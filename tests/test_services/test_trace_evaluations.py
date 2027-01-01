"""Unit tests for independent trace evaluation services."""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from app.services.trace_evaluations.transcript_loader import (
    clip_transcript,
    format_turns,
)
from app.services.trace_evaluations.validation import (
    TraceEvalValidationError,
    is_audio_only_metric,
    metric_rejection_reason,
    require_langfuse_include_io,
    sampling_includes,
    validate_eval_config,
)


ROOT = Path(__file__).resolve().parents[2]
TRACE_EVAL_PATHS = [
    ROOT / "app" / "services" / "trace_evaluations",
    ROOT / "app" / "workers" / "tasks" / "trace_eval_tasks.py",
    ROOT / "app" / "workers" / "concurrency" / "trace_fair_dispatch.py",
    ROOT / "app" / "workers" / "concurrency" / "trace_eval_limits.py",
    ROOT / "app" / "api" / "v1" / "routes" / "trace_evaluations.py",
]


def _metric(**kwargs):
    defaults = {
        "name": "Helpfulness",
        "enabled": True,
        "lifecycle": "active",
        "scoring_method": "llm",
        "compare_transcripts": False,
        "tags": [],
        "metric_origin": "custom",
    }
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def test_format_turns_includes_user_agent_and_clipped_tools():
    text = format_turns(
        [
            {"role": "user", "text": "Hello"},
            {"role": "agent", "text": "Hi there"},
            {"role": "tool", "tool_name": "lookup", "text": "x" * 2000},
        ]
    )
    assert "[User]: Hello" in text
    assert "[Agent]: Hi there" in text
    assert "[Tool (lookup)]:" in text
    assert "…" in text


def test_clip_transcript_keeps_head_and_tail():
    lines = [f"[User]: turn {index}" for index in range(4000)]
    clipped = clip_transcript("\n".join(lines), max_chars=400)
    assert "middle turns omitted" in clipped
    assert "turn 0" in clipped
    assert "turn 3999" in clipped


def test_empty_dialogue_is_detectable():
    text = format_turns([{"role": "tool", "tool_name": "cron", "text": "ok"}])
    assert "[User]:" not in text
    assert "[Agent]:" not in text


def test_rejects_audio_and_wer_metrics():
    assert is_audio_only_metric(_metric(name="MOS Score"))
    assert metric_rejection_reason(_metric(name="Helpfulness", scoring_method="user_wer"))
    assert metric_rejection_reason(_metric(compare_transcripts=True))
    assert metric_rejection_reason(_metric(lifecycle="draft"))
    assert metric_rejection_reason(_metric(enabled=False))
    assert metric_rejection_reason(_metric()) is None


def test_langfuse_eval_requires_include_io():
    job = SimpleNamespace(include_io=False)
    try:
        require_langfuse_include_io(job)
        raise AssertionError("expected validation error")
    except TraceEvalValidationError as exc:
        assert "include_io" in str(exc)


def test_validate_eval_config_requires_metrics_when_enabled():
    try:
        validate_eval_config({"enabled": True, "selected_metric_ids": []})
        raise AssertionError("expected validation error")
    except TraceEvalValidationError:
        pass
    try:
        validate_eval_config({"enabled": True, "selected_metric_ids": [str(uuid4())], "inference_mode": "sync"})
        raise AssertionError("expected validation error")
    except TraceEvalValidationError as exc:
        assert "LLM" in str(exc)
    try:
        validate_eval_config(
            {
                "enabled": True,
                "selected_metric_ids": [str(uuid4())],
                "inference_mode": "sync",
                "llm_model": "gpt-4o",
            }
        )
        raise AssertionError("expected validation error")
    except TraceEvalValidationError as exc:
        assert "provider" in str(exc).lower()
    payload = validate_eval_config(
        {
            "enabled": True,
            "selected_metric_ids": [str(uuid4())],
            "inference_mode": "sync",
            "llm_provider": "openai",
            "llm_model": "gpt-4o",
        }
    )
    assert payload["enabled"] is True
    assert payload["llm_model"] == "gpt-4o"


def test_sampling_includes_full_rate():
    assert sampling_includes(uuid4(), 1.0) is True


def test_trace_eval_modules_do_not_import_call_imports_or_enterprise():
    forbidden = (
        "app.services.call_imports",
        "CallImportEvaluation",
        "@enterprise/call_imports",
        "evaluate_call_import_row",
    )
    files = []
    for path in TRACE_EVAL_PATHS:
        if path.is_dir():
            files.extend(path.glob("*.py"))
        else:
            files.append(path)
    for file_path in files:
        source = file_path.read_text()
        tree = ast.parse(source)
        imported = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.append(node.module)
        joined = " ".join(imported) + "\n" + source
        for needle in forbidden:
            assert needle not in joined, f"{file_path} contains {needle}"


def test_materializer_uses_group_by_and_conflict_do_nothing():
    source = (ROOT / "app" / "workers" / "tasks" / "trace_eval_tasks.py").read_text()
    query = (ROOT / "app" / "services" / "trace_evaluations" / "source_query.py").read_text()
    assert "GROUP BY trace_uuid" in query
    assert "on_conflict_do_nothing" in source
    assert "CHUNK_SIZE" in source


def test_fair_dispatch_batch_size_default():
    from app.config import settings

    assert int(settings.TRACE_EVAL_FAIR_DISPATCH_BATCH_SIZE) == 75


def test_retry_and_cancel_use_bulk_updates():
    retry_src = (ROOT / "app" / "services" / "trace_evaluations" / "retry.py").read_text()
    cancel_src = (ROOT / "app" / "services" / "trace_evaluations" / "cancel.py").read_text()
    scoring_src = (ROOT / "app" / "services" / "trace_evaluations" / "scoring.py").read_text()
    worker_src = (ROOT / "app" / "workers" / "tasks" / "trace_eval_tasks.py").read_text()
    assert "query.update(" in retry_src
    assert "synchronize_session=False" in retry_src
    assert ".all()" not in retry_src
    assert "revoke_celery_tasks" in cancel_src
    assert "synchronize_session=False" in cancel_src
    assert "llm_usage_context" in scoring_src
    assert "usage_context_for_trace_evaluation" in scoring_src
    assert "run.status == \"cancelled\"" in worker_src
    closed_src = (ROOT / "app" / "services" / "trace_evaluations" / "closed.py").read_text()
    query_src = (ROOT / "app" / "services" / "trace_evaluations" / "source_query.py").read_text()
    live_src = (ROOT / "app" / "services" / "trace_evaluations" / "live_trigger.py").read_text()
    assert "closed" in closed_src and "finalized" in closed_src
    assert "anyLast(status) IN ('closed', 'finalized')" in query_src
    # ClickHouse treats a SELECT alias that matches a WHERE column as the
    # aggregate, which rejects live-trace listing with ILLEGAL_AGGREGATION.
    assert "anyLast(transport) AS transport" not in query_src
    assert "anyLast(call_short_id) AS call_short_id" not in query_src
    assert "anyLast(transport) AS trace_transport" in query_src
    assert "trace_is_closed" in worker_src
    assert "trace_is_closed" in live_src
    assert "Trace is still open" in worker_src
