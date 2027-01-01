"""Usage context builders for Langfuse and live trace evaluations."""

from __future__ import annotations

from typing import Any, Optional

from app.services.usage.context import (
    LLMUsageContext,
    LLMUsageProductSection,
    USAGE_ROLE_JUDGE,
)

TRACE_EVAL_GROUP_LANGFUSE = "langfuse"
TRACE_EVAL_GROUP_LIVE = "live"


def trace_eval_group_for_run(run: Any) -> str:
    """Langfuse import runs bill as Langfuse traces; everything else is live traces."""
    source_type = str(getattr(run, "source_type", "") or "")
    if source_type == "langfuse_import" or getattr(run, "langfuse_import_job_id", None):
        return TRACE_EVAL_GROUP_LANGFUSE
    return TRACE_EVAL_GROUP_LIVE


def product_section_for_trace_eval_run(run: Any) -> LLMUsageProductSection:
    if trace_eval_group_for_run(run) == TRACE_EVAL_GROUP_LANGFUSE:
        return LLMUsageProductSection.LANGFUSE_TRACE_EVALUATIONS
    return LLMUsageProductSection.LIVE_TRACE_EVALUATIONS


def usage_context_for_trace_evaluation(
    run: Any,
    *,
    billing_tier: Optional[str] = None,
) -> LLMUsageContext:
    """Roll up judge spend for one trace evaluation run (not per trace)."""
    group = trace_eval_group_for_run(run)
    extra: dict[str, str] = {
        "trace_evaluation_run_id": str(run.id),
        "trace_eval_group": group,
        "source_type": str(getattr(run, "source_type", "") or ""),
        "usage_role": USAGE_ROLE_JUDGE,
    }
    job_id = getattr(run, "langfuse_import_job_id", None)
    if job_id:
        extra["langfuse_import_job_id"] = str(job_id)
    if billing_tier:
        extra["billing_tier"] = str(billing_tier)
    elif str(getattr(run, "inference_mode", "") or "") == "batch":
        extra["billing_tier"] = "batch"
    return LLMUsageContext(
        organization_id=run.organization_id,
        workspace_id=run.workspace_id,
        product_section=product_section_for_trace_eval_run(run),
        resource_id=run.id,
        resource_type="trace_evaluation_run",
        extra=extra,
    )
