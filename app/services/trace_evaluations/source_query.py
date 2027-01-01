"""Keyset listing of traces that a materializer can turn into evaluation rows."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.database import CallRecording, CallRecordingSource
from app.services.clickhouse.client import clickhouse_enabled, get_client
from app.services.langfuse.constants import LANGFUSE_SOURCE
from app.services.synthetic_traces.clickhouse_store import _dt_to_ch

CHUNK_SIZE = 5000


def _cursor_predicate(cursor: Optional[Dict[str, Any]], params: Dict[str, Any]) -> str:
    if not cursor or not cursor.get("started_at") or not cursor.get("trace_id"):
        return ""
    params["cursor_started"] = cursor["started_at"]
    params["cursor_id"] = str(cursor["trace_id"])
    return (
        "(max(started_at), trace_uuid) < "
        "({cursor_started:DateTime64(3)}, {cursor_id:UUID})"
    )


def _having_clause(*predicates: str) -> str:
    parts = [part for part in predicates if part]
    if not parts:
        return ""
    return "HAVING " + " AND ".join(parts)


def list_langfuse_eval_keys(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    import_job_id: UUID,
    cursor: Optional[Dict[str, Any]] = None,
    limit: int = CHUNK_SIZE,
) -> List[Tuple[UUID, datetime, Optional[str]]]:
    if not clickhouse_enabled():
        return []
    params: Dict[str, Any] = {
        "org_id": organization_id,
        "ws_id": workspace_id,
        "job_id": str(import_job_id),
    }
    having = _having_clause(
        "anyLast(status) IN ('closed', 'finalized')",
        _cursor_predicate(cursor, params),
    )
    result = get_client().query(
        f"""
        SELECT trace_uuid, max(started_at) AS max_started_at,
               anyLast(external_trace_id) AS external_trace_id
        FROM langfuse_traces
        WHERE organization_id = {{org_id:UUID}}
          AND workspace_id = {{ws_id:UUID}}
          AND import_job_id = {{job_id:String}}
        GROUP BY trace_uuid
        {having}
        ORDER BY max_started_at DESC, trace_uuid DESC
        LIMIT {int(limit)}
        """,
        parameters=params,
    )
    rows: List[Tuple[UUID, datetime, Optional[str]]] = []
    for row in result.result_rows:
        rows.append((UUID(str(row[0])), row[1], str(row[2]) if row[2] else None))
    return rows


def _otlp_filters(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    window_start: Optional[datetime],
    window_end: Optional[datetime],
    modality: str,
    search: Optional[str],
) -> Tuple[str, Dict[str, Any]]:
    conditions = [
        "organization_id = {org_id:UUID}",
        "workspace_id = {ws_id:UUID}",
        "status IN ('closed', 'finalized')",
        "evaluator_result_id IS NULL",
        f"(source IS NULL OR source != '{LANGFUSE_SOURCE}')",
        "transport != 'websocket'",
    ]
    params: Dict[str, Any] = {"org_id": organization_id, "ws_id": workspace_id}
    if window_start is not None:
        conditions.append("started_at >= {window_start:DateTime64(3)}")
        params["window_start"] = _dt_to_ch(window_start)
    if window_end is not None:
        conditions.append("started_at <= {window_end:DateTime64(3)}")
        params["window_end"] = _dt_to_ch(window_end)
    if search and search.strip():
        conditions.append(
            "(positionCaseInsensitive(ifNull(call_short_id, ''), {search:String}) > 0 "
            "OR positionCaseInsensitive(toString(trace_uuid), {search:String}) > 0)"
        )
        params["search"] = search.strip()
    if modality == "chat":
        conditions.append("transport IN ('custom', 'chat')")
    elif modality == "voice":
        conditions.append("transport IN ('phone', 'webrtc', 'sip', 'voice')")
    return " AND ".join(conditions), params


def list_otlp_eval_keys(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    window_start: Optional[datetime] = None,
    window_end: Optional[datetime] = None,
    modality: str = "all",
    search: Optional[str] = None,
    cursor: Optional[Dict[str, Any]] = None,
    limit: int = CHUNK_SIZE,
) -> List[Tuple[UUID, datetime, Optional[str], Optional[str]]]:
    if not clickhouse_enabled():
        return []
    where, params = _otlp_filters(
        organization_id=organization_id,
        workspace_id=workspace_id,
        window_start=window_start,
        window_end=window_end,
        modality=modality,
        search=search,
    )
    having = _having_clause(_cursor_predicate(cursor, params))
    result = get_client().query(
        f"""
        SELECT trace_uuid, max(started_at) AS max_started_at,
               anyLast(call_short_id) AS short_id,
               anyLast(transport) AS trace_transport
        FROM call_traces
        WHERE {where}
        GROUP BY trace_uuid
        {having}
        ORDER BY max_started_at DESC, trace_uuid DESC
        LIMIT {int(limit)}
        """,
        parameters=params,
    )
    rows: List[Tuple[UUID, datetime, Optional[str], Optional[str]]] = []
    for row in result.result_rows:
        transport = str(row[3] or "")
        modality_value = "chat" if transport == "websocket" else "voice"
        rows.append(
            (
                UUID(str(row[0])),
                row[1],
                str(row[2]) if row[2] else None,
                modality_value,
            )
        )
    return rows


def count_otlp_eval_traces(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    window_start: Optional[datetime] = None,
    window_end: Optional[datetime] = None,
    modality: str = "all",
    search: Optional[str] = None,
) -> int:
    if not clickhouse_enabled():
        return 0
    where, params = _otlp_filters(
        organization_id=organization_id,
        workspace_id=workspace_id,
        window_start=window_start,
        window_end=window_end,
        modality=modality,
        search=search,
    )
    result = get_client().query(
        f"SELECT uniqExact(trace_uuid) FROM call_traces WHERE {where}",
        parameters=params,
    )
    return int(result.result_rows[0][0]) if result.result_rows else 0


def list_webhook_eval_rows(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    window_start: Optional[datetime] = None,
    window_end: Optional[datetime] = None,
    search: Optional[str] = None,
    cursor: Optional[Dict[str, Any]] = None,
    limit: int = CHUNK_SIZE,
) -> List[CallRecording]:
    query = db.query(CallRecording).filter(
        CallRecording.organization_id == organization_id,
        CallRecording.workspace_id == workspace_id,
        CallRecording.call_event == "call_ended",
        CallRecording.evaluator_result_id.is_(None),
        CallRecording.source == CallRecordingSource.WEBHOOK,
    )
    if window_start is not None:
        query = query.filter(CallRecording.created_at >= window_start)
    if window_end is not None:
        query = query.filter(CallRecording.created_at <= window_end)
    if search and search.strip():
        needle = f"%{search.strip()}%"
        query = query.filter(CallRecording.call_short_id.ilike(needle))
    if cursor and cursor.get("started_at") and cursor.get("trace_id"):
        started = cursor["started_at"]
        if isinstance(started, str):
            started = datetime.fromisoformat(started.replace("Z", "+00:00"))
        query = query.filter(
            (CallRecording.created_at < started)
            | (
                (CallRecording.created_at == started)
                & (CallRecording.id < UUID(str(cursor["trace_id"])))
            )
        )
    return (
        query.order_by(CallRecording.created_at.desc(), CallRecording.id.desc())
        .limit(limit)
        .all()
    )


def count_webhook_eval_rows(
    db: Session,
    *,
    organization_id: UUID,
    workspace_id: UUID,
    window_start: Optional[datetime] = None,
    window_end: Optional[datetime] = None,
    search: Optional[str] = None,
) -> int:
    query = db.query(CallRecording).filter(
        CallRecording.organization_id == organization_id,
        CallRecording.workspace_id == workspace_id,
        CallRecording.call_event == "call_ended",
        CallRecording.evaluator_result_id.is_(None),
        CallRecording.source == CallRecordingSource.WEBHOOK,
    )
    if window_start is not None:
        query = query.filter(CallRecording.created_at >= window_start)
    if window_end is not None:
        query = query.filter(CallRecording.created_at <= window_end)
    if search and search.strip():
        needle = f"%{search.strip()}%"
        query = query.filter(CallRecording.call_short_id.ilike(needle))
    return int(query.count())
