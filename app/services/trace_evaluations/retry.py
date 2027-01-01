"""Retry failed or cancelled trace evaluation rows."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.database import TraceEvaluationRow, TraceEvaluationRun
from app.services.trace_evaluations.progress import recount_progress


RETRYABLE = frozenset({"failed", "cancelled", "skipped"})


def retry_rows(
    db: Session,
    run: TraceEvaluationRun,
    *,
    row_ids: Optional[Iterable[UUID]] = None,
) -> int:
    query = db.query(TraceEvaluationRow).filter(
        TraceEvaluationRow.run_id == run.id,
        TraceEvaluationRow.status.in_(tuple(RETRYABLE)),
    )
    id_list = list(row_ids) if row_ids is not None else None
    if id_list is not None:
        if not id_list:
            return 0
        query = query.filter(TraceEvaluationRow.id.in_(id_list))
    now = datetime.now(timezone.utc)
    updated = query.update(
        {
            TraceEvaluationRow.status: "pending",
            TraceEvaluationRow.error_message: None,
            TraceEvaluationRow.metric_scores: {},
            TraceEvaluationRow.started_at: None,
            TraceEvaluationRow.finished_at: None,
            TraceEvaluationRow.celery_task_id: None,
            TraceEvaluationRow.updated_at: now,
        },
        synchronize_session=False,
    )
    run.status = "running"
    run.finished_at = None
    run.error_message = None
    run.batch_collecting = False
    run.inference_mode = "sync" if run.inference_mode == "batch" else run.inference_mode
    recount_progress(db, run)
    db.commit()
    from app.workers.concurrency.trace_fair_dispatch import schedule_trace_fair_dispatch

    schedule_trace_fair_dispatch(max_workspace_turns=999)
    return int(updated or 0)
