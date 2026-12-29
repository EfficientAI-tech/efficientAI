"""Bulk ClickHouse writes and reads for imported Langfuse traces."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

from app.services.clickhouse.client import clickhouse_enabled, get_client
from app.services.langfuse.aggregates import aggregate_trace_detail, cost_payload
from app.services.langfuse.constants import CLICKHOUSE_FLUSH_ROWS, LANGFUSE_SOURCE
from app.services.langfuse.errors import ClickHouseMemoryLimitError, is_clickhouse_memory_limit
from app.services.synthetic_traces.clickhouse_store import (
    TraceRecord,
    _TRACE_COLUMNS,
    _TRACE_LIST_COLUMNS,
    _ch_to_dt,
    _decode_trace_cursor,
    _dt_to_ch,
    _encode_trace_cursor,
    _json_dumps,
    _json_loads,
    _row_to_trace,
    _utcnow,
)

_LANGFUSE_TRACES = "langfuse_traces"
_LANGFUSE_OBSERVATIONS = "langfuse_observations"
_READ_SETTINGS = {"max_threads": 1}
_TRACE_DETAIL_COLUMNS = [
    "trace_uuid",
    "organization_id",
    "workspace_id",
    "environment",
    "source",
    "external_trace_id",
    "import_job_id",
    "status",
    "started_at",
    "ended_at",
    "component_aggregates",
    "span_count",
    "updated_at",
]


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
    _insert_rows(_LANGFUSE_TRACES, rows, _TRACE_COLUMNS, flush_rows=flush_rows)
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
    _insert_rows(_LANGFUSE_OBSERVATIONS, rows, columns, flush_rows=flush_rows)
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
        "total_cost": aggregates.get("total_cost"),
    }


def _detail_cost_and_transcript(
    trace: TraceRecord,
    spans: List[Dict[str, Any]],
) -> Dict[str, Any]:
    if spans:
        return aggregate_trace_detail(spans)
    aggregates = _as_dict(trace.component_aggregates)
    return {
        "total_cost": aggregates.get("total_cost"),
        "input_tokens": aggregates.get("input_tokens") or 0,
        "output_tokens": aggregates.get("output_tokens") or 0,
        "cost_by_model": aggregates.get("cost_by_model") or {},
        "cost_by_type": aggregates.get("cost_by_type") or {},
        "cost_observations": aggregates.get("cost_observations") or [],
        "transcript": aggregates.get("transcript") or [],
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
        SELECT trace_uuid, span_id, parent_span_id, name
        FROM langfuse_observations
        WHERE workspace_id = {ws_id:UUID} AND trace_uuid IN {ids:Array(UUID)}
        ORDER BY received_at DESC
        LIMIT 1 BY trace_uuid, span_id
        """,
        parameters={"ws_id": workspace_id, "ids": trace_ids},
        settings=_READ_SETTINGS,
    )
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for row in result.result_rows:
        grouped.setdefault(str(row[0]), []).append(
            {
                "span_id": row[1],
                "parent_span_id": row[2],
                "name": row[3],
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
        "environment IS NOT NULL",
        "environment != ''",
    ]
    params: Dict[str, Any] = {
        "org_id": organization_id,
        "ws_id": workspace_id,
    }
    if import_job_id:
        conditions.append("import_job_id = {import_job_id:String}")
        params["import_job_id"] = import_job_id
    result = get_client().query(
        f"""
        SELECT DISTINCT environment
        FROM langfuse_traces
        WHERE {' AND '.join(conditions)}
        ORDER BY environment ASC
        """,
        parameters=params,
    )
    return [str(row[0]) for row in result.result_rows if row and row[0]]


def _imported_list_filters(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    import_job_id: Optional[str] = None,
    search: Optional[str] = None,
    environment: Optional[str] = None,
    min_span_count: Optional[int] = None,
) -> Tuple[str, Dict[str, Any]]:
    conditions = [
        "organization_id = {org_id:UUID}",
        "workspace_id = {ws_id:UUID}",
    ]
    params: Dict[str, Any] = {"org_id": organization_id, "ws_id": workspace_id}
    if import_job_id:
        conditions.append("import_job_id = {import_job_id:String}")
        params["import_job_id"] = import_job_id
    if search and search.strip():
        conditions.append(
            "("
            "positionCaseInsensitive(ifNull(external_trace_id, ''), {search:String}) > 0 "
            "OR positionCaseInsensitive(toString(trace_uuid), {search:String}) > 0 "
            "OR positionCaseInsensitive(ifNull(component_aggregates, ''), {search:String}) > 0"
            ")"
        )
        params["search"] = search.strip()
    if environment and environment.strip() and environment.strip().lower() != "all":
        conditions.append("environment = {environment:String}")
        params["environment"] = environment.strip()
    if min_span_count is not None and int(min_span_count) > 0:
        conditions.append("span_count >= {min_span_count:UInt32}")
        params["min_span_count"] = int(min_span_count)
    return " AND ".join(conditions), params


def _count_imported_traces(where: str, params: Dict[str, Any]) -> int:
    result = get_client().query(
        f"SELECT uniqExact(trace_uuid) FROM langfuse_traces WHERE {where}",
        parameters=params,
    )
    return int(result.result_rows[0][0]) if result.result_rows else 0


def _fetch_imported_traces_by_keys(
    *,
    where_clause: str,
    params: Dict[str, Any],
    keys: List[Tuple[UUID, Any]],
) -> List[TraceRecord]:
    if not keys:
        return []
    cols = ", ".join(_TRACE_LIST_COLUMNS)
    fetch_params = dict(params)
    fetch_params["page_ids"] = [trace_id for trace_id, _started in keys]
    fetch_params["page_started"] = [
        _dt_to_ch(_ch_to_dt(started) or started) for _trace_id, started in keys
    ]
    result = get_client().query(
        f"SELECT {cols} FROM langfuse_traces "
        f"WHERE ({where_clause}) "
        f"AND trace_uuid IN {{page_ids:Array(UUID)}} "
        f"AND started_at IN {{page_started:Array(DateTime64(3))}} "
        f"ORDER BY updated_at DESC LIMIT 1 BY trace_uuid",
        parameters=fetch_params,
    )
    by_id = {
        trace.id: trace
        for trace in (
            _row_to_trace(row, list(result.column_names)) for row in result.result_rows
        )
    }
    return [by_id[trace_id] for trace_id, _started in keys if trace_id in by_id]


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
    client = get_client()
    where, params = _imported_list_filters(
        organization_id=organization_id,
        workspace_id=workspace_id,
        import_job_id=import_job_id,
        search=search,
        environment=environment,
        min_span_count=min_span_count,
    )
    latest_keys = (
        f"SELECT trace_uuid, started_at FROM langfuse_traces WHERE {where} "
        f"ORDER BY updated_at DESC LIMIT 1 BY trace_uuid"
    )

    if cursor:
        started_at, trace_id = _decode_trace_cursor(cursor)
        params["cursor_started"] = _dt_to_ch(started_at)
        params["cursor_id"] = trace_id
        cursor_where = (
            f"started_at < {{cursor_started:DateTime64(3)}} "
            f"OR (started_at = {{cursor_started:DateTime64(3)}} AND trace_uuid < {{cursor_id:UUID}})"
        )
        result = client.query(
            f"SELECT trace_uuid, started_at FROM ({latest_keys}) "
            f"WHERE {cursor_where} "
            f"ORDER BY started_at DESC, trace_uuid DESC LIMIT {limit + 1}",
            parameters=params,
        )
        page_keys = [(UUID(str(row[0])), row[1]) for row in result.result_rows]
        has_more = len(page_keys) > limit
        if has_more:
            page_keys = page_keys[:limit]
        rows = _fetch_imported_traces_by_keys(
            where_clause=where, params=params, keys=page_keys
        )
        next_cursor = _encode_trace_cursor(rows[-1]) if has_more and rows else None
        return rows, None, next_cursor, has_more

    total = _count_imported_traces(where, params)
    result = client.query(
        f"SELECT trace_uuid, started_at FROM ({latest_keys}) "
        f"ORDER BY started_at DESC, trace_uuid DESC LIMIT {limit} OFFSET {skip}",
        parameters=params,
    )
    page_keys = [(UUID(str(row[0])), row[1]) for row in result.result_rows]
    rows = _fetch_imported_traces_by_keys(
        where_clause=where, params=params, keys=page_keys
    )
    return rows, total, None, False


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


def _imported_trace_exists(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    trace_id: UUID,
) -> bool:
    if not clickhouse_enabled():
        return False
    result = get_client().query(
        "SELECT 1 FROM langfuse_traces "
        "WHERE organization_id = {org_id:UUID} "
        "AND workspace_id = {ws_id:UUID} "
        "AND trace_uuid = {trace_id:UUID} "
        "LIMIT 1",
        parameters={
            "org_id": organization_id,
            "ws_id": workspace_id,
            "trace_id": trace_id,
        },
        settings=_READ_SETTINGS,
    )
    return bool(result.result_rows)


def _get_imported_trace_record(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    trace_id: UUID,
) -> Optional[TraceRecord]:
    if not clickhouse_enabled():
        return None
    cols = ", ".join(_TRACE_DETAIL_COLUMNS)
    result = get_client().query(
        f"SELECT {cols} FROM langfuse_traces "
        "WHERE organization_id = {org_id:UUID} "
        "AND workspace_id = {ws_id:UUID} "
        "AND trace_uuid = {trace_id:UUID} "
        "ORDER BY updated_at DESC LIMIT 1",
        parameters={
            "org_id": organization_id,
            "ws_id": workspace_id,
            "trace_id": trace_id,
        },
        settings=_READ_SETTINGS,
    )
    if not result.result_rows:
        return None
    return _row_to_trace(result.result_rows[0], list(result.column_names))


def _get_imported_observations(
    *,
    workspace_id: UUID,
    trace_id: UUID,
) -> List[Dict[str, Any]]:
    result = get_client().query(
        """
        SELECT span_id, parent_span_id, name, kind, start_time_unix_nano,
               end_time_unix_nano, attributes, status_code, status_message
        FROM langfuse_observations
        WHERE workspace_id = {ws_id:UUID} AND trace_uuid = {trace_id:UUID}
        ORDER BY span_id, received_at DESC
        LIMIT 1 BY span_id
        """,
        parameters={"ws_id": workspace_id, "trace_id": trace_id},
        settings=_READ_SETTINGS,
    )
    spans: List[Dict[str, Any]] = []
    for row in result.result_rows:
        span: Dict[str, Any] = {
            "span_id": row[0],
            "parent_span_id": row[1],
            "name": row[2],
            "kind": row[3],
            "start_time_unix_nano": row[4],
            "end_time_unix_nano": row[5],
            "attributes": _as_dict(row[6]),
            "events": [],
        }
        if row[7]:
            span["status"] = {"code": row[7], "message": row[8]}
        spans.append(span)
    spans.sort(key=lambda span: int(span.get("start_time_unix_nano") or 0))
    return spans


def delete_imported_trace(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    trace_id: UUID,
) -> bool:
    if not _imported_trace_exists(
        organization_id=organization_id,
        workspace_id=workspace_id,
        trace_id=trace_id,
    ):
        return False
    params = {
        "org_id": organization_id,
        "ws_id": workspace_id,
        "trace_id": trace_id,
    }
    client = get_client()
    client.command(
        "ALTER TABLE langfuse_observations DELETE WHERE "
        "workspace_id = {ws_id:UUID} AND trace_uuid = {trace_id:UUID}",
        parameters=params,
    )
    client.command(
        "ALTER TABLE langfuse_traces DELETE WHERE "
        "organization_id = {org_id:UUID} AND workspace_id = {ws_id:UUID} "
        "AND trace_uuid = {trace_id:UUID}",
        parameters=params,
    )
    return True


def delete_imported_traces_for_job(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    import_job_id: str,
) -> int:
    if not clickhouse_enabled():
        return 0
    params = {
        "org_id": organization_id,
        "ws_id": workspace_id,
        "import_job_id": import_job_id,
    }
    client = get_client()
    count_result = client.query(
        "SELECT uniqExact(trace_uuid) FROM langfuse_traces "
        "WHERE organization_id = {org_id:UUID} "
        "AND workspace_id = {ws_id:UUID} "
        "AND import_job_id = {import_job_id:String}",
        parameters=params,
    )
    deleted = int(count_result.result_rows[0][0]) if count_result.result_rows else 0
    if deleted == 0:
        return 0
    client.command(
        "ALTER TABLE langfuse_observations DELETE WHERE "
        "workspace_id = {ws_id:UUID} AND trace_uuid IN ("
        "SELECT trace_uuid FROM langfuse_traces "
        "WHERE organization_id = {org_id:UUID} "
        "AND workspace_id = {ws_id:UUID} "
        "AND import_job_id = {import_job_id:String})",
        parameters=params,
    )
    client.command(
        "ALTER TABLE langfuse_traces DELETE WHERE "
        "organization_id = {org_id:UUID} AND workspace_id = {ws_id:UUID} "
        "AND import_job_id = {import_job_id:String}",
        parameters=params,
    )
    return deleted


def get_imported_trace(
    *,
    organization_id: UUID,
    workspace_id: UUID,
    trace_id: UUID,
) -> Optional[Dict[str, Any]]:
    trace = _get_imported_trace_record(
        organization_id=organization_id,
        workspace_id=workspace_id,
        trace_id=trace_id,
    )
    if trace is None or trace.workspace_id != workspace_id:
        return None
    spans = _get_imported_observations(workspace_id=workspace_id, trace_id=trace.id)
    summary = summarize_imported_trace(trace, spans)
    detail = _detail_cost_and_transcript(trace, spans)
    summary["cost"] = cost_payload(detail)
    summary["usage"] = {
        "input_tokens": detail.get("input_tokens") or 0,
        "output_tokens": detail.get("output_tokens") or 0,
    }
    summary["transcript"] = detail.get("transcript") or []
    summary["total_cost"] = detail.get("total_cost")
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
    if not _imported_trace_exists(
        organization_id=organization_id,
        workspace_id=workspace_id,
        trace_id=trace_id,
    ):
        return None
    if not clickhouse_enabled():
        return None
    result = get_client().query(
        """
        SELECT span_id, parent_span_id, name, kind, start_time_unix_nano,
               end_time_unix_nano, attributes, events, status_code, status_message
        FROM langfuse_observations
        WHERE workspace_id = {ws_id:UUID}
          AND trace_uuid = {trace_id:UUID}
          AND span_id = {span_id:String}
        ORDER BY received_at DESC
        LIMIT 1
        """,
        parameters={"ws_id": workspace_id, "trace_id": trace_id, "span_id": span_id},
        settings=_READ_SETTINGS,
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
