"""Usage UI/API helpers for sync vs provider batch inference."""

from __future__ import annotations

from typing import Optional

from sqlalchemy import case, or_
from sqlalchemy.orm import Query

from app.models.database import LLMUsageDaily

InferenceMode = str  # sync | batch | openrouter_batch

_BILLING_TIER_BATCH = "batch"
_BILLING_TIER_OPENROUTER = "openrouter_batch"
_ANY_BATCH = (_BILLING_TIER_BATCH, _BILLING_TIER_OPENROUTER)


def context_billing_tier_expr():
    return LLMUsageDaily.context["billing_tier"].astext


def inference_mode_bucket_expr():
    """Map JSONB billing_tier to a stable bucket for GROUP BY and API rows."""
    tier = context_billing_tier_expr()
    return case(
        (tier == _BILLING_TIER_BATCH, _BILLING_TIER_BATCH),
        (tier == _BILLING_TIER_OPENROUTER, _BILLING_TIER_OPENROUTER),
        else_="sync",
    )


def should_split_inference_rows(*, group_by: str, model_filter: Optional[str]) -> bool:
    return group_by == "model" or (group_by == "usage_kind" and bool(model_filter))


def resolve_inference_filter(
    inference_mode: Optional[str],
    billing_tier: Optional[str],
) -> Optional[str]:
    """Normalize query params to an internal filter key."""
    if inference_mode:
        raw = inference_mode.strip().lower()
        if raw in ("sync", "batch", "openrouter_batch", "batch_any"):
            return raw
    if billing_tier == "sync":
        return "sync"
    if billing_tier == "batch":
        return "batch"
    return None


def apply_inference_mode_filter(query: Query, filt: Optional[str]) -> Query:
    if not filt:
        return query
    tier = context_billing_tier_expr()
    if filt == "sync":
        return query.filter(or_(tier.is_(None), ~tier.in_(_ANY_BATCH)))
    if filt == "batch_any":
        return query.filter(tier.in_(_ANY_BATCH))
    if filt == "batch":
        return query.filter(tier == _BILLING_TIER_BATCH)
    if filt == "openrouter_batch":
        return query.filter(tier == _BILLING_TIER_OPENROUTER)
    return query


def inference_mode_for_evaluation_usage(
    *,
    has_openrouter_batch: bool,
    has_litellm_batch: bool,
    eval_inference_mode: Optional[str],
) -> InferenceMode:
    if has_openrouter_batch:
        return "openrouter_batch"
    if has_litellm_batch:
        return "batch"
    if (eval_inference_mode or "").strip().lower() == "batch":
        return "batch"
    return "sync"