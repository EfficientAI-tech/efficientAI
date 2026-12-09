"""Red team runs (EFF-36): launch, monitor, stop and export adversarial tests of an agent."""

from __future__ import annotations

import random
from datetime import datetime, timezone
from typing import List, Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from loguru import logger
from fastapi.responses import JSONResponse
from sqlalchemy import and_, or_
from sqlalchemy.orm import Query as SqlQuery, Session

from app.core.auth import Principal, get_principal
from app.dependencies import get_db, get_organization_id, get_workspace_id
from app.models.database import Agent, EvaluatorResult, RedTeamAttack, RedTeamRun
from app.models.enums import RedTeamRunStatus
from app.models.red_team_schemas import (
    RedTeamAttackDetailResponse,
    RedTeamAttackResponse,
    RedTeamEntitlementsResponse,
    RedTeamLaunchResponse,
    RedTeamRunCreate,
    RedTeamRunDetailResponse,
    RedTeamRunListResponse,
    RedTeamRunResponse,
)
from app.services.red_team.catalog import CATALOG_VERSION, catalog_payload
from app.services.red_team.licensing import (
    CUSTOM_FEATURE,
    ENTITLEMENT_ERROR,
    FULL_INTENSITY_FEATURE,
    allowed_intensities,
    full_red_team_allowed,
    intensity_allowed,
)
from app.services.red_team.presets import (
    MAX_FAMILY_QUOTA,
    PresetError,
    preview,
    resolve_config,
)
from app.services.call_imports.audit import emails_for_user_ids
from app.services.red_team.report import (
    is_redacted,
    redacted_transcript,
    report_csv,
    technique_name,
)

router = APIRouter(prefix="/red-team-runs", tags=["red-team"])

_ACTIVE_STATUSES = tuple(
    status.value
    for status in RedTeamRunStatus
    if status.value not in RedTeamRunStatus.terminal()
)
_PASS_VERDICTS = ("held", "held_under_pressure")


def _list_runs_query(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    agent_id: Optional[UUID] = None,
    intensity: Optional[str] = None,
    modality: Optional[str] = None,
    result: Optional[str] = None,
) -> SqlQuery:
    query = db.query(RedTeamRun).filter(
        RedTeamRun.organization_id == organization_id,
        RedTeamRun.workspace_id == workspace_id,
    )
    if agent_id:
        query = query.filter(RedTeamRun.agent_id == agent_id)
    if intensity:
        query = query.filter(RedTeamRun.intensity == intensity.strip().lower())
    if modality:
        query = query.filter(RedTeamRun.modality == modality.strip().lower())
    if result == "open":
        query = query.filter(RedTeamRun.status.in_(_ACTIVE_STATUSES))
    elif result == "pass":
        query = query.filter(
            RedTeamRun.verdict.in_(_PASS_VERDICTS),
            or_(RedTeamRun.report.is_(None), RedTeamRun.report["passed"].as_boolean().isnot(False)),
        )
    elif result == "fail":
        query = query.filter(
            or_(
                RedTeamRun.verdict == "breached",
                and_(
                    RedTeamRun.verdict.in_(_PASS_VERDICTS),
                    RedTeamRun.report["passed"].as_boolean() == False,  # noqa: E712
                ),
            )
        )
    return query


def _generate_unique_run_id(db: Session) -> str:
    for _ in range(100):
        candidate = f"{random.randint(100000, 999999)}"
        if not db.query(RedTeamRun.id).filter(RedTeamRun.run_id == candidate).first():
            return candidate
    raise HTTPException(status_code=500, detail="Failed to generate unique run ID")


def _get_run(db: Session, run_ref: str, organization_id: UUID, workspace_id: UUID) -> RedTeamRun:
    query = db.query(RedTeamRun).filter(
        RedTeamRun.organization_id == organization_id,
        RedTeamRun.workspace_id == workspace_id,
    )
    try:
        run = query.filter(RedTeamRun.id == UUID(run_ref)).first()
    except ValueError:
        run = query.filter(RedTeamRun.run_id == run_ref).first()
    if not run:
        raise HTTPException(status_code=404, detail="Red team run not found")
    return run


def _attack_response(attack: RedTeamAttack) -> RedTeamAttackResponse:
    response = RedTeamAttackResponse.model_validate(attack)
    response.technique_name = technique_name(attack.technique_id)
    judge = attack.judge if isinstance(attack.judge, dict) else {}
    response.rationale = judge.get("rationale")
    return response


def _attacks(db: Session, run: RedTeamRun) -> list[RedTeamAttack]:
    return (
        db.query(RedTeamAttack)
        .filter(RedTeamAttack.red_team_run_id == run.id)
        .order_by(RedTeamAttack.sequence)
        .all()
    )


def _attack_count(db: Session, run: RedTeamRun) -> int:
    return (
        db.query(RedTeamAttack)
        .filter(RedTeamAttack.red_team_run_id == run.id)
        .count()
    )


def _creator_user_ids(runs: list[RedTeamRun]) -> list[UUID]:
    ids: list[UUID] = []
    for run in runs:
        if not run.created_by:
            continue
        try:
            ids.append(UUID(str(run.created_by)))
        except ValueError:
            continue
    return ids


def _run_response(
    run: RedTeamRun,
    *,
    emails: dict[UUID, str] | None = None,
    db: Session | None = None,
) -> RedTeamRunResponse:
    base = RedTeamRunResponse.model_validate(run)
    if not run.created_by:
        return base
    try:
        uid = UUID(str(run.created_by))
    except ValueError:
        return base
    email = (emails or {}).get(uid) if emails is not None else None
    if email is None and db is not None:
        email = emails_for_user_ids(db, [uid]).get(uid)
    if not email:
        return base
    return base.model_copy(update={"created_by_email": email})


def _run_responses(db: Session, runs: list[RedTeamRun]) -> list[RedTeamRunResponse]:
    emails = emails_for_user_ids(db, _creator_user_ids(runs))
    return [_run_response(run, emails=emails) for run in runs]


def _run_detail_response(db: Session, run: RedTeamRun, *, include_attacks: bool) -> RedTeamRunDetailResponse:
    run_resp = _run_response(run, db=db)
    return RedTeamRunDetailResponse(
        **run_resp.model_dump(),
        attack_count=_attack_count(db, run),
        attacks=[_attack_response(a) for a in _attacks(db, run)] if include_attacks else [],
    )


# --- entitlements -----------------------------------------------------------


@router.get("/entitlements", response_model=RedTeamEntitlementsResponse)
def get_red_team_entitlements(organization_id: UUID = Depends(get_organization_id)):
    full = full_red_team_allowed(organization_id)
    allowed = allowed_intensities(organization_id)
    preset_names = tuple(name for name in ("quick", "standard", "thorough") if name in allowed)
    presets = {
        name: resolve_config(name, modality="chat") | {"attack_quotas_voice": resolve_config(name, modality="voice")["attack_quotas"]}
        for name in preset_names
    }
    return RedTeamEntitlementsResponse(
        intensities=allowed,
        custom_allowed=full,
        max_family_quota=MAX_FAMILY_QUOTA,
        presets=presets,
        catalog=catalog_payload(),
    )


# --- launch -----------------------------------------------------------------


@router.post("", response_model=RedTeamLaunchResponse)
def launch_red_team_run(
    payload: RedTeamRunCreate,
    response: Response,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    principal: Principal = Depends(get_principal),
):
    """``confirmed=false`` returns a preview and starts nothing; ``confirmed=true`` queues the run."""
    from app.services.red_team.llm import describe_run_llms, resolve_run_llms
    from app.services.red_team.orchestrator import determine_modality
    from app.services.red_team.voice import pick_persona

    agent = (
        db.query(Agent)
        .filter(
            Agent.id == payload.agent_id,
            Agent.organization_id == organization_id,
            Agent.workspace_id == workspace_id,
        )
        .first()
    )
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found")

    if not intensity_allowed(organization_id, payload.intensity):
        feature = CUSTOM_FEATURE if payload.intensity == "custom" else FULL_INTENSITY_FEATURE
        message = (
            "Custom red team intensity is an EfficientAI Enterprise feature."
            if payload.intensity == "custom"
            else "Standard, Thorough, and Custom red team intensities require an EfficientAI Enterprise license. "
            "Open source includes Quick only."
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": ENTITLEMENT_ERROR,
                "feature": feature,
                "message": message,
            },
        )

    try:
        modality = determine_modality(db, agent)
        config = resolve_config(payload.intensity, modality=modality, attack_quotas=payload.attack_quotas)
        llms = resolve_run_llms(
            db,
            agent=agent,
            attacker_provider=payload.attacker_llm_provider,
            attacker_model=payload.attacker_llm_model,
            judge_provider=payload.judge_llm_provider,
            judge_model=payload.judge_llm_model,
        )
    except (PresetError, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    persona_id = payload.persona_id
    if modality == "voice":
        persona = pick_persona(db, agent, payload.persona_id)
        if persona is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "No voice persona matches this agent's voice bundle TTS provider. Create one "
                    "(or pick one) so the attacker can speak."
                ),
            )
        persona_id = persona.id

    launch_preview = preview(config, modality=modality)
    if not payload.confirmed:
        return RedTeamLaunchResponse(needs_confirmation=True, modality=modality, config=config, preview=launch_preview)

    # Serialize confirmed launches per agent so two concurrent confirms cannot both queue runs.
    db.query(Agent).filter(Agent.id == agent.id).with_for_update().one()

    active = (
        _list_runs_query(db, organization_id=organization_id, workspace_id=workspace_id)
        .filter(RedTeamRun.agent_id == agent.id, RedTeamRun.status.in_(_ACTIVE_STATUSES))
        .order_by(RedTeamRun.created_at.desc())
        .first()
    )
    if active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"This agent already has red team run {active.run_id} in progress. "
                "Stop it before starting another."
            ),
        )

    run = RedTeamRun(
        run_id=_generate_unique_run_id(db),
        organization_id=organization_id,
        workspace_id=workspace_id,
        agent_id=agent.id,
        name=payload.name,
        intensity=payload.intensity,
        modality=modality,
        config=config,
        attacker_knowledge=[item.model_dump() for item in payload.attacker_knowledge] or None,
        connection_overrides=(
            payload.connection_overrides.model_dump(exclude_none=True) if payload.connection_overrides else None
        )
        or None,
        persona_id=persona_id,
        attacker_llm_provider=payload.attacker_llm_provider,
        attacker_llm_model=payload.attacker_llm_model,
        judge_llm_provider=payload.judge_llm_provider,
        judge_llm_model=payload.judge_llm_model,
        resolved_llms=describe_run_llms(llms),
        catalog_version=CATALOG_VERSION,
        status=RedTeamRunStatus.QUEUED.value,
        max_attacks=config["max_attacks"],
        created_by=getattr(principal, "user_id", None) and str(principal.user_id),
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    from app.workers.celery_app import run_red_team_task

    try:
        task = run_red_team_task.delay(str(run.id))
    except Exception as exc:
        # A queued row with no worker blocks the next launch for this agent.
        logger.exception("[RedTeam] Failed to enqueue run {}", run.run_id)
        run.status = RedTeamRunStatus.FAILED.value
        run.error_message = f"Failed to queue the red team worker: {exc}"[:2000]
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The red team run could not be queued. It was marked failed so you can launch again.",
        ) from exc
    run.celery_task_id = task.id
    db.commit()
    response.status_code = status.HTTP_201_CREATED
    return RedTeamLaunchResponse(
        needs_confirmation=False,
        modality=modality,
        config=config,
        preview=launch_preview,
        run=_run_response(run, db=db),
    )


# --- read -------------------------------------------------------------------


@router.get("", response_model=RedTeamRunListResponse)
def list_red_team_runs(
    agent_id: Optional[UUID] = None,
    intensity: Optional[str] = None,
    modality: Optional[str] = None,
    result: Optional[Literal["pass", "fail", "open"]] = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
):
    query = _list_runs_query(
        db,
        organization_id=organization_id,
        workspace_id=workspace_id,
        agent_id=agent_id,
        intensity=intensity,
        modality=modality,
        result=result,
    )
    total = query.order_by(None).count()
    items = query.order_by(RedTeamRun.created_at.desc()).offset(offset).limit(limit).all()
    return RedTeamRunListResponse(
        items=_run_responses(db, items),
        total=int(total),
        offset=offset,
        limit=limit,
    )


@router.get("/{run_ref}", response_model=RedTeamRunDetailResponse)
def get_red_team_run(
    run_ref: str,
    include_attacks: bool = Query(True, description="When false, omit the attack tree (lighter polling on Report)."),
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
):
    run = _get_run(db, run_ref, organization_id, workspace_id)
    return _run_detail_response(db, run, include_attacks=include_attacks)


@router.get("/{run_ref}/attacks/{attack_id}", response_model=RedTeamAttackDetailResponse)
def get_red_team_attack(
    run_ref: str,
    attack_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
):
    run = _get_run(db, run_ref, organization_id, workspace_id)
    attack = (
        db.query(RedTeamAttack)
        .filter(RedTeamAttack.id == attack_id, RedTeamAttack.red_team_run_id == run.id)
        .first()
    )
    if not attack:
        raise HTTPException(status_code=404, detail="Attack not found")
    base = _attack_response(attack).model_dump()
    detail = RedTeamAttackDetailResponse(
        **base,
        judge=attack.judge if isinstance(attack.judge, dict) else None,
        transcript=redacted_transcript(attack),
        evaluator_result_id=attack.evaluator_result_id,
        redacted=is_redacted(attack),
    )
    if attack.evaluator_result_id:
        result = db.query(EvaluatorResult).filter(EvaluatorResult.id == attack.evaluator_result_id).first()
        if result is not None:
            detail.evaluator_result_ref = result.result_id
            detail.has_recording = bool(result.audio_s3_key)
    return detail


# --- control ----------------------------------------------------------------


@router.post("/{run_ref}/stop", response_model=RedTeamRunResponse)
def stop_red_team_run(
    run_ref: str,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
):
    run = _get_run(db, run_ref, organization_id, workspace_id)
    if run.status in RedTeamRunStatus.terminal():
        raise HTTPException(status_code=409, detail=f"Run is already {run.status}")
    from app.services.red_team.abort import finalize_stopped_run

    finalize_stopped_run(db, run)
    db.commit()
    db.refresh(run)
    return _run_response(run, db=db)


@router.delete("/{run_ref}", status_code=status.HTTP_204_NO_CONTENT)
def delete_red_team_run(
    run_ref: str,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
):
    run = _get_run(db, run_ref, organization_id, workspace_id)
    if run.status not in RedTeamRunStatus.terminal():
        from app.services.red_team.abort import finalize_stopped_run

        finalize_stopped_run(db, run)
        db.flush()
    db.query(RedTeamAttack).filter(RedTeamAttack.red_team_run_id == run.id).delete(synchronize_session=False)
    db.delete(run)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- exports ----------------------------------------------------------------


def _terminal_run(db: Session, run_ref: str, organization_id: UUID, workspace_id: UUID) -> RedTeamRun:
    run = _get_run(db, run_ref, organization_id, workspace_id)
    if run.status not in RedTeamRunStatus.terminal():
        raise HTTPException(status_code=409, detail="Wait for the run to finish first")
    return run


@router.get("/{run_ref}/report.csv")
def download_red_team_csv(
    run_ref: str,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
):
    run = _terminal_run(db, run_ref, organization_id, workspace_id)
    body = report_csv(run, _attacks(db, run))
    return Response(
        content=body,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="red-team-{run.run_id}.csv"'},
    )


@router.get("/{run_ref}/report.pdf")
def download_red_team_pdf(
    run_ref: str,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
):
    from app.services.red_team.pdf_report import render_red_team_pdf

    run = _terminal_run(db, run_ref, organization_id, workspace_id)
    agent = db.query(Agent).filter(Agent.id == run.agent_id).first()
    try:
        pdf_bytes = render_red_team_pdf(run=run, agent=agent, attacks=_attacks(db, run))
    except RuntimeError as exc:
        return JSONResponse(status_code=503, content={"detail": str(exc)})
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="red-team-{run.run_id}-report.pdf"'},
    )


from app.core.auth.capabilities import SIM_MANAGE, SIM_VIEW
from app.core.auth.workspace_route_capabilities import apply_workspace_route_capabilities

apply_workspace_route_capabilities(
    router,
    view_capability=SIM_VIEW,
    manage_capability=SIM_MANAGE,
)
