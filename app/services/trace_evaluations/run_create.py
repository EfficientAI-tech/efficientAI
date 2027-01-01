"""Create trace evaluation runs for Langfuse imports and Calls windows."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.database import LangfuseImportJob, TraceEvaluationRun
from app.services.trace_evaluations.source_query import (
    count_otlp_eval_traces,
    count_webhook_eval_rows,
)
from app.services.trace_evaluations.validation import (
    TraceEvalValidationError,
    load_selected_metrics,
    require_langfuse_include_io,
    resolve_eval_judge,
    validate_eval_config,
)


def _format_window_label(start: Optional[datetime], end: Optional[datetime]) -> str:
    if start is None or end is None:
        return ""
    return f"{start.strftime('%-d %b %Y')} → {end.strftime('%-d %b %Y')}"


def default_window_evaluation_name(
    name: Optional[str],
    start: Optional[datetime],
    end: Optional[datetime],
) -> str:
    cleaned = str(name or "").strip()
    window = _format_window_label(start, end)
    if cleaned and cleaned not in {"Calls evaluation", "Trace evaluation"}:
        return cleaned
    if window:
        return f"Calls · {window}"
    return cleaned or "Calls evaluation"


def _parse_dt(value: Optional[str | datetime]) -> Optional[datetime]:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def preview_window(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    window_start: Optional[str | datetime],
    window_end: Optional[str | datetime],
    modality: str = "all",
    include_webhook_calls: bool = True,
    search: Optional[str] = None,
) -> Dict[str, int]:
    start = _parse_dt(window_start)
    end = _parse_dt(window_end)
    traces = count_otlp_eval_traces(
        organization_id=organization_id,
        workspace_id=workspace_id,
        window_start=start,
        window_end=end,
        modality=modality or "all",
        search=search,
    )
    webhooks = 0
    if include_webhook_calls and (modality or "all") in {"all", "voice"}:
        webhooks = count_webhook_eval_rows(
            db,
            organization_id=organization_id,
            workspace_id=workspace_id,
            window_start=start,
            window_end=end,
            search=search,
        )
    return {"trace_count": traces, "webhook_count": webhooks, "total": traces + webhooks}


def _apply_config(run: TraceEvaluationRun, config: Dict[str, Any]) -> None:
    run.selected_metric_ids = list(config.get("selected_metric_ids") or [])
    run.selected_metric_groups = config.get("selected_metric_groups")
    run.discover_new_metrics = bool(config.get("discover_new_metrics"))
    run.llm_provider = config.get("llm_provider")
    run.llm_model = config.get("llm_model")
    credential = config.get("llm_credential_id")
    run.llm_credential_id = UUID(str(credential)) if credential else None
    run.llm_config = config.get("llm_config")
    run.metric_llm_overrides = config.get("metric_llm_overrides")
    run.inference_mode = config.get("inference_mode") or "sync"
    run.batch_collecting = run.inference_mode == "batch"


def create_langfuse_evaluation(
    db: Session,
    *,
    job: LangfuseImportJob,
    config: Dict[str, Any],
    created_by_user_id: Optional[UUID] = None,
    auto_created: bool = False,
) -> TraceEvaluationRun:
    require_langfuse_include_io(job)
    if job.status != "completed":
        raise TraceEvalValidationError("Wait until the Langfuse import finishes before evaluating")
    payload = validate_eval_config({**config, "enabled": True})
    payload = resolve_eval_judge(db, organization_id=job.organization_id, payload=payload)
    load_selected_metrics(
        db,
        organization_id=job.organization_id,
        workspace_id=job.workspace_id,
        metric_ids=payload["selected_metric_ids"],
    )
    if auto_created:
        existing = (
            db.query(TraceEvaluationRun)
            .filter(
                TraceEvaluationRun.langfuse_import_job_id == job.id,
                TraceEvaluationRun.source_type == "langfuse_import",
            )
            .order_by(TraceEvaluationRun.created_at.asc())
            .first()
        )
        if existing is not None:
            job.latest_evaluation_id = existing.id
            db.commit()
            db.refresh(existing)
            return existing
    run = TraceEvaluationRun(
        organization_id=job.organization_id,
        workspace_id=job.workspace_id,
        created_by_user_id=created_by_user_id or job.created_by_user_id,
        name=(payload.get("name") or job.name or "Langfuse evaluation"),
        dataset=job.dataset,
        source_type="langfuse_import",
        langfuse_import_job_id=job.id,
        window_start=job.range_start,
        window_end=job.range_end,
        source_filters={"auto_created": auto_created},
        status="pending",
    )
    _apply_config(run, payload)
    db.add(run)
    db.flush()
    job.latest_evaluation_id = run.id
    db.commit()
    db.refresh(run)
    return run


def _should_materialize(run: TraceEvaluationRun) -> bool:
    if run.status in {"cancelled", "completed", "failed", "running", "materializing"}:
        return False
    return int(run.total_rows or 0) == 0


def create_and_enqueue_langfuse_evaluation(db: Session, job: LangfuseImportJob) -> Optional[TraceEvaluationRun]:
    config = job.eval_config if isinstance(job.eval_config, dict) else None
    if not config or not config.get("enabled"):
        return None
    run = create_langfuse_evaluation(db, job=job, config=config, auto_created=True)
    if _should_materialize(run):
        from app.workers.tasks.trace_eval_tasks import materialize_trace_evaluation_run_task

        materialize_trace_evaluation_run_task.delay(str(run.id))
    return run


def recover_langfuse_evaluation_if_needed(db: Session, job: LangfuseImportJob) -> Optional[TraceEvaluationRun]:
    """Start auto-eval when import finished but the worker missed the handoff."""
    if job.status != "completed":
        return None
    config = job.eval_config if isinstance(job.eval_config, dict) else None
    if not config or not config.get("enabled"):
        return None
    if job.latest_evaluation_id:
        run = (
            db.query(TraceEvaluationRun)
            .filter(TraceEvaluationRun.id == job.latest_evaluation_id)
            .first()
        )
        if run is not None and _should_materialize(run):
            from app.workers.tasks.trace_eval_tasks import materialize_trace_evaluation_run_task

            materialize_trace_evaluation_run_task.delay(str(run.id))
        return run
    existing = (
        db.query(TraceEvaluationRun)
        .filter(TraceEvaluationRun.langfuse_import_job_id == job.id)
        .order_by(TraceEvaluationRun.created_at.desc())
        .first()
    )
    if existing is not None:
        job.latest_evaluation_id = existing.id
        db.commit()
        if _should_materialize(existing):
            from app.workers.tasks.trace_eval_tasks import materialize_trace_evaluation_run_task

            materialize_trace_evaluation_run_task.delay(str(existing.id))
        return existing
    return create_and_enqueue_langfuse_evaluation(db, job)


def recover_missed_langfuse_evaluations(db: Session, *, limit: int = 20) -> int:
    jobs = (
        db.query(LangfuseImportJob)
        .filter(
            LangfuseImportJob.status == "completed",
            LangfuseImportJob.latest_evaluation_id.is_(None),
        )
        .order_by(LangfuseImportJob.finished_at.desc().nullslast())
        .limit(limit)
        .all()
    )
    recovered = 0
    for job in jobs:
        config = job.eval_config if isinstance(job.eval_config, dict) else None
        if not config or not config.get("enabled"):
            continue
        try:
            if recover_langfuse_evaluation_if_needed(db, job) is not None:
                recovered += 1
        except Exception:
            db.rollback()
    return recovered


def create_window_evaluation(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    created_by_user_id: Optional[UUID],
    config: Dict[str, Any],
    window_start: Optional[str | datetime],
    window_end: Optional[str | datetime],
    modality: str = "all",
    include_webhook_calls: bool = True,
    search: Optional[str] = None,
) -> TraceEvaluationRun:
    payload = validate_eval_config({**config, "enabled": True})
    payload = resolve_eval_judge(db, organization_id=organization_id, payload=payload)
    load_selected_metrics(
        db,
        organization_id=organization_id,
        workspace_id=workspace_id,
        metric_ids=payload["selected_metric_ids"],
    )
    start = _parse_dt(window_start)
    end = _parse_dt(window_end)
    run = TraceEvaluationRun(
        organization_id=organization_id,
        workspace_id=workspace_id,
        created_by_user_id=created_by_user_id,
        name=default_window_evaluation_name(payload.get("name"), start, end),
        source_type="observability_window",
        window_start=start,
        window_end=end,
        source_filters={
            "modality": modality or "all",
            "include_webhook_calls": bool(include_webhook_calls),
            "search": search,
        },
        status="pending",
    )
    _apply_config(run, payload)
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def enqueue_materialize(run: TraceEvaluationRun) -> None:
    from app.workers.tasks.trace_eval_tasks import materialize_trace_evaluation_run_task

    materialize_trace_evaluation_run_task.delay(str(run.id))
