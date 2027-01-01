"""Redis-buffered progress counters for trace evaluation runs."""

from __future__ import annotations

from typing import Dict, Optional
from uuid import UUID

import redis
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.config import settings
from app.models.database import TraceEvaluationRun, TraceEvaluationRow

PROGRESS_PREFIX = "trace-eval:progress:"
TERMINAL_ROW_STATUSES = frozenset({"completed", "failed", "skipped", "cancelled"})
ACTIVE_RUN_STATUSES = frozenset({"pending", "materializing", "running"})


def redis_client() -> redis.Redis:
    return redis.from_url(settings.REDIS_URL, decode_responses=True)


def _key(run_id: UUID | str) -> str:
    return f"{PROGRESS_PREFIX}{run_id}"


def seed_progress(run: TraceEvaluationRun) -> None:
    client = redis_client()
    client.hset(
        _key(run.id),
        mapping={
            "total": int(run.total_rows or 0),
            "completed": int(run.completed_rows or 0),
            "failed": int(run.failed_rows or 0),
            "skipped": int(run.skipped_rows or 0),
            "gen": int(run.progress_counter_gen or 0),
        },
    )
    client.expire(_key(run.id), 7 * 24 * 3600)


def increment_progress(run_id: UUID | str, field: str, amount: int = 1) -> None:
    if field not in {"total", "completed", "failed", "skipped"}:
        return
    client = redis_client()
    client.hincrby(_key(run_id), field, amount)
    client.expire(_key(run_id), 7 * 24 * 3600)


def read_progress(run_id: UUID | str) -> Dict[str, int]:
    raw = redis_client().hgetall(_key(run_id)) or {}
    return {
        "total": int(raw.get("total") or 0),
        "completed": int(raw.get("completed") or 0),
        "failed": int(raw.get("failed") or 0),
        "skipped": int(raw.get("skipped") or 0),
        "gen": int(raw.get("gen") or 0),
    }


def flush_progress(db: Session, run: TraceEvaluationRun) -> TraceEvaluationRun:
    buffered = read_progress(run.id)
    if buffered["total"] or buffered["completed"] or buffered["failed"] or buffered["skipped"]:
        run.total_rows = max(int(run.total_rows or 0), buffered["total"])
        run.completed_rows = max(int(run.completed_rows or 0), buffered["completed"])
        run.failed_rows = max(int(run.failed_rows or 0), buffered["failed"])
        run.skipped_rows = max(int(run.skipped_rows or 0), buffered["skipped"])
        run.progress_flush_seq = int(run.progress_flush_seq or 0) + 1
    return run


def repair_overwritten_terminal_rows(db: Session, run: TraceEvaluationRun) -> int:
    """Restore rows that finished, then were written back to running by dispatch."""
    repaired = 0
    rows = (
        db.query(TraceEvaluationRow)
        .filter(
            TraceEvaluationRow.run_id == run.id,
            TraceEvaluationRow.status == "running",
            TraceEvaluationRow.finished_at.isnot(None),
        )
        .all()
    )
    for row in rows:
        error = str(row.error_message or "")
        scores = row.metric_scores if isinstance(row.metric_scores, dict) else {}
        if error in {"Empty transcript", "Trace is still open"}:
            row.status = "skipped"
        elif scores:
            row.status = "completed"
            row.error_message = None
        elif error:
            row.status = "failed"
        else:
            continue
        repaired += 1
    return repaired


def recount_progress(db: Session, run: TraceEvaluationRun) -> TraceEvaluationRun:
    counts = {"pending": 0, "running": 0, "completed": 0, "failed": 0, "skipped": 0, "cancelled": 0}
    rows = (
        db.query(TraceEvaluationRow.status, func.count(TraceEvaluationRow.id))
        .filter(TraceEvaluationRow.run_id == run.id)
        .group_by(TraceEvaluationRow.status)
        .all()
    )
    total = 0
    for status, count in rows:
        key = str(status or "pending")
        value = int(count or 0)
        counts[key] = counts.get(key, 0) + value
        total += value
    run.total_rows = total
    run.completed_rows = counts.get("completed", 0)
    run.failed_rows = counts.get("failed", 0)
    run.skipped_rows = counts.get("skipped", 0)
    run.progress_counter_gen = int(run.progress_counter_gen or 0) + 1
    seed_progress(run)
    return run


def maybe_finalize_status(run: TraceEvaluationRun) -> Optional[str]:
    if run.status in {"cancelled", "failed"}:
        return run.status
    done = int(run.completed_rows or 0) + int(run.failed_rows or 0) + int(run.skipped_rows or 0)
    total = int(run.total_rows or 0)
    if run.status == "materializing":
        return None
    if total <= 0:
        return "completed"
    if done < total:
        return "running"
    if int(run.failed_rows or 0) and int(run.completed_rows or 0):
        return "partial"
    if int(run.failed_rows or 0) and not int(run.completed_rows or 0):
        return "failed"
    return "completed"
