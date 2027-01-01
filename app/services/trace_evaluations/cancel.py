"""Cancel a trace evaluation run and its provider batch jobs."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models.database import TraceEvalBatchJob, TraceEvaluationRow, TraceEvaluationRun
from app.services.evaluation.batch_provider import cancel_batch, resolve_batch_credentials
from app.services.trace_evaluations.progress import recount_progress
from app.workers.celery_revoke import revoke_celery_tasks
from app.workers.concurrency.trace_eval_limits import release_trace_eval_slot

_CANCEL_PAGE = 500
_ACTIVE_ROW_STATUSES = ("pending", "running")


def cancel_run(db: Session, run: TraceEvaluationRun) -> TraceEvaluationRun:
    now = datetime.now(timezone.utc)
    run.status = "cancelled"
    run.finished_at = now
    run.batch_collecting = False
    db.commit()

    _revoke_and_release_active_rows(db, run)
    db.query(TraceEvaluationRow).filter(
        TraceEvaluationRow.run_id == run.id,
        TraceEvaluationRow.status.in_(_ACTIVE_ROW_STATUSES),
    ).update(
        {
            TraceEvaluationRow.status: "cancelled",
            TraceEvaluationRow.finished_at: now,
            TraceEvaluationRow.error_message: "Evaluation cancelled",
            TraceEvaluationRow.celery_task_id: None,
        },
        synchronize_session=False,
    )

    jobs = (
        db.query(TraceEvalBatchJob)
        .filter(
            TraceEvalBatchJob.run_id == run.id,
            TraceEvalBatchJob.status.in_(
                ("pending_submission", "submitted", "in_progress")
            ),
        )
        .all()
    )
    for job in jobs:
        if job.provider_batch_id:
            try:
                creds = resolve_batch_credentials(
                    db,
                    organization_id=run.organization_id,
                    provider=job.provider,
                    credential_id=str(job.credential_id) if job.credential_id else None,
                )
                cancel_batch(
                    job.provider,
                    creds=creds,
                    provider_batch_id=job.provider_batch_id,
                    model=job.model,
                )
            except Exception:
                pass
        job.status = "cancelled"
        job.completed_at = now
    recount_progress(db, run)
    db.commit()
    db.refresh(run)
    return run


def _revoke_and_release_active_rows(db: Session, run: TraceEvaluationRun) -> None:
    last_id = None
    while True:
        query = (
            db.query(
                TraceEvaluationRow.id,
                TraceEvaluationRow.celery_task_id,
                TraceEvaluationRow.status,
                TraceEvaluationRow.workspace_id,
                TraceEvaluationRow.organization_id,
            )
            .filter(
                TraceEvaluationRow.run_id == run.id,
                TraceEvaluationRow.status.in_(_ACTIVE_ROW_STATUSES),
            )
            .order_by(TraceEvaluationRow.id.asc())
        )
        if last_id is not None:
            query = query.filter(TraceEvaluationRow.id > last_id)
        page = query.limit(_CANCEL_PAGE).all()
        if not page:
            break
        task_ids = [
            task_id
            for _row_id, task_id, _status, _ws, _org in page
            if task_id and task_id != "batch-wait"
        ]
        if task_ids:
            revoke_celery_tasks(task_ids, terminate=False)
        for row_id, _task_id, status, workspace_id, organization_id in page:
            if status != "running":
                continue
            try:
                release_trace_eval_slot(
                    workspace_id=workspace_id,
                    organization_id=organization_id,
                    job_id=run.id,
                    lease_id=str(row_id),
                )
            except Exception:
                pass
        last_id = page[-1][0]


def cancel_runs_for_langfuse_job(db: Session, job_id) -> None:
    runs = (
        db.query(TraceEvaluationRun)
        .filter(
            TraceEvaluationRun.langfuse_import_job_id == job_id,
            TraceEvaluationRun.status.in_(("pending", "materializing", "running")),
        )
        .all()
    )
    for run in runs:
        cancel_run(db, run)
