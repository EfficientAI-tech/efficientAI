"""Round-robin fair dispatch for pending trace evaluation rows."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List
from uuid import UUID

from loguru import logger
from sqlalchemy import distinct

from app.config import settings
from app.database import SessionLocal
from app.models.database import TraceEvaluationRow, TraceEvaluationRun
from app.services.trace_evaluations.batch_runs import park_trace_eval_row_for_batch
from app.workers.concurrency.trace_eval_limits import acquire_trace_eval_slot, release_trace_eval_slot

DISPATCH_CURSOR_KEY = "trace-eval:dispatch:cursor"
DISPATCH_LOCK_KEY = "trace-eval:dispatch:lock"


def _batch_size() -> int:
    try:
        return max(1, int(getattr(settings, "TRACE_EVAL_FAIR_DISPATCH_BATCH_SIZE", 75) or 75))
    except (TypeError, ValueError):
        return 75


def schedule_trace_fair_dispatch(*, max_workspace_turns: int = 1) -> None:
    from app.workers.tasks.trace_eval_tasks import dispatch_fair_trace_eval_rows_task

    dispatch_fair_trace_eval_rows_task.delay(int(max_workspace_turns or 1))


def dispatch_fair_trace_eval_rows(*, max_workspace_turns: int = 1) -> dict:
    from app.services.trace_evaluations.progress import redis_client
    from app.workers.tasks.trace_eval_tasks import evaluate_trace_row_task

    client = redis_client()
    if not client.set(DISPATCH_LOCK_KEY, "1", nx=True, ex=120):
        return {"status": "locked"}
    db = SessionLocal()
    dispatched = 0
    parked = 0
    try:
        workspace_ids = [
            row[0]
            for row in db.query(distinct(TraceEvaluationRow.workspace_id))
            .filter(TraceEvaluationRow.status == "pending")
            .all()
        ]
        if not workspace_ids:
            return {"status": "idle", "dispatched": 0}
        workspace_ids = sorted(workspace_ids, key=lambda value: str(value))
        cursor_raw = client.get(DISPATCH_CURSOR_KEY)
        start = 0
        if cursor_raw:
            for index, workspace_id in enumerate(workspace_ids):
                if str(workspace_id) == cursor_raw:
                    start = (index + 1) % len(workspace_ids)
                    break
        turns = max(1, int(max_workspace_turns or 1))
        ordered = workspace_ids[start:] + workspace_ids[:start]
        used = 0
        last_workspace = None
        for workspace_id in ordered:
            if used >= turns:
                break
            last_workspace = workspace_id
            taken, parked_now = _dispatch_workspace(
                db,
                workspace_id=workspace_id,
                evaluate_trace_row_task=evaluate_trace_row_task,
            )
            dispatched += taken
            parked += parked_now
            used += 1
        if last_workspace is not None:
            client.set(DISPATCH_CURSOR_KEY, str(last_workspace), ex=3600)
        if dispatched or parked:
            schedule_trace_fair_dispatch(max_workspace_turns=1)
        return {"status": "ok", "dispatched": dispatched, "parked": parked}
    except Exception:
        logger.exception("Trace eval fair dispatch failed")
        raise
    finally:
        db.close()
        try:
            client.delete(DISPATCH_LOCK_KEY)
        except Exception:
            pass


def _dispatch_workspace(db, *, workspace_id: UUID, evaluate_trace_row_task) -> tuple[int, int]:
    rows: List[TraceEvaluationRow] = (
        db.query(TraceEvaluationRow)
        .filter(
            TraceEvaluationRow.workspace_id == workspace_id,
            TraceEvaluationRow.status == "pending",
        )
        .order_by(TraceEvaluationRow.created_at.asc())
        .limit(_batch_size())
        .all()
    )
    dispatched = 0
    parked = 0
    for row in rows:
        run = None
        if row.run_id:
            run = db.query(TraceEvaluationRun).filter(TraceEvaluationRun.id == row.run_id).first()
            if run is None or run.status == "cancelled":
                row.status = "cancelled"
                continue
            if run.inference_mode == "batch" and run.batch_collecting:
                park_trace_eval_row_for_batch(row)
                parked += 1
                continue
        if not acquire_trace_eval_slot(
            workspace_id=row.workspace_id,
            organization_id=row.organization_id,
            job_id=row.run_id,
            lease_id=str(row.id),
        ):
            break
        # Mark running before enqueueing. Empty-transcript rows can finish in
        # milliseconds; writing "running" after delay() overwrites skipped.
        row.status = "running"
        row.started_at = datetime.now(timezone.utc)
        db.flush()
        async_result = evaluate_trace_row_task.delay(str(row.id))
        row.celery_task_id = async_result.id
        dispatched += 1
    db.commit()
    if parked:
        from app.workers.tasks.trace_eval_tasks import submit_trace_eval_batch_task

        run_ids = {row.run_id for row in rows if row.run_id}
        for run_id in run_ids:
            submit_trace_eval_batch_task.delay(str(run_id))
    return dispatched, parked
