"""Usage attribution for Langfuse and live trace evaluations."""

from types import SimpleNamespace
from uuid import uuid4

from app.services.usage.bucket_context import build_bucket_context
from app.services.usage.context import LLMUsageProductSection
from app.services.usage.trace_eval_context import (
    TRACE_EVAL_GROUP_LANGFUSE,
    TRACE_EVAL_GROUP_LIVE,
    product_section_for_trace_eval_run,
    trace_eval_group_for_run,
    usage_context_for_trace_evaluation,
)
from app.services.usage.usage_labels import build_usage_resource_label, UsageNameResolver


def _run(**kwargs):
    defaults = {
        "id": uuid4(),
        "organization_id": uuid4(),
        "workspace_id": uuid4(),
        "source_type": "observability_window",
        "langfuse_import_job_id": None,
        "inference_mode": "sync",
        "name": "Window eval",
    }
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def test_langfuse_runs_bill_under_langfuse_traces():
    job_id = uuid4()
    run = _run(source_type="langfuse_import", langfuse_import_job_id=job_id)
    assert trace_eval_group_for_run(run) == TRACE_EVAL_GROUP_LANGFUSE
    assert product_section_for_trace_eval_run(run) == LLMUsageProductSection.LANGFUSE_TRACE_EVALUATIONS
    ctx = usage_context_for_trace_evaluation(run)
    assert ctx.product_section == LLMUsageProductSection.LANGFUSE_TRACE_EVALUATIONS
    assert ctx.resource_type == "trace_evaluation_run"
    assert ctx.resource_id == run.id
    assert ctx.extra["trace_eval_group"] == "langfuse"
    assert ctx.extra["langfuse_import_job_id"] == str(job_id)
    bucket = build_bucket_context(
        resource_id=ctx.resource_id,
        resource_type=ctx.resource_type,
        extra=ctx.extra,
    )
    assert bucket["trace_eval_group"] == "langfuse"
    assert "trace_evaluation_run_id" in bucket


def test_live_and_window_runs_bill_under_live_traces():
    for source_type in ("observability_window", "live_auto"):
        run = _run(source_type=source_type)
        assert trace_eval_group_for_run(run) == TRACE_EVAL_GROUP_LIVE
        ctx = usage_context_for_trace_evaluation(run)
        assert ctx.product_section == LLMUsageProductSection.LIVE_TRACE_EVALUATIONS
        assert ctx.extra["trace_eval_group"] == "live"


def test_batch_runs_stamp_batch_billing_tier():
    run = _run(inference_mode="batch")
    ctx = usage_context_for_trace_evaluation(run)
    assert ctx.extra["billing_tier"] == "batch"


def test_trace_eval_resource_label_includes_child_group():
    run_id = uuid4()
    resolver = UsageNameResolver.__new__(UsageNameResolver)
    resolver._trace_evaluation_runs = {run_id: "Langfuse evaluation-abcd1234"}
    label = build_usage_resource_label(
        {
            "resource_id": str(run_id),
            "resource_type": "trace_evaluation_run",
            "trace_eval_group": "langfuse",
        },
        "trace_evaluation_run",
        resolver,
    )
    assert label == "Langfuse traces / Langfuse evaluation-abcd1234"
