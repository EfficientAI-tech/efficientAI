"""Submit and poll provider batch jobs for a trace evaluation run."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import List
from uuid import UUID

from loguru import logger
from sqlalchemy.orm import Session

from app.models.database import AIProvider, TraceEvalBatchJob, TraceEvaluationRow, TraceEvaluationRun
from app.services.evaluation.batch_provider import (
    download_batch_output,
    poll_batch,
    resolve_batch_credentials,
    submit_batch,
)
from app.services.evaluation.batch_schema import (
    BATCH_CHUNK_MAX_ROWS,
    batch_custom_id,
    build_response_schema,
    next_poll_at,
    batch_usage_snapshot,
    parse_output_jsonl,
    provider_jsonl_line,
)
from app.services.trace_evaluations.progress import increment_progress
from app.services.trace_evaluations.scoring import judge_from_run, metric_groups_for_run
from app.services.trace_evaluations.transcript_loader import load_trace_transcript
from app.services.trace_evaluations.validation import load_selected_metrics
from app.services.usage.context import llm_usage_context
from app.services.usage.llm_usage import record_llm_usage
from app.services.usage.normalize import usage_snapshot_is_billable
from app.services.usage.trace_eval_context import usage_context_for_trace_evaluation
from app.workers.tasks.helpers.llm_evaluation import (
    _map_evaluation_to_metrics,
    _parse_llm_response,
    build_standard_judge_request,
)

BATCH_WAIT = "batch-wait"


def park_trace_eval_row_for_batch(row: TraceEvaluationRow) -> None:
    row.celery_task_id = BATCH_WAIT
    row.status = "pending"


def collect_and_submit_batches(db: Session, run: TraceEvaluationRun) -> int:
    if run.inference_mode != "batch":
        return 0
    metrics = load_selected_metrics(
        db,
        organization_id=run.organization_id,
        workspace_id=run.workspace_id,
        metric_ids=list(run.selected_metric_ids or []),
    )
    judge = judge_from_run(run)
    provider = str(judge.llm_provider or "").strip()
    model = str(judge.llm_model or "").strip()
    if not provider or not model:
        raise ValueError("Select an evaluation LLM provider and model")
    submitted = 0
    chunk_index = 0
    while True:
        db.refresh(run)
        if run.status == "cancelled":
            break
        chunk = (
            db.query(TraceEvaluationRow)
            .filter(
                TraceEvaluationRow.run_id == run.id,
                TraceEvaluationRow.status == "pending",
                TraceEvaluationRow.celery_task_id == BATCH_WAIT,
            )
            .order_by(TraceEvaluationRow.created_at.asc())
            .limit(BATCH_CHUNK_MAX_ROWS)
            .all()
        )
        if not chunk:
            break
        job = TraceEvalBatchJob(
            run_id=run.id,
            chunk_index=chunk_index,
            attempt=1,
            provider=provider,
            model=model,
            credential_id=run.llm_credential_id,
            llm_bucket_key=f"{provider}:{model}",
            status="pending_submission",
            metric_ids=[str(metric.id) for metric in metrics],
            row_ids=[str(row.id) for row in chunk],
            total_rows=len(chunk),
        )
        db.add(job)
        db.flush()
        _submit_job(db, run, job, chunk, metrics, judge)
        submitted += 1
        chunk_index += 1
        db.commit()
    run.batch_collecting = False
    db.commit()
    return submitted


def _submit_job(db, run, job, rows, metrics, judge) -> None:
    groups = metric_groups_for_run(metrics)
    schema = build_response_schema(groups, metrics)
    lines: List[bytes] = []
    db.refresh(run)
    if run.status == "cancelled":
        job.status = "cancelled"
        job.completed_at = datetime.now(timezone.utc)
        return
    for row in rows:
        db.refresh(run)
        if run.status == "cancelled":
            row.status = "cancelled"
            row.finished_at = datetime.now(timezone.utc)
            continue
        transcript = load_trace_transcript(
            db,
            organization_id=run.organization_id,
            workspace_id=run.workspace_id,
            trace_source=row.trace_source,
            trace_id=row.trace_id,
        )
        if transcript.empty:
            row.status = "skipped"
            row.error_message = "Empty transcript"
            increment_progress(run.id, "skipped")
            continue
        prepared = build_standard_judge_request(
            transcription=transcript.text,
            llm_metrics=metrics,
            evaluator=judge,
            metric_groups=groups,
            discover_new_metrics=bool(run.discover_new_metrics),
        )
        if not prepared.messages:
            row.status = "failed"
            row.error_message = "No judge messages for this trace"
            increment_progress(run.id, "failed")
            continue
        lines.append(
            provider_jsonl_line(
                job.provider,
                custom_id=batch_custom_id(row.id, 0),
                model=job.model,
                messages=prepared.messages,
                max_tokens=prepared.max_tokens,
                temperature=prepared.temperature,
                response_schema=schema,
                llm_config=run.llm_config if isinstance(run.llm_config, dict) else None,
            )
        )
        row.status = "running"
        row.started_at = datetime.now(timezone.utc)
    db.refresh(run)
    if run.status == "cancelled":
        for row in rows:
            if row.status in {"pending", "running"}:
                row.status = "cancelled"
                row.finished_at = datetime.now(timezone.utc)
        job.status = "cancelled"
        job.completed_at = datetime.now(timezone.utc)
        return
    if not lines:
        job.status = "completed"
        job.completed_at = datetime.now(timezone.utc)
        return
    creds = resolve_batch_credentials(
        db,
        organization_id=run.organization_id,
        provider=job.provider,
        credential_id=str(job.credential_id) if job.credential_id else None,
    )
    handle = submit_batch(
        job.provider,
        creds=creds,
        model=job.model,
        jsonl=b"".join(lines),
    )
    job.provider_batch_id = handle.provider_batch_id
    job.input_file_id = handle.input_file_id
    job.status = "submitted"
    job.submitted_at = datetime.now(timezone.utc)
    job.next_poll_at = next_poll_at(job.submitted_at)
    job.system_prompt_snapshot = None
    job.response_schema_snapshot = schema


def poll_due_jobs(db: Session) -> int:
    now = datetime.now(timezone.utc)
    jobs = (
        db.query(TraceEvalBatchJob)
        .filter(
            TraceEvalBatchJob.status.in_(("submitted", "in_progress")),
            TraceEvalBatchJob.next_poll_at.isnot(None),
            TraceEvalBatchJob.next_poll_at <= now,
        )
        .all()
    )
    processed = 0
    for job in jobs:
        run = db.query(TraceEvaluationRun).filter(TraceEvaluationRun.id == job.run_id).first()
        if run is None or run.status == "cancelled":
            job.status = "cancelled"
            continue
        try:
            _poll_job(db, run, job)
            processed += 1
        except Exception:
            logger.exception("Trace eval batch poll failed for {}", job.id)
            job.error_message = "Batch poll failed"
    db.commit()
    return processed


def _poll_job(db: Session, run: TraceEvaluationRun, job: TraceEvalBatchJob) -> None:
    creds = resolve_batch_credentials(
        db,
        organization_id=run.organization_id,
        provider=job.provider,
        credential_id=str(job.credential_id) if job.credential_id else None,
    )
    status = poll_batch(
        job.provider,
        creds=creds,
        provider_batch_id=job.provider_batch_id or "",
        model=job.model,
    )
    job.output_file_id = status.output_file_id
    job.error_file_id = status.error_file_id
    if status.state in {"submitted", "in_progress"}:
        job.status = "in_progress"
        job.next_poll_at = next_poll_at(job.submitted_at or datetime.now(timezone.utc))
        return
    if status.state != "completed":
        job.status = "failed"
        job.error_message = status.error_message or status.state
        job.completed_at = datetime.now(timezone.utc)
        _fail_job_rows(db, run, job, job.error_message)
        return
    output, _errors = download_batch_output(
        job.provider,
        creds=creds,
        status=status,
        provider_batch_id=job.provider_batch_id,
        model=job.model,
    )
    metrics = load_selected_metrics(
        db,
        organization_id=run.organization_id,
        workspace_id=run.workspace_id,
        metric_ids=list(job.metric_ids or run.selected_metric_ids or []),
    )
    groups = metric_groups_for_run(metrics)
    parsed = parse_output_jsonl(job.provider, output)
    by_id = {line.eval_row_id: line for line in parsed if line.eval_row_id}
    succeeded = 0
    failed = 0
    usage_ctx = usage_context_for_trace_evaluation(run, billing_tier="batch")
    for raw_id in job.row_ids or []:
        db.refresh(run)
        row = db.query(TraceEvaluationRow).filter(TraceEvaluationRow.id == UUID(str(raw_id))).first()
        if row is None or row.status in {"skipped", "cancelled", "completed"}:
            continue
        if run.status == "cancelled":
            row.status = "cancelled"
            row.finished_at = datetime.now(timezone.utc)
            continue
        line = by_id.get(row.id)
        if line is not None and line.usage:
            try:
                snapshot = batch_usage_snapshot(line.usage)
                if usage_snapshot_is_billable(snapshot):
                    with llm_usage_context(usage_ctx):
                        record_llm_usage(
                            job.model,
                            snapshot,
                            organization_id=run.organization_id,
                        )
            except Exception as exc:
                logger.debug("Trace eval batch usage record skipped: {}", exc)
        if line is None or line.error or not line.text:
            row.status = "failed"
            row.error_message = (line.error if line else "Missing batch output") or "Batch scoring failed"
            row.finished_at = datetime.now(timezone.utc)
            increment_progress(run.id, "failed")
            failed += 1
            continue
        try:
            evaluation_data = _parse_llm_response(line.text, str(row.id))
            if "metrics" in evaluation_data and isinstance(evaluation_data["metrics"], dict):
                evaluation_data = evaluation_data["metrics"]
            row.metric_scores = _map_evaluation_to_metrics(
                evaluation_data,
                metrics,
                metric_groups=groups,
            )
            row.status = "completed"
            row.finished_at = datetime.now(timezone.utc)
            increment_progress(run.id, "completed")
            succeeded += 1
        except Exception as exc:
            row.status = "failed"
            row.error_message = str(exc)
            row.finished_at = datetime.now(timezone.utc)
            increment_progress(run.id, "failed")
            failed += 1
    job.succeeded_rows = succeeded
    job.failed_rows = failed
    job.status = "completed"
    job.completed_at = datetime.now(timezone.utc)
    job.next_poll_at = None


def _fail_job_rows(db: Session, run: TraceEvaluationRun, job: TraceEvalBatchJob, message: str) -> None:
    for raw_id in job.row_ids or []:
        row = db.query(TraceEvaluationRow).filter(TraceEvaluationRow.id == UUID(str(raw_id))).first()
        if row is None or row.status in {"completed", "skipped", "cancelled"}:
            continue
        row.status = "failed"
        row.error_message = message
        row.finished_at = datetime.now(timezone.utc)
        increment_progress(run.id, "failed")
