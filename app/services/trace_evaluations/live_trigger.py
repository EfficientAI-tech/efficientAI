"""Debounced live auto-evaluation for closed platform traces and webhook calls."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID

import redis
from loguru import logger
from sqlalchemy.orm import Session

from app.config import settings
from app.models.database import CallRecording, TraceAutoEvalConfig, TraceEvaluationRow, TraceEvaluationRun
from app.services.langfuse.constants import LANGFUSE_SOURCE
from app.services.trace_evaluations.validation import sampling_includes

CONFIG_CACHE_PREFIX = "trace-eval:auto_cfg:"
DEBOUNCE_PREFIX = "trace-eval:live_debounce:"
DEBOUNCE_SECONDS = 10
CONFIG_CACHE_TTL = 60


def _redis() -> redis.Redis:
    return redis.from_url(settings.REDIS_URL, decode_responses=True)


def invalidate_auto_eval_cache(workspace_id: UUID) -> None:
    try:
        _redis().delete(f"{CONFIG_CACHE_PREFIX}{workspace_id}")
    except redis.RedisError:
        pass


def get_auto_eval_config(db: Session, workspace_id: UUID) -> Optional[TraceAutoEvalConfig]:
    cache_key = f"{CONFIG_CACHE_PREFIX}{workspace_id}"
    try:
        cached = _redis().get(cache_key)
        if cached == "none":
            return None
        if cached:
            payload = json.loads(cached)
            config = (
                db.query(TraceAutoEvalConfig)
                .filter(TraceAutoEvalConfig.id == UUID(payload["id"]))
                .first()
            )
            if config is not None:
                return config
    except (redis.RedisError, ValueError, KeyError, TypeError):
        pass
    config = (
        db.query(TraceAutoEvalConfig)
        .filter(TraceAutoEvalConfig.workspace_id == workspace_id)
        .first()
    )
    try:
        client = _redis()
        if config is None:
            client.setex(cache_key, CONFIG_CACHE_TTL, "none")
        else:
            client.setex(cache_key, CONFIG_CACHE_TTL, json.dumps({"id": str(config.id)}))
    except redis.RedisError:
        pass
    return config


def _is_playground_trace(trace: Any) -> bool:
    transport = str(getattr(trace, "transport", "") or "").lower()
    if transport != "websocket":
        return False
    if getattr(trace, "evaluator_result_id", None):
        return True
    aggregates = getattr(trace, "component_aggregates", None) or {}
    if isinstance(aggregates, dict) and aggregates.get("playground"):
        return True
    source = str(getattr(trace, "source", "") or "").lower()
    return source in {"playground", "internal"}


def _modality_of_trace(trace: Any) -> str:
    aggregates = getattr(trace, "component_aggregates", None) or {}
    if isinstance(aggregates, dict) and aggregates.get("session_modality") in {"voice", "chat"}:
        return str(aggregates.get("session_modality"))
    transport = str(getattr(trace, "transport", "") or "").lower()
    if transport in {"custom", "chat", "websocket"}:
        return "chat"
    return "voice"


def schedule_live_trace_auto_eval(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    trace_id: UUID,
    trace_source: str,
    modality: Optional[str] = None,
) -> None:
    try:
        from app.workers.tasks.trace_eval_tasks import enqueue_live_trace_auto_eval_task

        enqueue_live_trace_auto_eval_task.apply_async(
            args=[
                str(organization_id),
                str(workspace_id),
                str(trace_id),
                trace_source,
                modality,
            ],
            countdown=DEBOUNCE_SECONDS,
            queue="trace-eval-control",
        )
    except Exception:
        logger.exception("Failed to schedule live trace auto-eval for {}", trace_id)


def maybe_schedule_closed_trace(trace: Any) -> None:
    if trace is None:
        return
    if getattr(trace, "evaluator_result_id", None):
        return
    if str(getattr(trace, "source", "") or "") == LANGFUSE_SOURCE:
        return
    if _is_playground_trace(trace):
        return
    status = str(getattr(trace, "status", "") or "")
    if status not in {"closed", "finalized"}:
        return
    schedule_live_trace_auto_eval(
        organization_id=trace.organization_id,
        workspace_id=trace.workspace_id,
        trace_id=trace.id,
        trace_source="otlp_trace",
        modality=_modality_of_trace(trace),
    )


def maybe_schedule_webhook_call(recording: CallRecording) -> None:
    if recording is None:
        return
    if recording.evaluator_result_id is not None:
        return
    if str(recording.call_event or "") != "call_ended":
        return
    schedule_live_trace_auto_eval(
        organization_id=recording.organization_id,
        workspace_id=recording.workspace_id,
        trace_id=recording.id,
        trace_source="webhook_call",
        modality="voice",
    )


def _daily_live_run(db: Session, config: TraceAutoEvalConfig) -> TraceEvaluationRun:
    today = datetime.now(timezone.utc).date().isoformat()
    existing = (
        db.query(TraceEvaluationRun)
        .filter(
            TraceEvaluationRun.workspace_id == config.workspace_id,
            TraceEvaluationRun.source_type == "live_auto",
            TraceEvaluationRun.auto_eval_config_id == config.id,
            TraceEvaluationRun.dataset == today,
            TraceEvaluationRun.status != "cancelled",
        )
        .order_by(TraceEvaluationRun.created_at.desc())
        .first()
    )
    if existing is not None:
        return existing
    run = TraceEvaluationRun(
        organization_id=config.organization_id,
        workspace_id=config.workspace_id,
        name=f"Live auto-eval {today}",
        dataset=today,
        source_type="live_auto",
        auto_eval_config_id=config.id,
        selected_metric_ids=list(config.selected_metric_ids or []),
        selected_metric_groups=config.selected_metric_groups,
        discover_new_metrics=bool(config.discover_new_metrics),
        llm_provider=config.llm_provider,
        llm_model=config.llm_model,
        llm_credential_id=config.llm_credential_id,
        llm_config=config.llm_config,
        metric_llm_overrides=config.metric_llm_overrides,
        inference_mode="sync",
        status="running",
        started_at=datetime.now(timezone.utc),
    )
    db.add(run)
    db.flush()
    return run


def enqueue_live_row(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    trace_id: UUID,
    trace_source: str,
    modality: Optional[str],
) -> Optional[TraceEvaluationRow]:
    config = get_auto_eval_config(db, workspace_id)
    if config is None or not config.enabled:
        return None
    if not config.selected_metric_ids:
        return None
    if not str(config.llm_provider or "").strip() or not str(config.llm_model or "").strip():
        return None
    if trace_source == "webhook_call" and not config.include_webhook_calls:
        return None
    resolved_modality = modality or ("voice" if trace_source == "webhook_call" else None)
    if config.modality_filter not in {None, "", "all"} and resolved_modality:
        if config.modality_filter != resolved_modality:
            return None
    if not sampling_includes(trace_id, float(config.sampling_rate or 1.0)):
        return None
    from app.services.trace_evaluations.closed import trace_is_closed

    if not trace_is_closed(
        db,
        organization_id=organization_id,
        workspace_id=workspace_id,
        trace_source=trace_source,
        trace_id=trace_id,
    ):
        return None

    debounce_key = f"{DEBOUNCE_PREFIX}{config.id}:{trace_id}"
    try:
        acquired = _redis().set(debounce_key, "1", nx=True, ex=3600)
        if not acquired:
            existing = (
                db.query(TraceEvaluationRow)
                .filter(
                    TraceEvaluationRow.auto_eval_config_id == config.id,
                    TraceEvaluationRow.trace_id == trace_id,
                )
                .first()
            )
            return existing
    except redis.RedisError:
        pass

    run = _daily_live_run(db, config)
    if run.status in {"completed", "partial", "failed"}:
        run.status = "running"
        run.finished_at = None
        run.error_message = None
    existing = (
        db.query(TraceEvaluationRow)
        .filter(
            TraceEvaluationRow.run_id == run.id,
            TraceEvaluationRow.trace_id == trace_id,
        )
        .first()
    )
    if existing is not None:
        return existing
    row = TraceEvaluationRow(
        run_id=run.id,
        auto_eval_config_id=config.id,
        organization_id=organization_id,
        workspace_id=workspace_id,
        trace_source=trace_source,
        trace_id=trace_id,
        modality=resolved_modality,
        status="pending",
    )
    db.add(row)
    run.total_rows = int(run.total_rows or 0) + 1
    db.commit()
    db.refresh(row)
    from app.services.trace_evaluations.progress import increment_progress, seed_progress
    from app.workers.concurrency.trace_fair_dispatch import schedule_trace_fair_dispatch

    seed_progress(run)
    increment_progress(run.id, "total", 0)
    schedule_trace_fair_dispatch(max_workspace_turns=1)
    return row
