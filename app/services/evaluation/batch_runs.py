"""Submit, poll, and ingest opt-in provider batch evaluations."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Iterator
from uuid import UUID

from loguru import logger
from sqlalchemy.orm import Session

from app.models.database import (
    CallImportEvaluation,
    CallImportEvaluationRow,
    CallImportRow,
    EvalBatchJob,
)
from app.services.evaluation.batch_provider import (
    ProviderBatchStatus,
    cancel_batch,
    download_batch_output,
    poll_batch,
    batch_jsonl_provider,
    resolve_batch_credentials,
    submit_batch,
)
from app.services.evaluation.batch_schema import (
    BATCH_PROVIDERS,
    BATCH_WAIT_TASK_ID,
    MAX_BATCH_ATTEMPTS,
    JsonlChunkSpool,
    ParsedBatchLine,
    batch_custom_id,
    bucket_key,
    stored_bucket_key,
    build_response_schema,
    batch_meta_terminal,
    collecting_gate_from_counts,
    fold_bucket_result,
    note_planned_bucket,
    index_parsed_lines,
    POLLABLE_JOB_STATUSES,
    judge_buckets_block_reason,
    missing_batch_transcript_error,
    next_poll_at,
    parse_output_jsonl,
    provider_jsonl_line,
)

ACTIVE_JOB_STATUSES = ("pending_submission", "submitted", "in_progress", "ingesting")
INGEST_WRITE_BATCH = 200


def should_park_for_batch(
    evaluation: CallImportEvaluation,
    restricted_metric_ids: list[str] | None = None,
    eval_row: CallImportEvaluationRow | None = None,
) -> bool:
    """Initial batch runs park rows instead of calling the live judge.

    A retried row carries ``_batch_sync`` and stays on the live worker.
    Other parked rows in the same run keep waiting for the provider batch.
    """
    mode = (getattr(evaluation, "inference_mode", None) or "sync").strip().lower()
    if mode != "batch":
        return False
    if restricted_metric_ids:
        return False
    scores = getattr(eval_row, "metric_scores", None) if eval_row is not None else None
    if isinstance(scores, dict) and scores.get("_batch_sync"):
        return False
    return bool(getattr(evaluation, "batch_collecting", False))


def park_eval_row_for_batch(session: Session, eval_row: CallImportEvaluationRow) -> None:
    eval_row.status = "pending"
    eval_row.celery_task_id = BATCH_WAIT_TASK_ID
    eval_row.error_message = None
    session.commit()


def _submit_lock_key(evaluation_id: UUID) -> str:
    return f"eval:batch_submit:{evaluation_id}"


def _acquire_submit_lock(evaluation_id: UUID) -> bool:
    """One submit at a time per evaluation. Parallel park callbacks must not double-send."""
    try:
        from app.workers.concurrency.limits import _get_redis

        return bool(
            _get_redis().set(_submit_lock_key(evaluation_id), "1", nx=True, ex=900)
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("batch submit lock unavailable for {}: {}", evaluation_id, exc)
        return True


def _release_submit_lock(evaluation_id: UUID) -> None:
    try:
        from app.workers.concurrency.limits import _get_redis

        _get_redis().delete(_submit_lock_key(evaluation_id))
    except Exception:
        return


def schedule_eval_batch_submit(evaluation_id: UUID) -> None:
    from app.workers.tasks.poll_eval_batch_jobs import submit_eval_batch_task

    try:
        from app.workers.concurrency.limits import _get_redis

        dedupe_key = f"eval:batch_submit_sched:{evaluation_id}"
        if not _get_redis().set(dedupe_key, "1", nx=True, ex=5):
            return
    except Exception:
        pass
    submit_eval_batch_task.apply_async(args=(str(evaluation_id),), countdown=5)


def _poll_lease_key(job_id: UUID) -> str:
    return f"eval:batch_poll:{job_id}"


def _acquire_poll_lease(job_id: UUID, *, ttl_seconds: int = 600) -> bool:
    try:
        from app.workers.concurrency.limits import _get_redis

        return bool(_get_redis().set(_poll_lease_key(job_id), "1", nx=True, ex=ttl_seconds))
    except Exception as exc:  # noqa: BLE001
        logger.warning("batch poll lease unavailable for {}: {}", job_id, exc)
        return True


def _release_poll_lease(job_id: UUID) -> None:
    try:
        from app.workers.concurrency.limits import _get_redis

        _get_redis().delete(_poll_lease_key(job_id))
    except Exception:
        return


def _claim_job_for_poll(db: Session, job_id: UUID) -> EvalBatchJob | None:
    """Skip jobs another Beat tick is already polling or ingesting."""
    claimed = (
        db.query(EvalBatchJob)
        .filter(
            EvalBatchJob.id == job_id,
            EvalBatchJob.status.in_(POLLABLE_JOB_STATUSES),
        )
        .update(
            {"status": "in_progress"},
            synchronize_session=False,
        )
    )
    if not claimed:
        db.rollback()
        return None
    db.commit()
    return db.query(EvalBatchJob).filter(EvalBatchJob.id == job_id).first()


def assert_batch_mode_allowed(
    db: Session,
    metrics: list,
    *,
    organization_id: UUID | None = None,
    overrides: dict | None,
    run_provider: str | None,
    run_model: str | None,
    run_llm_config: dict | None,
    run_credential_id: str | None,
) -> None:
    from fastapi import HTTPException

    from app.services.metrics.computed_metrics import is_computed_metric
    from app.services.credentials.resolver import credential_id_usable_for_provider
    from app.workers.tasks.evaluate_call_import_row_core import resolve_metric_llm_config
    from app.workers.tasks.helpers.constants import AUDIO_ONLY_METRIC_NAMES

    buckets: list[tuple[str | None, str | None]] = []
    credential_buckets: set[tuple[str, str | None]] = set()
    for metric in metrics:
        name = (getattr(metric, "name", None) or "").strip().lower()
        if name in AUDIO_ONLY_METRIC_NAMES or is_computed_metric(metric):
            continue
        provider, model, _cfg, cred = resolve_metric_llm_config(
            metric,
            overrides=overrides or {},
            run_provider=run_provider,
            run_model=run_model,
            run_llm_config=run_llm_config,
            run_credential_id=run_credential_id,
        )
        buckets.append((provider, model))
        provider_norm = (provider or "").strip().lower()
        cred_value = str(cred) if cred else None
        if db is not None and organization_id is not None and cred_value:
            cred_value = credential_id_usable_for_provider(
                db,
                organization_id=organization_id,
                provider=provider_norm,
                credential_id=cred_value,
            )
        credential_buckets.add((provider_norm, cred_value))
    reason = judge_buckets_block_reason(buckets)
    if reason:
        raise HTTPException(status_code=400, detail=reason)
    if db is None or organization_id is None:
        return
    checked: set[tuple[str, str | None]] = set()
    for provider_norm, cred_value in credential_buckets:
        if provider_norm not in BATCH_PROVIDERS:
            continue
        key = (provider_norm, cred_value)
        if key in checked:
            continue
        checked.add(key)
        try:
            resolve_batch_credentials(
                db,
                organization_id=organization_id,
                provider=provider_norm,
                credential_id=cred_value,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc


def stop_collecting(db: Session, evaluation: CallImportEvaluation) -> None:
    evaluation.batch_collecting = False
    db.commit()
    from app.services.call_imports.eval_settings_version import bump_settings_version

    bump_settings_version([evaluation.id])


def cancel_evaluation_batches(db: Session, evaluation_id: UUID) -> int:
    """Cancel provider batches and stop a collecting run from submitting more."""
    evaluation = (
        db.query(CallImportEvaluation)
        .filter(CallImportEvaluation.id == evaluation_id)
        .first()
    )
    if evaluation is not None and getattr(evaluation, "batch_collecting", False):
        evaluation.batch_collecting = False
        db.commit()
        from app.services.call_imports.eval_settings_version import bump_settings_version

        bump_settings_version([evaluation.id])
    jobs = (
        db.query(EvalBatchJob)
        .filter(
            EvalBatchJob.evaluation_id == evaluation_id,
            EvalBatchJob.status.in_(ACTIVE_JOB_STATUSES),
        )
        .all()
    )
    cancelled = 0
    for job in jobs:
        if job.provider_batch_id:
            try:
                creds = resolve_batch_credentials(
                    db,
                    organization_id=evaluation.organization_id if evaluation else job.evaluation.organization_id,
                    provider=job.provider,
                    credential_id=job.credential_id,
                )
                cancel_batch(
                    job.provider,
                    creds=creds,
                    provider_batch_id=job.provider_batch_id,
                    model=job.model,
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("batch cancel skipped for {}: {}", job.id, exc)
        job.status = "cancelled"
        job.completed_at = datetime.now(timezone.utc)
        cancelled += 1
    db.commit()
    return cancelled


def submit_ready_evaluation(db: Session, evaluation_id: UUID) -> dict:
    evaluation = (
        db.query(CallImportEvaluation)
        .filter(CallImportEvaluation.id == evaluation_id)
        .first()
    )
    if evaluation is None:
        return {"status": "missing"}
    mode = (evaluation.inference_mode or "sync").strip().lower()
    if mode != "batch" or not evaluation.batch_collecting:
        return {"status": "skipped"}
    if not _acquire_submit_lock(evaluation_id):
        return {"status": "locked"}
    try:
        return _submit_ready_evaluation_locked(db, evaluation)
    finally:
        _release_submit_lock(evaluation_id)


def _submit_ready_evaluation_locked(db: Session, evaluation: CallImportEvaluation) -> dict:
    evaluation_id = evaluation.id
    db.refresh(evaluation)
    if (evaluation.inference_mode or "sync").strip().lower() != "batch":
        return {"status": "skipped"}
    if not evaluation.batch_collecting:
        return {"status": "skipped"}
    if _active_job_exists(db, evaluation_id):
        return {"status": "in_flight"}
    # A rejected submit leaves rows parked. Close those before the gate,
    # including runs that already used every retry.
    terminal_error = _terminal_submit_failure(db, evaluation)
    if terminal_error:
        _close_rejected_batch(db, evaluation, terminal_error)
        return {"status": "failed", "reason": "provider_rejected"}
    # A finished provider file can leave rows parked when the score was saved
    # but the row was not flipped. Close those before deciding to upload again.
    _finalize_stuck_batch_rows(db, evaluation)
    gate = _collecting_gate(evaluation)
    if gate == "wait":
        from app.workers.concurrency.fair_dispatch import _schedule_dispatch_deduped

        # Rows may still be transcribing, or a park-only turn may have
        # stopped after one page. One follow-up dispatch is enough; the
        # dedupe key stops every parked row from queueing its own.
        _schedule_dispatch_deduped(max_workspace_turns=20, countdown=2)
        return {"status": "waiting_for_rows"}
    if gate == "idle":
        stop_collecting(db, evaluation)
        return {"status": "idle"}
    return _build_and_submit(db, evaluation, attempt=_next_batch_attempt(db, evaluation_id))


def poll_due_batch_jobs(db: Session, *, now: datetime | None = None) -> dict:
    current = now or datetime.now(timezone.utc)
    _recover_stuck_jobs(db, current)
    jobs = (
        db.query(EvalBatchJob)
        .filter(
            EvalBatchJob.status.in_(POLLABLE_JOB_STATUSES),
            EvalBatchJob.next_poll_at.isnot(None),
            EvalBatchJob.next_poll_at <= current,
        )
        .limit(25)
        .all()
    )
    polled = 0
    for job in jobs:
        if not _acquire_poll_lease(job.id):
            continue
        try:
            claimed = _claim_job_for_poll(db, job.id)
            if claimed is None:
                continue
            polled += 1
            _poll_one(db, claimed, now=current)
        finally:
            _release_poll_lease(job.id)
    waiting = (
        db.query(CallImportEvaluation.id)
        .filter(
            CallImportEvaluation.inference_mode == "batch",
            CallImportEvaluation.batch_collecting.is_(True),
            CallImportEvaluation.status.in_(("pending", "running")),
        )
        .limit(20)
        .all()
    )
    submitted = 0
    for (evaluation_id,) in waiting:
        result = submit_ready_evaluation(db, evaluation_id)
        if result.get("status") == "submitted":
            submitted += 1
    return {"polled": polled, "submitted": submitted}


def _provider_batch_has_output(status: ProviderBatchStatus) -> bool:
    """True when the provider exposed at least one results artifact to download."""
    if status.state == "completed":
        return True
    if (status.output_file_id or "").strip():
        return True
    if (status.results_url or "").strip():
        return True
    if (status.error_file_id or "").strip():
        return True
    return False


def _claim_job_for_ingest(db: Session, job_id: UUID) -> bool:
    claimed = (
        db.query(EvalBatchJob)
        .filter(
            EvalBatchJob.id == job_id,
            EvalBatchJob.status.in_(("submitted", "in_progress")),
        )
        .update({"status": "ingesting"}, synchronize_session=False)
    )
    if not claimed:
        db.rollback()
        return False
    db.commit()
    return True


def _poll_one(db: Session, job: EvalBatchJob, *, now: datetime) -> None:
    evaluation = job.evaluation or (
        db.query(CallImportEvaluation)
        .filter(CallImportEvaluation.id == job.evaluation_id)
        .first()
    )
    if evaluation is None or not job.provider_batch_id:
        job.status = "failed"
        job.error_message = "Missing provider batch id"
        db.commit()
        return
    provider_window_exhausted = bool(
        job.submitted_at and next_poll_at(job.submitted_at, now=now) is None
    )
    try:
        creds = resolve_batch_credentials(
            db,
            organization_id=evaluation.organization_id,
            provider=job.provider,
            credential_id=job.credential_id,
        )
        status = poll_batch(
            job.provider,
            creds=creds,
            provider_batch_id=job.provider_batch_id,
            model=job.model,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("batch poll failed for {}: {}", job.id, exc)
        if provider_window_exhausted:
            _expire_job(db, job, evaluation)
            return
        job.next_poll_at = next_poll_at(job.submitted_at or now, now=now) or now
        job.error_message = str(exc)[:2000]
        db.commit()
        return
    if status.output_file_id:
        job.output_file_id = status.output_file_id
    if status.error_file_id:
        job.error_file_id = status.error_file_id
    if status.state == "completed" or (
        status.state in {"expired", "cancelled", "failed"}
        and _provider_batch_has_output(status)
    ):
        if not _claim_job_for_ingest(db, job.id):
            return
        db.refresh(job)
        partial_note = None
        if status.state == "expired":
            partial_note = "Provider batch expired; ingested completed responses."
        elif status.state == "cancelled":
            partial_note = "Provider batch cancelled; ingested completed responses."
        elif status.state == "failed":
            partial_note = status.error_message or "Provider batch failed; ingested partial output."
        _ingest_completed_job(
            db,
            job,
            evaluation,
            creds=creds,
            status=status,
            completion_note=partial_note,
        )
        if status.state in {"expired", "failed"}:
            submit_ready_evaluation(db, evaluation.id)
        return
    if status.state in {"failed", "expired", "cancelled"}:
        if status.state == "expired" or provider_window_exhausted:
            _expire_job(db, job, evaluation)
        elif status.state == "cancelled":
            job.status = "cancelled"
            job.error_message = status.error_message
            job.completed_at = now
            db.commit()
        else:
            job.status = "failed"
            job.error_message = status.error_message
            job.completed_at = now
            db.commit()
            submit_ready_evaluation(db, evaluation.id)
        return
    if provider_window_exhausted:
        _expire_job(db, job, evaluation)
        return
    job.status = "in_progress" if status.state == "in_progress" else "submitted"
    job.next_poll_at = next_poll_at(job.submitted_at or now, now=now)
    db.commit()


def _expire_job(db: Session, job: EvalBatchJob, evaluation: CallImportEvaluation) -> None:
    job.status = "expired"
    job.completed_at = datetime.now(timezone.utc)
    job.error_message = "Provider batch expired before results were ready."
    db.commit()
    submit_ready_evaluation(db, evaluation.id)


def _ingest_completed_job(
    db,
    job,
    evaluation,
    *,
    creds,
    status,
    completion_note: str | None = None,
) -> None:
    try:
        output, error_payload = download_batch_output(
            job.provider,
            creds=creds,
            status=status,
            provider_batch_id=job.provider_batch_id,
            model=job.model,
        )
    except Exception as exc:  # noqa: BLE001
        # The provider already ran this batch. Retry the download, not the job.
        _defer_output_download(db, job, exc)
        return
    try:
        if not (output or b"").strip() and not (error_payload or b"").strip():
            raise RuntimeError("Batch output was empty")
        if _output_is_provider_error(output) or _output_is_provider_error(error_payload):
            raise RuntimeError("Batch output was an error document, not JSONL")
        lines = parse_output_jsonl(job.provider, output)
        if error_payload:
            lines.extend(parse_output_jsonl(job.provider, error_payload))
        if (output or error_payload) and not lines:
            raise RuntimeError("Batch output could not be parsed")
        indexed = index_parsed_lines(lines)
        known_ids = {UUID(str(row_id)) for row_id in (job.row_ids or [])}
        indexed = {
            row_id: line
            for row_id, line in indexed.items()
            if not known_ids or row_id in known_ids
        }
        for missing in known_ids - set(indexed):
            indexed[missing] = ParsedBatchLine(
                custom_id=str(missing),
                error="missing from batch output",
                eval_row_id=missing,
            )
        groups, bucket = _bucket_for_job(db, evaluation, job.llm_bucket_key)
        succeeded, failed = _apply_indexed_results(
            db,
            evaluation,
            job,
            indexed,
            groups=groups,
            bucket_metrics=bucket,
        )
    except Exception as exc:  # noqa: BLE001
        job.status = "in_progress"
        job.error_message = f"Failed to ingest batch output: {exc}"[:2000]
        job.next_poll_at = datetime.now(timezone.utc)
        db.commit()
        return
    db.refresh(job)
    if job.status == "cancelled":
        return
    job.succeeded_rows = succeeded
    job.failed_rows = failed
    job.status = "completed"
    job.completed_at = datetime.now(timezone.utc)
    if completion_note:
        job.error_message = completion_note[:2000]
    db.commit()
    _finalize_stuck_batch_rows(db, evaluation)
    _maybe_finish_collecting(db, evaluation)


def _apply_indexed_results(
    db: Session,
    evaluation: CallImportEvaluation,
    job: EvalBatchJob,
    indexed: dict[UUID, ParsedBatchLine],
    *,
    groups,
    bucket_metrics: list,
) -> tuple[int, int]:
    db.refresh(job)
    if job.status == "cancelled":
        return 0, 0
    succeeded = 0
    failed = 0
    id_list = list(indexed)
    for session in _iter_row_sessions(db):
        pending_writes: list[dict] = []
        for offset in range(0, len(id_list), 500):
            page_ids = id_list[offset : offset + 500]
            rows = (
                session.query(CallImportEvaluationRow, CallImportRow)
                .join(
                    CallImportRow,
                    CallImportRow.id == CallImportEvaluationRow.call_import_row_id,
                )
                .filter(
                    CallImportEvaluationRow.id.in_(page_ids),
                    CallImportEvaluationRow.evaluation_id == evaluation.id,
                    CallImportEvaluationRow.status.in_(("pending", "running")),
                )
                .all()
            )
            for eval_row, source_row in rows:
                line = indexed.get(eval_row.id)
                if line is None:
                    continue
                prepared = _prepare_ingest_write(
                    evaluation,
                    job,
                    eval_row,
                    source_row,
                    line,
                    groups=groups,
                    bucket_metrics=bucket_metrics,
                )
                pending_writes.append(prepared)
                if len(pending_writes) >= INGEST_WRITE_BATCH:
                    db.refresh(job)
                    if job.status == "cancelled":
                        return succeeded, failed
                    ok, bad = _flush_ingest_writes(
                        session, db, evaluation, job, pending_writes
                    )
                    succeeded += ok
                    failed += bad
                    pending_writes = []
        if pending_writes:
            db.refresh(job)
            if job.status == "cancelled":
                return succeeded, failed
            ok, bad = _flush_ingest_writes(session, db, evaluation, job, pending_writes)
            succeeded += ok
            failed += bad
    return succeeded, failed


def _prepare_ingest_write(
    evaluation,
    job,
    eval_row,
    source_row,
    line: ParsedBatchLine,
    *,
    groups,
    bucket_metrics: list,
) -> dict:
    from app.workers.tasks.helpers.llm_evaluation import (
        _map_evaluation_to_metrics,
        _parse_llm_response,
    )

    previous = eval_row.status or "pending"
    outcome = "ok"
    new_scores: dict | None = None
    error_message = eval_row.error_message
    if line.error or not line.text:
        outcome = "error"
        error_message = line.error or "empty batch result"
    else:
        try:
            parsed = _parse_llm_response(line.text, f"call-import-eval:{eval_row.id}")
            if isinstance(parsed.get("metrics"), dict):
                parsed = parsed["metrics"]
            new_scores = _map_evaluation_to_metrics(
                parsed,
                bucket_metrics,
                metric_groups=groups,
            )
            new_scores = _scores_for_job_metrics(new_scores, job)
        except Exception as exc:  # noqa: BLE001
            outcome = "error"
            error_message = str(exc)[:2000]
    return {
        "id": eval_row.id,
        "previous": previous,
        "outcome": outcome,
        "new_scores": new_scores,
        "usage": line.usage if outcome == "ok" else None,
        "error": error_message,
        "eval_row": eval_row,
        "source_row": source_row,
    }


def _flush_ingest_writes(
    session: Session,
    catalog_db: Session,
    evaluation: CallImportEvaluation,
    job: EvalBatchJob,
    writes: list[dict],
) -> tuple[int, int]:
    """Fold one page under row locks, then record usage after the commit."""
    from app.services.evaluation.batch_schema import fold_bucket_result
    from app.workers.tasks.evaluate_call_import_row_core import (
        billable_audio_minutes,
        load_evaluation_for_worker,
        record_buffered_transition,
        resolve_eval_row_audio_seconds,
        rollup_parent,
    )

    succeeded = 0
    failed = 0
    applied: list[dict] = []
    usage_events: list[tuple] = []
    now = datetime.now(timezone.utc)
    for item in writes:
        row = (
            session.query(CallImportEvaluationRow)
            .filter(
                CallImportEvaluationRow.id == item["id"],
                CallImportEvaluationRow.evaluation_id == evaluation.id,
                CallImportEvaluationRow.status.in_(("pending", "running")),
            )
            .populate_existing()
            .with_for_update()
            .first()
        )
        if row is None:
            continue
        if item["outcome"] == "ok":
            succeeded += 1
        else:
            failed += 1
        current = row.metric_scores if isinstance(row.metric_scores, dict) else {}
        if current.get("_batch_sync"):
            continue
        done_before = set()
        progress = current.get("_batch") if isinstance(current.get("_batch"), dict) else {}
        if isinstance(progress.get("done"), dict):
            done_before = set(progress["done"])
        merged, terminal = fold_bucket_result(
            current,
            item["new_scores"],
            bucket_key_value=job.llm_bucket_key,
            outcome=item["outcome"],
        )
        if terminal == "completed":
            item["error"] = None
        row.metric_scores = merged
        item["status"] = terminal
        item["scores"] = merged
        item["previous"] = row.status or item["previous"]
        if terminal:
            row.status = terminal
            row.error_message = item["error"]
            row.finished_at = now
            row.celery_task_id = None
        if item["outcome"] == "ok" and item.get("usage") and job.llm_bucket_key not in done_before:
            usage_events.append((row.id, item["usage"]))
        applied.append(item)
    session.commit()
    for row_id, usage in usage_events:
        _record_batch_usage(evaluation, job, row_id, usage)
    for item in applied:
        if not item["status"]:
            continue
        eval_row = item["eval_row"]
        eval_row.metric_scores = item["scores"]
        eval_row.status = item["status"]
        eval_row.error_message = item["error"]
        if item["status"] == "completed":
            from app.services.call_imports.discovered_running_cache import (
                record_row_discoveries,
            )
            from app.services.call_imports.eval_flexprice_billing import (
                maybe_enqueue_recording_minutes_for_completed_row,
            )

            record_row_discoveries(evaluation.id, eval_row.id, eval_row.metric_scores)
            maybe_enqueue_recording_minutes_for_completed_row(
                session,
                evaluation,
                eval_row,
                source_row=item["source_row"],
                resolve_audio_seconds=resolve_eval_row_audio_seconds,
                billable_minutes_fn=billable_audio_minutes,
            )
        if record_buffered_transition(
            evaluation.id,
            previous_row_status=item["previous"],
            new_row_status=item["status"],
        ):
            continue
        parent = load_evaluation_for_worker(catalog_db, evaluation.id)
        if parent is None:
            continue
        rollup_parent(
            catalog_db,
            parent,
            previous_row_status=item["previous"],
            new_row_status=item["status"],
        )
        catalog_db.commit()
    return succeeded, failed


def _record_batch_usage(evaluation: CallImportEvaluation, job: EvalBatchJob, row_id, usage: dict) -> None:
    if not usage:
        return
    from app.services.evaluation.batch_schema import (
        _openrouter_batch_catalog_id,
        batch_usage_snapshot,
    )
    from app.services.usage.call_import_context import call_import_evaluation_usage_context
    from app.services.usage.context import LLMUsageContext
    from app.services.usage.llm_usage import record_llm_usage

    if not _claim_batch_usage(job, row_id):
        return
    snapshot = batch_usage_snapshot(usage)
    base = call_import_evaluation_usage_context(
        organization_id=evaluation.organization_id,
        workspace_id=evaluation.workspace_id,
        evaluation_id=evaluation.id,
        call_import_id=evaluation.call_import_id,
    )
    extra = dict(base.extra or {})
    provider_key = (job.provider or "").strip().lower()
    pricing_model = job.model
    if provider_key == "openrouter":
        extra["billing_tier"] = "openrouter_batch"
        pricing_model = _openrouter_batch_catalog_id(job.model)
        reported = usage.get("cost") if isinstance(usage, dict) else None
        if reported is not None:
            try:
                extra["openrouter_cost_micro_usd"] = int(float(reported) * 1_000_000)
            except (TypeError, ValueError):
                pass
    else:
        extra["billing_tier"] = "batch"
    ctx = LLMUsageContext(
        organization_id=base.organization_id,
        workspace_id=base.workspace_id,
        product_section=base.product_section,
        resource_id=base.resource_id,
        resource_type=base.resource_type,
        extra=extra,
    )
    record_llm_usage(
        pricing_model,
        snapshot,
        organization_id=evaluation.organization_id,
        ctx=ctx,
    )


def _claim_batch_usage(job: EvalBatchJob, row_id) -> bool:
    """One usage increment per provider result. A replayed ingest does not bill again."""
    try:
        from app.workers.concurrency.limits import _get_redis

        key = f"eval:batch_usage:{job.id}:{row_id}:{job.llm_bucket_key}"
        return bool(_get_redis().set(key, "1", nx=True, ex=14 * 24 * 60 * 60))
    except Exception as exc:  # noqa: BLE001
        logger.warning("batch usage claim unavailable for {} {}: {}", job.id, row_id, exc)
        return True


def _defer_output_download(db: Session, job: EvalBatchJob, exc: Exception) -> None:
    now = datetime.now(timezone.utc)
    job.status = "in_progress"
    job.error_message = f"Failed to download batch output: {exc}"[:2000]
    job.next_poll_at = next_poll_at(job.submitted_at or now, now=now) or now
    db.commit()


def _output_is_provider_error(payload: bytes | None) -> bool:
    if not payload or not payload.strip():
        return False
    stripped = payload.strip()
    if stripped.startswith(b"<"):
        return True
    try:
        body = json.loads(stripped)
    except json.JSONDecodeError:
        return False
    return isinstance(body, dict) and "custom_id" not in body and "key" not in body and (
        "error" in body or "message" in body
    )


def _recover_stuck_jobs(db: Session, now: datetime) -> None:
    """Resume jobs left behind by a worker crash. Recent submits are left alone."""
    from datetime import timedelta

    cutoff = now - timedelta(minutes=30)
    provider_grace = now - timedelta(hours=25)
    stuck = (
        db.query(EvalBatchJob)
        .filter(
            EvalBatchJob.status.in_(("pending_submission", "ingesting")),
            EvalBatchJob.updated_at.isnot(None),
            EvalBatchJob.updated_at <= cutoff,
        )
        .limit(10)
        .all()
    )
    for job in stuck:
        if job.status == "ingesting" and job.provider_batch_id:
            job.status = "in_progress"
            job.next_poll_at = now
            db.commit()
            _poll_one(db, job, now=now)
            continue
        # A recent submit may still be uploading. Do not cancel it.
        # Ingesting jobs are local writes and are recovered above.
        if (
            job.status == "pending_submission"
            and job.provider_batch_id
            and job.submitted_at is not None
            and job.submitted_at > provider_grace
        ):
            continue
        if job.status == "pending_submission":
            if job.provider_batch_id:
                evaluation = job.evaluation or (
                    db.query(CallImportEvaluation)
                    .filter(CallImportEvaluation.id == job.evaluation_id)
                    .first()
                )
                if evaluation is not None:
                    try:
                        creds = resolve_batch_credentials(
                            db,
                            organization_id=evaluation.organization_id,
                            provider=job.provider,
                            credential_id=job.credential_id,
                        )
                        cancel_batch(
                            job.provider,
                            creds=creds,
                            provider_batch_id=job.provider_batch_id,
                            model=job.model,
                        )
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("batch orphan cancel skipped for {}: {}", job.id, exc)
            job.status = "failed"
            job.error_message = (
                "Batch submission was interrupted before the provider accepted it."
            )
            job.completed_at = now
            db.commit()
            submit_ready_evaluation(db, job.evaluation_id)


def _scores_for_job_metrics(scores: dict | None, job: EvalBatchJob) -> dict | None:
    if not scores:
        return scores
    allowed = {str(metric_id) for metric_id in (job.metric_ids or [])}
    if not allowed:
        return scores
    kept = {}
    for key, value in scores.items():
        if str(key) in allowed or str(key).startswith("_"):
            kept[key] = value
    return kept


def _llm_judge_metrics(metrics: list) -> list:
    from app.services.metrics.computed_metrics import is_computed_metric
    from app.workers.tasks.helpers.constants import AUDIO_ONLY_METRIC_NAMES

    chosen = []
    for metric in metrics:
        name = (getattr(metric, "name", None) or "").strip().lower()
        if name in AUDIO_ONLY_METRIC_NAMES or is_computed_metric(metric):
            continue
        chosen.append(metric)
    return chosen


def _build_and_submit(db: Session, evaluation: CallImportEvaluation, *, attempt: int) -> dict:
    from app.workers.tasks.evaluate_call_import_row_core import (
        build_llm_config_buckets,
        load_call_import_eval_context,
        load_enabled_metrics,
        mark_evaluation_running_if_pending,
    )

    all_metrics = load_enabled_metrics(db, evaluation)
    if not all_metrics:
        _fail_parked_rows(db, evaluation, "No enabled metrics selected for this evaluation")
        stop_collecting(db, evaluation)
        return {"status": "failed", "reason": "no_metrics"}
    metrics = _llm_judge_metrics(all_metrics)
    if not metrics:
        mark_evaluation_running_if_pending(db, evaluation)
        _finish_rows_without_llm(db, evaluation)
        stop_collecting(db, evaluation)
        return {"status": "completed", "chunks": 0}
    overrides = evaluation.metric_llm_overrides if isinstance(evaluation.metric_llm_overrides, dict) else {}
    buckets = build_llm_config_buckets(
        db,
        metrics,
        overrides=overrides,
        run_provider=evaluation.llm_provider,
        run_model=evaluation.llm_model,
        run_llm_config=evaluation.llm_config if isinstance(evaluation.llm_config, dict) else None,
        run_credential_id=str(evaluation.llm_credential_id) if evaluation.llm_credential_id else None,
    )
    mark_evaluation_running_if_pending(db, evaluation)
    custom_mapping, _aliases = load_call_import_eval_context(db, evaluation.call_import_id)
    for config, groups in buckets.items():
        provider, model, config_key, credential_id = config
        if not provider or not model:
            provider = provider or "openai"
            model = model or "gpt-4o"
        _plan_bucket_without_submit(
            db,
            evaluation,
            groups,
            provider=provider,
            model=model,
            config_key=config_key,
            credential_id=credential_id,
            custom_mapping=custom_mapping,
            bucket_index=_bucket_index(buckets, config),
        )
    _seal_parked_rows(db, evaluation)
    submitted_chunks = 0
    for config, groups in buckets.items():
        provider, model, config_key, credential_id = config
        if not provider or not model:
            provider = provider or "openai"
            model = model or "gpt-4o"
        key = stored_bucket_key(bucket_key(provider, model, config_key, credential_id))
        try:
            submitted_chunks += _stream_bucket_chunks(
                db,
                evaluation,
                groups,
                provider=provider,
                model=model,
                config_key=config_key,
                credential_id=credential_id,
                custom_mapping=custom_mapping,
                bucket_index=_bucket_index(buckets, config),
                bucket_storage_key=key,
                attempt=attempt,
            )
        except Exception as exc:
            terminal_error = _terminal_submit_failure(db, evaluation)
            if terminal_error:
                _close_rejected_batch(db, evaluation, terminal_error)
            return {
                "status": "failed",
                "reason": "provider_rejected" if terminal_error else "submit",
                "chunks": submitted_chunks,
            }
    if submitted_chunks == 0:
        _finish_rows_without_llm(db, evaluation)
        stop_collecting(db, evaluation)
        return {"status": "completed", "chunks": 0}
    return {"status": "submitted", "chunks": submitted_chunks}


def _plan_bucket_without_submit(
    db: Session,
    evaluation: CallImportEvaluation,
    groups,
    *,
    provider: str,
    model: str,
    config_key: str | None,
    credential_id: str | None,
    custom_mapping,
    bucket_index: int,
) -> None:
    for _line, _row_id, _system_prompt, _schema in _iter_bucket_lines(
        db,
        evaluation,
        groups,
        provider=provider,
        model=model,
        config_key=config_key,
        credential_id=credential_id,
        custom_mapping=custom_mapping,
        bucket_index=bucket_index,
        covered_row_ids=None,
        plan_only=True,
    ):
        del _line, _row_id, _system_prompt, _schema


def _stream_bucket_chunks(
    db: Session,
    evaluation: CallImportEvaluation,
    groups,
    *,
    provider: str,
    model: str,
    config_key: str | None,
    credential_id: str | None,
    custom_mapping,
    bucket_index: int,
    bucket_storage_key: str,
    attempt: int,
) -> int:
    """Stream one LLM bucket to temp JSONL files and submit each closed chunk."""
    system_prompt = ""
    schema: dict = {}
    spool = JsonlChunkSpool()
    submitted = 0
    covered, chunk_index = _covered_rows(db, evaluation.id, bucket_storage_key, attempt)
    from app.workers.tasks.helpers.llm_evaluation import flatten_metric_groups

    metric_ids = [str(metric.id) for metric in flatten_metric_groups(groups)]
    try:
        bucket_creds = resolve_batch_credentials(
            db,
            organization_id=evaluation.organization_id,
            provider=provider,
            credential_id=credential_id,
        )
        jsonl_provider = batch_jsonl_provider(provider, bucket_creds)
    except Exception as exc:  # noqa: BLE001
        logger.exception("batch credentials failed for evaluation {}", evaluation.id)
        raise RuntimeError(str(exc)) from exc
    try:
        for line, row_id, system_prompt, schema in _iter_bucket_lines(
            db,
            evaluation,
            groups,
            provider=provider,
            jsonl_provider=jsonl_provider,
            model=model,
            config_key=config_key,
            credential_id=credential_id,
            custom_mapping=custom_mapping,
            bucket_index=bucket_index,
            covered_row_ids=covered,
        ):
            finished = spool.write(line, row_id)
            if finished is not None:
                _submit_finished_chunk(
                    db,
                    evaluation,
                    finished,
                    provider=provider,
                    model=model,
                    credential_id=credential_id,
                    bucket_storage_key=bucket_storage_key,
                    system_prompt=system_prompt,
                    schema=schema,
                    chunk_index=chunk_index,
                    attempt=attempt,
                    metric_ids=metric_ids,
                )
                chunk_index += 1
                submitted += 1
        finished = spool.finish()
        if finished is not None:
            _submit_finished_chunk(
                db,
                evaluation,
                finished,
                provider=provider,
                model=model,
                credential_id=credential_id,
                bucket_storage_key=bucket_storage_key,
                system_prompt=system_prompt,
                schema=schema,
                chunk_index=chunk_index,
                attempt=attempt,
                metric_ids=metric_ids,
            )
            submitted += 1
    finally:
        spool.discard()
    return submitted


def _submit_finished_chunk(
    db: Session,
    evaluation: CallImportEvaluation,
    finished: tuple[str, list],
    **kwargs,
) -> None:
    import os

    path, row_ids = finished
    try:
        _submit_chunk_file(db, evaluation, path, row_ids, **kwargs)
    finally:
        if path and os.path.exists(path):
            os.unlink(path)


def _submit_chunk_file(
    db: Session,
    evaluation: CallImportEvaluation,
    path: str,
    row_ids: list,
    *,
    provider: str,
    model: str,
    credential_id: str | None,
    bucket_storage_key: str,
    system_prompt: str,
    schema: dict,
    chunk_index: int,
    attempt: int,
    metric_ids: list | None = None,
) -> None:
    from app.services.credentials.resolver import credential_id_usable_for_provider

    stored_credential_id = credential_id_usable_for_provider(
        db,
        organization_id=evaluation.organization_id,
        provider=provider,
        credential_id=credential_id,
    )
    job = EvalBatchJob(
        evaluation_id=evaluation.id,
        chunk_index=chunk_index,
        attempt=attempt,
        provider=provider,
        model=model,
        credential_id=UUID(stored_credential_id) if stored_credential_id else None,
        llm_bucket_key=stored_bucket_key(bucket_storage_key),
        status="pending_submission",
        system_prompt_snapshot=system_prompt,
        response_schema_snapshot=schema,
        metric_ids=list(metric_ids or []),
        row_ids=[str(row_id) for row_id in row_ids],
        total_rows=len(row_ids),
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    try:
        creds = resolve_batch_credentials(
            db,
            organization_id=evaluation.organization_id,
            provider=provider,
            credential_id=stored_credential_id,
        )
        handle = submit_batch(
            provider,
            creds=creds,
            model=model,
            jsonl_path=path,
        )
        db.refresh(job)
        if job.status != "pending_submission":
            cancel_batch(
                provider,
                creds=creds,
                provider_batch_id=handle.provider_batch_id,
                model=model,
            )
            return
    except Exception as exc:  # noqa: BLE001
        from app.services.evaluation.batch_provider import gemini_batch_refusal_message

        refusal = gemini_batch_refusal_message(str(exc))
        job.status = "failed"
        job.error_message = (refusal or str(exc))[:2000]
        job.completed_at = datetime.now(timezone.utc)
        db.commit()
        logger.exception("batch submit failed for evaluation {}", evaluation.id)
        if refusal:
            raise RuntimeError(refusal) from exc
        raise
    now = datetime.now(timezone.utc)
    job.provider_batch_id = handle.provider_batch_id
    job.input_file_id = handle.input_file_id
    job.status = "submitted"
    job.submitted_at = now
    job.next_poll_at = next_poll_at(now, now=now)
    db.commit()


def _iter_bucket_lines(
    db: Session,
    evaluation: CallImportEvaluation,
    groups,
    *,
    provider: str,
    jsonl_provider: str | None = None,
    model: str,
    config_key: str | None,
    credential_id: str | None,
    custom_mapping,
    bucket_index: int,
    covered_row_ids: set | None = None,
    plan_only: bool = False,
):
    from app.workers.tasks.evaluate_call_import_row_core import (
        bucket_needs_comparison_pair,
        build_all_columns_block,
        categorize_row_metrics,
    )
    from app.workers.tasks.helpers.llm_evaluation import (
        build_standard_judge_request,
        flatten_metric_groups,
        handle_llm_evaluation_error,
    )

    llm_cfg = json.loads(config_key) if config_key else None
    evaluator = SimpleNamespace(
        llm_provider=provider,
        llm_model=model,
        llm_config=llm_cfg,
        llm_credential_id=credential_id,
        custom_prompt=None,
    )
    bucket_metrics = flatten_metric_groups(groups)
    prepared_probe = build_standard_judge_request(
        transcription="",
        llm_metrics=bucket_metrics,
        evaluator=evaluator,
        metric_groups=groups,
        llm_provider=evaluator.llm_provider,
        llm_model=model,
        discover_new_metrics=bool(evaluation.discover_new_metrics),
    )
    system_prompt = ""
    if prepared_probe.messages:
        system_prompt = prepared_probe.messages[0].get("content") or ""
    label = "production" if (evaluation.transcript_source or "") == "production" else "diarised"
    already_sent = covered_row_ids or set()
    for session, eval_row, source_row in _iter_parked_rows(db, evaluation.id):
        if eval_row.id in already_sent:
            continue
        categorized = categorize_row_metrics(db, evaluation, source_row, bucket_metrics)
        eligible = list(categorized.transcript_metrics) + list(categorized.comparison_metrics)
        if categorized.skipped_scores:
            scores = dict(eval_row.metric_scores or {})
            scores.update(categorized.skipped_scores)
            eval_row.metric_scores = scores
        if not eligible:
            session.commit()
            continue
        row_metrics = eligible
        eligible_ids = {str(metric.id) for metric in row_metrics}
        row_groups = []
        for group in groups or []:
            leaves = [metric for metric in group.metrics if str(metric.id) in eligible_ids]
            if not leaves:
                continue
            row_groups.append(type(group)(group.parent_metric, leaves, getattr(group, "running_discovered", None)))
        production = (source_row.transcript or "").strip()
        diarised = (source_row.diarised_transcript or "").strip()
        transcript = production if label == "production" else diarised
        comparison_ids = {str(metric.id) for metric in categorized.comparison_metrics}
        raw_columns = source_row.raw_columns if isinstance(source_row.raw_columns, dict) else {}
        columns_block = build_all_columns_block(raw_columns, custom_mapping)
        comparison_pair = None
        if bucket_needs_comparison_pair(
            groups,
            production_transcript=production,
            diarised_transcript=diarised,
            comparison_metric_ids=comparison_ids,
        ):
            comparison_pair = (production, diarised)
        needs_transcript = any(str(metric.id) not in comparison_ids for metric in row_metrics)
        if needs_transcript and not transcript and not comparison_pair:
            scores = dict(eval_row.metric_scores or {})
            scores.update(
                handle_llm_evaluation_error(
                    row_metrics,
                    RuntimeError(f"No {label} transcript for this row"),
                )
            )
            _terminal_row(
                session,
                db,
                evaluation,
                eval_row,
                status="failed",
                error=missing_batch_transcript_error(label),
                scores=scores,
            )
            continue
        prepared = build_standard_judge_request(
            transcription=transcript if needs_transcript else "",
            llm_metrics=row_metrics,
            evaluator=evaluator,
            all_columns_block=columns_block,
            comparison_pair=comparison_pair,
            metric_groups=row_groups or None,
            llm_provider=provider,
            llm_model=model,
            discover_new_metrics=bool(evaluation.discover_new_metrics),
        )
        if prepared.classification_scores:
            scores = dict(eval_row.metric_scores or {})
            scores.update(prepared.classification_scores)
            eval_row.metric_scores = scores
            session.commit()
        eval_row.metric_scores = note_planned_bucket(
            eval_row.metric_scores if isinstance(eval_row.metric_scores, dict) else {},
            stored_bucket_key(bucket_key(provider, model, config_key, credential_id)),
        )
        session.commit()
        if not prepared.messages:
            continue
        if plan_only:
            continue
        row_schema = build_response_schema(row_groups or groups, row_metrics)
        custom_id = batch_custom_id(eval_row.id, bucket_index)
        line = provider_jsonl_line(
            jsonl_provider or provider,
            custom_id=custom_id,
            model=model,
            messages=prepared.messages,
            max_tokens=prepared.max_tokens,
            temperature=prepared.temperature,
            response_schema=row_schema,
            llm_config=llm_cfg,
        )
        yield line, eval_row.id, system_prompt, row_schema


def _finish_rows_without_llm(db: Session, evaluation: CallImportEvaluation) -> None:
    from app.workers.tasks.evaluate_call_import_row_core import (
        categorize_row_metrics,
        load_enabled_metrics,
        run_computed_metrics_for_row,
    )

    metrics = load_enabled_metrics(db, evaluation)
    _mapping, aliases = _mapping_and_aliases(db, evaluation)
    for session, eval_row, source_row in _iter_parked_rows(db, evaluation.id):
        categorized = categorize_row_metrics(db, evaluation, source_row, metrics)
        scores = dict(eval_row.metric_scores or {})
        scores.update(categorized.skipped_scores)
        progress = scores.get("_batch") if isinstance(scores.get("_batch"), dict) else {}
        done = progress.get("done") if isinstance(progress.get("done"), dict) else {}
        if done and any(str(value) != "ok" for value in done.values()):
            _terminal_row(
                session,
                db,
                evaluation,
                eval_row,
                status="failed",
                error=eval_row.error_message or "Batch bucket failed",
                scores=scores,
            )
            continue
        run_computed_metrics_for_row(
            source_row=source_row,
            computed_metrics=categorized.computed_metrics,
            metric_scores=scores,
            speaker_aliases=aliases,
        )
        status = "failed" if eval_row.error_message else "completed"
        _terminal_row(
            session,
            db,
            evaluation,
            eval_row,
            status=status,
            error=eval_row.error_message,
            scores=scores,
        )


def _terminal_row(session, catalog_db, evaluation, eval_row, *, status: str, error: str | None, scores: dict) -> None:
    from app.workers.tasks.evaluate_call_import_row_core import (
        commit_terminal_row_and_rollup,
    )

    previous = eval_row.status or "pending"
    scores = dict(scores)
    scores.pop("_batch", None)
    eval_row.metric_scores = scores
    eval_row.status = status
    eval_row.error_message = error
    eval_row.finished_at = datetime.now(timezone.utc)
    eval_row.celery_task_id = None
    commit_terminal_row_and_rollup(
        session,
        evaluation,
        eval_row,
        previous_row_status=previous,
        catalog_db=catalog_db if session is not catalog_db else None,
    )


def _terminal_submit_failure(db: Session, evaluation: CallImportEvaluation) -> str | None:
    """Error text when this run must stop, or None while a retry is still allowed."""
    from app.services.evaluation.batch_provider import (
        gemini_batch_refusal_message,
        submit_failure_is_permanent,
    )

    query = db.query(EvalBatchJob).filter(
        EvalBatchJob.evaluation_id == evaluation.id,
        EvalBatchJob.status.in_(("failed", "expired")),
    )
    if evaluation.started_at is not None:
        query = query.filter(EvalBatchJob.created_at >= evaluation.started_at)
    latest = query.order_by(EvalBatchJob.created_at.desc()).first()
    if latest is None:
        return None
    message = (latest.error_message or "").strip()
    if gemini_batch_refusal_message(message) or submit_failure_is_permanent(message):
        return message or "The provider rejected this batch."
    if _spent_attempts(db, evaluation.id, since=evaluation.started_at) >= MAX_BATCH_ATTEMPTS:
        return message or "Batch inference failed after retrying the provider job."
    return None


def _close_rejected_batch(db: Session, evaluation: CallImportEvaluation, message: str) -> None:
    """Fail rows still waiting on a batch the provider will not accept.

    One update per shard, then a single parent recount. Per-row rollup of a
    few hundred parked rows was leaving the run on "preparing" for minutes.
    """
    if _active_job_exists(db, evaluation.id):
        return
    detail = (message or "The provider rejected this batch.").strip().split("\n", 1)[0][:500]
    now = datetime.now(timezone.utc)
    for session in _iter_row_sessions(db):
        session.query(CallImportEvaluationRow).filter(
            CallImportEvaluationRow.evaluation_id == evaluation.id,
            CallImportEvaluationRow.status.in_(("pending", "running")),
            CallImportEvaluationRow.celery_task_id == BATCH_WAIT_TASK_ID,
        ).update(
            {
                CallImportEvaluationRow.status: "failed",
                CallImportEvaluationRow.error_message: detail,
                CallImportEvaluationRow.celery_task_id: None,
                CallImportEvaluationRow.finished_at: now,
            },
            synchronize_session=False,
        )
        session.commit()
    stop_collecting(db, evaluation)
    from app.workers.tasks.evaluate_call_import_row_core import (
        finalize_evaluation_progress,
    )

    finalize_evaluation_progress(db, evaluation.id)


def _fail_parked_rows(db: Session, evaluation: CallImportEvaluation, message: str) -> None:
    for session, eval_row, _source in _iter_parked_rows(db, evaluation.id):
        _terminal_row(
            session,
            db,
            evaluation,
            eval_row,
            status="failed",
            error=message,
            scores=dict(eval_row.metric_scores or {}),
        )


def _finalize_stuck_batch_rows(catalog_db: Session, evaluation: CallImportEvaluation) -> int:
    """Complete parked rows that already ingested every planned bucket but missed ``sealed``."""
    from app.workers.tasks.evaluate_call_import_row_core import (
        load_evaluation_for_worker,
        record_buffered_transition,
        rollup_parent,
    )

    finalized = 0
    now = datetime.now(timezone.utc)
    for session in _iter_row_sessions(catalog_db):
        last_id = None
        while True:
            query = (
                session.query(CallImportEvaluationRow)
                .filter(
                    CallImportEvaluationRow.evaluation_id == evaluation.id,
                    CallImportEvaluationRow.status.in_(("pending", "running")),
                    CallImportEvaluationRow.celery_task_id == BATCH_WAIT_TASK_ID,
                )
                .order_by(CallImportEvaluationRow.id.asc())
            )
            if last_id is not None:
                query = query.filter(CallImportEvaluationRow.id > last_id)
            page = query.limit(200).all()
            if not page:
                break
            for eval_row in page:
                scores = (
                    eval_row.metric_scores if isinstance(eval_row.metric_scores, dict) else {}
                )
                raw = scores.get("_batch") if isinstance(scores.get("_batch"), dict) else {}
                terminal = batch_meta_terminal(raw)
                if terminal is None:
                    continue
                previous = eval_row.status or "pending"
                if terminal == "failed":
                    error = eval_row.error_message or "Batch bucket reported an error"
                else:
                    error = None
                merged = dict(scores)
                merged.pop("_batch", None)
                eval_row.metric_scores = merged
                eval_row.status = terminal
                eval_row.error_message = error
                eval_row.finished_at = now
                eval_row.celery_task_id = None
                finalized += 1
                if record_buffered_transition(
                    evaluation.id,
                    previous_row_status=previous,
                    new_row_status=terminal,
                ):
                    continue
                parent = load_evaluation_for_worker(catalog_db, evaluation.id)
                if parent is None:
                    continue
                rollup_parent(
                    catalog_db,
                    parent,
                    previous_row_status=previous,
                    new_row_status=terminal,
                )
            session.commit()
            catalog_db.commit()
            last_id = page[-1].id
    if finalized:
        logger.info(
            "finalized {} stuck batch rows for evaluation {}",
            finalized,
            evaluation.id,
        )
    return finalized


def _maybe_finish_collecting(db: Session, evaluation: CallImportEvaluation) -> None:
    if _active_job_exists(db, evaluation.id):
        return
    _finalize_stuck_batch_rows(db, evaluation)
    # Parked rows here still have no provider result. A completed file must
    # not be uploaded again just because diarization failures kept
    # ``succeeded_rows`` below ``total_rows``.
    if _parked_count(evaluation.id):
        submit_ready_evaluation(db, evaluation.id)
        return
    if evaluation.batch_collecting:
        stop_collecting(db, evaluation)


def _collecting_gate(evaluation: CallImportEvaluation) -> str:
    """``wait`` until every row exists and transcription is done.

    ``submit`` when at least one row is parked for the batch.
    ``idle`` when materialize finished and nothing is left to submit.
    """
    expected = int(evaluation.total_rows or 0)
    evaluation_id = evaluation.id
    seen = 0
    parked = 0
    unparked = 0
    if expected > 0:
        for session in _iter_row_sessions_only(evaluation_id):
            seen += (
                session.query(CallImportEvaluationRow.id)
                .filter(CallImportEvaluationRow.evaluation_id == evaluation_id)
                .count()
            )
            unparked += (
                session.query(CallImportEvaluationRow.id)
                .filter(
                    CallImportEvaluationRow.evaluation_id == evaluation_id,
                    CallImportEvaluationRow.status.in_(("pending", "running")),
                    CallImportEvaluationRow.celery_task_id.is_distinct_from(
                        BATCH_WAIT_TASK_ID
                    ),
                )
                .count()
            )
            parked += (
                session.query(CallImportEvaluationRow.id)
                .filter(
                    CallImportEvaluationRow.evaluation_id == evaluation_id,
                    CallImportEvaluationRow.status.in_(("pending", "running")),
                    CallImportEvaluationRow.celery_task_id == BATCH_WAIT_TASK_ID,
                )
                .count()
            )
    return collecting_gate_from_counts(
        expected=expected,
        seen=seen,
        unparked_pending=unparked,
        parked=parked,
    )


def _parked_count(evaluation_id: UUID) -> int:
    total = 0
    for session in _iter_row_sessions_only(evaluation_id):
        total += (
            session.query(CallImportEvaluationRow.id)
            .filter(
                CallImportEvaluationRow.evaluation_id == evaluation_id,
                CallImportEvaluationRow.status.in_(("pending", "running")),
                CallImportEvaluationRow.celery_task_id == BATCH_WAIT_TASK_ID,
            )
            .count()
        )
    return total


def _active_job_exists(db: Session, evaluation_id: UUID) -> bool:
    return (
        db.query(EvalBatchJob.id)
        .filter(
            EvalBatchJob.evaluation_id == evaluation_id,
            EvalBatchJob.status.in_(ACTIVE_JOB_STATUSES),
        )
        .first()
        is not None
    )


def _covered_rows(db: Session, evaluation_id: UUID, bucket_key_value: str, attempt: int) -> tuple[set, int]:
    """Rows already accepted for this attempt, and the next free chunk index."""
    jobs = (
        db.query(EvalBatchJob)
        .filter(
            EvalBatchJob.evaluation_id == evaluation_id,
            EvalBatchJob.llm_bucket_key == stored_bucket_key(bucket_key_value),
            EvalBatchJob.attempt == attempt,
            EvalBatchJob.status.notin_(("failed", "expired", "cancelled")),
        )
        .all()
    )
    covered: set = set()
    next_index = 0
    for job in jobs:
        next_index = max(next_index, int(job.chunk_index or 0) + 1)
        for raw_id in job.row_ids or []:
            try:
                covered.add(UUID(str(raw_id)))
            except (TypeError, ValueError):
                continue
    return covered, next_index


def _seal_parked_rows(db: Session, evaluation: CallImportEvaluation) -> None:
    from app.services.evaluation.batch_schema import seal_batch_scores

    # Commit each row. The parked-row iterator closes shard sessions when
    # the loop ends, so a commit after the loop rolls the seal back.
    for session, eval_row, _source in _iter_parked_rows(db, evaluation.id):
        locked = (
            session.query(CallImportEvaluationRow)
            .filter(CallImportEvaluationRow.id == eval_row.id)
            .with_for_update()
            .first()
        )
        if locked is None:
            continue
        eval_row = locked
        scores = eval_row.metric_scores if isinstance(eval_row.metric_scores, dict) else {}
        progress = scores.get("_batch") if isinstance(scores.get("_batch"), dict) else {}
        if not progress.get("planned"):
            _terminal_row(
                session,
                db,
                evaluation,
                eval_row,
                status="failed" if eval_row.error_message else "completed",
                error=eval_row.error_message,
                scores=scores,
            )
            continue
        eval_row.metric_scores = seal_batch_scores(scores)
        session.commit()


def _spent_attempts(
    db: Session,
    evaluation_id: UUID,
    *,
    since: datetime | None = None,
) -> int:
    query = db.query(EvalBatchJob.attempt).filter(
        EvalBatchJob.evaluation_id == evaluation_id,
        EvalBatchJob.status.in_(("failed", "expired")),
    )
    if since is not None:
        query = query.filter(EvalBatchJob.created_at >= since)
    rows = query.all()
    if not rows:
        return 0
    # Count waves in this retry, not the global attempt number. A user retry
    # starts at attempt 3+ and must still get MAX_BATCH_ATTEMPTS failures.
    return len({int(attempt or 1) for (attempt,) in rows})


def _next_batch_attempt(db: Session, evaluation_id: UUID) -> int:
    rows = (
        db.query(EvalBatchJob.attempt)
        .filter(EvalBatchJob.evaluation_id == evaluation_id)
        .all()
    )
    if not rows:
        return 1
    return max(int(attempt or 1) for (attempt,) in rows) + 1


def _bucket_index(buckets: dict, target) -> int:
    for index, key in enumerate(buckets):
        if key == target:
            return index
    return 0


def _bucket_for_job(db: Session, evaluation: CallImportEvaluation, key: str):
    from app.workers.tasks.evaluate_call_import_row_core import (
        build_llm_config_buckets,
        load_enabled_metrics,
    )
    from app.workers.tasks.helpers.llm_evaluation import flatten_metric_groups

    metrics = _llm_judge_metrics(load_enabled_metrics(db, evaluation))
    overrides = evaluation.metric_llm_overrides if isinstance(evaluation.metric_llm_overrides, dict) else {}
    buckets = build_llm_config_buckets(
        db,
        metrics,
        overrides=overrides,
        run_provider=evaluation.llm_provider,
        run_model=evaluation.llm_model,
        run_llm_config=evaluation.llm_config if isinstance(evaluation.llm_config, dict) else None,
        run_credential_id=str(evaluation.llm_credential_id) if evaluation.llm_credential_id else None,
    )
    for config, groups in buckets.items():
        provider, model, config_key, credential_id = config
        if stored_bucket_key(
            bucket_key(provider or "openai", model or "gpt-4o", config_key, credential_id)
        ) == stored_bucket_key(key):
            return groups, flatten_metric_groups(groups)
    return None, metrics


def _row_ids_from_lines(chunk: list[bytes]) -> list[UUID]:
    from app.services.evaluation.batch_schema import parse_custom_id

    ids: list[UUID] = []
    for line in chunk:
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        custom_id = payload.get("custom_id") or payload.get("key")
        if not custom_id:
            continue
        try:
            ids.append(parse_custom_id(str(custom_id)))
        except (TypeError, ValueError):
            continue
    return ids


def _mapping_and_aliases(db: Session, evaluation: CallImportEvaluation):
    from app.workers.tasks.evaluate_call_import_row_core import load_call_import_eval_context

    return load_call_import_eval_context(db, evaluation.call_import_id)


def _iter_parked_rows(
    catalog_db: Session, evaluation_id: UUID
) -> Iterator[tuple[Session, CallImportEvaluationRow, CallImportRow]]:
    for session in _iter_row_sessions(catalog_db):
        last_id = None
        while True:
            query = (
                session.query(CallImportEvaluationRow, CallImportRow)
                .join(
                    CallImportRow,
                    CallImportRow.id == CallImportEvaluationRow.call_import_row_id,
                )
                .filter(
                    CallImportEvaluationRow.evaluation_id == evaluation_id,
                    CallImportEvaluationRow.status.in_(("pending", "running")),
                    CallImportEvaluationRow.celery_task_id == BATCH_WAIT_TASK_ID,
                )
                .order_by(CallImportEvaluationRow.id.asc())
            )
            if last_id is not None:
                query = query.filter(CallImportEvaluationRow.id > last_id)
            page = query.limit(100).all()
            if not page:
                break
            for eval_row, source_row in page:
                yield session, eval_row, source_row
            last_id = page[-1][0].id


def _iter_row_sessions(catalog_db: Session) -> Iterator[Session]:
    from app.db_sharding.sessions import is_sharding_enabled

    if not is_sharding_enabled():
        yield catalog_db
        return
    from app.db_sharding.pool_manager import db_pool_manager

    router = db_pool_manager.router
    if router is None:
        yield catalog_db
        return
    opened: list[Session] = []
    try:
        for shard_id in router.shard_ids:
            factory = db_pool_manager.shard_session_factory(shard_id)
            session = factory()
            opened.append(session)
            yield session
    finally:
        for session in opened:
            session.close()


def _iter_row_sessions_only(evaluation_id: UUID) -> Iterator[Session]:
    """Open sessions without an existing catalog handle. Caller does not keep them."""
    del evaluation_id
    from app.database import SessionLocal
    from app.db_sharding.sessions import is_sharding_enabled

    if not is_sharding_enabled():
        session = SessionLocal()
        try:
            yield session
        finally:
            session.close()
        return
    from app.db_sharding.pool_manager import db_pool_manager

    router = db_pool_manager.router
    if router is None:
        session = SessionLocal()
        try:
            yield session
        finally:
            session.close()
        return
    for shard_id in router.shard_ids:
        factory = db_pool_manager.shard_session_factory(shard_id)
        session = factory()
        try:
            yield session
        finally:
            session.close()
