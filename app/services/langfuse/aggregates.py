"""Trace-level cost, usage, and transcript rollups for imported Langfuse spans."""

from __future__ import annotations

import json
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

_USER_ROLES = {
    "user",
    "human",
    "caller",
    "customer",
    "client",
    "patient",
}
_AGENT_ROLES = {
    "assistant",
    "agent",
    "bot",
    "ai",
    "model",
    "system",
}
_TRANSCRIPT_TEXT_LIMIT = 4000


def _as_dict(value: Any) -> Dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str):
        parsed = _parse_maybe_json(value)
        return parsed if isinstance(parsed, dict) else {}
    return {}


def _parse_maybe_json(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    text = value.strip()
    if not text:
        return value
    if text[0] not in "{[\"":
        return value
    try:
        return json.loads(text)
    except (TypeError, ValueError, json.JSONDecodeError):
        return value


def _to_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None
    if amount != amount:  # NaN
        return None
    return amount


def _to_int(value: Any) -> int:
    amount = _to_float(value)
    if amount is None:
        return 0
    return int(amount)


def _span_attrs(span: Dict[str, Any]) -> Dict[str, Any]:
    attrs = span.get("attributes")
    return attrs if isinstance(attrs, dict) else {}


def span_observation_type(span: Dict[str, Any]) -> str:
    attrs = _span_attrs(span)
    return str(attrs.get("langfuse.observation_type") or span.get("kind") or "SPAN").upper()


def span_model(span: Dict[str, Any]) -> Optional[str]:
    attrs = _span_attrs(span)
    metadata = _as_dict(attrs.get("langfuse.metadata"))
    model = (
        attrs.get("gen_ai.request.model")
        or attrs.get("langfuse.observation.model.name")
        or metadata.get("attributes.langfuse.observation.model.name")
    )
    return str(model) if model else None


def span_cost_amount(span: Dict[str, Any]) -> Optional[float]:
    attrs = _span_attrs(span)
    metadata = _as_dict(attrs.get("langfuse.metadata"))
    cost = (
        _as_dict(attrs.get("langfuse.cost"))
        or _as_dict(_parse_maybe_json(attrs.get("langfuse.observation.cost_details")))
        or _as_dict(metadata.get("attributes.langfuse.observation.cost_details"))
    )
    total = cost.get("total") if cost else None
    if total is None:
        total = attrs.get("langfuse.total_cost")
    return _to_float(total)


def span_usage_tokens(span: Dict[str, Any]) -> Tuple[int, int]:
    attrs = _span_attrs(span)
    metadata = _as_dict(attrs.get("langfuse.metadata"))
    usage = (
        _as_dict(attrs.get("gen_ai.usage"))
        or _as_dict(_parse_maybe_json(attrs.get("langfuse.observation.usage_details")))
        or _as_dict(metadata.get("attributes.langfuse.observation.usage_details"))
    )
    input_tokens = (
        usage.get("input")
        if usage
        else None
    )
    if input_tokens is None and usage:
        input_tokens = usage.get("input_tokens") or usage.get("promptTokens")
    if input_tokens is None:
        input_tokens = attrs.get("gen_ai.usage.input_tokens")
    output_tokens = usage.get("output") if usage else None
    if output_tokens is None and usage:
        output_tokens = usage.get("output_tokens") or usage.get("completionTokens")
    if output_tokens is None:
        output_tokens = attrs.get("gen_ai.usage.output_tokens")
    return _to_int(input_tokens), _to_int(output_tokens)


def _children_by_parent(spans: Iterable[Dict[str, Any]]) -> Dict[str, List[str]]:
    children: Dict[str, List[str]] = {}
    ids = {str(span.get("span_id") or "") for span in spans}
    for span in spans:
        span_id = str(span.get("span_id") or "")
        parent = span.get("parent_span_id")
        if not span_id or not parent:
            continue
        parent_id = str(parent)
        if parent_id not in ids:
            continue
        children.setdefault(parent_id, []).append(span_id)
    return children


def _descendant_ids(span_id: str, children: Dict[str, List[str]]) -> Set[str]:
    found: Set[str] = set()
    stack = list(children.get(span_id) or [])
    while stack:
        current = stack.pop()
        if current in found:
            continue
        found.add(current)
        stack.extend(children.get(current) or [])
    return found


def _counted_span_ids(
    spans: List[Dict[str, Any]],
    *,
    has_value,
) -> Set[str]:
    by_id = {str(span.get("span_id") or ""): span for span in spans if span.get("span_id")}
    children = _children_by_parent(spans)
    valued = {span_id for span_id, span in by_id.items() if has_value(span)}
    counted: Set[str] = set()
    for span_id in valued:
        descendants = _descendant_ids(span_id, children)
        if any(child_id in valued for child_id in descendants):
            continue
        counted.add(span_id)
    return counted


def aggregate_cost_and_usage(spans: List[Dict[str, Any]]) -> Dict[str, Any]:
    cost_ids = _counted_span_ids(spans, has_value=lambda span: span_cost_amount(span) is not None)
    usage_ids = _counted_span_ids(
        spans,
        has_value=lambda span: any(span_usage_tokens(span)),
    )
    by_id = {str(span.get("span_id") or ""): span for span in spans if span.get("span_id")}

    total_cost = 0.0
    cost_by_model: Dict[str, float] = {}
    cost_by_type: Dict[str, float] = {}
    observations: List[Dict[str, Any]] = []
    for span_id in cost_ids:
        span = by_id[span_id]
        amount = span_cost_amount(span) or 0.0
        total_cost += amount
        model = span_model(span) or "Unknown"
        obs_type = span_observation_type(span)
        cost_by_model[model] = cost_by_model.get(model, 0.0) + amount
        cost_by_type[obs_type] = cost_by_type.get(obs_type, 0.0) + amount
        observations.append(
            {
                "span_id": span_id,
                "name": span.get("name") or span_id,
                "type": obs_type,
                "model": span_model(span),
                "cost": amount,
            }
        )
    observations.sort(key=lambda row: float(row.get("cost") or 0), reverse=True)

    input_tokens = 0
    output_tokens = 0
    for span_id in usage_ids:
        span_in, span_out = span_usage_tokens(by_id[span_id])
        input_tokens += span_in
        output_tokens += span_out

    return {
        "total_cost": round(total_cost, 10) if cost_ids else None,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cost_by_model": cost_by_model,
        "cost_by_type": cost_by_type,
        "observations": observations,
    }


def _clip_text(value: str) -> str:
    text = value.strip()
    if len(text) <= _TRANSCRIPT_TEXT_LIMIT:
        return text
    return text[:_TRANSCRIPT_TEXT_LIMIT] + "…"


def _content_text(value: Any) -> str:
    parsed = _parse_maybe_json(value)
    if parsed is None:
        return ""
    if isinstance(parsed, str):
        return parsed.strip()
    if isinstance(parsed, (int, float, bool)):
        return str(parsed)
    if isinstance(parsed, list):
        parts = [_content_text(item) for item in parsed]
        return "\n".join(part for part in parts if part)
    if isinstance(parsed, dict):
        for key in ("content", "text", "message", "output", "input"):
            if parsed.get(key) not in (None, ""):
                return _content_text(parsed.get(key))
        try:
            return json.dumps(parsed, default=str)
        except TypeError:
            return str(parsed)
    return str(parsed).strip()


def _normalize_role(raw: Any) -> Optional[str]:
    role = str(raw or "").strip().lower()
    if not role:
        return None
    if role in _USER_ROLES:
        return "user"
    if role in _AGENT_ROLES:
        return "agent"
    return None


def extract_chat_messages(value: Any) -> Optional[List[Dict[str, str]]]:
    parsed = _parse_maybe_json(value)
    rows: Optional[List[Any]] = None
    if isinstance(parsed, list):
        rows = parsed
    elif isinstance(parsed, dict) and isinstance(parsed.get("messages"), list):
        rows = parsed.get("messages")
    if not rows:
        return None
    messages: List[Dict[str, str]] = []
    for item in rows:
        if not isinstance(item, dict):
            return None
        role = _normalize_role(item.get("role") or item.get("speaker"))
        content = item.get("content")
        if content is None:
            content = item.get("text") if item.get("text") is not None else item.get("message")
        if role is None or content is None:
            return None
        text = _content_text(content)
        if not text:
            continue
        messages.append({"role": role, "content": text})
    return messages or None


def _looks_like_conversation(value: Any) -> bool:
    return extract_chat_messages(value) is not None


def _trace_start_ns(spans: List[Dict[str, Any]]) -> int:
    starts = [int(span.get("start_time_unix_nano") or 0) for span in spans]
    starts = [value for value in starts if value]
    return min(starts) if starts else 0


def _offset_ms(span: Dict[str, Any], trace_start_ns: int) -> int:
    start = int(span.get("start_time_unix_nano") or 0)
    if not start or not trace_start_ns or start < trace_start_ns:
        return 0
    return int((start - trace_start_ns) / 1_000_000)


def _append_turn(
    turns: List[Dict[str, Any]],
    *,
    role: str,
    text: str,
    span: Dict[str, Any],
    trace_start_ns: int,
    tool_name: Optional[str] = None,
) -> None:
    cleaned = _clip_text(text)
    if not cleaned:
        return
    if turns:
        last = turns[-1]
        if (
            last.get("role") == role
            and last.get("text") == cleaned
            and last.get("tool_name") == tool_name
        ):
            return
    turn: Dict[str, Any] = {
        "role": role,
        "text": cleaned,
        "offset_ms": _offset_ms(span, trace_start_ns),
        "span_id": span.get("span_id"),
    }
    if tool_name:
        turn["tool_name"] = tool_name
    turns.append(turn)


def _extend_from_messages(
    turns: List[Dict[str, Any]],
    messages: List[Dict[str, str]],
    span: Dict[str, Any],
    trace_start_ns: int,
) -> None:
    existing = [(turn.get("role"), turn.get("text")) for turn in turns if turn.get("role") in {"user", "agent"}]
    incoming = [(message["role"], _clip_text(message["content"])) for message in messages]
    prefix = 0
    while prefix < len(existing) and prefix < len(incoming) and existing[prefix] == incoming[prefix]:
        prefix += 1
    for role, text in incoming[prefix:]:
        _append_turn(turns, role=role, text=text, span=span, trace_start_ns=trace_start_ns)


def _root_span(spans: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not spans:
        return None
    ids = {str(span.get("span_id") or "") for span in spans}
    for span in spans:
        if span.get("is_root"):
            return span
        parent = span.get("parent_span_id")
        if not parent or str(parent) not in ids:
            return span
    return spans[0]


def reconstruct_transcript(spans: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    ordered = sorted(spans, key=lambda span: int(span.get("start_time_unix_nano") or 0))
    trace_start_ns = _trace_start_ns(ordered)
    turns: List[Dict[str, Any]] = []

    for span in ordered:
        obs_type = span_observation_type(span)
        attrs = _span_attrs(span)
        if obs_type == "TOOL":
            tool_name = str(span.get("name") or "tool")
            detail = _content_text(attrs.get("output") or attrs.get("input") or tool_name)
            _append_turn(
                turns,
                role="tool",
                text=detail or tool_name,
                span=span,
                trace_start_ns=trace_start_ns,
                tool_name=tool_name,
            )
            continue
        if obs_type not in {"GENERATION", "AGENT", "CHAIN"} and attrs.get("gen_ai.operation.name") != "chat":
            continue
        messages = extract_chat_messages(attrs.get("input"))
        if messages:
            _extend_from_messages(turns, messages, span, trace_start_ns)
        else:
            input_text = _content_text(attrs.get("input"))
            if input_text and not _looks_like_conversation(attrs.get("input")):
                last_user = next((turn for turn in reversed(turns) if turn.get("role") == "user"), None)
                if not last_user or last_user.get("text") != _clip_text(input_text):
                    _append_turn(
                        turns,
                        role="user",
                        text=input_text,
                        span=span,
                        trace_start_ns=trace_start_ns,
                    )
        output_messages = extract_chat_messages(attrs.get("output"))
        if output_messages:
            _extend_from_messages(turns, output_messages, span, trace_start_ns)
        else:
            output_text = _content_text(attrs.get("output"))
            if output_text:
                _append_turn(
                    turns,
                    role="agent",
                    text=output_text,
                    span=span,
                    trace_start_ns=trace_start_ns,
                )

    if any(turn.get("role") in {"user", "agent"} for turn in turns):
        return turns

    root = _root_span(ordered)
    if root is None:
        return []
    attrs = _span_attrs(root)
    fallback: List[Dict[str, Any]] = []
    for field, default_role in (("input", "user"), ("output", "agent")):
        messages = extract_chat_messages(attrs.get(field))
        if messages:
            _extend_from_messages(fallback, messages, root, trace_start_ns)
            continue
        text = _content_text(attrs.get(field))
        if text:
            _append_turn(
                fallback,
                role=default_role,
                text=text,
                span=root,
                trace_start_ns=trace_start_ns,
            )
    return fallback


def aggregate_trace_detail(spans: List[Dict[str, Any]]) -> Dict[str, Any]:
    cost = aggregate_cost_and_usage(spans)
    transcript = reconstruct_transcript(spans)
    return {
        "total_cost": cost.get("total_cost"),
        "input_tokens": cost.get("input_tokens") or 0,
        "output_tokens": cost.get("output_tokens") or 0,
        "cost_by_model": cost.get("cost_by_model") or {},
        "cost_by_type": cost.get("cost_by_type") or {},
        "cost_observations": cost.get("observations") or [],
        "transcript": transcript,
    }


def cost_payload(aggregates: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "total": aggregates.get("total_cost"),
        "input_tokens": aggregates.get("input_tokens") or 0,
        "output_tokens": aggregates.get("output_tokens") or 0,
        "by_model": aggregates.get("cost_by_model") or {},
        "by_type": aggregates.get("cost_by_type") or {},
        "observations": aggregates.get("cost_observations") or [],
    }
