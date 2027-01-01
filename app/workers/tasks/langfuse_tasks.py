"""Celery tasks for staged Langfuse imports."""

from __future__ import annotations

from uuid import UUID

import redis
from celery.exceptions import Retry
from loguru import logger

from app.config import settings
from app.database import SessionLocal
from app.models.database import LangfuseImportJob
from app.services.langfuse.client import LangfuseRateLimitError
from app.services.langfuse.constants import CLICKHOUSE_MEMORY_RETRY_MESSAGE
from app.services.langfuse.errors import ClickHouseMemoryLimitError
from app.services.langfuse.importer import process_api_window, process_blob_job
from app.services.langfuse.jobs import next_pending_window
from app.services.langfuse.limits import acquire_global_slot, release_global_slot
from app.workers.config import LANGFUSE_IMPORT_QUEUE, celery_app

_LOCK_TTL_SECONDS = 15 * 60
_MEMORY_RETRY_COUNTDOWN = 20


def _redis() -> redis.Redis:
    return redis.from_url(settings.REDIS_URL, decode_responses=True)


def _lock_key(organization_id) -> str:
    return f"langfuse:import:{organization_id}"


def _handoff_langfuse_evaluation(db, job: LangfuseImportJob) -> None:
    try:
        from app.services.trace_evaluations.run_create import (
            create_and_enqueue_langfuse_evaluation,
        )

        create_and_enqueue_langfuse_evaluation(db, job)
    except Exception:
        logger.exception("Langfuse import {} evaluation handoff failed", job.id)


def _mark_memory_retry(db, job: LangfuseImportJob) -> None:
    if job.status not in {"paused", "cancelled"}:
        job.status = "running"
    job.last_error = CLICKHOUSE_MEMORY_RETRY_MESSAGE
    db.commit()


@celery_app.task(
    name="run_langfuse_import",
    queue=LANGFUSE_IMPORT_QUEUE,
    bind=True,
    max_retries=30,
    time_limit=60 * 60,
    soft_time_limit=55 * 60,
)
def run_langfuse_import_task(self, job_id: str) -> dict:
    db = SessionLocal()
    lock_name = None
    token = None
    global_slot_held = False
    client = None
    handoff_job_id = None
    try:
        job = db.query(LangfuseImportJob).filter(LangfuseImportJob.id == UUID(job_id)).first()
        if job is None:
            return {"status": "missing"}
        if job.status in {"paused", "cancelled"}:
            return {"status": job.status}
        if job.status == "completed":
            handoff_job_id = str(job.id)
            return {"status": job.status}

        client = _redis()
        lock_name = _lock_key(job.organization_id)
        token = job_id
        acquired = client.set(lock_name, token, nx=True, ex=_LOCK_TTL_SECONDS)
        if not acquired and client.get(lock_name) != token:
            raise self.retry(countdown=15)

        if not acquire_global_slot(client, job_id):
            raise self.retry(countdown=15)
        global_slot_held = True

        job.status = "running"
        if job.started_at is None:
            from datetime import datetime, timezone

            job.started_at = datetime.now(timezone.utc)
        db.commit()

        if job.mode == "blob":
            result = process_blob_job(db, job_id=job.id)
            db.refresh(job)
            if job.status == "completed":
                handoff_job_id = str(job.id)
            return result

        result: dict = {"status": "running"}
        while True:
            window = next_pending_window(db, job.id)
            if window is None:
                break
            try:
                result = process_api_window(db, job_id=job.id, window_id=window.id)
            except LangfuseRateLimitError as exc:
                raise self.retry(countdown=int(exc.retry_after)) from exc
            except ClickHouseMemoryLimitError as exc:
                _mark_memory_retry(db, job)
                raise self.retry(countdown=int(exc.retry_after or _MEMORY_RETRY_COUNTDOWN)) from exc
            db.refresh(job)
            if job.status in {"paused", "cancelled"}:
                return {"status": job.status}

        from datetime import datetime, timezone

        job.status = "completed"
        job.finished_at = datetime.now(timezone.utc)
        job.last_error = None
        db.commit()
        handoff_job_id = str(job.id)
        return {"status": "completed", **result}
    except Retry:
        raise
    except ClickHouseMemoryLimitError as exc:
        job = db.query(LangfuseImportJob).filter(LangfuseImportJob.id == UUID(job_id)).first()
        if job is not None:
            _mark_memory_retry(db, job)
        raise self.retry(countdown=int(getattr(exc, "retry_after", _MEMORY_RETRY_COUNTDOWN))) from exc
    except Exception:
        logger.exception("Langfuse import job {} failed", job_id)
        raise
    finally:
        if client is not None:
            try:
                if global_slot_held:
                    release_global_slot(client, job_id)
                if lock_name and token and client.get(lock_name) == token:
                    client.delete(lock_name)
            except redis.RedisError:
                pass
        db.close()
        if handoff_job_id:
            handoff_db = SessionLocal()
            try:
                completed_job = (
                    handoff_db.query(LangfuseImportJob)
                    .filter(LangfuseImportJob.id == UUID(handoff_job_id))
                    .first()
                )
                if completed_job is not None:
                    _handoff_langfuse_evaluation(handoff_db, completed_job)
            finally:
                handoff_db.close()
