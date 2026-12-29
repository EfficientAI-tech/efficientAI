"""Map Langfuse observation rows onto EfficientAI ClickHouse traces."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple
from uuid import UUID, uuid5

from app.services.langfuse.aggregates import aggregate_trace_detail
from app.services.langfuse.constants import (
    IO_INLINE_LIMIT_BYTES,
    LANGFUSE_SOURCE,
    TRACE_UUID_NAMESPACE,
)
from app.services.synthetic_traces.clickhouse_store import TraceRecord


def langfuse_trace_uuid(project_id: str, trace_id: str) -> UUID:
    return uuid5(TRACE_UUID_NAMESPACE, f"{project_id}:{trace_id}")


def _parse_dt(value: Any) -> Optional[datetime]:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    text = str(value).replace("Z", "+00:00")
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _unix_nano(value: Any) -> int:
    parsed = _parse_dt(value)
    if parsed is None:
        return 0
    return int(parsed.timestamp() * 1_000_000_000)


def _as_text(value: Any) -> Optional[str]:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    try:
        return json.dumps(value, default=str)
    except TypeError:
        return str(value)


def _cap_io(value: Any) -> Tuple[Optional[str], bool]:
    text = _as_text(value)
    if text is None:
        return None, False
    encoded = text.encode("utf-8")
    if len(encoded) <= IO_INLINE_LIMIT_BYTES:
        return text, False
    clipped = encoded[:IO_INLINE_LIMIT_BYTES].decode("utf-8", errors="ignore")
    return clipped, True


def _observation_id(row: Dict[str, Any]) -> str:
    return str(row.get("id") or row.get("observationId") or row.get("observation_id") or "")


def _trace_id(row: Dict[str, Any]) -> str:
    return str(row.get("traceId") or row.get("trace_id") or "")


def _first(row: Dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if row.get(key) not in (None, ""):
            return row.get(key)
    return None


def map_observation_to_span(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    span_id = _observation_id(row)
    trace_id = _trace_id(row)
    if not span_id or not trace_id:
        return None

    obs_type = str(row.get("type") or "SPAN")
    model = _first(row, "model", "providedModelName", "provided_model_name")
    input_text, input_truncated = _cap_io(row.get("input"))
    output_text, output_truncated = _cap_io(row.get("output"))
    usage = _first(row, "usageDetails", "usage_details", "usage") or {}
    if not isinstance(usage, dict):
        usage = {}
    cost = _first(row, "costDetails", "cost_details") or {}
    if not isinstance(cost, dict):
        cost = {}
    metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    trace_name = _first(row, "traceName", "trace_name")

    attributes: Dict[str, Any] = {
        "langfuse.trace_id": trace_id,
        "langfuse.observation_id": span_id,
        "langfuse.observation_type": obs_type,
        "langfuse.trace.name": trace_name,
        "langfuse.session_id": _first(row, "sessionId", "session_id"),
        "langfuse.user_id": _first(row, "userId", "user_id"),
        "langfuse.tags": row.get("tags") or row.get("traceTags"),
        "langfuse.release": row.get("release"),
        "langfuse.version": row.get("version"),
        "langfuse.prompt_name": _first(row, "promptName", "prompt_name"),
        "langfuse.prompt_version": _first(row, "promptVersion", "prompt_version"),
        "langfuse.environment": row.get("environment"),
        "langfuse.metadata": metadata or row.get("metadata"),
        "gen_ai.operation.name": "chat" if obs_type == "GENERATION" else obs_type.lower(),
    }
    if model:
        attributes["gen_ai.request.model"] = model
    provider = metadata.get("provider") or metadata.get("ls_provider")
    if provider:
        attributes["gen_ai.provider.name"] = provider
    if usage:
        attributes["gen_ai.usage"] = usage
        if usage.get("input") is not None:
            attributes["gen_ai.usage.input_tokens"] = usage.get("input")
        if usage.get("output") is not None:
            attributes["gen_ai.usage.output_tokens"] = usage.get("output")
    if cost:
        attributes["langfuse.cost"] = cost
    total_cost = _first(row, "totalCost", "total_cost")
    if total_cost is not None:
        attributes["langfuse.total_cost"] = total_cost
    if input_text is not None:
        attributes["input"] = input_text
        if input_truncated:
            attributes["langfuse.input_truncated"] = True
    if output_text is not None:
        attributes["output"] = output_text
        if output_truncated:
            attributes["langfuse.output_truncated"] = True

    level = str(row.get("level") or "").upper()
    status_code = "ERROR" if level == "ERROR" else "OK"
    parent = _first(row, "parentObservationId", "parent_observation_id")
    start = _first(row, "startTime", "start_time")
    end = _first(row, "endTime", "end_time") or start
    is_root = bool(_first(row, "isRootObservation", "is_root_observation")) or not parent

    return {
        "trace_id": trace_id,
        "span_id": span_id,
        "parent_span_id": str(parent) if parent else None,
        "name": str(row.get("name") or obs_type),
        "kind": obs_type,
        "start_time_unix_nano": _unix_nano(start),
        "end_time_unix_nano": _unix_nano(end),
        "attributes": {k: v for k, v in attributes.items() if v is not None},
        "events": [],
        "status": {
            "code": status_code,
            "message": _first(row, "statusMessage", "status_message"),
        },
        "received_at": _parse_dt(start) or datetime.now(timezone.utc),
        "environment": row.get("environment") or "default",
        "is_root": is_root,
    }


def _trace_summary(root: Dict[str, Any], spans: List[Dict[str, Any]]) -> Dict[str, Any]:
    attrs = root.get("attributes") if isinstance(root.get("attributes"), dict) else {}
    metadata = attrs.get("langfuse.metadata") if isinstance(attrs.get("langfuse.metadata"), dict) else {}
    name = (
        attrs.get("langfuse.trace.name")
        or metadata.get("attributes.langfuse.trace.name")
        or root.get("name")
    )
    tags = attrs.get("langfuse.tags") or metadata.get("attributes.langfuse.trace.tags") or []
    if isinstance(tags, str):
        tags = [tags]
    models = []
    for span in spans:
        span_attrs = span.get("attributes") if isinstance(span.get("attributes"), dict) else {}
        model = span_attrs.get("gen_ai.request.model")
        if model and model not in models:
            models.append(model)
    summary = {
        "trace_name": name,
        "user_id": attrs.get("langfuse.user_id") or metadata.get("attributes.langfuse.user.id"),
        "session_id": attrs.get("langfuse.session_id") or metadata.get("attributes.langfuse.session.id"),
        "tags": tags,
        "models": models,
        "root_input": attrs.get("input"),
        "root_output": attrs.get("output"),
    }
    summary.update(aggregate_trace_detail(spans))
    return summary


def group_mapped_observations(
    rows: Iterable[Dict[str, Any]],
    *,
    project_id: str,
    organization_id: UUID,
    workspace_id: UUID,
    import_job_id: Optional[str] = None,
) -> Tuple[List[TraceRecord], List[Dict[str, Any]]]:
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    spans: List[Dict[str, Any]] = []
    for row in rows:
        mapped = map_observation_to_span(row)
        if mapped is None:
            continue
        grouped.setdefault(mapped["trace_id"], []).append(mapped)
        spans.append(mapped)

    headers: List[TraceRecord] = []
    for trace_id, trace_spans in grouped.items():
        starts = [span["start_time_unix_nano"] for span in trace_spans if span["start_time_unix_nano"]]
        ends = [span["end_time_unix_nano"] for span in trace_spans if span["end_time_unix_nano"]]
        started = (
            datetime.fromtimestamp(min(starts) / 1_000_000_000, tz=timezone.utc)
            if starts
            else datetime.now(timezone.utc)
        )
        ended = (
            datetime.fromtimestamp(max(ends) / 1_000_000_000, tz=timezone.utc)
            if ends
            else started
        )
        root = next((span for span in trace_spans if span.get("is_root")), trace_spans[0])
        headers.append(
            TraceRecord(
                id=langfuse_trace_uuid(project_id, trace_id),
                organization_id=organization_id,
                workspace_id=workspace_id,
                environment=str(root.get("environment") or "default"),
                provider_platform="langfuse",
                source=LANGFUSE_SOURCE,
                external_trace_id=trace_id,
                import_job_id=import_job_id,
                transport="custom",
                tier="component",
                status="closed",
                started_at=started,
                ended_at=ended,
                span_count=len(trace_spans),
                last_span_at=ended,
                turns=[],
                component_aggregates=_trace_summary(root, trace_spans),
            )
        )
        for span in trace_spans:
            span["trace_uuid"] = langfuse_trace_uuid(project_id, trace_id)
    return headers, spans
