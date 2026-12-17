"""Tests for eval-chain vs standalone transcribe queue routing."""

from __future__ import annotations

import sys
import types
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

import pytest

from app.models.enums import CallImportRowStatus
from app.workers.concurrency.diarization_dispatch import (
    _try_dispatch_single_diarization_row,
)
from app.workers.concurrency.eval_dispatch import (
    DIARIZATION_QUEUE,
    EvalDispatchOutcome,
    _try_dispatch_single_row,
)


@pytest.fixture(autouse=True)
def stub_worker_task_modules():
    """Avoid importing heavy worker task package __init__ (optional deps)."""
    mock_transcribe_task = MagicMock()

    fake_tasks_pkg = types.ModuleType("app.workers.tasks")
    fake_tasks_pkg.__path__ = []

    fake_transcribe = types.ModuleType("app.workers.tasks.transcribe_call_import_row")
    fake_transcribe.transcribe_call_import_row_task = mock_transcribe_task

    fake_eval = types.ModuleType("app.workers.tasks.evaluate_call_import_row")
    fake_eval.evaluate_call_import_row_task = MagicMock()

    fake_audio = types.ModuleType("app.workers.tasks.evaluate_call_import_row_audio")
    fake_audio.evaluate_call_import_row_audio_task = MagicMock()

    fake_core = types.ModuleType("app.workers.tasks.evaluate_call_import_row_core")
    fake_core.row_needs_audio_phase = lambda *_a, **_kw: False
    fake_core.row_needs_computed_phase = lambda *_a, **_kw: False
    fake_core.EVAL_CANCELLED_BY_USER_ERROR = "Evaluation cancelled by user"

    def _is_eval_row_user_cancelled(eval_row):
        return (
            (getattr(eval_row, "status", "") or "").lower() == "failed"
            and (getattr(eval_row, "error_message", "") or "")
            == fake_core.EVAL_CANCELLED_BY_USER_ERROR
        )

    fake_core.is_eval_row_user_cancelled = _is_eval_row_user_cancelled
    fake_core.evaluation_needs_diarised_reference = lambda *_a, **_kw: False
    fake_core.commit_terminal_row_and_rollup = MagicMock()

    fake_process_import = types.ModuleType("app.workers.tasks.process_call_import_row")
    fake_process_import.process_call_import_row_task = MagicMock()

    modules = {
        "app.workers.tasks": fake_tasks_pkg,
        "app.workers.tasks.transcribe_call_import_row": fake_transcribe,
        "app.workers.tasks.evaluate_call_import_row": fake_eval,
        "app.workers.tasks.evaluate_call_import_row_audio": fake_audio,
        "app.workers.tasks.evaluate_call_import_row_core": fake_core,
        "app.workers.tasks.process_call_import_row": fake_process_import,
    }
    previous = {key: sys.modules.get(key) for key in modules}
    sys.modules.update(modules)
    try:
        yield mock_transcribe_task
    finally:
        for key, value in previous.items():
            if value is None:
                sys.modules.pop(key, None)
            else:
                sys.modules[key] = value


def _fake_async_result(task_id: str):
    result = MagicMock()
    result.id = task_id
    return result


@patch(
    "app.workers.concurrency.eval_dispatch.acquire_eval_slot",
    return_value=True,
)
def test_eval_chain_transcribe_uses_diarization_queue(
    _mock_acquire,
    stub_worker_task_modules,
    monkeypatch,
):
    monkeypatch.setattr(
        "app.db_sharding.sessions.is_sharding_enabled",
        lambda: False,
    )
    stub_worker_task_modules.apply_async.side_effect = (
        lambda **kwargs: _fake_async_result(kwargs["task_id"])
    )

    eval_row_id = uuid4()
    source_row_id = uuid4()
    evaluation = SimpleNamespace(
        id=uuid4(),
        call_import_id=uuid4(),
        workspace_id=uuid4(),
        organization_id=uuid4(),
        status="pending",
        transcribe_mode="stt_llm",
        stt_provider="openai",
        stt_model="whisper-1",
        stt_credential_id=uuid4(),
        diarisation_llm_provider="openai",
        diarisation_llm_model="gpt-4o",
        diarisation_llm_credential_id=uuid4(),
        diarisation_prompt=None,
    )
    eval_row = SimpleNamespace(id=eval_row_id, celery_task_id=None)
    source_row = SimpleNamespace(
        id=source_row_id,
        call_import_id=evaluation.call_import_id,
        row_index=0,
        status=CallImportRowStatus.COMPLETED,
        recording_s3_key="audio/test.wav",
        diarised_transcript="",
        diarised_transcript_status=None,
        celery_task_id=None,
    )
    db = MagicMock()

    result = _try_dispatch_single_row(
        db=db,
        evaluation=evaluation,
        eval_row=eval_row,
        source_row=source_row,
    )

    assert result == EvalDispatchOutcome("dispatched")
    stub_worker_task_modules.apply_async.assert_called_once()
    call_kwargs = stub_worker_task_modules.apply_async.call_args.kwargs
    assert call_kwargs["queue"] == DIARIZATION_QUEUE
    assert call_kwargs["args"][6] == str(eval_row_id)


@patch(
    "app.workers.concurrency.eval_dispatch.acquire_eval_slot",
    return_value=True,
)
def test_eval_dispatch_skips_failed_diarization_without_overwrite(
    _mock_acquire,
    stub_worker_task_modules,
):
    evaluation = SimpleNamespace(
        id=uuid4(),
        call_import_id=uuid4(),
        workspace_id=uuid4(),
        organization_id=uuid4(),
        status="pending",
        transcribe_mode="stt_llm",
        stt_provider="openai",
        stt_model="whisper-1",
        stt_credential_id=uuid4(),
        diarisation_llm_provider="openai",
        diarisation_llm_model="gpt-4o",
        diarisation_llm_credential_id=uuid4(),
        diarisation_prompt=None,
    )
    eval_row = SimpleNamespace(id=uuid4(), celery_task_id=None)
    source_row = SimpleNamespace(
        id=uuid4(),
        call_import_id=evaluation.call_import_id,
        row_index=0,
        status=CallImportRowStatus.COMPLETED,
        recording_s3_key="audio/test.wav",
        diarised_transcript="",
        diarised_transcript_status="failed",
        diarised_transcript_error="Diariser returned no storable transcript text.",
        celery_task_id=None,
    )
    db = MagicMock()

    result = _try_dispatch_single_row(
        db=db,
        evaluation=evaluation,
        eval_row=eval_row,
        source_row=source_row,
        transcribe_overwrite=False,
    )

    assert result == EvalDispatchOutcome("skip")
    stub_worker_task_modules.apply_async.assert_not_called()
    assert eval_row.status == "failed"
    assert (
        eval_row.error_message
        == "Diariser returned no storable transcript text."
    )


@patch(
    "app.workers.concurrency.eval_dispatch.acquire_eval_slot",
    return_value=True,
)
def test_production_run_scores_after_failed_diarisation(
    _mock_acquire,
    stub_worker_task_modules,
    monkeypatch,
):
    monkeypatch.setattr(
        "app.db_sharding.sessions.is_sharding_enabled",
        lambda: False,
    )
    core = sys.modules["app.workers.tasks.evaluate_call_import_row_core"]
    core.evaluation_needs_diarised_reference = lambda *_a, **_kw: True
    eval_task = sys.modules[
        "app.workers.tasks.evaluate_call_import_row"
    ].evaluate_call_import_row_task
    eval_task.apply_async.side_effect = (
        lambda **kwargs: _fake_async_result(kwargs["task_id"])
    )

    evaluation = SimpleNamespace(
        id=uuid4(),
        call_import_id=uuid4(),
        workspace_id=uuid4(),
        organization_id=uuid4(),
        status="pending",
        transcript_source="production",
        transcribe_mode="stt_llm",
        stt_provider="openai",
        stt_model="whisper-1",
        stt_credential_id=uuid4(),
        diarisation_llm_provider="openai",
        diarisation_llm_model="gpt-4o",
        diarisation_llm_credential_id=uuid4(),
        diarisation_prompt=None,
    )
    eval_row = SimpleNamespace(id=uuid4(), celery_task_id=None, status="pending")
    source_row = SimpleNamespace(
        id=uuid4(),
        call_import_id=evaluation.call_import_id,
        row_index=0,
        status=CallImportRowStatus.COMPLETED,
        recording_s3_key="audio/test.wav",
        diarised_transcript="",
        diarised_transcript_status="failed",
        diarised_transcript_error="Diariser returned no storable transcript text.",
        celery_task_id=None,
    )

    result = _try_dispatch_single_row(
        db=MagicMock(),
        evaluation=evaluation,
        eval_row=eval_row,
        source_row=source_row,
        transcribe_overwrite=False,
    )

    assert result == EvalDispatchOutcome("dispatched")
    stub_worker_task_modules.apply_async.assert_not_called()
    eval_task.apply_async.assert_called_once()
    assert eval_row.status == "pending"


@patch(
    "app.workers.concurrency.diarization_dispatch.acquire_eval_slot",
    return_value=True,
)
def test_standalone_diarization_uses_diarization_queue(
    _mock_acquire,
    stub_worker_task_modules,
):
    stub_worker_task_modules.apply_async.side_effect = (
        lambda **kwargs: _fake_async_result(kwargs["task_id"])
    )

    row_id = uuid4()
    row = SimpleNamespace(
        id=row_id,
        diarised_transcript_status="pending",
        celery_task_id=None,
    )
    call_import = SimpleNamespace(
        workspace_id=uuid4(),
        organization_id=uuid4(),
    )
    params = {
        "stt_provider": "openai",
        "stt_model": "whisper-1",
        "credential_id": None,
        "language": None,
        "overwrite_existing": False,
        "diarization_llm_provider": "openai",
        "diarization_llm_model": "gpt-4o",
        "diarization_llm_credential_id": None,
        "diarization_prompt": None,
        "mode": "stt_llm",
    }
    db = MagicMock()

    result = _try_dispatch_single_diarization_row(
        db=db,
        row=row,
        call_import=call_import,
        params=params,
    )

    assert result == "dispatched"
    stub_worker_task_modules.apply_async.assert_called_once()
    call_kwargs = stub_worker_task_modules.apply_async.call_args.kwargs
    assert call_kwargs["queue"] == DIARIZATION_QUEUE
    assert call_kwargs["args"][6] is None


def test_needs_transcribe_overwrite_rediarises_transcripts_from_earlier_runs(
    monkeypatch,
):
    """A completed transcript predating the run must not be treated as fresh."""
    from app.workers.concurrency.eval_dispatch import _needs_transcribe_for_eval

    monkeypatch.setattr(
        "app.db_sharding.scatter_gather.row_text_present",
        lambda *_a, **_kw: True,
    )
    evaluation = SimpleNamespace(
        id=uuid4(),
        transcript_source="diarised",
        transcribe_mode="stt_llm",
        stt_provider="openai",
        stt_model="whisper-1",
        diarisation_llm_provider="openai",
        diarisation_llm_model="gpt-4o",
    )
    source_row = SimpleNamespace(
        id=uuid4(),
        recording_s3_key="audio/test.wav",
        diarised_transcript="agent: hi",
        diarised_transcript_status="completed",
        diarised_at=datetime(2026, 1, 1, tzinfo=timezone.utc),
    )
    evaluation.started_at = datetime(2026, 2, 1, tzinfo=timezone.utc)

    # Nothing marked for this pass yet → the stale transcript is re-diarised.
    assert (
        _needs_transcribe_for_eval(
            evaluation,
            source_row,
            transcribe_overwrite=True,
        )
        is True
    )


def test_needs_transcribe_skips_overwrite_when_row_diarised_this_pass(
    monkeypatch,
):
    """Once the worker records the row for this pass, dispatch moves on to scoring."""
    from app.workers.concurrency.eval_dispatch import _needs_transcribe_for_eval

    monkeypatch.setattr(
        "app.db_sharding.scatter_gather.row_text_present",
        lambda *_a, **_kw: True,
    )
    monkeypatch.setattr(
        "app.workers.concurrency.fair_dispatch.row_diarised_in_pass",
        lambda *_a, **_kw: True,
    )
    evaluation = SimpleNamespace(
        id=uuid4(),
        transcript_source="diarised",
        transcribe_mode="stt_llm",
        stt_provider="openai",
        stt_model="whisper-1",
        diarisation_llm_provider="openai",
        diarisation_llm_model="gpt-4o",
    )
    source_row = SimpleNamespace(
        id=uuid4(),
        recording_s3_key="audio/test.wav",
        diarised_transcript="agent: hi",
        diarised_transcript_status="completed",
    )

    assert (
        _needs_transcribe_for_eval(
            evaluation,
            source_row,
            transcribe_overwrite=True,
        )
        is False
    )
