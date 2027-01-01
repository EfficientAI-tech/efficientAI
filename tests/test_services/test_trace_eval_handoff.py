"""Langfuse completion handoff and live auto-eval idempotency helpers."""

from types import SimpleNamespace
from unittest.mock import MagicMock
from uuid import uuid4

from app.services.trace_evaluations.live_trigger import maybe_schedule_closed_trace
from app.services.trace_evaluations.run_create import create_and_enqueue_langfuse_evaluation


def test_handoff_skips_when_eval_disabled():
    job = SimpleNamespace(eval_config={"enabled": False})
    assert create_and_enqueue_langfuse_evaluation(MagicMock(), job) is None


def test_recover_skips_incomplete_or_disabled_jobs():
    from app.services.trace_evaluations.run_create import recover_langfuse_evaluation_if_needed

    running = SimpleNamespace(status="running", eval_config={"enabled": True}, latest_evaluation_id=None)
    disabled = SimpleNamespace(status="completed", eval_config={"enabled": False}, latest_evaluation_id=None)
    assert recover_langfuse_evaluation_if_needed(MagicMock(), running) is None
    assert recover_langfuse_evaluation_if_needed(MagicMock(), disabled) is None


def test_live_schedule_skips_simulation_and_langfuse(monkeypatch):
    called = []
    monkeypatch.setattr(
        "app.services.trace_evaluations.live_trigger.schedule_live_trace_auto_eval",
        lambda **kwargs: called.append(kwargs),
    )
    maybe_schedule_closed_trace(
        SimpleNamespace(
            evaluator_result_id=uuid4(),
            source="live",
            transport="phone",
            status="closed",
            organization_id=uuid4(),
            workspace_id=uuid4(),
            id=uuid4(),
            component_aggregates={},
        )
    )
    maybe_schedule_closed_trace(
        SimpleNamespace(
            evaluator_result_id=None,
            source="langfuse",
            transport="custom",
            status="closed",
            organization_id=uuid4(),
            workspace_id=uuid4(),
            id=uuid4(),
            component_aggregates={},
        )
    )
    assert called == []


def test_live_schedule_enqueues_closed_platform_trace(monkeypatch):
    called = []
    monkeypatch.setattr(
        "app.services.trace_evaluations.live_trigger.schedule_live_trace_auto_eval",
        lambda **kwargs: called.append(kwargs),
    )
    trace_id = uuid4()
    maybe_schedule_closed_trace(
        SimpleNamespace(
            evaluator_result_id=None,
            source="live",
            transport="phone",
            status="closed",
            organization_id=uuid4(),
            workspace_id=uuid4(),
            id=trace_id,
            component_aggregates={},
        )
    )
    assert len(called) == 1
    assert called[0]["trace_id"] == trace_id
    assert called[0]["trace_source"] == "otlp_trace"
