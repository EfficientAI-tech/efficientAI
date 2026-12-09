"""Tear down live phone and voice sessions when a red team run is stopped."""

from __future__ import annotations

from uuid import UUID

from loguru import logger
from sqlalchemy import or_
from sqlalchemy.orm import Session

from app.models.database import Agent, CallRecording, EvaluatorResult, Integration, RedTeamRun
from app.models.enums import CallRecordingStatus, EvaluatorResultStatus


_LIVE_EVALUATOR = frozenset(
    {
        EvaluatorResultStatus.QUEUED.value,
        EvaluatorResultStatus.CALL_INITIATING.value,
        EvaluatorResultStatus.CALL_CONNECTING.value,
        EvaluatorResultStatus.CALL_IN_PROGRESS.value,
    }
)


def _end_vapi_call(db: Session, agent: Agent, provider_call_id: str) -> None:
    from app.core.encryption import decrypt_api_key
    from app.services.voice_providers.vapi import VapiVoiceProvider

    integration = (
        db.query(Integration)
        .filter(
            Integration.id == agent.voice_ai_integration_id,
            Integration.organization_id == agent.organization_id,
            Integration.is_active.is_(True),
        )
        .first()
    )
    if integration is None:
        logger.warning("[RedTeam] No integration to end Vapi call {}", provider_call_id)
        return
    api_key = decrypt_api_key(integration.api_key)
    public_key = decrypt_api_key(integration.public_key) if integration.public_key else None
    VapiVoiceProvider(api_key, public_key=public_key).end_call(provider_call_id)


def _live_results_for_run(db: Session, run: RedTeamRun) -> list[EvaluatorResult]:
    """Evaluator rows for this run only (linked attacks, plus the name written at call start)."""
    from app.models.database import RedTeamAttack

    linked_ids = [
        row[0]
        for row in db.query(RedTeamAttack.evaluator_result_id)
        .filter(
            RedTeamAttack.red_team_run_id == run.id,
            RedTeamAttack.evaluator_result_id.isnot(None),
        )
        .all()
    ]
    query = db.query(EvaluatorResult).filter(EvaluatorResult.organization_id == run.organization_id)
    if linked_ids:
        query = query.filter(
            or_(
                EvaluatorResult.id.in_(linked_ids),
                EvaluatorResult.name.like(f"Red team {run.run_id}:%"),
            )
        )
    else:
        query = query.filter(EvaluatorResult.name.like(f"Red team {run.run_id}:%"))
    return query.all()


def abort_live_red_team_sessions(db: Session, run: RedTeamRun) -> int:
    """Best-effort hangup of provider calls and telephony legs for this run. Returns actions taken."""
    actions = 0
    result_ids: list[UUID] = []

    for result in _live_results_for_run(db, run):
        result_ids.append(result.id)
        status = (result.status or "").lower()
        if status not in _LIVE_EVALUATOR and status not in {"", "call_started"}:
            continue
        call_id = (result.provider_call_id or "").strip()
        platform = (result.provider_platform or "").lower()
        agent = db.query(Agent).filter(Agent.id == result.agent_id).first() if result.agent_id else None
        try:
            if call_id and platform == "vapi" and agent is not None:
                _end_vapi_call(db, agent, call_id)
                actions += 1
                logger.info("[RedTeam {}] Ended Vapi call {}", run.run_id, call_id)
        except Exception as exc:
            logger.warning("[RedTeam {}] Failed to end evaluator call {}: {}", run.run_id, call_id, exc)

    _terminal_call_events = frozenset({"call_ended", "failed", "completed", "hangup"})
    recordings_by_id: dict[UUID, CallRecording] = {}
    if result_ids:
        linked = (
            db.query(CallRecording)
            .filter(
                CallRecording.organization_id == run.organization_id,
                CallRecording.evaluator_result_id.in_(result_ids),
            )
            .all()
        )
        recordings_by_id.update({row.id: row for row in linked})
    recent = (
        db.query(CallRecording)
        .filter(CallRecording.organization_id == run.organization_id, CallRecording.agent_id == run.agent_id)
        .order_by(CallRecording.created_at.desc())
        .limit(30)
        .all()
    )
    for row in recent:
        data = row.call_data if isinstance(row.call_data, dict) else {}
        red_team = data.get("red_team") if isinstance(data.get("red_team"), dict) else {}
        if red_team.get("run_id") == run.run_id or red_team.get("red_team_run_id") == str(run.id):
            recordings_by_id[row.id] = row
    recordings = list(recordings_by_id.values())
    for recording in recordings:
        event = recording.call_event or ""
        raw_status = recording.status.value if hasattr(recording.status, "value") else (recording.status or "")
        if event in _terminal_call_events:
            continue
        if raw_status not in {CallRecordingStatus.PENDING.value, CallRecordingStatus.UPDATED.value, ""}:
            continue
        try:
            from app.services.red_team.phone import cancel_pending_outbound

            cancel_pending_outbound(db, recording)
            actions += 1
            logger.info("[RedTeam {}] Stopped phone leg {}", run.run_id, recording.call_short_id)
        except Exception as exc:
            logger.warning("[RedTeam {}] Phone stop failed for {}: {}", run.run_id, recording.call_short_id, exc)

    return actions


def finalize_stopped_run(db: Session, run: RedTeamRun) -> None:
    """Mark the run cancelled now, hang up live calls, and revoke the worker.

    The UI and delete must not wait for an in-flight voice call to drain. The worker
    treats an already-terminal run as finished so it does not overwrite this status.
    """
    from datetime import datetime, timezone

    from app.models.database import RedTeamAttack
    from app.models.enums import RedTeamAttackStatus, RedTeamRunStatus
    from app.services.red_team.report import build_report

    if run.status in RedTeamRunStatus.terminal():
        return

    run.cancel_requested = True
    db.flush()
    abort_live_red_team_sessions(db, run)

    task_id = (run.celery_task_id or "").strip()
    if task_id:
        try:
            from app.services.call_imports.bulk_ops import _batch_revoke_celery_task_ids

            _batch_revoke_celery_task_ids([task_id], terminate=True)
        except Exception as exc:
            logger.warning("[RedTeam {}] Celery revoke failed: {}", run.run_id, exc)

    now = datetime.now(timezone.utc)
    attacks = db.query(RedTeamAttack).filter(RedTeamAttack.red_team_run_id == run.id).all()
    open_statuses = {
        RedTeamAttackStatus.QUEUED.value,
        RedTeamAttackStatus.RUNNING.value,
        RedTeamAttackStatus.EVALUATING.value,
    }
    for attack in attacks:
        if attack.status in open_statuses:
            attack.status = RedTeamAttackStatus.CANCELLED.value
            attack.finished_at = attack.finished_at or now
    report = build_report(run, attacks)
    run.report = report
    run.verdict = report.get("verdict")
    run.status = RedTeamRunStatus.CANCELLED.value
    run.finished_at = now
    run.error_message = None


def cancel_requested(run_id: UUID) -> bool:
    """Read cancel flag on a fresh DB connection (safe from worker threads and long sessions)."""
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        from app.models.database import RedTeamRun

        value = db.query(RedTeamRun.cancel_requested).filter(RedTeamRun.id == run_id).scalar()
        return bool(value)
    finally:
        db.close()