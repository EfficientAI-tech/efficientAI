"""Metric and source validation for trace evaluations."""

from __future__ import annotations

from typing import Any, Iterable, List, Optional, Sequence
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.database import AIProvider, LangfuseImportJob, Metric
from app.services.evaluation.batch_schema import batch_block_reason

AUDIO_ONLY_NAMES = frozenset(
    {
        "Pitch Variance",
        "Jitter",
        "Shimmer",
        "HNR",
        "MOS Score",
        "Emotion Category",
        "Emotion Confidence",
        "Valence",
        "Arousal",
        "Speaker Consistency",
        "Prosody Score",
    }
)
AUDIO_ONLY_TAGS = frozenset({"voice_only", "audio", "praat", "utmos", "prosody"})
UNSUPPORTED_SCORING_METHODS = frozenset({"user_wer", "user_cer"})


class TraceEvalValidationError(ValueError):
    """Raised when a trace evaluation cannot be created."""


def is_audio_only_metric(metric: Metric) -> bool:
    name = str(getattr(metric, "name", "") or "")
    if name in AUDIO_ONLY_NAMES or name.strip().lower() in {item.lower() for item in AUDIO_ONLY_NAMES}:
        return True
    tags = getattr(metric, "tags", None) or []
    if any(str(tag).strip().lower() in AUDIO_ONLY_TAGS for tag in tags):
        return True
    origin = str(getattr(metric, "metric_origin", "") or "").lower()
    return origin in {"praat", "utmos", "audio", "prosody"}


def metric_rejection_reason(metric: Metric) -> Optional[str]:
    if not bool(getattr(metric, "enabled", True)):
        return f"Metric '{metric.name}' is disabled"
    lifecycle = str(getattr(metric, "lifecycle", "active") or "active").lower()
    if lifecycle == "draft":
        return f"Metric '{metric.name}' is still a draft"
    scoring = str(getattr(metric, "scoring_method", "llm") or "llm").lower()
    if scoring in UNSUPPORTED_SCORING_METHODS:
        return (
            f"Metric '{metric.name}' needs paired production and diarised transcripts, "
            "which traces do not have"
        )
    if bool(getattr(metric, "compare_transcripts", False)):
        return (
            f"Metric '{metric.name}' compares two transcripts, "
            "which traces do not have"
        )
    if is_audio_only_metric(metric):
        return f"Metric '{metric.name}' requires audio and cannot score a text transcript"
    return None


def load_selected_metrics(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    metric_ids: Sequence[str],
) -> List[Metric]:
    if not metric_ids:
        raise TraceEvalValidationError("Select at least one metric")
    parsed: List[UUID] = []
    for raw in metric_ids:
        try:
            parsed.append(UUID(str(raw)))
        except (TypeError, ValueError) as exc:
            raise TraceEvalValidationError(f"Invalid metric id: {raw}") from exc
    rows = (
        db.query(Metric)
        .filter(
            Metric.organization_id == organization_id,
            Metric.id.in_(parsed),
        )
        .all()
    )
    by_id = {row.id: row for row in rows}
    missing = [str(metric_id) for metric_id in parsed if metric_id not in by_id]
    if missing:
        raise TraceEvalValidationError("One or more selected metrics were not found")
    selected: List[Metric] = []
    for metric_id in parsed:
        metric = by_id[metric_id]
        if metric.workspace_id not in (None, workspace_id):
            raise TraceEvalValidationError(
                f"Metric '{metric.name}' is not available in this workspace"
            )
        reason = metric_rejection_reason(metric)
        if reason:
            raise TraceEvalValidationError(reason)
        selected.append(metric)
        if metric.parent_metric_id is None and metric.selection_mode:
            children = (
                db.query(Metric)
                .filter(
                    Metric.organization_id == organization_id,
                    Metric.parent_metric_id == metric.id,
                    Metric.enabled.is_(True),
                )
                .all()
            )
            for child in children:
                child_reason = metric_rejection_reason(child)
                if child_reason:
                    continue
                if child not in selected:
                    selected.append(child)
    return selected


def require_langfuse_include_io(job: LangfuseImportJob) -> None:
    if not bool(job.include_io):
        raise TraceEvalValidationError(
            "This Langfuse import was created without input and output bodies. "
            "Re-import with include_io enabled before evaluating traces."
        )


def validate_eval_config(config: Optional[dict[str, Any]]) -> dict[str, Any]:
    payload = dict(config or {})
    enabled = bool(payload.get("enabled"))
    inference_mode = str(payload.get("inference_mode") or "sync").strip().lower()
    if inference_mode not in {"sync", "batch"}:
        raise TraceEvalValidationError("inference_mode must be sync or batch")
    payload["enabled"] = enabled
    payload["inference_mode"] = inference_mode
    payload["selected_metric_ids"] = [
        str(item) for item in (payload.get("selected_metric_ids") or [])
    ]
    payload["discover_new_metrics"] = bool(payload.get("discover_new_metrics"))
    if enabled and not payload["selected_metric_ids"]:
        raise TraceEvalValidationError("Select at least one metric to evaluate traces")
    payload["llm_provider"] = str(payload.get("llm_provider") or "").strip() or None
    payload["llm_model"] = str(payload.get("llm_model") or "").strip() or None
    if enabled and not payload["llm_provider"]:
        raise TraceEvalValidationError("Select an evaluation LLM provider")
    if enabled and not (payload["llm_model"] or payload.get("llm_credential_id")):
        raise TraceEvalValidationError("Select an evaluation LLM model")
    if inference_mode == "batch":
        if not payload["llm_model"]:
            raise TraceEvalValidationError("Select an evaluation LLM model")
        reason = batch_block_reason(payload.get("llm_provider"), payload.get("llm_model"))
        if reason:
            raise TraceEvalValidationError(reason)
    return payload


def resolve_eval_judge(
    db: Session,
    *,
    organization_id: UUID,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Fill a gateway-pinned model from the selected credential. Never invent a default."""
    resolved = dict(payload)
    model = str(resolved.get("llm_model") or "").strip()
    if model:
        resolved["llm_model"] = model
        return resolved
    credential_id = resolved.get("llm_credential_id")
    if not credential_id:
        raise TraceEvalValidationError("Select an evaluation LLM model")
    try:
        parsed_id = credential_id if isinstance(credential_id, UUID) else UUID(str(credential_id))
    except (TypeError, ValueError) as exc:
        raise TraceEvalValidationError("Select an evaluation LLM model") from exc
    credential = (
        db.query(AIProvider)
        .filter(
            AIProvider.id == parsed_id,
            AIProvider.organization_id == organization_id,
            AIProvider.is_active.is_(True),
        )
        .first()
    )
    gateway_model = str(getattr(credential, "gateway_model", "") or "").strip() if credential else ""
    if not gateway_model:
        raise TraceEvalValidationError("Select an evaluation LLM model")
    resolved["llm_model"] = gateway_model
    if not resolved.get("llm_provider") and credential is not None:
        resolved["llm_provider"] = str(credential.provider or "").strip() or None
    return resolved


def sampling_includes(trace_id: UUID, sampling_rate: float) -> bool:
    rate = min(1.0, max(0.01, float(sampling_rate or 1.0)))
    if rate >= 1.0:
        return True
    bucket = abs(hash(str(trace_id))) % 10000
    return bucket < int(rate * 10000)


def filter_unsupported_metric_ids(
    metrics: Iterable[Metric],
) -> List[str]:
    return [str(metric.id) for metric in metrics if metric_rejection_reason(metric) is None]
