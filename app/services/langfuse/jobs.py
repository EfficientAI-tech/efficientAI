"""Create and advance Langfuse import jobs."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.database import Integration, LangfuseImportJob, LangfuseImportWindow
from app.services.langfuse.credentials import build_client
from app.services.langfuse.discovery import discover_project
from app.services.langfuse.windows import slice_windows


def _normalize_tags(raw: Optional[Any]) -> List[str]:
    if raw is None:
        return []
    items = raw.split(",") if isinstance(raw, str) else list(raw)
    tags: List[str] = []
    seen = set()
    for item in items:
        tag = str(item or "").strip()
        key = tag.lower()
        if not tag or key in seen:
            continue
        seen.add(key)
        tags.append(tag[:64])
    return tags[:20]


def _parse_dt(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def discover_integration(
    integration: Integration,
    *,
    plan: str = "pro",
    range_start: Optional[str] = None,
    range_end: Optional[str] = None,
) -> Dict[str, Any]:
    client = build_client(integration)
    return discover_project(
        client,
        plan=plan,
        range_start=range_start,
        range_end=range_end,
    )


def create_import_job(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    integration: Integration,
    mode: str = "api",
    include_io: bool = True,
    range_start: Optional[str] = None,
    range_end: Optional[str] = None,
    blob_prefix: Optional[str] = None,
    blob: Optional[Dict[str, Any]] = None,
    plan: str = "pro",
    name: Optional[str] = None,
    dataset: Optional[str] = None,
    provider: Optional[str] = None,
    tags: Optional[list] = None,
    created_by_user_id: Optional[UUID] = None,
    eval_config: Optional[Dict[str, Any]] = None,
) -> LangfuseImportJob:
    discovery = discover_integration(
        integration,
        plan=plan,
        range_start=range_start,
        range_end=range_end,
    )
    if mode == "blob":
        prefix = (blob_prefix or (blob or {}).get("prefix") or "").strip()
        bucket = str((blob or {}).get("bucket") or "").strip()
        if not prefix:
            raise ValueError("Blob import needs the Langfuse export prefix")
        if not bucket:
            raise ValueError("Blob import needs the bucket Langfuse exports to")
        blob_prefix = prefix
        blob = {**(blob or {}), "prefix": prefix, "bucket": bucket}
    if blob:
        discovery["blob"] = blob
    start = _parse_dt(range_start) or _parse_dt(discovery.get("range_start"))
    end = _parse_dt(range_end) or _parse_dt(discovery.get("range_end")) or datetime.now(timezone.utc)
    if start is None:
        start = datetime(2020, 1, 1, tzinfo=timezone.utc)

    job = LangfuseImportJob(
        organization_id=organization_id,
        workspace_id=workspace_id,
        integration_id=integration.id,
        name=(name or "").strip() or None,
        dataset=(dataset or "").strip() or "Langfuse",
        provider=(provider or "").strip().lower() or "langfuse",
        tags=_normalize_tags(tags),
        created_by_user_id=created_by_user_id,
        mode=mode if mode in {"api", "blob"} else "api",
        status="pending",
        include_io=True,
        range_start=start,
        range_end=end,
        blob_prefix=blob_prefix,
        discovery=discovery,
        observations_total=int(discovery.get("observation_count") or 0),
        eval_config=eval_config,
    )
    db.add(job)
    db.flush()

    if job.mode == "api":
        windows = slice_windows(start, end, discovery.get("daily_counts") or [])
        if not windows and int(discovery.get("observation_count") or 0) > 0:
            windows = slice_windows(start, end, [])
        for window_start, window_end in windows:
            db.add(
                LangfuseImportWindow(
                    job_id=job.id,
                    window_start=window_start,
                    window_end=window_end,
                    status="pending",
                )
            )
    db.commit()
    db.refresh(job)
    return job


def pause_import_job(db: Session, job: LangfuseImportJob) -> LangfuseImportJob:
    if job.status in {"completed", "cancelled"}:
        return job
    job.status = "paused"
    db.commit()
    db.refresh(job)
    return job


def resume_import_job(db: Session, job: LangfuseImportJob) -> LangfuseImportJob:
    if job.status in {"completed", "cancelled"}:
        return job
    job.status = "pending"
    job.last_error = None
    db.commit()
    db.refresh(job)
    return job


def delete_import_job(db: Session, job: LangfuseImportJob) -> Dict[str, Any]:
    from app.services.langfuse.store import delete_imported_traces_for_job
    from app.services.trace_evaluations.cancel import cancel_runs_for_langfuse_job

    if job.status in {"pending", "running", "paused"}:
        job.status = "cancelled"
        db.commit()
    cancel_runs_for_langfuse_job(db, job.id)
    deleted_traces = delete_imported_traces_for_job(
        organization_id=job.organization_id,
        workspace_id=job.workspace_id,
        import_job_id=str(job.id),
    )
    db.delete(job)
    db.commit()
    return {"deleted": True, "deleted_traces": deleted_traces}


def next_pending_window(db: Session, job_id: UUID) -> Optional[LangfuseImportWindow]:
    return (
        db.query(LangfuseImportWindow)
        .filter(
            LangfuseImportWindow.job_id == job_id,
            LangfuseImportWindow.status.in_(("pending", "failed", "paused", "running")),
        )
        .order_by(LangfuseImportWindow.window_start.desc())
        .first()
    )
