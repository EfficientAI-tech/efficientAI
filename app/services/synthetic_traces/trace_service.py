"""Open, update, and finalize synthetic call traces."""

from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from loguru import logger
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from app.config import settings
from app.models.database import (
    Agent,
    CallRecording,
    EvaluatorResult,
    SyntheticCallTrace,
    SyntheticTraceOtelPayload,
    SyntheticTracePayload,
)
from app.models.synthetic_trace_schemas import VALID_TRACE_TRANSPORTS
from app.utils.call_recordings import generate_unique_call_short_id
from app.services.synthetic_traces.span_storage import (
    SPANS_STORAGE_BATCHES,
    SPANS_STORAGE_S3,
    collect_trace_ids,
    delete_trace_batches,
    load_trace_spans,
    delete_trace_s3_wal_batches,
    upload_trace_spans_to_s3,
)
from app.services.synthetic_traces import ch_trace_ops
from app.services.synthetic_traces.clickhouse_store import (
    delete_trace_record as ch_delete_trace_record,
    get_trace_by_call_short_id as ch_get_trace_by_call_short_id,
    get_trace_by_evaluator_result_id as ch_get_trace_by_evaluator_result_id,
    get_trace_by_id as ch_get_trace_by_id,
    list_traces as ch_list_traces,
)
from app.services.synthetic_traces.otlp_mapper import (
    annotate_spans_with_display_turn,
    compute_component_aggregates,
    compute_trace_latency_summary,
    derive_turns_from_spans,
    extract_correlation_ids,
    filter_spans_for_trace,
    group_spans_by_call_short_id,
    extract_pipeline_models,
    merge_tier1_and_otel_turns,
    spans_indicate_session_end,
)


OPEN_TRACE_IDLE_CLOSE_SECONDS = settings.TRACES_IDLE_CLOSE_SECONDS


def _pg_trace_table_available(db: Session) -> bool:
    from sqlalchemy import inspect

    return inspect(db.get_bind()).has_table("synthetic_call_traces")


def trace_storage_available(db: Session) -> bool:
    if ch_trace_ops.use_ch():
        return True
    return _pg_trace_table_available(db)


def _require_pg_trace_storage(db: Session) -> None:
    """Fail fast when migration 092 removed PG tables and ClickHouse is not configured."""
    if trace_storage_available(db):
        return
    raise RuntimeError(
        "Trace storage requires ClickHouse (configure clickhouse.url). "
        "Postgres trace tables are unavailable after migration 092."
    )


def _normalize_turn_row(turn: Dict[str, Any]) -> Dict[str, Any]:
    row = dict(turn)
    if row.get("talk_over") is None:
        row["talk_over"] = False
    if row.get("extra") is None:
        row["extra"] = {}
    return row


def _normalize_turn_rows(turns: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [_normalize_turn_row(t) for t in turns]


def resolve_trace_turns(
    trace: SyntheticCallTrace,
    payload: Optional[SyntheticTracePayload],
    otel_payload: Optional[SyntheticTraceOtelPayload],
    *,
    preloaded_spans: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Rebuild per-turn metrics from stored payload + OTLP spans."""
    if preloaded_spans is not None:
        raw_spans = preloaded_spans
    else:
        raw_spans = list(otel_payload.spans or []) if otel_payload else []
    scoped_spans = filter_spans_for_trace(raw_spans, call_short_id=trace.call_short_id)
    stored_turns = list(payload.turns or []) if payload else []

    tier1_turns: List[Dict[str, Any]] = []
    for turn in stored_turns:
        num = turn.get("turn_number")
        sut = turn.get("sut_response_latency_ms")
        if num is not None and sut is not None:
            tier1_turns.append(
                {
                    "turn_number": int(num),
                    "sut_response_latency_ms": float(sut),
                    "talk_over": bool(turn.get("talk_over") or False),
                    "extra": dict(turn.get("extra") or {}),
                }
            )

    otel_turns = derive_turns_from_spans(scoped_spans)
    if scoped_spans:
        turns = merge_tier1_and_otel_turns(tier1_turns, otel_turns)
    else:
        turns = stored_turns
    return _normalize_turn_rows(turns)


def enrich_trace_summaries(
    db: Session,
    traces: List[SyntheticCallTrace],
) -> List[Dict[str, Any]]:
    """Build list rows from header aggregates (Phase 2) with legacy fallback."""
    if not traces:
        return []

    trace_ids = [t.id for t in traces]
    legacy_ids = [
        t.id for t in traces if (t.spans_storage or "legacy_jsonb") == "legacy_jsonb"
    ]
    payload_by_trace: Dict[UUID, SyntheticTracePayload] = {}
    otel_by_trace: Dict[UUID, SyntheticTraceOtelPayload] = {}
    if legacy_ids:
        payloads = (
            db.query(SyntheticTracePayload)
            .filter(SyntheticTracePayload.synthetic_call_trace_id.in_(legacy_ids))
            .all()
        )
        otel_payloads = (
            db.query(SyntheticTraceOtelPayload)
            .filter(SyntheticTraceOtelPayload.synthetic_call_trace_id.in_(legacy_ids))
            .all()
        )
        payload_by_trace = {p.synthetic_call_trace_id: p for p in payloads}
        otel_by_trace = {p.synthetic_call_trace_id: p for p in otel_payloads}

    use_ch = ch_trace_ops.use_ch()
    items: List[Dict[str, Any]] = []
    for trace in traces:
        turn_count = int(trace.turn_count or 0)
        if use_ch and trace.status == "open":
            from app.services.synthetic_traces.clickhouse_store import get_live_turns

            live_turns = get_live_turns(trace.id)
            if live_turns is not None:
                turn_count = len(live_turns)
            elif trace.turns:
                turn_count = len(trace.turns)
        session_modality = None
        transport = (trace.transport or "").lower()
        if isinstance(trace.component_aggregates, dict):
            stored = trace.component_aggregates.get("session_modality")
            if stored in ("chat", "voice"):
                session_modality = stored
            elif any(
                key in trace.component_aggregates
                for key in ("stt_ttfb_ms", "tts_ttfb_ms", "s2s_ttfb_ms")
            ):
                session_modality = "voice"
            elif trace.component_aggregates.get("llm_ttfb_ms"):
                if transport in ("phone", "webrtc", "sip"):
                    session_modality = "voice"
                elif transport == "custom":
                    session_modality = "chat"
                elif transport == "websocket" and trace.component_aggregates.get("session_modality") == "chat":
                    session_modality = "chat"
        if session_modality is None and transport in ("phone", "webrtc", "sip"):
            session_modality = "voice"
        base = {
            "id": trace.id,
            "evaluator_result_id": trace.evaluator_result_id,
            "agent_id": trace.agent_id,
            "call_short_id": trace.call_short_id,
            "environment": trace.environment,
            "transport": trace.transport,
            **({"session_modality": session_modality} if session_modality else {}),
            "tier": trace.tier,
            "status": trace.status,
            "started_at": trace.started_at,
            "ended_at": trace.ended_at,
            "turn_count": turn_count,
            "response_latency_p50_ms": trace.response_latency_p50_ms,
            "response_latency_p90_ms": trace.response_latency_p90_ms,
            "response_latency_p95_ms": trace.response_latency_p95_ms,
            "response_latency_sample_count": None,
            "component_aggregates": trace.component_aggregates,
            "failure_flags": trace.failure_flags,
            "call_recording_id": trace.call_recording_id,
            "spans_storage": trace.spans_storage,
            "span_count": int(getattr(trace, "span_count", 0) or 0),
            "derive_pending": bool(getattr(trace, "derive_pending", False)),
        }
        storage = trace.spans_storage or "legacy_jsonb"
        needs_fallback = (
            storage == "legacy_jsonb"
            and trace.response_latency_p50_ms is None
            and trace.turn_count > 0
        )
        if needs_fallback:
            turns = resolve_trace_turns(
                trace,
                payload_by_trace.get(trace.id),
                otel_by_trace.get(trace.id),
            )
            if turns:
                summary = compute_trace_latency_summary(turns)
                base["turn_count"] = summary.get("turn_count", base["turn_count"])
                base["response_latency_sample_count"] = summary.get(
                    "response_latency_sample_count"
                )
                base["response_latency_p50_ms"] = summary.get("response_latency_p50_ms")
                base["response_latency_p90_ms"] = summary.get("response_latency_p90_ms")
                base["response_latency_p95_ms"] = summary.get("response_latency_p95_ms")
                base["component_aggregates"] = summary.get("component_aggregates")
        items.append(base)
    return items


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def open_trace(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    evaluator_result_id: Optional[UUID] = None,
    agent_id: Optional[UUID] = None,
    persona_id: Optional[UUID] = None,
    scenario_id: Optional[UUID] = None,
    evaluator_id: Optional[UUID] = None,
    call_recording_id: Optional[UUID] = None,
    call_short_id: Optional[str] = None,
    transport: str = "phone",
    provider_platform: Optional[str] = "vobiz",
    environment: str = "pre_prod",
    tier: str = "black_box",
) -> SyntheticCallTrace:
    if ch_trace_ops.use_ch():
        return ch_trace_ops.open_trace_ch(
            db,
            organization_id=organization_id,
            workspace_id=workspace_id,
            evaluator_result_id=evaluator_result_id,
            agent_id=agent_id,
            persona_id=persona_id,
            scenario_id=scenario_id,
            evaluator_id=evaluator_id,
            call_recording_id=call_recording_id,
            call_short_id=call_short_id,
            transport=transport,
            provider_platform=provider_platform,
            environment=environment,
            tier=tier,
        )

    _require_pg_trace_storage(db)
    existing = None
    if evaluator_result_id:
        existing = (
            db.query(SyntheticCallTrace)
            .filter(SyntheticCallTrace.evaluator_result_id == evaluator_result_id)
            .order_by(SyntheticCallTrace.created_at.desc())
            .first()
        )
    if existing and existing.status == "open":
        return existing

    trace = SyntheticCallTrace(
        organization_id=organization_id,
        workspace_id=workspace_id,
        evaluator_result_id=evaluator_result_id,
        agent_id=agent_id,
        persona_id=persona_id,
        scenario_id=scenario_id,
        evaluator_id=evaluator_id,
        call_recording_id=call_recording_id,
        call_short_id=call_short_id,
        environment=environment,
        provider_platform=provider_platform,
        transport=transport,
        tier=tier,
        status="open",
        started_at=_utcnow(),
        spans_storage=SPANS_STORAGE_BATCHES,
    )
    db.add(trace)
    db.flush()

    db.add(
        SyntheticTracePayload(
            synthetic_call_trace_id=trace.id,
            workspace_id=workspace_id,
            turns=[],
        )
    )
    db.add(
        SyntheticTraceOtelPayload(
            synthetic_call_trace_id=trace.id,
            workspace_id=workspace_id,
            spans=[],
            trace_ids=[],
        )
    )

    if evaluator_result_id:
        result = db.query(EvaluatorResult).filter(EvaluatorResult.id == evaluator_result_id).first()
        if result:
            result.synthetic_call_trace_id = trace.id

    db.commit()
    db.refresh(trace)
    return trace


def open_trace_for_call_recording(
    db: Session,
    *,
    recording: CallRecording,
    evaluator_result: EvaluatorResult,
) -> Optional[SyntheticCallTrace]:
    """Open a synthetic trace when a phone evaluator call starts."""
    try:
        workspace_id = evaluator_result.workspace_id or recording.workspace_id
        return open_trace(
            db,
            organization_id=recording.organization_id,
            workspace_id=workspace_id,
            evaluator_result_id=evaluator_result.id,
            agent_id=evaluator_result.agent_id,
            persona_id=evaluator_result.persona_id,
            scenario_id=evaluator_result.scenario_id,
            evaluator_id=evaluator_result.evaluator_id,
            call_recording_id=recording.id,
            call_short_id=recording.call_short_id,
            transport="phone",
            provider_platform=recording.provider_platform or "vobiz",
        )
    except Exception as exc:
        logger.warning("Failed to open synthetic call trace: {}", exc)
        return None


def _session_modality_for_transport(transport: str) -> Optional[str]:
    if transport in ("phone", "webrtc", "sip"):
        return "voice"
    return None


def open_trace_session(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    agent_id: Optional[UUID] = None,
    evaluator_result_id: Optional[UUID] = None,
    transport: str = "websocket",
    call_short_id: Optional[str] = None,
) -> SyntheticCallTrace:
    """Mint call_short_id and open a transport-agnostic trace before audio flows."""
    if ch_trace_ops.use_ch():
        return ch_trace_ops.open_trace_session_ch(
            db,
            organization_id=organization_id,
            workspace_id=workspace_id,
            agent_id=agent_id,
            evaluator_result_id=evaluator_result_id,
            transport=transport,
            call_short_id=call_short_id,
        )

    _require_pg_trace_storage(db)
    if transport not in VALID_TRACE_TRANSPORTS:
        raise ValueError(f"transport must be one of {VALID_TRACE_TRANSPORTS}")

    if agent_id is not None:
        agent = (
            db.query(Agent)
            .filter(Agent.id == agent_id, Agent.organization_id == organization_id)
            .first()
        )
        if not agent:
            raise ValueError("Agent not found")

    short_id = call_short_id or generate_unique_call_short_id(db)
    provider_platform = "vobiz" if transport == "phone" else None

    persona_id = None
    scenario_id = None
    evaluator_id = None
    if evaluator_result_id:
        result = (
            db.query(EvaluatorResult)
            .filter(
                EvaluatorResult.id == evaluator_result_id,
                EvaluatorResult.organization_id == organization_id,
            )
            .first()
        )
        if result:
            persona_id = result.persona_id
            scenario_id = result.scenario_id
            evaluator_id = result.evaluator_id

    trace = open_trace(
        db,
        organization_id=organization_id,
        workspace_id=workspace_id,
        evaluator_result_id=evaluator_result_id,
        agent_id=agent_id,
        persona_id=persona_id,
        scenario_id=scenario_id,
        evaluator_id=evaluator_id,
        call_short_id=short_id,
        transport=transport,
        provider_platform=provider_platform,
        tier="component",
    )
    modality = _session_modality_for_transport(transport)
    if modality and not (trace.component_aggregates or {}).get("session_modality"):
        trace.component_aggregates = {**(trace.component_aggregates or {}), "session_modality": modality}
        db.commit()
        db.refresh(trace)
    return trace


def _sync_trace_from_otel_spans(db: Session, trace: SyntheticCallTrace) -> None:
    """Re-derive turn rows and header metrics from stored OTLP spans."""
    otel_payload = (
        db.query(SyntheticTraceOtelPayload)
        .filter(SyntheticTraceOtelPayload.synthetic_call_trace_id == trace.id)
        .first()
    )
    raw_spans = list(otel_payload.spans or []) if otel_payload else []
    spans = filter_spans_for_trace(raw_spans, call_short_id=trace.call_short_id)
    if not spans:
        return

    payload = (
        db.query(SyntheticTracePayload)
        .filter(SyntheticTracePayload.synthetic_call_trace_id == trace.id)
        .first()
    )
    tier1_turns: List[Dict[str, Any]] = []
    if payload and payload.turns:
        for turn in payload.turns:
            num = turn.get("turn_number")
            sut = turn.get("sut_response_latency_ms")
            if num is not None and sut is not None:
                tier1_turns.append(
                    {
                        "turn_number": int(num),
                        "sut_response_latency_ms": float(sut),
                        "talk_over": bool(turn.get("talk_over") or False),
                        "extra": dict(turn.get("extra") or {}),
                    }
                )

    otel_turns = derive_turns_from_spans(spans)
    merged = merge_tier1_and_otel_turns(tier1_turns, otel_turns)
    if payload:
        payload.turns = merged
    else:
        db.add(
            SyntheticTracePayload(
                synthetic_call_trace_id=trace.id,
                workspace_id=trace.workspace_id,
                turns=merged,
            )
        )

    trace.turn_count = len(merged)
    trace.component_aggregates = compute_component_aggregates(
        merged,
        transport=trace.transport,
        existing_aggregates=trace.component_aggregates,
    )
    if otel_turns:
        trace.tier = "mixed" if tier1_turns else "component"
    _update_latency_aggregates(trace, merged)


def close_simulation_trace_for_result(
    db: Session,
    *,
    organization_id: UUID,
    evaluator_result_id: UUID,
    workspace_id: Optional[UUID] = None,
) -> None:
    """Close a platform-opened simulation trace when the evaluator run finishes."""
    trace = get_trace_for_result(
        db,
        organization_id=organization_id,
        evaluator_result_id=evaluator_result_id,
        workspace_id=workspace_id,
        auto_close=False,
    )
    if not trace or not trace.call_short_id:
        return
    if trace.status in ("closed", "finalized", "closing"):
        return
    close_trace_session(
        db,
        organization_id=organization_id,
        call_short_id=str(trace.call_short_id),
        workspace_id=workspace_id or trace.workspace_id,
    )


def close_trace_session(
    db: Session,
    *,
    organization_id: UUID,
    call_short_id: str,
    workspace_id: Optional[UUID] = None,
) -> Optional[SyntheticCallTrace]:
    """Close a trace session without requiring a CallRecording."""
    if ch_trace_ops.use_ch():
        return ch_trace_ops.close_trace_session_ch(
            db,
            organization_id=organization_id,
            call_short_id=call_short_id,
            workspace_id=workspace_id,
        )

    _require_pg_trace_storage(db)
    query = db.query(SyntheticCallTrace).filter(
        SyntheticCallTrace.organization_id == organization_id,
        SyntheticCallTrace.call_short_id == call_short_id,
    )
    if workspace_id is not None:
        query = query.filter(SyntheticCallTrace.workspace_id == workspace_id)
    trace = query.order_by(SyntheticCallTrace.created_at.desc()).first()
    if not trace:
        return None
    if settings.TRACES_ASYNC_INGEST_ENABLED:
        from app.workers.tasks.trace_tasks import close_and_offload_trace_task

        try:
            close_and_offload_trace_task.delay(str(trace.id))
        except Exception as exc:
            logger.debug("Celery unavailable for close; running inline: {}", exc)
            close_and_offload_trace(db, trace_id=trace.id)
            db.refresh(trace)
            return trace
        trace.status = "closing"
        db.commit()
        db.refresh(trace)
        return trace
    return _close_open_trace(db, trace)


def _close_open_trace(db: Session, trace: SyntheticCallTrace) -> SyntheticCallTrace:
    if trace.status in ("closed", "finalized"):
        return trace
    _sync_trace_from_otel_spans(db, trace)
    trace.status = "closed"
    trace.ended_at = _utcnow()
    trace.failure_flags = _compute_failure_flags(trace)
    db.commit()
    db.refresh(trace)
    try:
        from app.services.trace_evaluations.live_trigger import maybe_schedule_closed_trace

        maybe_schedule_closed_trace(trace)
    except Exception:
        pass
    return trace


def maybe_auto_close_open_trace(
    db: Session,
    trace: SyntheticCallTrace,
    *,
    triggering_spans: Optional[List[Dict[str, Any]]] = None,
    all_spans: Optional[List[Dict[str, Any]]] = None,
) -> SyntheticCallTrace:
    """Close open traces when the session clearly ended or went idle after data arrived."""
    if trace.status in ("closed", "finalized"):
        return trace

    span_batch = list(triggering_spans or [])
    if all_spans:
        span_batch = span_batch + list(all_spans)

    if span_batch and spans_indicate_session_end(span_batch):
        return _close_open_trace(db, trace)

    if trace.turn_count < 1:
        return trace

    updated_at = trace.last_span_at or trace.updated_at or trace.started_at
    if not updated_at:
        return trace
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=timezone.utc)
    idle_seconds = (_utcnow() - updated_at).total_seconds()
    if idle_seconds >= OPEN_TRACE_IDLE_CLOSE_SECONDS:
        return _close_open_trace(db, trace)

    return trace


def link_trace_to_call_recording(
    db: Session,
    *,
    organization_id: UUID,
    call_short_id: str,
    call_recording_id: UUID,
) -> Optional[SyntheticCallTrace]:
    trace = (
        db.query(SyntheticCallTrace)
        .filter(
            SyntheticCallTrace.organization_id == organization_id,
            SyntheticCallTrace.call_short_id == call_short_id,
        )
        .order_by(SyntheticCallTrace.created_at.desc())
        .first()
    )
    if not trace:
        return None
    trace.call_recording_id = call_recording_id
    db.commit()
    db.refresh(trace)
    return trace


def link_trace_to_evaluator_result(
    db: Session,
    *,
    organization_id: UUID,
    call_short_id: str,
    evaluator_result_id: UUID,
    call_recording_id: Optional[UUID] = None,
    workspace_id: Optional[UUID] = None,
) -> Optional[SyntheticCallTrace]:
    if ch_trace_ops.use_ch():
        return ch_trace_ops.link_trace_to_evaluator_result_ch(
            db,
            organization_id=organization_id,
            call_short_id=call_short_id,
            evaluator_result_id=evaluator_result_id,
            workspace_id=workspace_id,
            call_recording_id=call_recording_id,
        )

    _require_pg_trace_storage(db)
    trace_query = db.query(SyntheticCallTrace).filter(
        SyntheticCallTrace.organization_id == organization_id,
        SyntheticCallTrace.call_short_id == call_short_id,
    )
    if workspace_id is not None:
        trace_query = trace_query.filter(SyntheticCallTrace.workspace_id == workspace_id)
    trace = trace_query.order_by(SyntheticCallTrace.created_at.desc()).first()
    if not trace:
        return None
    result = (
        db.query(EvaluatorResult)
        .filter(
            EvaluatorResult.id == evaluator_result_id,
            EvaluatorResult.organization_id == organization_id,
        )
        .first()
    )
    if result and trace.workspace_id and result.workspace_id != trace.workspace_id:
        raise ValueError("Evaluator result workspace does not match trace workspace")
    trace.evaluator_result_id = evaluator_result_id
    if call_recording_id:
        trace.call_recording_id = call_recording_id
    if result:
        result.synthetic_call_trace_id = trace.id
    db.commit()
    db.refresh(trace)
    return trace


OBSERVABILITY_TRACES_API_PATH = "/api/v1/observability/traces"


def build_session_otel_correlation(
    *,
    api_base_url: str,
    call_short_id: str,
    workspace_id: UUID,
    evaluator_result_id: Optional[UUID] = None,
) -> Dict[str, Any]:
    otlp_endpoint = f"{api_base_url.rstrip('/')}{OBSERVABILITY_TRACES_API_PATH}"
    env_vars: Dict[str, str] = {
        "EFFICIENTAI_OTLP_ENDPOINT": otlp_endpoint,
        "EFFICIENTAI_API_KEY": "<your-efficientai-api-key>",
        "EFFICIENTAI_WORKSPACE_ID": str(workspace_id),
        "EFFICIENTAI_CALL_SHORT_ID": call_short_id,
    }
    span_attrs: Dict[str, str] = {
        "efficientai.call_short_id": call_short_id,
        "efficientai.workspace_id": str(workspace_id),
        "efficientai.environment": "pre_prod",
    }
    headers: Dict[str, str] = {
        "X-API-Key": "<your-efficientai-api-key>",
        "X-Workspace-Id": str(workspace_id),
        "X-EfficientAI-Call-Short-Id": call_short_id,
    }
    if evaluator_result_id:
        env_vars["EFFICIENTAI_EVALUATOR_RESULT_ID"] = str(evaluator_result_id)
        span_attrs["efficientai.evaluator_result_id"] = str(evaluator_result_id)
        headers["X-EfficientAI-Run-Id"] = str(evaluator_result_id)

    return {
        "otlp_endpoint": otlp_endpoint,
        "api_key_header": "X-API-Key",
        "suggested_env_vars": env_vars,
        "suggested_otlp_headers": headers,
        "suggested_span_attributes": span_attrs,
    }


def backfill_missing_traces_from_call_recordings(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    limit: int = 50,
) -> int:
    """Create synthetic traces for phone evaluator recordings that never got one."""
    if ch_trace_ops.use_ch():
        return ch_trace_ops.backfill_missing_traces_ch(
            db,
            organization_id=organization_id,
            workspace_id=workspace_id,
            limit=limit,
        )

    _require_pg_trace_storage(db)
    linked_result_ids = {
        row[0]
        for row in db.query(SyntheticCallTrace.evaluator_result_id)
        .filter(
            SyntheticCallTrace.organization_id == organization_id,
            SyntheticCallTrace.workspace_id == workspace_id,
            SyntheticCallTrace.evaluator_result_id.isnot(None),
        )
        .all()
    }

    recordings = (
        db.query(CallRecording)
        .filter(
            CallRecording.organization_id == organization_id,
            CallRecording.workspace_id == workspace_id,
            CallRecording.evaluator_result_id.isnot(None),
            CallRecording.provider_platform == "vobiz",
        )
        .order_by(CallRecording.created_at.desc())
        .limit(limit * 3)
        .all()
    )

    created = 0
    for recording in recordings:
        if recording.evaluator_result_id in linked_result_ids:
            continue
        result = (
            db.query(EvaluatorResult)
            .filter(EvaluatorResult.id == recording.evaluator_result_id)
            .first()
        )
        if not result:
            continue
        trace = open_trace_for_call_recording(db, recording=recording, evaluator_result=result)
        if not trace:
            continue
        linked_result_ids.add(recording.evaluator_result_id)
        created += 1
        event = (recording.call_event or "").lower()
        if event in {"call_ended", "completed", "failed"} or (
            isinstance(recording.call_data, dict) and recording.call_data.get("ended_at")
        ):
            finalize_trace(db, call_short_id=recording.call_short_id)
        if created >= limit:
            break
    return created


def resolve_call_short_id_for_evaluator_result(
    db: Session,
    result: EvaluatorResult,
) -> Optional[str]:
    if isinstance(result.call_data, dict):
        raw = result.call_data.get("call_short_id")
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    recording = (
        db.query(CallRecording)
        .filter(
            CallRecording.evaluator_result_id == result.id,
            CallRecording.organization_id == result.organization_id,
        )
        .order_by(CallRecording.created_at.desc())
        .first()
    )
    if recording and recording.call_short_id:
        return recording.call_short_id
    return None


def get_trace_for_result(
    db: Session,
    *,
    organization_id: UUID,
    evaluator_result_id: UUID,
    workspace_id: Optional[UUID] = None,
    auto_close: bool = True,
) -> Optional[SyntheticCallTrace]:
    if ch_trace_ops.use_ch():
        trace = ch_get_trace_by_evaluator_result_id(
            organization_id=organization_id,
            evaluator_result_id=evaluator_result_id,
            workspace_id=workspace_id,
        )
        return trace

    _require_pg_trace_storage(db)
    query = db.query(SyntheticCallTrace).filter(
        SyntheticCallTrace.organization_id == organization_id,
        SyntheticCallTrace.evaluator_result_id == evaluator_result_id,
    )
    if workspace_id is not None:
        query = query.filter(SyntheticCallTrace.workspace_id == workspace_id)
    trace = query.order_by(SyntheticCallTrace.created_at.desc()).first()
    if trace and auto_close:
        trace = maybe_auto_close_open_trace(db, trace)
    return trace


def lookup_call_trace_status(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    synthetic_call_trace_id: Optional[UUID] = None,
    call_short_id: Optional[str] = None,
) -> Optional[str]:
    """Best-effort trace status for read endpoints (result detail/list, playground).

    Read-only (no auto-close commit) and fail-soft: if trace storage is
    unavailable (no ClickHouse and no Postgres trace tables, or a driver/SQL
    error) this returns None instead of failing the caller's request. The
    savepoint keeps a failed query from aborting the caller's transaction,
    which matters when this runs once per row in list endpoints.
    """
    if not synthetic_call_trace_id and not call_short_id:
        return None
    trace = None
    try:
        with db.begin_nested():
            if synthetic_call_trace_id:
                trace = get_trace_by_id(
                    db,
                    organization_id=organization_id,
                    trace_id=synthetic_call_trace_id,
                    workspace_id=workspace_id,
                    auto_close=False,
                )
            else:
                trace = get_trace_by_call_short_id(
                    db,
                    organization_id=organization_id,
                    call_short_id=call_short_id,
                    workspace_id=workspace_id,
                    auto_close=False,
                )
    except Exception as exc:
        logger.warning("Trace status lookup unavailable: {}", exc)
        return None
    return trace.status if trace else None


def _unlink_evaluator_result_trace(db: Session, trace_id: UUID, evaluator_result_id: Optional[UUID]) -> None:
    if not evaluator_result_id:
        return
    result = db.query(EvaluatorResult).filter(EvaluatorResult.id == evaluator_result_id).first()
    if result and result.synthetic_call_trace_id == trace_id:
        result.synthetic_call_trace_id = None


def delete_call_trace(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    trace_id: UUID,
) -> bool:
    trace = get_trace_by_id(
        db,
        organization_id=organization_id,
        trace_id=trace_id,
        workspace_id=workspace_id,
    )
    if not trace:
        return False

    tid = trace.id
    er_id = getattr(trace, "evaluator_result_id", None)

    if ch_trace_ops.use_ch():
        if not ch_delete_trace_record(
            organization_id=organization_id,
            workspace_id=workspace_id,
            trace_id=tid,
        ):
            return False
        delete_trace_s3_wal_batches(
            organization_id=organization_id,
            workspace_id=workspace_id,
            trace_id=tid,
        )
        _unlink_evaluator_result_trace(db, tid, er_id)
        db.commit()
        return True

    _require_pg_trace_storage(db)
    if not isinstance(trace, SyntheticCallTrace):
        return False
    delete_trace_batches(db, tid)
    delete_trace_s3_wal_batches(
        organization_id=organization_id,
        workspace_id=workspace_id,
        trace_id=tid,
    )
    db.query(SyntheticTraceOtelPayload).filter(
        SyntheticTraceOtelPayload.synthetic_call_trace_id == tid,
    ).delete(synchronize_session=False)
    db.query(SyntheticTracePayload).filter(
        SyntheticTracePayload.synthetic_call_trace_id == tid,
    ).delete(synchronize_session=False)
    _unlink_evaluator_result_trace(db, tid, er_id)
    db.delete(trace)
    db.commit()
    return True


def get_trace_by_id(
    db: Session,
    *,
    organization_id: UUID,
    trace_id: UUID,
    workspace_id: Optional[UUID] = None,
    auto_close: bool = True,
) -> Optional[SyntheticCallTrace]:
    if ch_trace_ops.use_ch():
        return ch_get_trace_by_id(
            organization_id=organization_id,
            trace_id=trace_id,
            workspace_id=workspace_id,
        )

    _require_pg_trace_storage(db)
    query = db.query(SyntheticCallTrace).filter(
        SyntheticCallTrace.id == trace_id,
        SyntheticCallTrace.organization_id == organization_id,
    )
    if workspace_id is not None:
        query = query.filter(SyntheticCallTrace.workspace_id == workspace_id)
    trace = query.first()
    if trace and auto_close:
        trace = maybe_auto_close_open_trace(db, trace)
    return trace


def get_trace_by_call_short_id(
    db: Session,
    *,
    organization_id: UUID,
    call_short_id: str,
    workspace_id: Optional[UUID] = None,
    auto_close: bool = True,
) -> Optional[SyntheticCallTrace]:
    if ch_trace_ops.use_ch():
        return ch_get_trace_by_call_short_id(
            organization_id=organization_id,
            call_short_id=call_short_id,
            workspace_id=workspace_id,
        )

    _require_pg_trace_storage(db)
    query = db.query(SyntheticCallTrace).filter(
        SyntheticCallTrace.organization_id == organization_id,
        SyntheticCallTrace.call_short_id == call_short_id,
    )
    if workspace_id is not None:
        query = query.filter(SyntheticCallTrace.workspace_id == workspace_id)
    trace = query.order_by(SyntheticCallTrace.created_at.desc()).first()
    if trace and auto_close:
        trace = maybe_auto_close_open_trace(db, trace)
    return trace


def list_traces(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    skip: int = 0,
    limit: int = 50,
    status: Optional[str] = None,
    cursor: Optional[str] = None,
    since: Optional[datetime] = None,
    exclude_playground_websocket: bool = False,
) -> tuple[List[SyntheticCallTrace], Optional[int], Optional[str], bool]:
    if not ch_trace_ops.use_ch() and not _pg_trace_table_available(db):
        return [], 0, None, False

    if ch_trace_ops.use_ch():
        return ch_list_traces(
            organization_id=organization_id,
            workspace_id=workspace_id,
            skip=skip,
            limit=limit,
            status=status,
            cursor=cursor,
            since=since,
            exclude_playground_websocket=exclude_playground_websocket,
        )

    _require_pg_trace_storage(db)
    query = db.query(SyntheticCallTrace).filter(
        SyntheticCallTrace.organization_id == organization_id,
        SyntheticCallTrace.workspace_id == workspace_id,
    )
    if exclude_playground_websocket:
        query = query.filter(
            or_(
                SyntheticCallTrace.transport != "websocket",
                SyntheticCallTrace.evaluator_result_id.isnot(None),
            )
        )
    if since is not None:
        query = query.filter(SyntheticCallTrace.started_at >= since)
    if status:
        if status == "closed":
            query = query.filter(SyntheticCallTrace.status.in_(("closed", "finalized", "closing")))
        else:
            query = query.filter(SyntheticCallTrace.status == status)

    total: Optional[int] = None
    if cursor:
        started_at, trace_id = _decode_trace_cursor(cursor)
        query = query.filter(
            or_(
                SyntheticCallTrace.started_at < started_at,
                and_(
                    SyntheticCallTrace.started_at == started_at,
                    SyntheticCallTrace.id < trace_id,
                ),
            )
        )
        rows = (
            query.order_by(
                SyntheticCallTrace.started_at.desc(),
                SyntheticCallTrace.id.desc(),
            )
            .limit(limit + 1)
            .all()
        )
        has_more = len(rows) > limit
        if has_more:
            rows = rows[:limit]
        next_cursor = _encode_trace_cursor(rows[-1]) if has_more and rows else None
        return rows, None, next_cursor, has_more

    total = query.count()
    rows = (
        query.order_by(SyntheticCallTrace.started_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return rows, total, None, False


def count_traces(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    status: Optional[str] = None,
    since: Optional[datetime] = None,
    exclude_playground_websocket: bool = False,
) -> int:
    if ch_trace_ops.use_ch():
        from app.services.synthetic_traces.clickhouse_store import count_traces as ch_count_traces

        return ch_count_traces(
            organization_id=organization_id,
            workspace_id=workspace_id,
            status=status,
            since=since,
            exclude_playground_websocket=exclude_playground_websocket,
        )
    _, total, _, _ = list_traces(
        db,
        organization_id=organization_id,
        workspace_id=workspace_id,
        skip=0,
        limit=1,
        status=status,
        since=since,
        exclude_playground_websocket=exclude_playground_websocket,
    )
    return int(total or 0)


def _encode_trace_cursor(trace: SyntheticCallTrace) -> str:
    started = trace.started_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    payload = {"started_at": started.isoformat(), "id": str(trace.id)}
    return base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("ascii")


def _decode_trace_cursor(cursor: str) -> Tuple[datetime, UUID]:
    raw = base64.urlsafe_b64decode(cursor.encode("ascii"))
    payload = json.loads(raw.decode("utf-8"))
    started_at = datetime.fromisoformat(payload["started_at"])
    if started_at.tzinfo is None:
        started_at = started_at.replace(tzinfo=timezone.utc)
    return started_at, UUID(payload["id"])


def default_trace_list_since() -> datetime:
    days = max(1, int(settings.TRACES_LIST_DEFAULT_DAYS))
    return _utcnow() - timedelta(days=days)


def build_otlp_setup_info(
    *,
    api_base_url: str,
    workspace_id: Optional[UUID] = None,
) -> Dict[str, Any]:
    api_base = api_base_url.rstrip("/")
    otlp_endpoint = f"{api_base}{OBSERVABILITY_TRACES_API_PATH}"
    sessions_endpoint = f"{api_base}{OBSERVABILITY_TRACES_API_PATH}/sessions"
    workspace_value = str(workspace_id) if workspace_id else "<workspace-uuid>"
    # The SDK is not on PyPI yet; install it from the repo subdirectory.
    install_command = (
        'pip install "efficientai-sdk[otel] @ '
        'git+https://github.com/EfficientAI-tech/efficientAI.git#subdirectory=sdks/python"'
    )
    docs_url = "https://docs.efficientai.cloud/docs/sdk/"
    env_block = "\n".join(
        [
            "# Save as .env next to your voice agent (Pipecat, LiveKit worker, custom, etc.).",
            "# Do NOT set EFFICIENTAI_CALL_SHORT_ID: a new Call ID is created per call.",
            "",
            f"EFFICIENTAI_BASE_URL={api_base}",
            f"EFFICIENTAI_WORKSPACE_ID={workspace_value}",
            "EFFICIENTAI_API_KEY=",
            "",
            f"# Optional: override where spans are sent (default {otlp_endpoint})",
            f"# EFFICIENTAI_OTLP_ENDPOINT={otlp_endpoint}",
        ]
    )
    bot_imports_snippet = '''from dotenv import load_dotenv

from efficientai_sdk import AsyncEfficientAI

load_dotenv(override=True)
efficientai = AsyncEfficientAI()  # reads EFFICIENTAI_* from the environment
'''
    pipecat_example = '''# One trace session per call (safe with many concurrent calls per process).

async def handle_call(first_message=None):
    # On test calls from EfficientAI, pass the platform's handshake message so the
    # trace links to the simulation result. Otherwise a new session is opened.
    async with efficientai.trace.session(transport="websocket", handshake=first_message) as call:
        with call.turn():
            with call.stt(model="nova-3", provider="deepgram") as stt:
                stt.set_transcript(user_text)
            with call.llm(model="gpt-4o", provider="openai") as llm:
                llm.set_output(reply).set_ttfb(first_token_seconds)
            with call.tts(model="sonic", provider="cartesia") as tts:
                tts.set_text(reply)

# Pipecat: let Pipecat create the spans and attach them to the call
from efficientai_sdk.integrations.pipecat import task_kwargs

async with efficientai.trace.session(transport="webrtc", handshake=first_message) as call:
    task = PipelineTask(pipeline, **task_kwargs(call))
    await PipelineRunner().run(task)

# Any other OpenTelemetry stack: export its spans, tagged with the active call
efficientai.trace.instrument()
'''
    setup_sections = [
        {
            "part": "1",
            "title": "EfficientAI (in your browser)",
            "subtitle": "One-time account setup — you are already signed in here.",
            "steps": [
                {
                    "title": "Select this workspace",
                    "detail": (
                        "Traces appear only for the active workspace. "
                        "Switch workspaces in the header if needed."
                    ),
                },
                {
                    "title": "Create an API key",
                    "detail": (
                        "Open Settings → API keys, create a key, and copy it. "
                        "You will paste it into your agent .env file below."
                    ),
                },
            ],
        },
        {
            "part": "2",
            "title": "Voice agent project (on your computer)",
            "subtitle": (
                "In the folder where you run your bot or worker — not inside the EfficientAI repo."
            ),
            "steps": [
                {
                    "title": "Create a .env file",
                    "detail": (
                        "Copy the environment block below. Paste your API key on the "
                        "EFFICIENTAI_API_KEY line. Workspace ID and API URL are pre-filled."
                    ),
                },
                {
                    "title": "Install packages (once)",
                    "detail": (
                        "Install efficientai-sdk[otel] in your agent project "
                        "(see the install command below)."
                    ),
                },
            ],
        },
        {
            "part": "3",
            "title": "Open session, export OTLP, close session",
            "subtitle": (
                "Mint a Call ID per conversation, export OpenTelemetry spans to EfficientAI, "
                "then close the session when the call ends."
            ),
            "steps": [
                {
                    "title": "Add imports at the top of bot.py",
                    "detail": "Copy the imports block below.",
                },
                {
                    "title": "Wire tracing when a call starts and ends",
                    "detail": (
                        "Wrap each call in `async with efficientai.trace.session(...) as call:`. "
                        "It opens the trace, tags every span with the Call ID, and closes the "
                        "trace when the block ends."
                    ),
                },
                {
                    "title": "Framework examples (optional)",
                    "detail": (
                        "Pipecat: pass task_kwargs(call) to PipelineTask. Custom stacks: use "
                        "call.turn() / call.stt() / call.llm() / call.tts(). Existing "
                        "OpenTelemetry setups: call efficientai.trace.instrument()."
                    ),
                },
            ],
        },
        {
            "part": "4",
            "title": "Run a test call and view traces",
            "subtitle": "Your bot runs locally; traces appear in EfficientAI.",
            "steps": [
                {
                    "title": "Start your bot",
                    "detail": "Run your agent (e.g. uv run bot.py or your LiveKit worker).",
                },
                {
                    "title": "Place a test call",
                    "detail": (
                        "Connect via your transport (WebRTC, WebSocket, phone, etc.), "
                        "speak for a few turns, then hang up."
                    ),
                },
                {
                    "title": "View traces here",
                    "detail": (
                        "Open the Calls tab on this page and click Refresh. "
                        "Open your call row to see STT, LLM, TTS, and response time per turn."
                    ),
                },
            ],
        },
    ]
    setup_steps = [
        {"title": step["title"], "detail": step["detail"]}
        for section in setup_sections
        for step in section["steps"]
    ]
    setup_checklist = [
        "API key created in Settings → API keys",
        (
            ".env in agent project: EFFICIENTAI_API_KEY, EFFICIENTAI_WORKSPACE_ID, "
            "EFFICIENTAI_BASE_URL"
        ),
        "efficientai-sdk[otel] installed (plus your voice framework)",
        "Per call: async with efficientai.trace.session(...) as call",
        "Test call → Refresh on Calls tab",
    ]
    integration_pieces = [
        {"piece": ".env", "role": "API key, workspace, and where to send traces"},
        {
            "piece": "efficientai.trace.session()",
            "role": "Opens a trace, receives a six-digit Call ID, and closes it at the end",
        },
        {
            "piece": "OTLP export (automatic)",
            "role": "Sends OpenTelemetry spans tagged with the Call ID and workspace",
        },
        {
            "piece": "STT / LLM / TTS spans",
            "role": "From your framework (e.g. Pipecat enable_tracing) or your own instrumentation",
        },
        {"piece": "End of the session block", "role": "Flushes spans and marks the trace closed"},
    ]
    troubleshooting = [
        {
            "symptom": "Bot crashes on start",
            "fix": "Check EFFICIENTAI_API_KEY and EFFICIENTAI_WORKSPACE_ID in .env",
        },
        {
            "symptom": "UI empty after a test call",
            "fix": (
                "Confirm EFFICIENTAI_BASE_URL points at this EfficientAI deployment "
                "(the SDK defaults to http://localhost:8000)"
            ),
        },
        {
            "symptom": "Call ID in logs but empty trace",
            "fix": "Ensure OTLP export is configured and spans include efficientai.call_short_id",
        },
        {
            "symptom": "Trace stays open",
            "fix": "Run the call inside the trace.session() block so it closes at the end",
        },
    ]
    return {
        "otlp_endpoint": otlp_endpoint,
        "api_key_header": "X-API-Key",
        "setup_intro": (
            "Connect any self-hosted voice agent (Pipecat, LiveKit, custom) via OpenTelemetry. "
            "Add a .env file, install efficientai-sdk[otel], and wrap each call in a trace "
            "session. Spans are exported to EfficientAI and the session closes when the call ends."
        ),
        "install_command": install_command,
        "env_block": env_block,
        "docs_url": docs_url,
        "bot_imports_snippet": bot_imports_snippet,
        "run_command": "# your agent start command",
        "test_client_url": "",
        "example_bot_path": "docs/examples/",
        "one_time_env_vars": {
            "EFFICIENTAI_BASE_URL": api_base,
            "EFFICIENTAI_WORKSPACE_ID": workspace_value,
            "EFFICIENTAI_API_KEY": "<paste-from-settings-api-keys>",
            "EFFICIENTAI_OTLP_ENDPOINT": otlp_endpoint,
        },
        "transport_options": {
            "webrtc": "WebRTC client",
            "websocket": "WebSocket / RTVI",
            "phone": "Telephony / SIP",
            "custom": "Other",
        },
        "sessions_endpoint": sessions_endpoint,
        "workspace_header": "X-Workspace-Id",
        "setup_sections": setup_sections,
        "setup_checklist": setup_checklist,
        "integration_pieces": integration_pieces,
        "troubleshooting": troubleshooting,
        "setup_steps": setup_steps,
        "per_call_correlation": {
            "session_api": sessions_endpoint,
            "header": "X-EfficientAI-Call-Short-Id",
            "span_attribute": "efficientai.call_short_id",
            "workspace_span_attribute": "efficientai.workspace_id",
            "note": (
                "Each call receives a six-digit Call ID when your bot starts. "
                "Do not set a Call ID in your .env file. "
                "Spans are sent to POST /api/v1/observability/traces with your API key and workspace ID."
            ),
        },
        "suggested_span_resource_attributes": {
            "efficientai.environment": "pre_prod",
            "efficientai.workspace_id": workspace_value,
        },
        "pipecat_python_example": pipecat_example,
    }


def record_tier1_turns(
    db: Session,
    trace: SyntheticCallTrace,
    turns: List[Dict[str, Any]],
) -> None:
    if not turns:
        return
    payload = (
        db.query(SyntheticTracePayload)
        .filter(SyntheticTracePayload.synthetic_call_trace_id == trace.id)
        .first()
    )
    if not payload:
        payload = SyntheticTracePayload(
            synthetic_call_trace_id=trace.id,
            workspace_id=trace.workspace_id,
            turns=[],
        )
        db.add(payload)

    otel_payload = (
        db.query(SyntheticTraceOtelPayload)
        .filter(SyntheticTraceOtelPayload.synthetic_call_trace_id == trace.id)
        .first()
    )
    otel_turns = derive_turns_from_spans(otel_payload.spans if otel_payload else [])
    payload.turns = merge_tier1_and_otel_turns(turns, otel_turns)
    trace.turn_count = len(payload.turns)
    _update_latency_aggregates(trace, payload.turns)
    if otel_turns:
        trace.tier = "mixed" if turns else "component"
    db.commit()


def ingest_otlp_spans(
    db: Session,
    *,
    organization_id: UUID,
    spans: List[Dict[str, Any]],
    header_evaluator_result_id: Optional[str] = None,
    header_agent_id: Optional[str] = None,
    header_call_short_id: Optional[str] = None,
    workspace_id: Optional[UUID] = None,
) -> tuple[SyntheticCallTrace | None, int, bool]:
    from app.services.synthetic_traces import ch_trace_ops

    if ch_trace_ops.use_ch():
        from app.services.synthetic_traces.ingest_pipeline import ingest_otlp_batch_ch

        return ingest_otlp_batch_ch(
            db,
            organization_id=organization_id,
            spans=spans,
            header_evaluator_result_id=header_evaluator_result_id,
            header_agent_id=header_agent_id,
            header_call_short_id=header_call_short_id,
            workspace_id=workspace_id,
        )

    _require_pg_trace_storage(db)
    if not spans:
        return None, 0, False

    groups = group_spans_by_call_short_id(spans, header_call_short_id=header_call_short_id)
    last_trace: Optional[SyntheticCallTrace] = None
    total_accepted = 0
    any_correlated = False

    for group_call_short_id, group_spans in groups.items():
        trace, accepted, correlated = _ingest_otlp_span_group(
            db,
            organization_id=organization_id,
            spans=group_spans,
            header_evaluator_result_id=header_evaluator_result_id,
            header_agent_id=header_agent_id,
            header_call_short_id=group_call_short_id or header_call_short_id,
            workspace_id=workspace_id,
        )
        total_accepted += accepted
        any_correlated = any_correlated or correlated
        if trace is not None:
            last_trace = trace

    return last_trace, total_accepted, any_correlated


def _ingest_otlp_span_group(
    db: Session,
    *,
    organization_id: UUID,
    spans: List[Dict[str, Any]],
    header_evaluator_result_id: Optional[str] = None,
    header_agent_id: Optional[str] = None,
    header_call_short_id: Optional[str] = None,
    workspace_id: Optional[UUID] = None,
) -> tuple[SyntheticCallTrace | None, int, bool]:
    if not spans:
        return None, 0, False

    correlation = extract_correlation_ids(spans)
    evaluator_result_id = (
        header_evaluator_result_id
        or correlation.get("evaluator_result_id")
    )
    call_short_id = correlation.get("call_short_id") or header_call_short_id
    _ = header_agent_id or correlation.get("agent_id")

    trace: Optional[SyntheticCallTrace] = None
    correlated = False

    if evaluator_result_id:
        try:
            result_uuid = UUID(str(evaluator_result_id))
            trace = get_trace_for_result(
                db,
                organization_id=organization_id,
                evaluator_result_id=result_uuid,
                workspace_id=workspace_id,
                auto_close=False,
            )
            if not trace:
                result = (
                    db.query(EvaluatorResult)
                    .filter(
                        EvaluatorResult.id == result_uuid,
                        EvaluatorResult.organization_id == organization_id,
                    )
                    .first()
                )
                if result and workspace_id is not None and result.workspace_id != workspace_id:
                    result = None
                if result:
                    trace = open_trace(
                        db,
                        organization_id=organization_id,
                        workspace_id=result.workspace_id,
                        evaluator_result_id=result.id,
                        agent_id=result.agent_id,
                        persona_id=result.persona_id,
                        scenario_id=result.scenario_id,
                        evaluator_id=result.evaluator_id,
                        call_short_id=call_short_id,
                        transport="phone",
                        tier="component",
                    )
            correlated = trace is not None
        except ValueError:
            trace = None

    if not trace and call_short_id:
        trace = get_trace_by_call_short_id(
            db,
            organization_id=organization_id,
            call_short_id=call_short_id,
            workspace_id=workspace_id,
        )
        correlated = trace is not None

    if not trace and call_short_id and workspace_id:
        transport = correlation.get("transport") or "custom"
        if transport not in VALID_TRACE_TRANSPORTS:
            transport = "custom"
        try:
            trace = open_trace_session(
                db,
                organization_id=organization_id,
                workspace_id=workspace_id,
                call_short_id=call_short_id,
                transport=transport,
            )
            correlated = True
        except ValueError:
            trace = None

    if not trace:
        return None, len(spans), False

    if trace.status in ("closed", "finalized"):
        trace.status = "open"
        trace.ended_at = None

    otel_payload = (
        db.query(SyntheticTraceOtelPayload)
        .filter(SyntheticTraceOtelPayload.synthetic_call_trace_id == trace.id)
        .first()
    )
    if not otel_payload:
        otel_payload = SyntheticTraceOtelPayload(
            synthetic_call_trace_id=trace.id,
            workspace_id=trace.workspace_id,
            spans=[],
            trace_ids=[],
        )
        db.add(otel_payload)

    existing_spans: List[Dict[str, Any]] = list(otel_payload.spans or [])
    existing_ids = {(s.get("trace_id"), s.get("span_id")) for s in existing_spans}
    new_trace_ids = set(otel_payload.trace_ids or [])

    for span in spans:
        key = (span.get("trace_id"), span.get("span_id"))
        if key in existing_ids:
            continue
        existing_spans.append(span)
        existing_ids.add(key)
        if span.get("trace_id"):
            new_trace_ids.add(span["trace_id"])

    otel_payload.spans = existing_spans
    otel_payload.trace_ids = sorted(new_trace_ids)

    scoped_spans = filter_spans_for_trace(existing_spans, call_short_id=trace.call_short_id)

    payload = (
        db.query(SyntheticTracePayload)
        .filter(SyntheticTracePayload.synthetic_call_trace_id == trace.id)
        .first()
    )
    tier1_turns = list(payload.turns or []) if payload else []
    otel_turns = derive_turns_from_spans(scoped_spans)
    merged = merge_tier1_and_otel_turns(tier1_turns, otel_turns)

    if payload:
        payload.turns = merged
    else:
        db.add(
            SyntheticTracePayload(
                synthetic_call_trace_id=trace.id,
                workspace_id=trace.workspace_id,
                turns=merged,
            )
        )

    trace.turn_count = len(merged)
    trace.component_aggregates = compute_component_aggregates(
        merged,
        transport=trace.transport,
        existing_aggregates=trace.component_aggregates,
    )
    transport = correlation.get("transport")
    if transport in VALID_TRACE_TRANSPORTS:
        trace.transport = transport
    if otel_turns:
        trace.tier = "mixed" if tier1_turns else "component"
    _update_latency_aggregates(trace, merged)
    trace = maybe_auto_close_open_trace(
        db,
        trace,
        triggering_spans=spans,
        all_spans=existing_spans,
    )
    db.commit()
    db.refresh(trace)
    return trace, len(spans), correlated


def ingest_json_spans(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    call_short_id: str,
    agent_id: Optional[UUID] = None,
    spans: List[Dict[str, Any]],
) -> tuple[SyntheticCallTrace | None, int, bool]:
    """Convert simple JSON span payloads into OTLP-shaped records for ingest."""
    import uuid as _uuid

    otlp_spans: List[Dict[str, Any]] = []
    for idx, span in enumerate(spans):
        name = str(span.get("name") or "unknown")
        turn_number = int(span.get("turn_number") or 1)
        attrs: Dict[str, Any] = dict(span.get("attributes") or {})
        attrs.setdefault("gen_ai.operation.name", name.lower())
        attrs.setdefault("turn.number", turn_number)
        ttfb_ms = span.get("ttfb_ms")
        if ttfb_ms is not None:
            attrs.setdefault("metrics.ttfb", float(ttfb_ms) / 1000.0)
        otlp_spans.append(
            {
                "trace_id": f"json-{call_short_id}",
                "span_id": f"json-{idx}-{_uuid.uuid4().hex[:8]}",
                "name": name,
                "attributes": attrs,
            }
        )

    return ingest_otlp_spans(
        db,
        organization_id=organization_id,
        spans=otlp_spans,
        header_call_short_id=call_short_id,
        header_agent_id=str(agent_id) if agent_id else None,
        workspace_id=workspace_id,
    )


def finalize_trace(
    db: Session,
    *,
    call_short_id: str,
    tier1_turns: Optional[List[Dict[str, Any]]] = None,
) -> Optional[SyntheticCallTrace]:
    if ch_trace_ops.use_ch():
        return ch_trace_ops.finalize_trace_ch(
            db,
            call_short_id=call_short_id,
            tier1_turns=tier1_turns,
        )

    _require_pg_trace_storage(db)
    recording = (
        db.query(CallRecording)
        .filter(CallRecording.call_short_id == call_short_id)
        .first()
    )
    if not recording:
        logger.warning("finalize_trace: no CallRecording for call_short_id={}", call_short_id)
        return None

    trace = None
    if recording.evaluator_result_id:
        trace = (
            db.query(SyntheticCallTrace)
            .filter(SyntheticCallTrace.evaluator_result_id == recording.evaluator_result_id)
            .order_by(SyntheticCallTrace.created_at.desc())
            .first()
        )
    if not trace:
        trace = (
            db.query(SyntheticCallTrace)
            .filter(SyntheticCallTrace.call_short_id == call_short_id)
            .order_by(SyntheticCallTrace.created_at.desc())
            .first()
        )

    if not trace:
        if not recording.evaluator_result_id:
            return None
        result = (
            db.query(EvaluatorResult)
            .filter(EvaluatorResult.id == recording.evaluator_result_id)
            .first()
        )
        if not result:
            return None
        trace = open_trace(
            db,
            organization_id=recording.organization_id,
            workspace_id=recording.workspace_id,
            evaluator_result_id=result.id,
            agent_id=result.agent_id,
            persona_id=result.persona_id,
            scenario_id=result.scenario_id,
            evaluator_id=result.evaluator_id,
            call_recording_id=recording.id,
            call_short_id=call_short_id,
            transport="phone",
            provider_platform=recording.provider_platform or "vobiz",
        )

    if tier1_turns:
        record_tier1_turns(db, trace, tier1_turns)
        db.refresh(trace)

    trace.status = "closed"
    trace.ended_at = _utcnow()
    trace.call_recording_id = recording.id
    trace.call_short_id = call_short_id
    trace.failure_flags = _compute_failure_flags(trace)
    db.commit()
    db.refresh(trace)
    try:
        from app.services.trace_evaluations.live_trigger import maybe_schedule_closed_trace

        maybe_schedule_closed_trace(trace)
    except Exception:
        logger.exception("Live auto-eval schedule failed for finalized trace {}", trace.id)
    return trace


def load_trace_detail(
    db: Session,
    trace: SyntheticCallTrace,
    *,
    include_spans: bool = True,
) -> Dict[str, Any]:
    if ch_trace_ops.use_ch():
        return ch_trace_ops.load_trace_detail_ch(trace, include_spans=include_spans)

    _require_pg_trace_storage(db)
    payload = (
        db.query(SyntheticTracePayload)
        .filter(SyntheticTracePayload.synthetic_call_trace_id == trace.id)
        .first()
    )
    otel_payload = (
        db.query(SyntheticTraceOtelPayload)
        .filter(SyntheticTraceOtelPayload.synthetic_call_trace_id == trace.id)
        .first()
    )
    raw_spans = load_trace_spans(db, trace)
    scoped_spans = filter_spans_for_trace(raw_spans, call_short_id=trace.call_short_id)
    turns = resolve_trace_turns(
        trace,
        payload,
        otel_payload,
        preloaded_spans=scoped_spans,
    )
    annotated_spans = (
        annotate_spans_with_display_turn(scoped_spans, precomputed_turns=turns)
        if scoped_spans
        else []
    )
    otel_spans = annotated_spans if include_spans else []
    latency_summary = compute_trace_latency_summary(turns) if turns else {}
    trace_ids = collect_trace_ids(scoped_spans) if scoped_spans else []
    if not trace_ids and otel_payload:
        trace_ids = list(otel_payload.trace_ids or [])

    return {
        "trace": trace,
        "turns": turns,
        "otel_spans": otel_spans,
        "otel_trace_ids": trace_ids,
        "latency_summary": latency_summary,
        "pipeline_models": extract_pipeline_models(annotated_spans),
    }


def load_trace_spans_only(db: Session, trace: SyntheticCallTrace) -> Dict[str, Any]:
    if ch_trace_ops.use_ch():
        return ch_trace_ops.load_trace_spans_only_ch(trace)

    _require_pg_trace_storage(db)
    raw_spans = load_trace_spans(db, trace)
    scoped_spans = filter_spans_for_trace(raw_spans, call_short_id=trace.call_short_id)
    payload = (
        db.query(SyntheticTracePayload)
        .filter(SyntheticTracePayload.synthetic_call_trace_id == trace.id)
        .first()
    )
    otel_payload = (
        db.query(SyntheticTraceOtelPayload)
        .filter(SyntheticTraceOtelPayload.synthetic_call_trace_id == trace.id)
        .first()
    )
    turns = resolve_trace_turns(
        trace,
        payload,
        otel_payload,
        preloaded_spans=scoped_spans,
    )
    otel_spans = annotate_spans_with_display_turn(scoped_spans, precomputed_turns=turns)
    return {
        "otel_spans": otel_spans,
        "otel_trace_ids": collect_trace_ids(scoped_spans),
        "spans_storage": trace.spans_storage,
    }


def _apply_derived_turns(
    db: Session,
    trace: SyntheticCallTrace,
    scoped_spans: List[Dict[str, Any]],
) -> SyntheticCallTrace:
    payload = (
        db.query(SyntheticTracePayload)
        .filter(SyntheticTracePayload.synthetic_call_trace_id == trace.id)
        .first()
    )
    tier1_turns = list(payload.turns or []) if payload else []
    otel_turns = derive_turns_from_spans(scoped_spans)
    merged = merge_tier1_and_otel_turns(tier1_turns, otel_turns)

    if payload:
        payload.turns = merged
    else:
        db.add(
            SyntheticTracePayload(
                synthetic_call_trace_id=trace.id,
                workspace_id=trace.workspace_id,
                turns=merged,
            )
        )

    trace.turn_count = len(merged)
    trace.component_aggregates = compute_component_aggregates(
        merged,
        transport=trace.transport,
        existing_aggregates=trace.component_aggregates,
    )
    if otel_turns:
        trace.tier = "mixed" if tier1_turns else "component"
    _update_latency_aggregates(trace, merged)
    trace.derive_pending = False
    return trace


def derive_trace_turns(db: Session, *, trace_id: UUID) -> Optional[SyntheticCallTrace]:
    if ch_trace_ops.use_ch():
        return ch_trace_ops.derive_trace_turns_ch(db, trace_id=trace_id)

    _require_pg_trace_storage(db)
    from sqlalchemy import func

    from app.models.database import SyntheticTraceSpanBatch
    from app.workers.tasks.trace_tasks import close_and_offload_trace_task

    trace = (
        db.query(SyntheticCallTrace)
        .filter(SyntheticCallTrace.id == trace_id)
        .with_for_update(skip_locked=True)
        .first()
    )
    if not trace:
        return None

    max_seq_before = (
        db.query(func.max(SyntheticTraceSpanBatch.seq))
        .filter(SyntheticTraceSpanBatch.synthetic_call_trace_id == trace.id)
        .scalar()
    ) or 0

    raw_spans = load_trace_spans(db, trace)
    scoped_spans = filter_spans_for_trace(raw_spans, call_short_id=trace.call_short_id)
    trace = _apply_derived_turns(db, trace, scoped_spans)
    db.commit()
    db.refresh(trace)

    max_seq_after = (
        db.query(func.max(SyntheticTraceSpanBatch.seq))
        .filter(SyntheticTraceSpanBatch.synthetic_call_trace_id == trace.id)
        .scalar()
    ) or 0
    if max_seq_after > max_seq_before:
        trace.derive_pending = True
        db.commit()
        from app.services.synthetic_traces.ingest_pipeline import schedule_derive

        schedule_derive(trace.id)
    elif scoped_spans and spans_indicate_session_end(scoped_spans):
        close_and_offload_trace_task.delay(str(trace.id))

    return trace


def sweep_idle_traces(db: Session) -> int:
    if ch_trace_ops.use_ch():
        return ch_trace_ops.sweep_idle_traces_ch(db)

    _require_pg_trace_storage(db)
    idle_seconds = max(1, int(settings.TRACES_IDLE_CLOSE_SECONDS))
    cutoff = _utcnow() - timedelta(seconds=idle_seconds)
    rows = (
        db.query(SyntheticCallTrace)
        .filter(
            SyntheticCallTrace.status == "open",
            or_(
                and_(
                    SyntheticCallTrace.last_span_at.isnot(None),
                    SyntheticCallTrace.last_span_at < cutoff,
                ),
                and_(
                    SyntheticCallTrace.last_span_at.is_(None),
                    SyntheticCallTrace.started_at < cutoff,
                ),
            ),
        )
        .limit(200)
        .all()
    )
    from app.workers.tasks.trace_tasks import close_and_offload_trace_task

    count = 0
    for trace in rows:
        close_and_offload_trace_task.delay(str(trace.id))
        count += 1
    if count:
        backfill_missing_traces_from_call_recordings(
            db,
            organization_id=rows[0].organization_id,
            workspace_id=rows[0].workspace_id,
            limit=10,
        )
    return count


def close_and_offload_trace(db: Session, *, trace_id: UUID) -> Optional[SyntheticCallTrace]:
    if ch_trace_ops.use_ch():
        return ch_trace_ops.close_and_offload_trace_ch(db, trace_id=trace_id)

    _require_pg_trace_storage(db)
    trace = (
        db.query(SyntheticCallTrace)
        .filter(SyntheticCallTrace.id == trace_id)
        .with_for_update()
        .first()
    )
    if not trace:
        return None

    raw_spans = load_trace_spans(db, trace)
    scoped_spans = filter_spans_for_trace(raw_spans, call_short_id=trace.call_short_id)
    trace = _apply_derived_turns(db, trace, scoped_spans)

    s3_key = upload_trace_spans_to_s3(db, trace, scoped_spans)
    if s3_key:
        trace.spans_s3_key = s3_key
        trace.spans_storage = SPANS_STORAGE_S3
        delete_trace_batches(db, trace.id)
        delete_trace_s3_wal_batches(
            organization_id=trace.organization_id,
            workspace_id=trace.workspace_id,
            trace_id=trace.id,
        )
        otel_payload = (
            db.query(SyntheticTraceOtelPayload)
            .filter(SyntheticTraceOtelPayload.synthetic_call_trace_id == trace.id)
            .first()
        )
        if otel_payload:
            otel_payload.spans = []
            otel_payload.trace_ids = collect_trace_ids(scoped_spans)
    elif trace.spans_storage != SPANS_STORAGE_S3:
        trace.spans_storage = SPANS_STORAGE_BATCHES

    trace.status = "closed"
    trace.ended_at = _utcnow()
    trace.failure_flags = _compute_failure_flags(trace)
    trace.derive_pending = False
    db.commit()
    db.refresh(trace)
    try:
        from app.services.trace_evaluations.live_trigger import maybe_schedule_closed_trace

        maybe_schedule_closed_trace(trace)
    except Exception:
        logger.exception("Live auto-eval schedule failed for closed trace {}", trace.id)
    return trace


def build_otel_correlation(
    db: Session,
    result: EvaluatorResult,
    *,
    api_base_url: str,
) -> Dict[str, Any]:
    trace = None
    if result.synthetic_call_trace_id:
        trace = get_trace_by_id(
            db,
            organization_id=result.organization_id,
            trace_id=result.synthetic_call_trace_id,
        )
    if not trace:
        trace = get_trace_for_result(
            db,
            organization_id=result.organization_id,
            evaluator_result_id=result.id,
        )

    call_short_id = trace.call_short_id if trace else None
    if not call_short_id and result.call_data and isinstance(result.call_data, dict):
        call_short_id = result.call_data.get("call_short_id")

    otlp_endpoint = f"{api_base_url.rstrip('/')}{OBSERVABILITY_TRACES_API_PATH}"
    env_vars = {
        "EFFICIENTAI_OTLP_ENDPOINT": otlp_endpoint,
        "EFFICIENTAI_API_KEY": "<your-efficientai-api-key>",
    }
    if result.workspace_id:
        env_vars["EFFICIENTAI_WORKSPACE_ID"] = str(result.workspace_id)
    if call_short_id:
        env_vars["EFFICIENTAI_CALL_SHORT_ID"] = call_short_id

    span_attrs: Dict[str, str] = {
        "efficientai.evaluator_result_id": str(result.id),
        "efficientai.call_short_id": call_short_id or "",
        "efficientai.environment": "pre_prod",
    }
    if result.workspace_id:
        span_attrs["efficientai.workspace_id"] = str(result.workspace_id)

    return {
        "evaluator_result_id": result.id,
        "synthetic_call_trace_id": trace.id if trace else result.synthetic_call_trace_id,
        "call_short_id": call_short_id,
        "agent_id": result.agent_id,
        "otlp_endpoint": otlp_endpoint,
        "suggested_env_vars": env_vars,
        "suggested_span_attributes": span_attrs,
    }


def _update_latency_aggregates(trace: SyntheticCallTrace, turns: List[Dict[str, Any]]) -> None:
    summary = compute_trace_latency_summary(turns)
    if summary.get("response_latency_p50_ms") is not None:
        trace.response_latency_p50_ms = summary["response_latency_p50_ms"]
        trace.response_latency_p90_ms = summary.get("response_latency_p90_ms")
        trace.response_latency_p95_ms = summary.get("response_latency_p95_ms")


def _compute_failure_flags(trace: SyntheticCallTrace) -> List[str]:
    flags: List[str] = []
    if trace.turn_count == 0:
        flags.append("no_turns")
    if trace.response_latency_p95_ms and trace.response_latency_p95_ms > 3000:
        flags.append("high_latency")
    return flags
