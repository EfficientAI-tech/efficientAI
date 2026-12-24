"""Execute one Langfuse import window or blob manifest batch."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional
from uuid import UUID

from loguru import logger
from sqlalchemy.orm import Session

from app.models.database import Integration, LangfuseImportJob, LangfuseImportWindow
from app.services.langfuse.blob import BlobExportReader
from app.services.langfuse.client import LangfuseRateLimitError
from app.services.langfuse.constants import (
    ALL_FIELDS,
    CLICKHOUSE_MEMORY_RETRY_MESSAGE,
    CORE_FIELDS,
    clickhouse_flush_rows,
)
from app.services.langfuse.credentials import build_client, project_id_of
from app.services.langfuse.errors import ClickHouseMemoryLimitError, is_clickhouse_memory_limit
from app.services.langfuse.mapper import _parse_dt, group_mapped_observations
from app.services.langfuse.store import bulk_insert_observations, bulk_upsert_headers


def _blob_row_in_range(row: Dict[str, Any], start: Optional[datetime], end: Optional[datetime]) -> bool:
    stamp = _parse_dt(row.get("startTime") or row.get("start_time"))
    if stamp is None:
        return True
    if start and stamp < start:
        return False
    if end and stamp > end:
        return False
    return True


def _iso(value: datetime) -> str:
    aware = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return aware.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_rows(
    *,
    job: LangfuseImportJob,
    project_id: str,
    rows: list,
) -> int:
    headers, spans = group_mapped_observations(
        rows,
        project_id=project_id,
        organization_id=job.organization_id,
        workspace_id=job.workspace_id,
        import_job_id=str(job.id),
    )
    flush_rows = clickhouse_flush_rows(include_io=bool(job.include_io))
    bulk_upsert_headers(headers, flush_rows=flush_rows)
    written = bulk_insert_observations(
        workspace_id=job.workspace_id,
        spans=spans,
        flush_rows=flush_rows,
    )
    job.observations_written = int(job.observations_written or 0) + written
    job.traces_written = int(job.traces_written or 0) + len(headers)
    return written


def _checkpoint_memory_retry(
    db: Session,
    *,
    job: LangfuseImportJob,
    window: Optional[LangfuseImportWindow] = None,
) -> None:
    if window is not None:
        window.status = "pending"
        window.last_error = CLICKHOUSE_MEMORY_RETRY_MESSAGE
    if job.status not in {"paused", "cancelled"}:
        job.status = "running"
    job.last_error = CLICKHOUSE_MEMORY_RETRY_MESSAGE
    db.commit()


def process_api_window(db: Session, *, job_id: UUID, window_id: UUID) -> Dict[str, Any]:
    job = db.query(LangfuseImportJob).filter(LangfuseImportJob.id == job_id).first()
    window = (
        db.query(LangfuseImportWindow).filter(LangfuseImportWindow.id == window_id).first()
    )
    if job is None or window is None:
        return {"status": "missing"}
    if job.status in {"paused", "cancelled"}:
        return {"status": job.status}

    integration = db.query(Integration).filter(Integration.id == job.integration_id).first()
    if integration is None:
        job.status = "failed"
        job.last_error = "Langfuse integration was deleted"
        db.commit()
        return {"status": "failed"}

    client = build_client(integration)
    client.probe_observations_api()
    project_id = project_id_of(integration)
    fields = ALL_FIELDS if job.include_io else CORE_FIELDS
    cursor = window.cursor
    page = int(cursor) if cursor and str(cursor).isdigit() else 1
    window.status = "running"
    job.status = "running"
    db.commit()

    try:
        while True:
            db.refresh(job)
            if job.status in {"paused", "cancelled"}:
                window.status = "paused"
                db.commit()
                return {"status": job.status}
            payload = client.list_observations(
                from_start=_iso(window.window_start),
                to_start=_iso(window.window_end),
                cursor=None if client.observations_api == "v1" else cursor,
                page=page,
                fields=fields,
            )
            rows = payload.get("data") or []
            if rows and job.include_io and client.observations_api == "v2":
                # Second pass is unnecessary when ALL_FIELDS already includes io.
                pass
            written = _write_rows(job=job, project_id=project_id, rows=rows) if rows else 0
            window.rows_written = int(window.rows_written or 0) + written
            next_cursor = payload.get("cursor")
            window.cursor = next_cursor
            if job.last_error == CLICKHOUSE_MEMORY_RETRY_MESSAGE:
                job.last_error = None
                window.last_error = None
            db.commit()
            if not next_cursor:
                break
            cursor = next_cursor
            if client.observations_api == "v1":
                page = int(next_cursor)
        window.status = "completed"
        window.last_error = None
        db.commit()
        return {"status": "completed", "rows_written": window.rows_written}
    except LangfuseRateLimitError as exc:
        window.status = "pending"
        window.last_error = str(exc)
        db.commit()
        raise
    except ClickHouseMemoryLimitError:
        _checkpoint_memory_retry(db, job=job, window=window)
        raise
    except Exception as exc:
        if is_clickhouse_memory_limit(exc):
            _checkpoint_memory_retry(db, job=job, window=window)
            raise ClickHouseMemoryLimitError() from exc
        window.status = "failed"
        window.last_error = str(exc)
        job.last_error = str(exc)
        db.commit()
        logger.exception("Langfuse window {} failed", window_id)
        raise


def process_blob_job(db: Session, *, job_id: UUID) -> Dict[str, Any]:
    job = db.query(LangfuseImportJob).filter(LangfuseImportJob.id == job_id).first()
    if job is None:
        return {"status": "missing"}
    integration = db.query(Integration).filter(Integration.id == job.integration_id).first()
    if integration is None:
        job.status = "failed"
        job.last_error = "Langfuse integration was deleted"
        db.commit()
        return {"status": "failed"}

    settings = job.discovery or {}
    blob = settings.get("blob") or {}
    reader = BlobExportReader(
        prefix=job.blob_prefix or blob.get("prefix") or "",
        bucket=blob.get("bucket"),
        region=blob.get("region"),
        access_key=blob.get("access_key"),
        secret_key=blob.get("secret_key"),
        endpoint_url=blob.get("endpoint_url"),
    )
    project_id = project_id_of(integration)
    job.status = "running"
    db.commit()
    processed = set((job.discovery or {}).get("processed_manifests") or [])
    observations_seen = 0
    try:
        manifests = reader.list_manifests(project_id)
        if not manifests:
            job.status = "failed"
            job.last_error = (
                "No Langfuse export manifests found. Check the bucket, prefix, and project id. "
                "Langfuse writes manifests to {prefix}{project-id}/manifests/."
            )
            db.commit()
            return {"status": "failed", "last_error": job.last_error}
        for manifest_key in manifests:
            db.refresh(job)
            if job.status in {"paused", "cancelled"}:
                db.commit()
                return {"status": job.status}
            if manifest_key in processed:
                continue
            manifest = reader.load_manifest(manifest_key)
            batch: list = []
            blob_batch_size = clickhouse_flush_rows(include_io=bool(job.include_io))
            for row in reader.iter_observation_rows(manifest):
                if not _blob_row_in_range(row, job.range_start, job.range_end):
                    continue
                observations_seen += 1
                batch.append(row)
                if len(batch) >= blob_batch_size:
                    _write_rows(job=job, project_id=project_id, rows=batch)
                    batch = []
                    if job.last_error == CLICKHOUSE_MEMORY_RETRY_MESSAGE:
                        job.last_error = None
                    db.commit()
            if batch:
                _write_rows(job=job, project_id=project_id, rows=batch)
                if job.last_error == CLICKHOUSE_MEMORY_RETRY_MESSAGE:
                    job.last_error = None
            processed.add(manifest_key)
            discovery = dict(job.discovery or {})
            discovery["processed_manifests"] = sorted(processed)
            job.discovery = discovery
            db.commit()
        if observations_seen == 0 and int(job.observations_written or 0) == 0:
            job.status = "failed"
            job.last_error = (
                "Export manifests were found, but no observation rows matched this time range."
            )
            db.commit()
            return {"status": "failed", "last_error": job.last_error}
        job.status = "completed"
        job.finished_at = datetime.now(timezone.utc)
        db.commit()
        return {"status": "completed"}
    except ClickHouseMemoryLimitError:
        _checkpoint_memory_retry(db, job=job)
        raise
    except Exception as exc:
        if is_clickhouse_memory_limit(exc):
            _checkpoint_memory_retry(db, job=job)
            raise ClickHouseMemoryLimitError() from exc
        job.status = "failed"
        job.last_error = str(exc)
        db.commit()
        logger.exception("Langfuse blob import {} failed", job_id)
        raise
