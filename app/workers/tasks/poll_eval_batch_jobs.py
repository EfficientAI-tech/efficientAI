"""Beat task: submit ready batch evals and poll provider batch jobs."""

from __future__ import annotations

from uuid import UUID

from app.database import SessionLocal
from app.workers.config import EVAL_CONTROL_QUEUE, celery_app


@celery_app.task(name="submit_eval_batch", queue=EVAL_CONTROL_QUEUE)
def submit_eval_batch_task(evaluation_id: str) -> dict:
    from app.services.evaluation.batch_runs import submit_ready_evaluation

    db = SessionLocal()
    try:
        return submit_ready_evaluation(db, UUID(evaluation_id))
    finally:
        db.close()


@celery_app.task(name="poll_eval_batch_jobs", queue=EVAL_CONTROL_QUEUE)
def poll_eval_batch_jobs_task() -> dict:
    from app.services.evaluation.batch_runs import poll_due_batch_jobs

    db = SessionLocal()
    try:
        return poll_due_batch_jobs(db)
    finally:
        db.close()
