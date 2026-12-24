"""Bulk ClickHouse writes and reads for imported Langfuse traces."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from app.services.clickhouse.client import clickhouse_enabled, get_client
from app.services.langfuse.constants import CLICKHOUSE_FLUSH_ROWS, LANGFUSE_SOURCE
from app.services.langfuse.errors import ClickHouseMemoryLimitError, is_clickhouse_memory_limit
from app.services.synthetic_traces.clickhouse_store import (
    TraceRecord,
    _TRACE_COLUMNS,
    _dt_to_ch,
    _json_dumps,
    _json_loads,
    _row_to_trace,
    _utcnow,
    delete_trace_record,
    get_observations,
    get_trace_by_id,
    list_traces,
)


def _header_row(trace: TraceRecord) -> list:
    now = _utcnow()
    return [
        trace.id,
        trace.organization_id,
        trace.workspace_id,
        trace.evaluator_result_id,
        trace.agent_id,
        trace.persona_id,
        trace.scenario_id,
        trace.evaluator_id,
        trace.call_recording_id,
        trace.call_short_id,
        trace.environment,
        trace.provider_platform,
        trace.source or LANGFUSE_SOURCE,
        trace.external_trace_id,
        trace.import_job_id,
        trace.transport,
        trace.tier,
        trace.status,
        _dt_to_ch(trace.started_at),
        _dt_to_ch(trace.ended_at) if trace.ended_at else None,
        trace.turn_count,
        trace.response_latency_p50_ms,
        trace.response_latency_p90_ms,
        trace.response_latency_p95_ms,
        _json_dumps(trace.component_aggregates),
        _json_dumps(trace.failure_flags),
        trace.spans_s3_key,
        trace.spans_storage,
        trace.span_count,
        _dt_to_ch(trace.last_span_at) if trace.last_span_at else None,
        _json_dumps(trace.turns),
        _dt_to_ch(now),
    ]


def _insert_rows(
    table: str,
    rows: List[list],
    column_names: List[str],
    *,
    flush_rows: int,
) -> None:
    if not rows:
        return
    client = get_client()
    batch_size = max(1, int(flush_rows or CLICKHOUSE_FLUSH_ROWS))
    settings = {"max_insert_block_size": batch_size}
    for offset in range(0, len(rows), batch_size):
        try:
            client.insert(
                table,
                rows[offset : offset + batch_size],
                column_names=column_names,
                settings=settings,
            )
        except Exception as exc:
            if is_clickhouse_memory_limit(exc):
                raise ClickHouseMemoryLimitError() from exc
            raise


def bulk_upsert_headers(
    traces: List[TraceRecord],
    *,
    flush_rows: int = CLICKHOUSE_FLUSH_ROWS,
) -> int:
    if not traces or not clickhouse_enabled():
        return 0
    rows = [_header_row(trace) for trace in traces]
    _insert_rows("call_traces", rows, _TRACE_COLUMNS, flush_rows=flush_rows)
    return len(rows)


def bulk_insert_observations(
    *,
    workspace_id: UUID,
    spans: List[Dict[str, Any]],
    flush_rows: int = CLICKHOUSE_FLUSH_ROWS,
) -> int:
    if not spans or not clickhouse_enabled():
        return 0
    rows = []
    for span in spans:
        span_id = str(span.get("span_id") or "")
        trace_uuid = span.get("trace_uuid")
        if not span_id or not trace_uuid:
            continue
        received = span.get("received_at") or datetime.now(timezone.utc)
        status = span.get("status") if isinstance(span.get("status"), dict) else {}
        rows.append(
            [
                workspace_id,
                trace_uuid,
                span_id,
                span.get("parent_span_id"),
                str(span.get("name") or ""),
                span.get("kind"),
                int(span.get("start_time_unix_nano") or 0),
                int(span.get("end_time_unix_nano") or 0),
                json.dumps(span.get("attributes") or {}, default=str),
                json.dumps(span.get("events") or [], default=str),
                status.get("code") or span.get("status_code"),
                status.get("message") or span.get("status_message"),
                _dt_to_ch(received),
            ]
        )
    if not rows:
        return 0
    columns = [
        "workspace_id",
        "trace_uuid",
        "span_id",
        "parent_span_id",
        "name",
        "kind",
        "start_time_unix_nano",
        "end_time_unix_nano",
        "attributes",
        "events",
        "status_code",
        "status_message",
        "received_at",
    ]
    _insert_rows("trace_observations", rows, columns, flush_rows=flush_rows)
    return len(rows)


def _as_dict(value: Any) -> Dict[str, Any]:
    if isinstance(value, dict):
        return value
    loaded = _json_loads(value) if isinstance(value, str) else None
    return loaded if isinstance(loaded, dict) else {}


def _root_span(spans: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not spans:
        return None
    by_id = {str(span.get("span_id")): span for span in spans}
    for span in spans:
        parent = span.get("parent_span_id")
        if not parent or str(parent) not in by_id:
            return span
    return spans[0]


def summarize_imported_trace(
    trace: TraceRecord,
    spans: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    aggregates = _as_dict(trace.component_aggregates)
    root = _root_span(spans or [])
    root_attrs = _as_dict((root or {}).get("attributes"))
    metadata = _as_dict(root_attrs.get("langfuse.metadata"))
    name = (
        aggregates.get("trace_name")
        or metadata.get("attributes.langfuse.trace.name")
        or (root or {}).get("name")
        or trace.external_trace_id
    )
    tags = aggregates.get("tags") or root_attrs.get("langfuse.tags") or []
    if isinstance(tags, str):
        tags = [tags]
    duration_ms = None
    if trace.started_at and trace.ended_at:
        duration_ms = max(0, int((trace.ended_at - trace.started_at).total_seconds() * 1000))
    return {
        "id": str(trace.id),
        "external_trace_id": trace.external_trace_id,
        "import_job_id": trace.import_job_id,
        "name": name,
        "environment": trace.environment,
        "started_at": trace.started_at.isoformat() if trace.started_at else None,
        "ended_at": trace.ended_at.isoformat() if trace.ended_at else None,
        "duration_ms": duration_ms,
        "span_count": trace.span_count,
        "status": trace.status,
        "user_id": aggregates.get("user_id") or root_attrs.get("langfuse.user_id"),
        "session_id": aggregates.get("session_id") or root_attrs.get("langfuse.session_id"),
        "tags": tags,
        "models": aggregates.get("models") or [],
        "input_preview": aggregates.get("root_input") or root_attrs.get("input"),
        "output_preview": aggregates.get("root_output") or root_attrs.get("output"),
    }


def _load_spans_for_traces(
    *,
    workspace_id: UUID,
    trace_ids: List[UUID],
) -> Dict[str, List[Dict[str, Any]]]:
    if not trace_ids or not clickhouse_enabled():
        return {}
    result = get_client().query(
        """
        SELECT trace_uuid, span_id, parent_span_id, name, kind, start_time_unix_nano,
               end_time_unix_nano, attributes
        FROM trace_observations FINAL
        WHERE workspace_id = {ws_id:UUID} AND trace_uuid IN {ids:Array(UUID)}
        ORDER BY start_time_unix_nano ASC
        """,
        parameters={"ws_id": workspace_id, "ids": trace_ids},
    )
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for row in result.result_rows:
        grouped.setdefault(str(row[0]), []).append(
            {
                "span_id": row[1],
                "parent_span_id": row[2],
                "name": row[3],
                "kind": row[4],
                "start_time_unix_nano": row[5],
                "end_time_unix_nano": row[6],
                "attributes": _as_dict(row[7]),
            }
        )
    return grouped


def enrich_imported_traces(
    rows: List[TraceRecord],
    *,
    workspace_id: UUID,
) -> List[Dict[str, Any]]:
    missing_ids = [
        row.id
        for row in rows
        if not _as_dict(row.component_aggregates).get("trace_name")
    ]
    spans_by_trace = _load_spans_for_traces(
        workspace_id=workspace_id,
        trace_ids=missing_ids,
    )
    return [
        summarize_imported_trace(row, spans_by_trace.get(str(row.id)) or [])
        for row in rows
    ]


def list_imported_environments(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    import_job_id: Optional[str] = None,
) -> List[str]:
    if not clickhouse_enabled():
        return []
    conditions = [
        "organization_id = {org_id:UUID}",
        "workspace_id = {ws_id:UUID}",
        "source = {source:String}",
        "environment IS NOT NULL",
        "environment != ''",
    ]
    params: Dict[str, Any] = {
        "org_id": organization_id,
        "ws_id": workspace_id,
        "source": LANGFUSE_SOURCE,
    }
    if import_job_id:
        conditions.append("import_job_id = {import_job_id:String}")
        params["import_job_id"] = import_job_id
    result = get_client().query(
        f"""
        SELECT DISTINCT environment
        FROM call_traces FINAL
        WHERE {' AND '.join(conditions)}
        ORDER BY environment ASC
        """,
        parameters=params,
    )
    return [str(row[0]) for row in result.result_rows if row and row[0]]


def list_imported_traces(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    skip: int = 0,
    limit: int = 50,
    cursor: Optional[str] = None,
    import_job_id: Optional[str] = None,
    search: Optional[str] = None,
    environment: Optional[str] = None,
    min_span_count: Optional[int] = None,
) -> Tuple[List[TraceRecord], Optional[int], Optional[str], bool]:
    return list_traces(
        organization_id=organization_id,
        workspace_id=workspace_id,
        skip=skip,
        limit=limit,
        cursor=cursor,
        source=LANGFUSE_SOURCE,
        exclude_imported=False,
        import_job_id=import_job_id,
        search=search,
        environment=environment,
        min_span_count=min_span_count,
    )


def list_imported_trace_ids_for_job(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    import_job_id: str,
) -> List[UUID]:
    ids: List[UUID] = []
    skip = 0
    while True:
        rows, total, _, _ = list_imported_traces(
            organization_id=organization_id,
            workspace_id=workspace_id,
            skip=skip,
            limit=200,
            import_job_id=import_job_id,
        )
        ids.extend(row.id for row in rows)
        skip += len(rows)
        if not rows or (total is not None and skip >= total):
            break
    return ids


def delete_imported_trace(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    trace_id: UUID,
) -> bool:
    trace = get_trace_by_id(
        organization_id=organization_id,
        workspace_id=workspace_id,
        trace_id=trace_id,
    )
    if trace is None or (trace.source or "live") != LANGFUSE_SOURCE:
        return False
    return delete_trace_record(
        organization_id=organization_id,
        workspace_id=workspace_id,
        trace_id=trace_id,
    )


def delete_imported_traces_for_job(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    import_job_id: str,
) -> int:
    deleted = 0
    for trace_id in list_imported_trace_ids_for_job(
        organization_id=organization_id,
        workspace_id=workspace_id,
        import_job_id=import_job_id,
    ):
        if delete_imported_trace(
            organization_id=organization_id,
            workspace_id=workspace_id,
            trace_id=trace_id,
        ):
            deleted += 1
    return deleted


def get_imported_trace(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    trace_id: UUID,
) -> Optional[Dict[str, Any]]:
    trace = get_trace_by_id(
        organization_id=organization_id,
        workspace_id=workspace_id,
        trace_id=trace_id,
    )
    if trace is None or trace.workspace_id != workspace_id:
        return None
    if (trace.source or "live") != LANGFUSE_SOURCE:
        return None
    spans = get_observations(trace.id, workspace_id=workspace_id)
    summary = summarize_imported_trace(trace, spans)
    summary["spans"] = [_span_without_io(span) for span in spans]
    return summary


_IO_ATTRIBUTE_KEYS = ("input", "output")


def _span_without_io(span: Dict[str, Any]) -> Dict[str, Any]:
    attrs = dict(span.get("attributes") or {})
    for key in _IO_ATTRIBUTE_KEYS:
        attrs.pop(key, None)
    stripped = dict(span)
    stripped["attributes"] = attrs
    return stripped


def get_imported_observation(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    trace_id: UUID,
    span_id: str,
) -> Optional[Dict[str, Any]]:
    trace = get_trace_by_id(
        organization_id=organization_id,
        workspace_id=workspace_id,
        trace_id=trace_id,
    )
    if trace is None or trace.workspace_id != workspace_id:
        return None
    if (trace.source or "live") != LANGFUSE_SOURCE:
        return None
    if not clickhouse_enabled():
        return None
    result = get_client().query(
        """
        SELECT span_id, parent_span_id, name, kind, start_time_unix_nano,
               end_time_unix_nano, attributes, events, status_code, status_message
        FROM trace_observations FINAL
        WHERE workspace_id = {ws_id:UUID}
          AND trace_uuid = {trace_id:UUID}
          AND span_id = {span_id:String}
        LIMIT 1
        """,
        parameters={"ws_id": workspace_id, "trace_id": trace.id, "span_id": span_id},
    )
    if not result.result_rows:
        return None
    row = result.result_rows[0]
    span: Dict[str, Any] = {
        "span_id": row[0],
        "parent_span_id": row[1],
        "name": row[2],
        "kind": row[3],
        "start_time_unix_nano": row[4],
        "end_time_unix_nano": row[5],
        "attributes": _as_dict(row[6]),
        "events": _json_loads(row[7]) or [],
    }
    if row[8]:
        span["status"] = {"code": row[8], "message": row[9]}
    return span
