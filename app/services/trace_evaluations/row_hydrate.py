"""Attach imported-trace metadata onto evaluation rows for list/detail UIs."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.database import CallRecording, TraceEvaluationRow
from app.services.clickhouse.client import clickhouse_enabled, get_client
from app.services.langfuse.store import _as_dict


def _duration_ms(started_at, ended_at) -> Optional[int]:
    if not started_at or not ended_at:
        return None
    try:
        return max(0, int((ended_at - started_at).total_seconds() * 1000))
    except Exception:
        return None


def _iso(value) -> Optional[str]:
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _langfuse_meta(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    trace_ids: List[UUID],
) -> Dict[str, Dict[str, Any]]:
    if not trace_ids or not clickhouse_enabled():
        return {}
    result = get_client().query(
        """
        SELECT
            trace_uuid,
            anyLast(status) AS status,
            anyLast(environment) AS environment,
            anyLast(started_at) AS started_at,
            anyLast(ended_at) AS ended_at,
            anyLast(span_count) AS span_count,
            anyLast(component_aggregates) AS component_aggregates,
            anyLast(external_trace_id) AS external_trace_id
        FROM langfuse_traces
        WHERE organization_id = {org_id:UUID}
          AND workspace_id = {ws_id:UUID}
          AND trace_uuid IN {ids:Array(UUID)}
        GROUP BY trace_uuid
        """,
        parameters={
            "org_id": organization_id,
            "ws_id": workspace_id,
            "ids": trace_ids,
        },
    )
    payload: Dict[str, Dict[str, Any]] = {}
    for row in result.result_rows:
        aggregates = _as_dict(row[6])
        name = aggregates.get("trace_name") or (str(row[7]) if row[7] else None)
        payload[str(row[0])] = {
            "name": name,
            "environment": row[2],
            "trace_status": row[1],
            "started_at": _iso(row[3]),
            "duration_ms": _duration_ms(row[3], row[4]),
            "span_count": int(row[5] or 0),
            "external_ref": str(row[7]) if row[7] else None,
        }
    return payload


def _otlp_meta(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    trace_ids: List[UUID],
) -> Dict[str, Dict[str, Any]]:
    if not trace_ids or not clickhouse_enabled():
        return {}
    result = get_client().query(
        """
        SELECT
            trace_uuid,
            anyLast(status) AS status,
            anyLast(environment) AS environment,
            anyLast(started_at) AS started_at,
            anyLast(ended_at) AS ended_at,
            anyLast(span_count) AS span_count,
            anyLast(turn_count) AS turn_count,
            anyLast(call_short_id) AS call_short_id,
            anyLast(transport) AS transport
        FROM call_traces
        WHERE organization_id = {org_id:UUID}
          AND workspace_id = {ws_id:UUID}
          AND trace_uuid IN {ids:Array(UUID)}
        GROUP BY trace_uuid
        """,
        parameters={
            "org_id": organization_id,
            "ws_id": workspace_id,
            "ids": trace_ids,
        },
    )
    payload: Dict[str, Dict[str, Any]] = {}
    for row in result.result_rows:
        short_id = str(row[7]) if row[7] else None
        payload[str(row[0])] = {
            "name": f"#{short_id}" if short_id else None,
            "environment": row[2],
            "trace_status": row[1],
            "started_at": _iso(row[3]),
            "duration_ms": _duration_ms(row[3], row[4]),
            "span_count": int(row[5] or 0),
            "turn_count": int(row[6] or 0),
            "external_ref": short_id,
            "transport": row[8],
        }
    return payload


def _webhook_meta(db: Session, *, workspace_id: UUID, trace_ids: List[UUID]) -> Dict[str, Dict[str, Any]]:
    if not trace_ids:
        return {}
    rows = (
        db.query(CallRecording)
        .filter(
            CallRecording.workspace_id == workspace_id,
            CallRecording.id.in_(trace_ids),
        )
        .all()
    )
    payload: Dict[str, Dict[str, Any]] = {}
    for recording in rows:
        payload[str(recording.id)] = {
            "name": f"#{recording.call_short_id}" if recording.call_short_id else None,
            "environment": recording.provider_platform,
            "trace_status": "closed" if recording.call_event == "call_ended" else "open",
            "started_at": _iso(recording.created_at),
            "duration_ms": None,
            "span_count": None,
            "external_ref": recording.call_short_id,
            "call_event": recording.call_event,
        }
    return payload


def hydrate_evaluation_rows(
    db: Session,
    rows: Iterable[TraceEvaluationRow],
) -> Dict[str, Dict[str, Any]]:
    grouped: Dict[str, List[TraceEvaluationRow]] = {}
    for row in rows:
        grouped.setdefault(row.trace_source, []).append(row)
    meta: Dict[str, Dict[str, Any]] = {}
    langfuse_rows = grouped.get("langfuse") or []
    if langfuse_rows:
        try:
            meta.update(
                _langfuse_meta(
                    organization_id=langfuse_rows[0].organization_id,
                    workspace_id=langfuse_rows[0].workspace_id,
                    trace_ids=[row.trace_id for row in langfuse_rows],
                )
            )
        except Exception:
            pass
    otlp_rows = grouped.get("otlp_trace") or []
    if otlp_rows:
        try:
            meta.update(
                _otlp_meta(
                    organization_id=otlp_rows[0].organization_id,
                    workspace_id=otlp_rows[0].workspace_id,
                    trace_ids=[row.trace_id for row in otlp_rows],
                )
            )
        except Exception:
            pass
    webhook_rows = grouped.get("webhook_call") or []
    if webhook_rows:
        meta.update(
            _webhook_meta(
                db,
                workspace_id=webhook_rows[0].workspace_id,
                trace_ids=[row.trace_id for row in webhook_rows],
            )
        )
    return meta
