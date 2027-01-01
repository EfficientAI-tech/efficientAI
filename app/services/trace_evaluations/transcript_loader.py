"""Load reconstructed transcripts from Langfuse, OTLP, and webhook traces."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.database import CallRecording
from app.services.langfuse.aggregates import reconstruct_transcript
from app.services.langfuse.store import _get_imported_observations, _get_imported_trace_record

MAX_TRANSCRIPT_CHARS = 120_000
TOOL_TURN_CHARS = 800
OMIT_MARKER = "[... middle turns omitted for context limit ...]"


@dataclass
class TranscriptResult:
    text: str
    empty: bool
    modality: Optional[str] = None
    external_ref: Optional[str] = None


def _clip(text: str, limit: int) -> str:
    value = (text or "").strip()
    if len(value) <= limit:
        return value
    return value[: max(0, limit - 1)].rstrip() + "…"


def _role_label(role: str, tool_name: Optional[str] = None) -> str:
    normalized = (role or "").strip().lower()
    if normalized in {"user", "human", "customer"}:
        return "User"
    if normalized in {"tool", "function"}:
        return f"Tool ({tool_name})" if tool_name else "Tool"
    return "Agent"


def format_turns(turns: List[Dict[str, Any]]) -> str:
    lines: List[str] = []
    for turn in turns:
        role = str(turn.get("role") or "")
        tool_name = turn.get("tool_name")
        text = str(turn.get("text") or turn.get("content") or "").strip()
        if not text:
            user_text = str(turn.get("user_text") or "").strip()
            assistant_text = str(turn.get("assistant_text") or "").strip()
            transcript = str(turn.get("transcript") or "").strip()
            if user_text:
                lines.append(f"[User]: {user_text}")
            if assistant_text:
                lines.append(f"[Agent]: {assistant_text}")
            if transcript and not user_text and not assistant_text:
                lines.append(transcript)
            continue
        if role.lower() in {"tool", "function"}:
            text = _clip(text, TOOL_TURN_CHARS)
        lines.append(f"[{_role_label(role, tool_name)}]: {text}")
    return "\n".join(lines).strip()


def clip_transcript(text: str, *, max_chars: int = MAX_TRANSCRIPT_CHARS) -> str:
    value = (text or "").strip()
    if len(value) <= max_chars:
        return value
    lines = value.splitlines()
    if len(lines) <= 4:
        return value[:max_chars]
    head: List[str] = []
    tail: List[str] = []
    budget = max_chars - len(OMIT_MARKER) - 2
    half = max(1, budget // 2)
    used = 0
    for line in lines:
        extra = len(line) + 1
        if used + extra > half:
            break
        head.append(line)
        used += extra
    used = 0
    for line in reversed(lines):
        extra = len(line) + 1
        if used + extra > half:
            break
        tail.append(line)
        used += extra
    tail.reverse()
    if not head or not tail:
        return value[:max_chars]
    return "\n".join([*head, OMIT_MARKER, *tail])


def _has_dialogue(text: str) -> bool:
    lowered = text.lower()
    return "[user]:" in lowered or "[agent]:" in lowered


def _result_from_text(
    text: str,
    *,
    modality: Optional[str] = None,
    external_ref: Optional[str] = None,
) -> TranscriptResult:
    clipped = clip_transcript(text)
    empty = not _has_dialogue(clipped)
    return TranscriptResult(
        text=clipped,
        empty=empty,
        modality=modality,
        external_ref=external_ref,
    )


def load_langfuse_transcript(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    trace_id: UUID,
) -> TranscriptResult:
    trace = _get_imported_trace_record(
        organization_id=organization_id,
        workspace_id=workspace_id,
        trace_id=trace_id,
    )
    spans = _get_imported_observations(workspace_id=workspace_id, trace_id=trace_id)
    turns = reconstruct_transcript(spans) if spans else []
    if not turns and trace is not None:
        aggregates = trace.component_aggregates or {}
        fallback = aggregates.get("transcript") if isinstance(aggregates, dict) else None
        if isinstance(fallback, list):
            turns = fallback
    text = format_turns(turns)
    return _result_from_text(
        text,
        modality="chat",
        external_ref=getattr(trace, "external_trace_id", None) if trace else None,
    )


def _otlp_modality(trace) -> Optional[str]:
    transport = str(getattr(trace, "transport", "") or "").lower()
    if transport in {"websocket", "chat"}:
        return "chat"
    if transport in {"phone", "webrtc", "sip", "voice"}:
        return "voice"
    aggregates = getattr(trace, "component_aggregates", None) or {}
    if isinstance(aggregates, dict):
        modality = aggregates.get("session_modality") or aggregates.get("modality")
        if modality in {"voice", "chat"}:
            return str(modality)
    return "voice" if transport else None


def load_otlp_transcript(*, workspace_id: UUID, trace_id: UUID) -> TranscriptResult:
    from app.services.synthetic_traces.ch_trace_ops import _derive_turns_for_trace
    from app.services.synthetic_traces.clickhouse_store import get_observations, get_trace_by_uuid

    trace = get_trace_by_uuid(trace_id)
    if trace is None or trace.workspace_id != workspace_id:
        return TranscriptResult(text="", empty=True)
    turns = list(trace.turns or [])
    if (not turns or getattr(trace, "derive_pending", False)) and trace.id:
        spans = get_observations(trace.id, workspace_id=workspace_id)
        turns = _derive_turns_for_trace(trace, spans)
    text = format_turns(turns)
    return _result_from_text(
        text,
        modality=_otlp_modality(trace),
        external_ref=trace.call_short_id or trace.external_trace_id,
    )


def _messages_from_call(recording: CallRecording) -> List[Dict[str, Any]]:
    call_data = recording.call_data if isinstance(recording.call_data, dict) else {}
    messages = call_data.get("messages")
    if isinstance(messages, list) and messages:
        return messages
    live_transcript = call_data.get("live_transcript")
    if isinstance(live_transcript, list) and live_transcript:
        from app.services.telephony.call_recording_lifecycle import live_transcript_to_messages

        converted = live_transcript_to_messages(live_transcript)
        if isinstance(converted, list):
            return converted
    return []


def load_webhook_transcript(db: Session, *, recording_id: UUID) -> TranscriptResult:
    recording = db.query(CallRecording).filter(CallRecording.id == recording_id).first()
    if recording is None:
        return TranscriptResult(text="", empty=True)
    turns: List[Dict[str, Any]] = []
    for message in _messages_from_call(recording):
        if not isinstance(message, dict):
            continue
        role = str(message.get("role") or message.get("speaker") or "agent")
        text = str(message.get("content") or message.get("text") or message.get("message") or "")
        if text.strip():
            turns.append({"role": role, "text": text})
    return _result_from_text(
        format_turns(turns),
        modality="voice",
        external_ref=recording.call_short_id,
    )


def _normalize_turns(turns: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    normalized: List[Dict[str, Any]] = []
    for turn in turns:
        if not isinstance(turn, dict):
            continue
        role = str(turn.get("role") or "").strip().lower() or "agent"
        text = str(turn.get("text") or turn.get("content") or "").strip()
        if not text:
            user_text = str(turn.get("user_text") or "").strip()
            assistant_text = str(turn.get("assistant_text") or "").strip()
            transcript = str(turn.get("transcript") or "").strip()
            if user_text:
                normalized.append({"role": "user", "text": user_text, "offset_ms": turn.get("offset_ms")})
            if assistant_text:
                normalized.append({"role": "agent", "text": assistant_text, "offset_ms": turn.get("offset_ms")})
            if transcript and not user_text and not assistant_text:
                normalized.append({"role": role, "text": transcript, "offset_ms": turn.get("offset_ms")})
            continue
        payload = {
            "role": "tool" if role in {"tool", "function"} else ("user" if role in {"user", "human", "customer"} else "agent"),
            "text": text,
            "offset_ms": turn.get("offset_ms"),
            "span_id": turn.get("span_id"),
            "tool_name": turn.get("tool_name"),
        }
        normalized.append(payload)
    return normalized


def load_langfuse_turns(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    trace_id: UUID,
) -> List[Dict[str, Any]]:
    trace = _get_imported_trace_record(
        organization_id=organization_id,
        workspace_id=workspace_id,
        trace_id=trace_id,
    )
    spans = _get_imported_observations(workspace_id=workspace_id, trace_id=trace_id)
    turns = reconstruct_transcript(spans) if spans else []
    if not turns and trace is not None:
        aggregates = trace.component_aggregates or {}
        fallback = aggregates.get("transcript") if isinstance(aggregates, dict) else None
        if isinstance(fallback, list):
            turns = fallback
    return _normalize_turns(turns)


def load_otlp_turns(*, workspace_id: UUID, trace_id: UUID) -> List[Dict[str, Any]]:
    from app.services.synthetic_traces.ch_trace_ops import _derive_turns_for_trace
    from app.services.synthetic_traces.clickhouse_store import get_observations, get_trace_by_uuid

    trace = get_trace_by_uuid(trace_id)
    if trace is None or trace.workspace_id != workspace_id:
        return []
    turns = list(trace.turns or [])
    if (not turns or getattr(trace, "derive_pending", False)) and trace.id:
        spans = get_observations(trace.id, workspace_id=workspace_id)
        turns = _derive_turns_for_trace(trace, spans)
    return _normalize_turns(turns)


def load_webhook_turns(db: Session, *, recording_id: UUID) -> List[Dict[str, Any]]:
    recording = db.query(CallRecording).filter(CallRecording.id == recording_id).first()
    if recording is None:
        return []
    turns: List[Dict[str, Any]] = []
    for message in _messages_from_call(recording):
        if not isinstance(message, dict):
            continue
        role = str(message.get("role") or message.get("speaker") or "agent")
        text = str(message.get("content") or message.get("text") or message.get("message") or "")
        if text.strip():
            turns.append({"role": role, "text": text})
    return _normalize_turns(turns)


def load_trace_turns(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    trace_source: str,
    trace_id: UUID,
) -> List[Dict[str, Any]]:
    if trace_source == "langfuse":
        return load_langfuse_turns(
            organization_id=organization_id,
            workspace_id=workspace_id,
            trace_id=trace_id,
        )
    if trace_source == "otlp_trace":
        return load_otlp_turns(workspace_id=workspace_id, trace_id=trace_id)
    if trace_source == "webhook_call":
        return load_webhook_turns(db, recording_id=trace_id)
    return []


def load_trace_transcript(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    trace_source: str,
    trace_id: UUID,
) -> TranscriptResult:
    if trace_source == "langfuse":
        return load_langfuse_transcript(
            organization_id=organization_id,
            workspace_id=workspace_id,
            trace_id=trace_id,
        )
    if trace_source == "otlp_trace":
        return load_otlp_transcript(workspace_id=workspace_id, trace_id=trace_id)
    if trace_source == "webhook_call":
        return load_webhook_transcript(db, recording_id=trace_id)
    return TranscriptResult(text="", empty=True)
