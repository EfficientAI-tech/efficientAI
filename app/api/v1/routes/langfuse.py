"""Langfuse discovery, import jobs, and imported trace reads."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import String, cast, or_
from sqlalchemy.orm import Session

from app.core.auth import Principal, get_principal
from app.dependencies import get_api_key, get_db, get_organization_id, get_workspace_id
from app.models.database import Integration, LangfuseImportJob, LangfuseImportWindow
from app.core.auth.user_emails import emails_for_user_ids
from app.services.langfuse.client import LangfuseClientError
from app.services.langfuse.constants import LANGFUSE_PLATFORM
from app.services.langfuse.credentials import build_client
from app.services.langfuse.jobs import (
    create_import_job,
    delete_import_job,
    discover_integration,
    pause_import_job,
    resume_import_job,
)
from app.services.langfuse.store import (
    delete_imported_trace,
    enrich_imported_traces,
    get_imported_observation,
    get_imported_trace,
    list_imported_environments,
    list_imported_traces,
)
from app.workers.tasks.langfuse_tasks import run_langfuse_import_task

router = APIRouter(prefix="/langfuse", tags=["Langfuse"])


class DiscoverRequest(BaseModel):
    integration_id: UUID
    plan: str = "pro"
    range_start: Optional[str] = None
    range_end: Optional[str] = None


class ImportCreateRequest(BaseModel):
    integration_id: UUID
    mode: str = "api"
    include_io: bool = True
    range_start: Optional[str] = None
    range_end: Optional[str] = None
    blob_prefix: Optional[str] = None
    blob: Optional[Dict[str, Any]] = None
    plan: str = "pro"
    name: Optional[str] = None
    dataset: Optional[str] = None
    provider: Optional[str] = None
    tags: Optional[List[str]] = None
    eval_config: Optional[Dict[str, Any]] = None


class ImportJobResponse(BaseModel):
    id: UUID
    integration_id: UUID
    workspace_id: UUID
    name: Optional[str] = None
    dataset: Optional[str] = None
    provider: str = "langfuse"
    tags: List[str] = Field(default_factory=list)
    mode: str
    status: str
    include_io: bool
    range_start: Optional[str] = None
    range_end: Optional[str] = None
    blob_prefix: Optional[str] = None
    observations_total: int
    observations_written: int
    traces_written: int
    last_error: Optional[str] = None
    discovery: Dict[str, Any] = Field(default_factory=dict)
    created_at: Optional[str] = None
    finished_at: Optional[str] = None
    created_by_email: Optional[str] = None
    windows_total: int = 0
    windows_completed: int = 0
    current_window_status: Optional[str] = None
    eval_config: Optional[Dict[str, Any]] = None
    latest_evaluation: Optional[Dict[str, Any]] = None
    latest_evaluation_id: Optional[UUID] = None


class ImportJobListResponse(BaseModel):
    items: List[ImportJobResponse]
    total: int


def _public_discovery(discovery: Dict[str, Any]) -> Dict[str, Any]:
    public = dict(discovery)
    blob = public.get("blob")
    if isinstance(blob, dict):
        redacted = dict(blob)
        for secret in ("secret_key", "access_key"):
            if redacted.get(secret):
                redacted[secret] = "********"
        public["blob"] = redacted
    return public


def _window_progress(db: Session, job: LangfuseImportJob) -> Dict[str, Any]:
    if job.mode != "api":
        return {
            "windows_total": 0,
            "windows_completed": 0,
            "current_window_status": None,
        }
    windows = (
        db.query(LangfuseImportWindow)
        .filter(LangfuseImportWindow.job_id == job.id)
        .order_by(LangfuseImportWindow.window_start.desc())
        .all()
    )
    completed = sum(1 for window in windows if window.status == "completed")
    current = next(
        (
            window.status
            for window in windows
            if window.status in {"running", "pending", "failed", "paused"}
        ),
        None,
    )
    return {
        "windows_total": len(windows),
        "windows_completed": completed,
        "current_window_status": current,
    }


def _latest_evaluation_payload(db: Session, job: LangfuseImportJob) -> Optional[Dict[str, Any]]:
    from app.models.database import TraceEvaluationRun
    from app.services.trace_evaluations.summaries import latest_evaluation_summary

    run = None
    if job.latest_evaluation_id:
        run = db.query(TraceEvaluationRun).filter(TraceEvaluationRun.id == job.latest_evaluation_id).first()
    if run is None:
        run = (
            db.query(TraceEvaluationRun)
            .filter(TraceEvaluationRun.langfuse_import_job_id == job.id)
            .order_by(TraceEvaluationRun.created_at.desc())
            .first()
        )
    return latest_evaluation_summary(run)


def _job_response(
    job: LangfuseImportJob,
    *,
    created_by_email: Optional[str] = None,
    windows_total: int = 0,
    windows_completed: int = 0,
    current_window_status: Optional[str] = None,
    latest_evaluation: Optional[Dict[str, Any]] = None,
) -> ImportJobResponse:
    return ImportJobResponse(
        id=job.id,
        integration_id=job.integration_id,
        workspace_id=job.workspace_id,
        name=job.name,
        dataset=job.dataset,
        provider=str(getattr(job, "provider", None) or "langfuse"),
        tags=list(job.tags or []) if isinstance(getattr(job, "tags", None), list) else [],
        mode=job.mode,
        status=job.status,
        include_io=bool(job.include_io),
        range_start=job.range_start.isoformat() if job.range_start else None,
        range_end=job.range_end.isoformat() if job.range_end else None,
        blob_prefix=job.blob_prefix,
        observations_total=int(job.observations_total or 0),
        observations_written=int(job.observations_written or 0),
        traces_written=int(job.traces_written or 0),
        last_error=job.last_error,
        discovery=_public_discovery(job.discovery or {}),
        created_at=job.created_at.isoformat() if job.created_at else None,
        finished_at=job.finished_at.isoformat() if job.finished_at else None,
        created_by_email=created_by_email,
        windows_total=windows_total,
        windows_completed=windows_completed,
        current_window_status=current_window_status,
        eval_config=job.eval_config if isinstance(job.eval_config, dict) else None,
        latest_evaluation=latest_evaluation,
        latest_evaluation_id=job.latest_evaluation_id,
    )


def _created_by_emails(db: Session, jobs: List[LangfuseImportJob]) -> Dict[UUID, str]:
    user_ids = [job.created_by_user_id for job in jobs if job.created_by_user_id]
    return emails_for_user_ids(db, user_ids)


def _job_response_with_creator(db: Session, job: LangfuseImportJob) -> ImportJobResponse:
    emails = _created_by_emails(db, [job])
    email = emails.get(job.created_by_user_id) if job.created_by_user_id else None
    progress = _window_progress(db, job)
    return _job_response(
        job,
        created_by_email=email,
        latest_evaluation=_latest_evaluation_payload(db, job),
        **progress,
    )


def _get_langfuse_integration(
    db: Session, organization_id: UUID, integration_id: UUID
) -> Integration:
    integration = (
        db.query(Integration)
        .filter(
            Integration.id == integration_id,
            Integration.organization_id == organization_id,
            Integration.is_active.is_(True),
        )
        .first()
    )
    if integration is None:
        raise HTTPException(status_code=404, detail="Langfuse integration not found")
    platform = (
        integration.platform.value
        if hasattr(integration.platform, "value")
        else str(integration.platform)
    )
    if platform.lower() != LANGFUSE_PLATFORM:
        raise HTTPException(status_code=400, detail="Integration is not Langfuse")
    return integration


def _get_job(db: Session, organization_id: UUID, job_id: UUID) -> LangfuseImportJob:
    job = (
        db.query(LangfuseImportJob)
        .filter(
            LangfuseImportJob.id == job_id,
            LangfuseImportJob.organization_id == organization_id,
        )
        .first()
    )
    if job is None:
        raise HTTPException(status_code=404, detail="Import job not found")
    return job


@router.post("/discover")
def discover_langfuse_project(
    body: DiscoverRequest,
    organization_id: UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    integration = _get_langfuse_integration(db, organization_id, body.integration_id)
    try:
        return discover_integration(
            integration,
            plan=body.plan,
            range_start=body.range_start,
            range_end=body.range_end,
        )
    except (LangfuseClientError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/imports", response_model=ImportJobResponse, status_code=status.HTTP_201_CREATED)
def start_langfuse_import(
    body: ImportCreateRequest,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
    principal: Principal = Depends(get_principal),
):
    _ = api_key
    integration = _get_langfuse_integration(db, organization_id, body.integration_id)
    provider = (body.provider or "langfuse").strip().lower() or "langfuse"
    if provider != "langfuse":
        raise HTTPException(status_code=400, detail="Only Langfuse imports are supported")
    eval_config = body.eval_config if isinstance(body.eval_config, dict) else None
    include_io = True
    if eval_config and eval_config.get("enabled"):
        from app.services.trace_evaluations.validation import (
            TraceEvalValidationError,
            resolve_eval_judge,
            validate_eval_config,
        )

        try:
            eval_config = validate_eval_config(eval_config)
            eval_config = resolve_eval_judge(db, organization_id=organization_id, payload=eval_config)
        except TraceEvalValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    try:
        job = create_import_job(
            db,
            organization_id=organization_id,
            workspace_id=workspace_id,
            integration=integration,
            mode=body.mode,
            include_io=include_io,
            range_start=body.range_start,
            range_end=body.range_end,
            blob_prefix=body.blob_prefix,
            blob=body.blob,
            plan=body.plan,
            name=body.name,
            dataset=body.dataset,
            provider=body.provider,
            tags=body.tags,
            created_by_user_id=principal.user_id,
            eval_config=eval_config,
        )
    except (LangfuseClientError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    run_langfuse_import_task.delay(str(job.id))
    return _job_response_with_creator(db, job)


@router.get("/imports", response_model=ImportJobListResponse)
def list_langfuse_imports(
    status_filter: Optional[str] = Query(None, alias="status"),
    search: Optional[str] = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(20, ge=1, le=100),
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    query = db.query(LangfuseImportJob).filter(
        LangfuseImportJob.organization_id == organization_id,
        LangfuseImportJob.workspace_id == workspace_id,
    )
    if status_filter and status_filter != "all":
        query = query.filter(LangfuseImportJob.status == status_filter)
    if search and search.strip():
        needle = f"%{search.strip()}%"
        query = query.filter(
            or_(
                cast(LangfuseImportJob.id, String).ilike(needle),
                LangfuseImportJob.name.ilike(needle),
                LangfuseImportJob.dataset.ilike(needle),
                LangfuseImportJob.provider.ilike(needle),
                cast(LangfuseImportJob.tags, String).ilike(needle),
                LangfuseImportJob.status.ilike(needle),
                LangfuseImportJob.mode.ilike(needle),
                cast(LangfuseImportJob.discovery, String).ilike(needle),
            )
        )
    total = query.count()
    jobs = (
        query.order_by(LangfuseImportJob.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    from app.services.trace_evaluations.run_create import recover_langfuse_evaluation_if_needed

    for job in jobs:
        try:
            recover_langfuse_evaluation_if_needed(db, job)
        except Exception:
            db.rollback()
    emails = _created_by_emails(db, jobs)
    return ImportJobListResponse(
        items=[
            _job_response(
                job,
                created_by_email=emails.get(job.created_by_user_id) if job.created_by_user_id else None,
                latest_evaluation=_latest_evaluation_payload(db, job),
            )
            for job in jobs
        ],
        total=total,
    )


@router.get("/imports/{job_id}", response_model=ImportJobResponse)
def get_langfuse_import(
    job_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    job = _get_job(db, organization_id, job_id)
    from app.services.trace_evaluations.run_create import recover_langfuse_evaluation_if_needed

    try:
        recover_langfuse_evaluation_if_needed(db, job)
        db.refresh(job)
    except Exception:
        db.rollback()
        job = _get_job(db, organization_id, job_id)
    return _job_response_with_creator(db, job)


@router.post("/imports/{job_id}/pause", response_model=ImportJobResponse)
def pause_langfuse_import(
    job_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    job = pause_import_job(db, _get_job(db, organization_id, job_id))
    return _job_response_with_creator(db, job)


@router.post("/imports/{job_id}/resume", response_model=ImportJobResponse)
def resume_langfuse_import(
    job_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    job = resume_import_job(db, _get_job(db, organization_id, job_id))
    run_langfuse_import_task.delay(str(job.id))
    return _job_response_with_creator(db, job)


@router.delete("/imports/{job_id}")
def delete_langfuse_import(
    job_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    job = _get_job(db, organization_id, job_id)
    return delete_import_job(db, job)


@router.get("/imports/{job_id}/insights")
def get_langfuse_import_insights(
    job_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    _get_job(db, organization_id, job_id)
    from app.services.trace_evaluations.insights import build_source_insights

    return build_source_insights(
        db,
        organization_id=organization_id,
        workspace_id=workspace_id,
        langfuse_import_job_id=job_id,
    )


@router.get("/imports/{job_id}/traces")
def list_langfuse_import_traces(
    job_id: UUID,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    cursor: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    environment: Optional[str] = Query(None),
    min_observations: Optional[int] = Query(None, ge=0),
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    _get_job(db, organization_id, job_id)
    rows, total, next_cursor, has_more = list_imported_traces(
        organization_id=organization_id,
        workspace_id=workspace_id,
        skip=skip,
        limit=limit,
        cursor=cursor,
        import_job_id=str(job_id),
        search=search,
        environment=environment,
        min_span_count=min_observations,
    )
    items = enrich_imported_traces(rows, workspace_id=workspace_id)
    from app.services.trace_evaluations.summaries import enrich_trace_items

    enrich_trace_items(
        db,
        workspace_id=workspace_id,
        trace_source="langfuse",
        items=items,
        include_scores=False,
    )
    return {
        "items": items,
        "total": total if total is not None else len(rows),
        "next_cursor": next_cursor,
        "has_more": has_more,
        "environments": list_imported_environments(
            organization_id=organization_id,
            workspace_id=workspace_id,
            import_job_id=str(job_id),
        ),
    }


@router.get("/traces")
def list_langfuse_traces(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    cursor: Optional[str] = Query(None),
    import_job_id: Optional[UUID] = Query(None),
    search: Optional[str] = Query(None),
    environment: Optional[str] = Query(None),
    min_observations: Optional[int] = Query(None, ge=0),
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    rows, total, next_cursor, has_more = list_imported_traces(
        organization_id=organization_id,
        workspace_id=workspace_id,
        skip=skip,
        limit=limit,
        cursor=cursor,
        import_job_id=str(import_job_id) if import_job_id else None,
        search=search,
        environment=environment,
        min_span_count=min_observations,
    )
    items = enrich_imported_traces(rows, workspace_id=workspace_id)
    from app.services.trace_evaluations.summaries import enrich_trace_items

    enrich_trace_items(
        db,
        workspace_id=workspace_id,
        trace_source="langfuse",
        items=items,
        include_scores=False,
    )
    return {
        "items": items,
        "total": total if total is not None else len(rows),
        "next_cursor": next_cursor,
        "has_more": has_more,
    }


@router.delete("/traces/{trace_id}")
def delete_langfuse_trace(
    trace_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    deleted = delete_imported_trace(
        organization_id=organization_id,
        workspace_id=workspace_id,
        trace_id=trace_id,
    )
    if not deleted:
        raise HTTPException(status_code=404, detail="Imported Langfuse trace not found")
    return {"deleted": True, "id": str(trace_id)}


@router.get("/traces/{trace_id}")
def get_langfuse_trace(
    trace_id: UUID,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    db: Session = Depends(get_db),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    detail = get_imported_trace(
        organization_id=organization_id,
        workspace_id=workspace_id,
        trace_id=trace_id,
    )
    if detail is None:
        raise HTTPException(status_code=404, detail="Imported Langfuse trace not found")
    from app.services.trace_evaluations.summaries import enrich_trace_items

    enrich_trace_items(
        db,
        workspace_id=workspace_id,
        trace_source="langfuse",
        items=[detail],
        include_scores=True,
    )
    return detail


@router.get("/traces/{trace_id}/observations/{span_id}")
def get_langfuse_observation(
    trace_id: UUID,
    span_id: str,
    organization_id: UUID = Depends(get_organization_id),
    workspace_id: UUID = Depends(get_workspace_id),
    api_key: str = Depends(get_api_key),
):
    _ = api_key
    observation = get_imported_observation(
        organization_id=organization_id,
        workspace_id=workspace_id,
        trace_id=trace_id,
        span_id=span_id,
    )
    if observation is None:
        raise HTTPException(status_code=404, detail="Imported Langfuse observation not found")
    return observation
