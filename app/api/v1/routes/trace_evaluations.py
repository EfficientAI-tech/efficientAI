"""Trace evaluation run APIs for Langfuse imports and Observability windows."""

from __future__ import annotations

import csv
import io
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.auth import Principal, get_principal
from app.core.auth.capabilities import CALLS_VIEW
from app.dependencies import get_api_key, get_db, get_organization_id, get_workspace_id, require_capability
from app.models.database import LangfuseImportJob, TraceEvaluationRow, TraceEvaluationRun
from app.services.trace_evaluations.cancel import cancel_run
from app.services.trace_evaluations.retry import retry_rows
from app.services.trace_evaluations.run_create import (
    create_langfuse_evaluation,
    create_window_evaluation,
    enqueue_materialize,
    preview_window,
)
from app.services.trace_evaluations.scoring import score_summary
from app.services.trace_evaluations.summaries import latest_evaluation_summary, row_badge
from app.services.trace_evaluations.validation import TraceEvalValidationError

router = APIRouter(prefix="/trace-evaluations", tags=["Trace Evaluations"])


class EvalConfigPayload(BaseModel):
    enabled: bool = True
    name: Optional[str] = None
    selected_metric_ids: List[str] = Field(default_factory=list)
    selected_metric_groups: Optional[Dict[str, Any]] = None
    llm_provider: Optional[str] = None
    llm_model: Optional[str] = None
    llm_credential_id: Optional[UUID] = None
    llm_config: Optional[Dict[str, Any]] = None
    metric_llm_overrides: Optional[Dict[str, Any]] = None
    discover_new_metrics: bool = False
    inference_mode: str = "sync"


class PreviewWindowRequest(BaseModel):
    window_start: Optional[str] = None
    window_end: Optional[str] = None
    modality: str = "all"
    include_webhook_calls: bool = True
    search: Optional[str] = None


class CreateRunRequest(EvalConfigPayload):
    source_type: str
    langfuse_import_job_id: Optional[UUID] = None
    window_start: Optional[str] = None
    window_end: Optional[str] = None
    modality: str = "all"
    include_webhook_calls: bool = True
    search: Optional[str] = None


class RetryRequest(BaseModel):
    row_ids: Optional[List[UUID]] = None


def _get_run(db: Session, organization_id: UUID, workspace_id: UUID, run_id: UUID) -> TraceEvaluationRun:
    run = (
        db.query(TraceEvaluationRun)
        .filter(
            TraceEvaluationRun.id == run_id,
            TraceEvaluationRun.organization_id == organization_id,
            TraceEvaluationRun.workspace_id == workspace_id,
        )
        .first()
    )
    if run is None:
        raise HTTPException(status_code=404, detail="Trace evaluation run not found")
    return run


def serialize_run(run: TraceEvaluationRun, *, created_by_email: Optional[str] = None) -> Dict[str, Any]:
    return {
        "id": str(run.id),
        "name": run.name,
        "created_by_email": created_by_email,
        "dataset": run.dataset,
        "source_type": run.source_type,
        "langfuse_import_job_id": str(run.langfuse_import_job_id) if run.langfuse_import_job_id else None,
        "window_start": run.window_start.isoformat() if run.window_start else None,
        "window_end": run.window_end.isoformat() if run.window_end else None,
        "source_filters": run.source_filters or {},
        "selected_metric_ids": run.selected_metric_ids or [],
        "selected_metric_groups": run.selected_metric_groups,
        "llm_provider": run.llm_provider,
        "llm_model": run.llm_model,
        "llm_credential_id": str(run.llm_credential_id) if run.llm_credential_id else None,
        "llm_config": run.llm_config,
        "metric_llm_overrides": run.metric_llm_overrides,
        "inference_mode": run.inference_mode,
        "batch_collecting": bool(run.batch_collecting),
        "status": run.status,
        "total_rows": int(run.total_rows or 0),
        "completed_rows": int(run.completed_rows or 0),
        "failed_rows": int(run.failed_rows or 0),
        "skipped_rows": int(run.skipped_rows or 0),
        "error_message": run.error_message,
        "tldr_summary": run.tldr_summary,
        "user_insights": run.user_insights,
        "metric_clusters": run.metric_clusters,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "created_by_user_id": str(run.created_by_user_id) if run.created_by_user_id else None,
    }


def serialize_row(row: TraceEvaluationRow, meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    summary = score_summary(row.metric_scores)
    extra = meta or {}
    started = extra.get("started_at") or (
        row.trace_started_at.isoformat() if row.trace_started_at else None
    )
    return {
        "id": str(row.id),
        "run_id": str(row.run_id) if row.run_id else None,
        "trace_source": row.trace_source,
        "trace_id": str(row.trace_id),
        "external_ref": extra.get("external_ref") or row.external_ref,
        "name": extra.get("name") or extra.get("external_ref") or row.external_ref,
        "environment": extra.get("environment"),
        "trace_status": extra.get("trace_status"),
        "duration_ms": extra.get("duration_ms"),
        "span_count": extra.get("span_count"),
        "turn_count": extra.get("turn_count"),
        "trace_started_at": started,
        "modality": row.modality,
        "status": row.status,
        "metric_scores": row.metric_scores or {},
        "error_message": row.error_message,
        "pass_count": summary["pass_count"],
        "fail_count": summary["fail_count"],
        "started_at": row.started_at.isoformat() if row.started_at else None,
        "finished_at": row.finished_at.isoformat() if row.finished_at else None,
    }


@router.post("/preview-window", dependencies=[Depends(require_capability(CALLS_VIEW))])
def preview_trace_evaluation_window(
    body: PreviewWindowRequest,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    return preview_window(
        db,
        organization_id=organization_id,
        workspace_id=workspace_id,
        window_start=body.window_start,
        window_end=body.window_end,
        modality=body.modality,
        include_webhook_calls=body.include_webhook_calls,
        search=body.search,
    )


@router.post("/runs", dependencies=[Depends(require_capability(CALLS_VIEW))])
def create_trace_evaluation_run(
    body: CreateRunRequest,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
    principal: Principal = Depends(get_principal),
):
    _ = api_key
    config = body.model_dump()
    try:
        if body.source_type == "langfuse_import":
            if not body.langfuse_import_job_id:
                raise TraceEvalValidationError("langfuse_import_job_id is required")
            job = (
                db.query(LangfuseImportJob)
                .filter(
                    LangfuseImportJob.id == body.langfuse_import_job_id,
                    LangfuseImportJob.organization_id == organization_id,
                    LangfuseImportJob.workspace_id == workspace_id,
                )
                .first()
            )
            if job is None:
                raise HTTPException(status_code=404, detail="Langfuse import not found")
            run = create_langfuse_evaluation(
                db,
                job=job,
                config=config,
                created_by_user_id=principal.user_id,
            )
        elif body.source_type == "observability_window":
            run = create_window_evaluation(
                db,
                organization_id=organization_id,
                workspace_id=workspace_id,
                created_by_user_id=principal.user_id,
                config=config,
                window_start=body.window_start,
                window_end=body.window_end,
                modality=body.modality,
                include_webhook_calls=body.include_webhook_calls,
                search=body.search,
            )
        else:
            raise TraceEvalValidationError("source_type must be langfuse_import or observability_window")
    except TraceEvalValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    enqueue_materialize(run)
    return serialize_run(run)


@router.get("/insights", dependencies=[Depends(require_capability(CALLS_VIEW))])
def get_trace_evaluation_source_insights(
    source_type: Optional[str] = Query(None),
    langfuse_import_job_id: Optional[UUID] = Query(None),
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    from app.services.trace_evaluations.insights import build_source_insights

    return build_source_insights(
        db,
        organization_id=organization_id,
        workspace_id=workspace_id,
        langfuse_import_job_id=langfuse_import_job_id,
        source_type=source_type,
    )


@router.get("/runs", dependencies=[Depends(require_capability(CALLS_VIEW))])
def list_trace_evaluation_runs(
    source_type: Optional[str] = Query(None),
    langfuse_import_job_id: Optional[UUID] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=200),
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    query = db.query(TraceEvaluationRun).filter(
        TraceEvaluationRun.organization_id == organization_id,
        TraceEvaluationRun.workspace_id == workspace_id,
    )
    if source_type:
        if source_type == "observability":
            query = query.filter(TraceEvaluationRun.source_type.in_(("observability_window", "live_auto")))
        else:
            query = query.filter(TraceEvaluationRun.source_type == source_type)
    if langfuse_import_job_id:
        query = query.filter(TraceEvaluationRun.langfuse_import_job_id == langfuse_import_job_id)
    total = query.count()
    runs = query.order_by(TraceEvaluationRun.created_at.desc()).offset(skip).limit(limit).all()
    from app.core.auth.user_emails import emails_for_user_ids

    emails = emails_for_user_ids(db, [run.created_by_user_id for run in runs if run.created_by_user_id])
    return {
        "items": [
            serialize_run(
                run,
                created_by_email=emails.get(run.created_by_user_id) if run.created_by_user_id else None,
            )
            for run in runs
        ],
        "total": total,
    }


@router.get("/runs/{run_id}", dependencies=[Depends(require_capability(CALLS_VIEW))])
def get_trace_evaluation_run(
    run_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    run = _get_run(db, organization_id, workspace_id, run_id)
    from app.core.auth.user_emails import emails_for_user_ids

    emails = emails_for_user_ids(db, [run.created_by_user_id] if run.created_by_user_id else [])
    return serialize_run(
        run,
        created_by_email=emails.get(run.created_by_user_id) if run.created_by_user_id else None,
    )


@router.get("/runs/{run_id}/rows", dependencies=[Depends(require_capability(CALLS_VIEW))])
def list_trace_evaluation_rows(
    run_id: UUID,
    status: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    _get_run(db, organization_id, workspace_id, run_id)
    query = db.query(TraceEvaluationRow).filter(TraceEvaluationRow.run_id == run_id)
    if status and status != "all":
        query = query.filter(TraceEvaluationRow.status == status)
    if search and search.strip():
        needle = f"%{search.strip()}%"
        query = query.filter(TraceEvaluationRow.external_ref.ilike(needle))
    total = query.count()
    rows = (
        query.order_by(TraceEvaluationRow.trace_started_at.desc().nullslast(), TraceEvaluationRow.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    from app.services.trace_evaluations.row_hydrate import hydrate_evaluation_rows

    meta = hydrate_evaluation_rows(db, rows)
    return {
        "items": [serialize_row(row, meta.get(str(row.trace_id))) for row in rows],
        "total": total,
    }


@router.get("/runs/{run_id}/rows/{row_id}", dependencies=[Depends(require_capability(CALLS_VIEW))])
def get_trace_evaluation_row(
    run_id: UUID,
    row_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    _get_run(db, organization_id, workspace_id, run_id)
    row = (
        db.query(TraceEvaluationRow)
        .filter(TraceEvaluationRow.id == row_id, TraceEvaluationRow.run_id == run_id)
        .first()
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Trace evaluation row not found")
    from app.services.trace_evaluations.row_hydrate import hydrate_evaluation_rows
    from app.services.trace_evaluations.transcript_loader import load_trace_turns

    meta = hydrate_evaluation_rows(db, [row]).get(str(row.trace_id)) or {}
    payload = serialize_row(row, meta)
    payload["transcript"] = load_trace_turns(
        db,
        organization_id=organization_id,
        workspace_id=workspace_id,
        trace_source=row.trace_source,
        trace_id=row.trace_id,
    )
    payload["metadata"] = {
        "trace_id": str(row.trace_id),
        "external_ref": payload.get("external_ref"),
        "name": payload.get("name"),
        "environment": payload.get("environment"),
        "trace_status": payload.get("trace_status"),
        "duration_ms": payload.get("duration_ms"),
        "span_count": payload.get("span_count"),
        "turn_count": payload.get("turn_count") or len(payload["transcript"]),
        "started_at": payload.get("trace_started_at"),
        "modality": payload.get("modality"),
        "trace_source": row.trace_source,
        "session_id": meta.get("session_id"),
        "user_id": meta.get("user_id"),
        "transport": meta.get("transport"),
        "call_event": meta.get("call_event"),
    }
    return payload


@router.get("/runs/{run_id}/aggregate", dependencies=[Depends(require_capability(CALLS_VIEW))])
def get_trace_evaluation_aggregate(
    run_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    run = _get_run(db, organization_id, workspace_id, run_id)
    cached = run.aggregate_cache if isinstance(run.aggregate_cache, dict) else None
    cached_metrics = cached.get("metrics") if cached else None
    cache_has_value_counts = isinstance(cached_metrics, list) and all(
        isinstance(item, dict) and "value_counts" in item for item in cached_metrics
    )
    if (
        cached
        and cache_has_value_counts
        and int(cached.get("completed_rows") or -1) == int(run.completed_rows or 0)
        and run.status in {"completed", "partial", "failed", "cancelled"}
    ):
        return cached
    metrics: Dict[str, Dict[str, Any]] = {}
    completed_rows = 0
    query = (
        db.query(TraceEvaluationRow.metric_scores)
        .filter(TraceEvaluationRow.run_id == run.id, TraceEvaluationRow.status == "completed")
        .yield_per(500)
    )
    for (metric_scores,) in query:
        completed_rows += 1
        scores = metric_scores if isinstance(metric_scores, dict) else {}
        for metric_id, payload in scores.items():
            if str(metric_id).startswith("__") or not isinstance(payload, dict):
                continue
            bucket = metrics.setdefault(
                str(metric_id),
                {
                    "metric_id": str(metric_id),
                    "metric_name": payload.get("metric_name") or str(metric_id),
                    "type": payload.get("type"),
                    "count": 0,
                    "pass_count": 0,
                    "fail_count": 0,
                    "value_counts": {},
                },
            )
            bucket["count"] += 1
            summary = score_summary({metric_id: payload})
            bucket["pass_count"] += summary["pass_count"]
            bucket["fail_count"] += summary["fail_count"]
            label = str(payload.get("value") if payload.get("value") is not None else "—")
            bucket["value_counts"][label] = int(bucket["value_counts"].get(label) or 0) + 1
    items = []
    for bucket in metrics.values():
        count = max(1, int(bucket["count"]))
        items.append(
            {
                **bucket,
                "pass_rate": bucket["pass_count"] / count,
            }
        )
    run.aggregate_cache = {"metrics": items, "completed_rows": completed_rows}
    db.commit()
    return run.aggregate_cache


@router.post("/runs/{run_id}/retry", dependencies=[Depends(require_capability(CALLS_VIEW))])
def retry_trace_evaluation_run(
    run_id: UUID,
    body: RetryRequest | None = None,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    run = _get_run(db, organization_id, workspace_id, run_id)
    retried = retry_rows(db, run, row_ids=(body.row_ids if body else None))
    return {"retried": retried, "run": serialize_run(run)}


@router.post("/runs/{run_id}/rows/{row_id}/retry", dependencies=[Depends(require_capability(CALLS_VIEW))])
def retry_trace_evaluation_row(
    run_id: UUID,
    row_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    run = _get_run(db, organization_id, workspace_id, run_id)
    retried = retry_rows(db, run, row_ids=[row_id])
    return {"retried": retried}


@router.post("/runs/{run_id}/cancel", dependencies=[Depends(require_capability(CALLS_VIEW))])
def cancel_trace_evaluation_run(
    run_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    run = cancel_run(db, _get_run(db, organization_id, workspace_id, run_id))
    return serialize_run(run)


@router.post("/runs/{run_id}/insights", dependencies=[Depends(require_capability(CALLS_VIEW))])
def generate_trace_evaluation_insights(
    run_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    run = _get_run(db, organization_id, workspace_id, run_id)
    aggregate = get_trace_evaluation_aggregate(
        run_id, organization_id, workspace_id, db, api_key
    )
    weakest = sorted(aggregate.get("metrics") or [], key=lambda item: item.get("pass_rate") or 0)[:5]
    narrative = (
        f"{run.completed_rows} traces scored, {run.failed_rows} failed, {run.skipped_rows} skipped."
    )
    run.tldr_summary = {
        "narrative": narrative,
        "patterns": [
            f"{item.get('metric_name')}: {round((item.get('pass_rate') or 0) * 100)}% pass"
            for item in weakest
        ],
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "generated_at_completed_rows": int(run.completed_rows or 0),
    }
    db.commit()
    return run.tldr_summary


@router.get("/runs/{run_id}/export", dependencies=[Depends(require_capability(CALLS_VIEW))])
def export_trace_evaluation_run(
    run_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    run = _get_run(db, organization_id, workspace_id, run_id)

    def _rows():
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(
            ["row_id", "trace_id", "external_ref", "source", "status", "pass_count", "fail_count", "error"]
        )
        yield buffer.getvalue()
        query = (
            db.query(TraceEvaluationRow)
            .filter(TraceEvaluationRow.run_id == run.id)
            .order_by(TraceEvaluationRow.created_at.asc())
            .yield_per(500)
        )
        for row in query:
            buffer.seek(0)
            buffer.truncate(0)
            summary = score_summary(row.metric_scores)
            db.expunge(row)
            writer.writerow(
                [
                    str(row.id),
                    str(row.trace_id),
                    row.external_ref or "",
                    row.trace_source,
                    row.status,
                    summary["pass_count"],
                    summary["fail_count"],
                    row.error_message or "",
                ]
            )
            yield buffer.getvalue()

    filename = f"trace-evaluation-{run.id}.csv"
    return StreamingResponse(
        _rows(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/traces/{trace_source}/{trace_id}", dependencies=[Depends(require_capability(CALLS_VIEW))])
def get_latest_trace_evaluation(
    trace_source: str,
    trace_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    row = (
        db.query(TraceEvaluationRow)
        .filter(
            TraceEvaluationRow.organization_id == organization_id,
            TraceEvaluationRow.workspace_id == workspace_id,
            TraceEvaluationRow.trace_source == trace_source,
            TraceEvaluationRow.trace_id == trace_id,
        )
        .order_by(TraceEvaluationRow.created_at.desc())
        .first()
    )
    if row is None:
        return {"latest_evaluation": None}
    payload = serialize_row(row)
    payload["latest_evaluation"] = row_badge(row, include_scores=True)
    return payload
