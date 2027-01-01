"""Celery tasks for independent trace evaluation."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
from uuid import UUID

from loguru import logger
from sqlalchemy.dialects.postgresql import insert

from app.database import SessionLocal
from app.models.database import TraceEvaluationRow, TraceEvaluationRun
from app.services.trace_evaluations.batch_runs import collect_and_submit_batches, poll_due_jobs
from app.services.trace_evaluations.live_trigger import enqueue_live_row
from app.services.trace_evaluations.progress import (
    flush_progress,
    increment_progress,
    maybe_finalize_status,
    recount_progress,
    repair_overwritten_terminal_rows,
    seed_progress,
)
from app.services.trace_evaluations.scoring import score_transcript
from app.services.trace_evaluations.source_query import (
    CHUNK_SIZE,
    list_langfuse_eval_keys,
    list_otlp_eval_keys,
    list_webhook_eval_rows,
)
from app.services.trace_evaluations.transcript_loader import load_trace_transcript
from app.workers.concurrency.trace_eval_limits import release_trace_eval_slot
from app.workers.concurrency.trace_fair_dispatch import (
    dispatch_fair_trace_eval_rows,
    schedule_trace_fair_dispatch,
)
from app.workers.config import celery_app

CONTROL_QUEUE = "trace-eval-control"
SCORE_QUEUE = "trace-evaluations"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _cursor_payload(started_at, trace_id) -> Dict[str, Any]:
    stamp = started_at.isoformat() if hasattr(started_at, "isoformat") else str(started_at)
    return {"started_at": stamp, "trace_id": str(trace_id)}


def _parse_cursor(raw: Optional[dict]) -> Optional[dict]:
    if not raw:
        return None
    started = raw.get("started_at")
    if isinstance(started, str):
        started = datetime.fromisoformat(started.replace("Z", "+00:00"))
    return {"started_at": started, "trace_id": raw.get("trace_id")}


def _insert_rows(db, rows: list[dict]) -> int:
    if not rows:
        return 0
    stmt = insert(TraceEvaluationRow).values(rows)
    stmt = stmt.on_conflict_do_nothing(index_elements=["run_id", "trace_id"])
    result = db.execute(stmt)
    return int(result.rowcount or 0)


@celery_app.task(name="materialize_trace_evaluation_run", queue=CONTROL_QUEUE)
def materialize_trace_evaluation_run_task(run_id: str) -> dict:
    db = SessionLocal()
    try:
        run = db.query(TraceEvaluationRun).filter(TraceEvaluationRun.id == UUID(run_id)).first()
        if run is None:
            return {"status": "missing"}
        if run.status in {"cancelled", "completed", "failed"}:
            return {"status": run.status}
        run.status = "materializing"
        run.started_at = run.started_at or _utcnow()
        db.commit()
        inserted_total = 0
        while True:
            db.refresh(run)
            if run.status == "cancelled":
                return {"status": "cancelled"}
            cursor = _parse_cursor(run.materialization_cursor if isinstance(run.materialization_cursor, dict) else None)
            chunk_rows, next_cursor, exhausted = _next_chunk(db, run, cursor)
            if chunk_rows:
                inserted = _insert_rows(db, chunk_rows)
                inserted_total += inserted
                run.total_rows = int(run.total_rows or 0) + inserted
                if next_cursor:
                    run.materialization_cursor = next_cursor
                db.commit()
                seed_progress(run)
                increment_progress(run.id, "total", inserted)
                if run.inference_mode == "sync":
                    schedule_trace_fair_dispatch(max_workspace_turns=999)
            if exhausted:
                break
        run.status = "running"
        db.commit()
        seed_progress(run)
        if run.inference_mode == "batch":
            schedule_trace_fair_dispatch(max_workspace_turns=999)
        elif inserted_total == 0 and int(run.total_rows or 0) == 0:
            finalize_trace_evaluation_run_task.delay(str(run.id))
        else:
            schedule_trace_fair_dispatch(max_workspace_turns=999)
        return {"status": "running", "inserted": inserted_total}
    except Exception:
        logger.exception("Trace evaluation materialize failed for {}", run_id)
        run = db.query(TraceEvaluationRun).filter(TraceEvaluationRun.id == UUID(run_id)).first()
        if run is not None:
            run.status = "failed"
            run.error_message = "Failed to materialize evaluation rows"
            run.finished_at = _utcnow()
            db.commit()
        raise
    finally:
        db.close()


def _next_chunk(db, run: TraceEvaluationRun, cursor: Optional[dict]):
    if run.source_type == "langfuse_import":
        keys = list_langfuse_eval_keys(
            organization_id=run.organization_id,
            workspace_id=run.workspace_id,
            import_job_id=run.langfuse_import_job_id,
            cursor=cursor,
            limit=CHUNK_SIZE,
        )
        rows = [
            {
                "run_id": run.id,
                "organization_id": run.organization_id,
                "workspace_id": run.workspace_id,
                "trace_source": "langfuse",
                "trace_id": trace_id,
                "external_ref": external_ref,
                "trace_started_at": started_at,
                "modality": "chat",
                "status": "pending",
                "metric_scores": {},
            }
            for trace_id, started_at, external_ref in keys
        ]
        next_cursor = _cursor_payload(keys[-1][1], keys[-1][0]) if keys else None
        return rows, next_cursor, len(keys) < CHUNK_SIZE

    filters = run.source_filters if isinstance(run.source_filters, dict) else {}
    modality = str(filters.get("modality") or "all")
    search = filters.get("search")
    include_webhook = bool(filters.get("include_webhook_calls", True))
    phase = (cursor or {}).get("phase") or "otlp"
    if phase == "otlp":
        otlp_cursor = cursor if cursor and cursor.get("trace_id") else None
        keys = list_otlp_eval_keys(
            organization_id=run.organization_id,
            workspace_id=run.workspace_id,
            window_start=run.window_start,
            window_end=run.window_end,
            modality=modality,
            search=search,
            cursor=otlp_cursor,
            limit=CHUNK_SIZE,
        )
        rows = [
            {
                "run_id": run.id,
                "organization_id": run.organization_id,
                "workspace_id": run.workspace_id,
                "trace_source": "otlp_trace",
                "trace_id": trace_id,
                "external_ref": external_ref,
                "trace_started_at": started_at,
                "modality": modality_value,
                "status": "pending",
                "metric_scores": {},
            }
            for trace_id, started_at, external_ref, modality_value in keys
        ]
        if len(keys) == CHUNK_SIZE:
            next_cursor = _cursor_payload(keys[-1][1], keys[-1][0])
            next_cursor["phase"] = "otlp"
            return rows, next_cursor, False
        if include_webhook and modality in {"all", "voice"}:
            webhook_rows = list_webhook_eval_rows(
                db,
                organization_id=run.organization_id,
                workspace_id=run.workspace_id,
                window_start=run.window_start,
                window_end=run.window_end,
                search=search,
                cursor=None,
                limit=CHUNK_SIZE,
            )
            rows.extend(_webhook_payloads(run, webhook_rows))
            if len(webhook_rows) == CHUNK_SIZE:
                next_cursor = _cursor_payload(webhook_rows[-1].created_at, webhook_rows[-1].id)
                next_cursor["phase"] = "webhook"
                return rows, next_cursor, False
        return rows, None, True

    webhook_rows = list_webhook_eval_rows(
        db,
        organization_id=run.organization_id,
        workspace_id=run.workspace_id,
        window_start=run.window_start,
        window_end=run.window_end,
        search=search,
        cursor=cursor,
        limit=CHUNK_SIZE,
    )
    rows = _webhook_payloads(run, webhook_rows)
    if len(webhook_rows) == CHUNK_SIZE:
        next_cursor = _cursor_payload(webhook_rows[-1].created_at, webhook_rows[-1].id)
        next_cursor["phase"] = "webhook"
        return rows, next_cursor, False
    return rows, None, True


def _webhook_payloads(run: TraceEvaluationRun, recordings) -> list[dict]:
    return [
        {
            "run_id": run.id,
            "organization_id": run.organization_id,
            "workspace_id": run.workspace_id,
            "trace_source": "webhook_call",
            "trace_id": recording.id,
            "external_ref": recording.call_short_id,
            "trace_started_at": recording.created_at,
            "modality": "voice",
            "status": "pending",
            "metric_scores": {},
        }
        for recording in recordings
    ]


@celery_app.task(name="evaluate_trace_row", queue=SCORE_QUEUE)
def evaluate_trace_row_task(row_id: str) -> dict:
    db = SessionLocal()
    row = None
    try:
        row = db.query(TraceEvaluationRow).filter(TraceEvaluationRow.id == UUID(row_id)).first()
        if row is None:
            return {"status": "missing"}
        run = None
        if row.run_id:
            run = db.query(TraceEvaluationRun).filter(TraceEvaluationRun.id == row.run_id).first()
        if run is None:
            row.status = "failed"
            row.error_message = "Evaluation run is missing"
            db.commit()
            return {"status": "failed"}
        if run.status == "cancelled" or row.status == "cancelled":
            row.status = "cancelled"
            db.commit()
            return {"status": "cancelled"}
        if row.status == "pending":
            row.status = "running"
            row.started_at = row.started_at or _utcnow()
            db.commit()
        from app.services.trace_evaluations.closed import trace_is_closed

        if not trace_is_closed(
            db,
            organization_id=row.organization_id,
            workspace_id=row.workspace_id,
            trace_source=row.trace_source,
            trace_id=row.trace_id,
        ):
            row.status = "skipped"
            row.error_message = "Trace is still open"
            row.finished_at = _utcnow()
            db.commit()
            increment_progress(run.id, "skipped")
            finalize_trace_evaluation_run_task.delay(str(run.id))
            return {"status": "skipped"}
        transcript = load_trace_transcript(
            db,
            organization_id=row.organization_id,
            workspace_id=row.workspace_id,
            trace_source=row.trace_source,
            trace_id=row.trace_id,
        )
        if transcript.external_ref and not row.external_ref:
            row.external_ref = transcript.external_ref
        if transcript.modality and not row.modality:
            row.modality = transcript.modality
        if transcript.empty:
            db.refresh(run)
            db.refresh(row)
            if run.status == "cancelled" or row.status == "cancelled":
                row.status = "cancelled"
                row.finished_at = _utcnow()
                db.commit()
                return {"status": "cancelled"}
            row.status = "skipped"
            row.error_message = "Empty transcript"
            row.finished_at = _utcnow()
            db.commit()
            increment_progress(run.id, "skipped")
            finalize_trace_evaluation_run_task.delay(str(run.id))
            return {"status": "skipped"}
        scores = score_transcript(db, run=run, row=row, transcript=transcript.text)
        db.refresh(run)
        db.refresh(row)
        if run.status == "cancelled" or row.status == "cancelled":
            row.status = "cancelled"
            row.finished_at = _utcnow()
            db.commit()
            return {"status": "cancelled"}
        row.metric_scores = scores
        row.status = "completed"
        row.error_message = None
        row.finished_at = _utcnow()
        db.commit()
        increment_progress(run.id, "completed")
        finalize_trace_evaluation_run_task.delay(str(run.id))
        return {"status": "completed"}
    except Exception as exc:
        logger.exception("Trace evaluation row {} failed", row_id)
        if row is not None:
            run = None
            if row.run_id:
                run = db.query(TraceEvaluationRun).filter(TraceEvaluationRun.id == row.run_id).first()
            if (run is not None and run.status == "cancelled") or row.status == "cancelled":
                row.status = "cancelled"
                row.finished_at = _utcnow()
                db.commit()
                return {"status": "cancelled"}
            row.status = "failed"
            row.error_message = str(exc)[:2000]
            row.finished_at = _utcnow()
            db.commit()
            if row.run_id:
                increment_progress(row.run_id, "failed")
                finalize_trace_evaluation_run_task.delay(str(row.run_id))
        return {"status": "failed"}
    finally:
        if row is not None:
            try:
                release_trace_eval_slot(
                    workspace_id=row.workspace_id,
                    organization_id=row.organization_id,
                    job_id=row.run_id,
                    lease_id=str(row.id),
                )
            except Exception:
                pass
        db.close()
        schedule_trace_fair_dispatch(max_workspace_turns=1)


@celery_app.task(name="dispatch_fair_trace_eval_rows", queue=SCORE_QUEUE)
def dispatch_fair_trace_eval_rows_task(max_workspace_turns: int = 1) -> dict:
    return dispatch_fair_trace_eval_rows(max_workspace_turns=max_workspace_turns)


@celery_app.task(name="finalize_trace_evaluation_run", queue=CONTROL_QUEUE)
def finalize_trace_evaluation_run_task(run_id: str) -> dict:
    db = SessionLocal()
    try:
        run = db.query(TraceEvaluationRun).filter(TraceEvaluationRun.id == UUID(run_id)).first()
        if run is None:
            return {"status": "missing"}
        if run.status in {"cancelled"}:
            return {"status": run.status}
        repair_overwritten_terminal_rows(db, run)
        flush_progress(db, run)
        recount_progress(db, run)
        next_status = maybe_finalize_status(run)
        if next_status in {"completed", "partial", "failed"}:
            run.status = next_status
            run.finished_at = _utcnow()
        elif run.status == "materializing":
            pass
        else:
            run.status = "running"
        db.commit()
        return {"status": run.status}
    finally:
        db.close()


@celery_app.task(name="retry_trace_evaluation_run", queue=CONTROL_QUEUE)
def retry_trace_evaluation_run_task(run_id: str) -> dict:
    from app.services.trace_evaluations.retry import retry_rows

    db = SessionLocal()
    try:
        run = db.query(TraceEvaluationRun).filter(TraceEvaluationRun.id == UUID(run_id)).first()
        if run is None:
            return {"status": "missing"}
        count = retry_rows(db, run)
        return {"status": "running", "retried": count}
    finally:
        db.close()


@celery_app.task(name="cancel_trace_evaluation_run", queue=CONTROL_QUEUE)
def cancel_trace_evaluation_run_task(run_id: str) -> dict:
    from app.services.trace_evaluations.cancel import cancel_run

    db = SessionLocal()
    try:
        run = db.query(TraceEvaluationRun).filter(TraceEvaluationRun.id == UUID(run_id)).first()
        if run is None:
            return {"status": "missing"}
        cancel_run(db, run)
        return {"status": "cancelled"}
    finally:
        db.close()


@celery_app.task(name="enqueue_live_trace_auto_eval", queue=CONTROL_QUEUE)
def enqueue_live_trace_auto_eval_task(
    organization_id: str,
    workspace_id: str,
    trace_id: str,
    trace_source: str,
    modality: Optional[str] = None,
) -> dict:
    db = SessionLocal()
    try:
        row = enqueue_live_row(
            db,
            organization_id=UUID(organization_id),
            workspace_id=UUID(workspace_id),
            trace_id=UUID(trace_id),
            trace_source=trace_source,
            modality=modality,
        )
        return {"status": "queued" if row is not None else "skipped"}
    finally:
        db.close()


@celery_app.task(name="submit_trace_eval_batch", queue=CONTROL_QUEUE)
def submit_trace_eval_batch_task(run_id: str) -> dict:
    db = SessionLocal()
    try:
        run = db.query(TraceEvaluationRun).filter(TraceEvaluationRun.id == UUID(run_id)).first()
        if run is None:
            return {"status": "missing"}
        pending = (
            db.query(TraceEvaluationRow)
            .filter(
                TraceEvaluationRow.run_id == run.id,
                TraceEvaluationRow.status == "pending",
            )
            .count()
        )
        if pending and run.batch_collecting:
            schedule_trace_fair_dispatch(max_workspace_turns=999)
            return {"status": "collecting", "pending": pending}
        submitted = collect_and_submit_batches(db, run)
        return {"status": "submitted", "jobs": submitted}
    finally:
        db.close()


@celery_app.task(name="poll_trace_eval_batch_jobs", queue=CONTROL_QUEUE)
def poll_trace_eval_batch_jobs_task() -> dict:
    db = SessionLocal()
    try:
        processed = poll_due_jobs(db)
        running = (
            db.query(TraceEvaluationRun)
            .filter(TraceEvaluationRun.status.in_(("running", "materializing")))
            .all()
        )
        for run in running:
            finalize_trace_evaluation_run_task.delay(str(run.id))
        return {"processed": processed}
    finally:
        db.close()


@celery_app.task(name="flush_trace_eval_progress_counters", queue=CONTROL_QUEUE)
def flush_trace_eval_progress_counters_task() -> dict:
    db = SessionLocal()
    try:
        runs = (
            db.query(TraceEvaluationRun)
            .filter(TraceEvaluationRun.status.in_(("running", "materializing")))
            .all()
        )
        for run in runs:
            flush_progress(db, run)
        db.commit()
        return {"flushed": len(runs)}
    finally:
        db.close()


@celery_app.task(name="sweep_stale_trace_evaluations", queue=CONTROL_QUEUE)
def sweep_stale_trace_evaluations_task() -> dict:
    db = SessionLocal()
    try:
        repaired_runs = (
            db.query(TraceEvaluationRun)
            .filter(TraceEvaluationRun.status.in_(("pending", "materializing", "running")))
            .all()
        )
        repaired = 0
        for run in repaired_runs:
            changed = repair_overwritten_terminal_rows(db, run)
            if not changed:
                continue
            repaired += changed
            recount_progress(db, run)
            next_status = maybe_finalize_status(run)
            if next_status in {"completed", "partial", "failed"}:
                run.status = next_status
                run.finished_at = run.finished_at or _utcnow()
        if repaired:
            db.commit()
        cutoff = _utcnow() - timedelta(minutes=30)
        requeued = 0
        last_id = None
        while True:
            query = (
                db.query(TraceEvaluationRow)
                .filter(
                    TraceEvaluationRow.status == "running",
                    TraceEvaluationRow.started_at.isnot(None),
                    TraceEvaluationRow.started_at < cutoff,
                    TraceEvaluationRow.finished_at.is_(None),
                )
                .order_by(TraceEvaluationRow.id.asc())
            )
            if last_id is not None:
                query = query.filter(TraceEvaluationRow.id > last_id)
            stale_rows = query.limit(500).all()
            if not stale_rows:
                break
            for row in stale_rows:
                run = None
                if row.run_id:
                    run = (
                        db.query(TraceEvaluationRun)
                        .filter(TraceEvaluationRun.id == row.run_id)
                        .first()
                    )
                if run is not None and run.status == "cancelled":
                    row.status = "cancelled"
                    row.finished_at = _utcnow()
                else:
                    row.status = "pending"
                    row.celery_task_id = None
                    requeued += 1
                try:
                    release_trace_eval_slot(
                        workspace_id=row.workspace_id,
                        organization_id=row.organization_id,
                        job_id=row.run_id,
                        lease_id=str(row.id),
                    )
                except Exception:
                    pass
            last_id = stale_rows[-1].id
            db.commit()
        if requeued:
            schedule_trace_fair_dispatch(max_workspace_turns=999)
        poll_trace_eval_batch_jobs_task.delay()
        from app.services.trace_evaluations.run_create import recover_missed_langfuse_evaluations

        recovered = recover_missed_langfuse_evaluations(db)
        return {"requeued": requeued, "repaired": repaired, "recovered_langfuse_evals": recovered}
    finally:
        db.close()
