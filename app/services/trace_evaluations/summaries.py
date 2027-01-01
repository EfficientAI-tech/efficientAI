"""Batch-hydrate latest evaluation badges for Langfuse and Calls Hub reads."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.database import TraceEvaluationRow, TraceEvaluationRun
from app.services.trace_evaluations.scoring import score_summary


def latest_evaluation_summary(run: Optional[TraceEvaluationRun]) -> Optional[Dict[str, Any]]:
    if run is None:
        return None
    return {
        "id": str(run.id),
        "status": run.status,
        "inference_mode": run.inference_mode,
        "total_rows": int(run.total_rows or 0),
        "completed_rows": int(run.completed_rows or 0),
        "failed_rows": int(run.failed_rows or 0),
        "skipped_rows": int(run.skipped_rows or 0),
        "name": run.name,
        "source_type": run.source_type,
    }


def latest_rows_by_trace(
    db: Session,
    *,
    workspace_id: UUID,
    trace_source: str,
    trace_ids: Iterable[UUID],
) -> Dict[str, TraceEvaluationRow]:
    ids = [trace_id for trace_id in trace_ids if trace_id]
    if not ids:
        return {}
    rows = (
        db.query(TraceEvaluationRow)
        .filter(
            TraceEvaluationRow.workspace_id == workspace_id,
            TraceEvaluationRow.trace_source == trace_source,
            TraceEvaluationRow.trace_id.in_(ids),
        )
        .order_by(TraceEvaluationRow.created_at.desc())
        .all()
    )
    latest: Dict[str, TraceEvaluationRow] = {}
    for row in rows:
        key = str(row.trace_id)
        if key not in latest:
            latest[key] = row
    return latest


def row_badge(row: Optional[TraceEvaluationRow], *, include_scores: bool = False) -> Optional[Dict[str, Any]]:
    if row is None:
        return None
    summary = score_summary(row.metric_scores)
    payload = {
        "row_id": str(row.id),
        "run_id": str(row.run_id) if row.run_id else None,
        "status": row.status,
        "pass_count": summary["pass_count"],
        "fail_count": summary["fail_count"],
        "scored_count": summary["scored_count"],
        "flagged_count": summary["flagged_count"],
        "error_message": row.error_message,
    }
    if include_scores:
        payload["metric_scores"] = row.metric_scores or {}
    return payload


def enrich_trace_items(
    db: Session,
    *,
    workspace_id: UUID,
    trace_source: str,
    items: List[Dict[str, Any]],
    id_key: str = "id",
    include_scores: bool = False,
) -> List[Dict[str, Any]]:
    ids: List[UUID] = []
    for item in items:
        raw = item.get(id_key)
        if not raw:
            continue
        try:
            ids.append(UUID(str(raw)))
        except (TypeError, ValueError):
            continue
    latest = latest_rows_by_trace(
        db,
        workspace_id=workspace_id,
        trace_source=trace_source,
        trace_ids=ids,
    )
    for item in items:
        badge = row_badge(latest.get(str(item.get(id_key))), include_scores=include_scores)
        item["latest_evaluation"] = badge
        item["trace_evaluation_summary"] = badge
    return items


def enrich_calls_hub_items(
    db: Session,
    *,
    workspace_id: UUID,
    items: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    trace_ids: List[UUID] = []
    obs_ids: List[UUID] = []
    for item in items:
        if item.get("kind") == "trace" and isinstance(item.get("trace"), dict):
            raw = item["trace"].get("id")
            if raw:
                try:
                    trace_ids.append(UUID(str(raw)))
                except (TypeError, ValueError):
                    pass
        if item.get("kind") == "obs" and isinstance(item.get("obs"), dict):
            raw = item["obs"].get("id")
            if raw:
                try:
                    obs_ids.append(UUID(str(raw)))
                except (TypeError, ValueError):
                    pass
    traces = latest_rows_by_trace(
        db, workspace_id=workspace_id, trace_source="otlp_trace", trace_ids=trace_ids
    )
    calls = latest_rows_by_trace(
        db, workspace_id=workspace_id, trace_source="webhook_call", trace_ids=obs_ids
    )
    for item in items:
        if item.get("kind") == "trace" and isinstance(item.get("trace"), dict):
            item["trace_evaluation_summary"] = row_badge(
                traces.get(str(item["trace"].get("id"))), include_scores=False
            )
        elif item.get("kind") == "obs" and isinstance(item.get("obs"), dict):
            item["trace_evaluation_summary"] = row_badge(
                calls.get(str(item["obs"].get("id"))), include_scores=False
            )
    return items
