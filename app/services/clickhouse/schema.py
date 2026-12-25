"""Idempotent ClickHouse DDL for call traces."""

from __future__ import annotations

import time

from loguru import logger

from app.services.clickhouse.client import clickhouse_enabled, get_client

CALL_TRACES_DDL = """
CREATE TABLE IF NOT EXISTS call_traces
(
    trace_uuid UUID,
    organization_id UUID,
    workspace_id UUID,
    evaluator_result_id Nullable(UUID),
    agent_id Nullable(UUID),
    persona_id Nullable(UUID),
    scenario_id Nullable(UUID),
    evaluator_id Nullable(UUID),
    call_recording_id Nullable(UUID),
    call_short_id Nullable(String),
    environment String DEFAULT 'pre_prod',
    provider_platform Nullable(String),
    source String DEFAULT 'live',
    external_trace_id Nullable(String),
    import_job_id Nullable(String),
    transport String DEFAULT 'phone',
    tier String DEFAULT 'black_box',
    status String DEFAULT 'open',
    started_at DateTime64(3),
    ended_at Nullable(DateTime64(3)),
    turn_count UInt32 DEFAULT 0,
    response_latency_p50_ms Nullable(Float64),
    response_latency_p90_ms Nullable(Float64),
    response_latency_p95_ms Nullable(Float64),
    component_aggregates Nullable(String),
    failure_flags Nullable(String),
    spans_s3_key Nullable(String),
    spans_storage String DEFAULT 'clickhouse',
    span_count UInt32 DEFAULT 0,
    last_span_at Nullable(DateTime64(3)),
    turns Nullable(String),
    updated_at DateTime64(3) DEFAULT now64(3),
    INDEX idx_trace_uuid trace_uuid TYPE bloom_filter GRANULARITY 4,
    INDEX idx_call_short_id call_short_id TYPE bloom_filter GRANULARITY 4,
    INDEX idx_evaluator_result evaluator_result_id TYPE bloom_filter GRANULARITY 4
)
ENGINE = ReplacingMergeTree(updated_at)
PARTITION BY toYYYYMM(started_at)
ORDER BY (workspace_id, started_at, trace_uuid)
"""

TRACE_OBSERVATIONS_DDL = """
CREATE TABLE IF NOT EXISTS trace_observations
(
    workspace_id UUID,
    trace_uuid UUID,
    span_id String,
    parent_span_id Nullable(String),
    name String,
    kind Nullable(String),
    start_time_unix_nano UInt64,
    end_time_unix_nano UInt64,
    attributes String,
    events String,
    status_code Nullable(String),
    status_message Nullable(String),
    received_at DateTime64(3) DEFAULT now64(3)
)
ENGINE = ReplacingMergeTree(received_at)
PARTITION BY toYYYYMM(received_at)
ORDER BY (workspace_id, trace_uuid, span_id)
"""

LANGFUSE_TRACES_DDL = """
CREATE TABLE IF NOT EXISTS langfuse_traces
(
    trace_uuid UUID,
    organization_id UUID,
    workspace_id UUID,
    evaluator_result_id Nullable(UUID),
    agent_id Nullable(UUID),
    persona_id Nullable(UUID),
    scenario_id Nullable(UUID),
    evaluator_id Nullable(UUID),
    call_recording_id Nullable(UUID),
    call_short_id Nullable(String),
    environment String DEFAULT 'pre_prod',
    provider_platform Nullable(String),
    source String DEFAULT 'langfuse',
    external_trace_id Nullable(String),
    import_job_id Nullable(String),
    transport String DEFAULT 'phone',
    tier String DEFAULT 'black_box',
    status String DEFAULT 'open',
    started_at DateTime64(3),
    ended_at Nullable(DateTime64(3)),
    turn_count UInt32 DEFAULT 0,
    response_latency_p50_ms Nullable(Float64),
    response_latency_p90_ms Nullable(Float64),
    response_latency_p95_ms Nullable(Float64),
    component_aggregates Nullable(String),
    failure_flags Nullable(String),
    spans_s3_key Nullable(String),
    spans_storage String DEFAULT 'clickhouse',
    span_count UInt32 DEFAULT 0,
    last_span_at Nullable(DateTime64(3)),
    turns Nullable(String),
    updated_at DateTime64(3) DEFAULT now64(3),
    INDEX idx_trace_uuid trace_uuid TYPE bloom_filter GRANULARITY 4,
    INDEX idx_import_job_id import_job_id TYPE bloom_filter GRANULARITY 4,
    INDEX idx_external_trace_id external_trace_id TYPE bloom_filter GRANULARITY 4
)
ENGINE = ReplacingMergeTree(updated_at)
PARTITION BY toYYYYMM(started_at)
ORDER BY (workspace_id, started_at, trace_uuid)
"""

LANGFUSE_OBSERVATIONS_DDL = """
CREATE TABLE IF NOT EXISTS langfuse_observations
(
    workspace_id UUID,
    trace_uuid UUID,
    span_id String,
    parent_span_id Nullable(String),
    name String,
    kind Nullable(String),
    start_time_unix_nano UInt64,
    end_time_unix_nano UInt64,
    attributes String,
    events String,
    status_code Nullable(String),
    status_message Nullable(String),
    received_at DateTime64(3) DEFAULT now64(3)
)
ENGINE = ReplacingMergeTree(received_at)
PARTITION BY toYYYYMM(received_at)
ORDER BY (workspace_id, trace_uuid, span_id)
"""

_TRACE_INDEX_ALTER_STATEMENTS = [
    "ALTER TABLE call_traces ADD INDEX IF NOT EXISTS idx_trace_uuid trace_uuid TYPE bloom_filter GRANULARITY 4",
    "ALTER TABLE call_traces ADD INDEX IF NOT EXISTS idx_call_short_id call_short_id TYPE bloom_filter GRANULARITY 4",
    "ALTER TABLE call_traces ADD INDEX IF NOT EXISTS idx_evaluator_result evaluator_result_id TYPE bloom_filter GRANULARITY 4",
    "ALTER TABLE call_traces ADD COLUMN IF NOT EXISTS source String DEFAULT 'live'",
    "ALTER TABLE call_traces ADD COLUMN IF NOT EXISTS external_trace_id Nullable(String)",
    "ALTER TABLE call_traces ADD COLUMN IF NOT EXISTS import_job_id Nullable(String)",
]

_TRACE_OBSERVATIONS_LEGACY_TABLE = "trace_observations__legacy_mergetree"


def _table_engine(client, table_name: str) -> str | None:
    result = client.query(
        "SELECT engine FROM system.tables "
        "WHERE database = {db:String} AND name = {name:String}",
        parameters={"db": client.database, "name": table_name},
    )
    if not result.result_rows:
        return None
    return str(result.result_rows[0][0])


def _trace_observations_ddl(table_name: str) -> str:
    return TRACE_OBSERVATIONS_DDL.replace(
        "CREATE TABLE IF NOT EXISTS trace_observations",
        f"CREATE TABLE {table_name}",
    )


def _migrate_trace_observations_engine(client) -> None:
    engine = _table_engine(client, "trace_observations")
    if engine is None or engine == "ReplacingMergeTree":
        return
    if engine != "MergeTree":
        logger.warning(
            "trace_observations uses unexpected engine {}, skipping migration",
            engine,
        )
        return

    logger.info("Migrating trace_observations from MergeTree to ReplacingMergeTree")
    client.command(
        f"RENAME TABLE trace_observations TO {_TRACE_OBSERVATIONS_LEGACY_TABLE}"
    )
    try:
        client.command(_trace_observations_ddl("trace_observations"))
        client.command(
            f"INSERT INTO trace_observations SELECT * FROM {_TRACE_OBSERVATIONS_LEGACY_TABLE}"
        )
        client.command(f"DROP TABLE {_TRACE_OBSERVATIONS_LEGACY_TABLE}")
    except Exception:
        client.command(f"DROP TABLE IF EXISTS trace_observations")
        client.command(
            f"RENAME TABLE {_TRACE_OBSERVATIONS_LEGACY_TABLE} TO trace_observations"
        )
        raise
    logger.info("trace_observations engine migration complete")


def _count(client, sql: str) -> int:
    result = _query_with_retry(client, f"{sql} SETTINGS {_COPY_SETTINGS_SQL}")
    if not result.result_rows:
        return 0
    return int(result.result_rows[0][0] or 0)


def _wait_for_mutations(client, table: str, timeout_seconds: int = 900) -> None:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        pending = _count(
            client,
            "SELECT count() FROM system.mutations "
            f"WHERE database = currentDatabase() AND table = '{table}' AND is_done = 0",
        )
        if pending == 0:
            return
        time.sleep(1)
    raise RuntimeError(f"ClickHouse mutations on {table} did not finish")


_LANGFUSE_HEADER_COLUMNS = (
    "trace_uuid, organization_id, workspace_id, evaluator_result_id, agent_id, "
    "persona_id, scenario_id, evaluator_id, call_recording_id, call_short_id, "
    "environment, provider_platform, source, external_trace_id, import_job_id, "
    "transport, tier, status, started_at, ended_at, turn_count, "
    "response_latency_p50_ms, response_latency_p90_ms, response_latency_p95_ms, "
    "component_aggregates, failure_flags, spans_s3_key, spans_storage, span_count, "
    "last_span_at, turns, updated_at"
)
_LANGFUSE_OBSERVATIONS_TABLE = "langfuse_observations"
_LANGFUSE_OBSERVATION_COLUMNS = (
    "workspace_id, trace_uuid, span_id, parent_span_id, name, kind, "
    "start_time_unix_nano, end_time_unix_nano, attributes, events, "
    "status_code, status_message, received_at"
)
_LANGFUSE_OBS_COPY_PAGE = 16
_COPY_SETTINGS = {
    "max_threads": 1,
    "max_insert_threads": 1,
}
_COPY_SETTINGS_SQL = "max_threads = 1, max_insert_threads = 1, max_block_size = 16"


def _is_memory_limit(exc: BaseException) -> bool:
    text = str(exc)
    return "MEMORY_LIMIT_EXCEEDED" in text or "Code: 241" in text


def _command_with_retry(client, sql: str, *, parameters=None, attempts: int = 6) -> None:
    last_exc: BaseException | None = None
    for attempt in range(attempts):
        try:
            client.command(sql, parameters=parameters, settings=_COPY_SETTINGS)
            return
        except Exception as exc:
            last_exc = exc
            if not _is_memory_limit(exc) or attempt == attempts - 1:
                raise
            logger.warning("ClickHouse copy hit memory limit, retrying ({}/{})", attempt + 1, attempts)
            time.sleep(2 * (attempt + 1))
    if last_exc:
        raise last_exc


def _query_with_retry(client, sql: str, *, parameters=None, attempts: int = 6):
    last_exc: BaseException | None = None
    for attempt in range(attempts):
        try:
            return client.query(sql, parameters=parameters, settings=_COPY_SETTINGS)
        except Exception as exc:
            last_exc = exc
            if not _is_memory_limit(exc) or attempt == attempts - 1:
                raise
            logger.warning("ClickHouse copy hit memory limit, retrying ({}/{})", attempt + 1, attempts)
            time.sleep(2 * (attempt + 1))
    if last_exc:
        raise last_exc
    raise RuntimeError("ClickHouse copy query failed")


def _trace_counts(client, table: str, trace_ids: list) -> dict:
    if not trace_ids:
        return {}
    result = _query_with_retry(
        client,
        f"SELECT trace_uuid, uniqExact(span_id) FROM {table} "
        "WHERE trace_uuid IN {ids:Array(UUID)} GROUP BY trace_uuid "
        f"SETTINGS {_COPY_SETTINGS_SQL}",
        parameters={"ids": trace_ids},
    )
    return {row[0]: int(row[1]) for row in result.result_rows}


def _insert_with_retry(client, table: str, rows: list, column_names: list[str], attempts: int = 6) -> None:
    last_exc: BaseException | None = None
    for attempt in range(attempts):
        try:
            client.insert(table, rows, column_names=column_names)
            return
        except Exception as exc:
            last_exc = exc
            if not _is_memory_limit(exc) or attempt == attempts - 1:
                raise
            logger.warning("ClickHouse copy hit memory limit, retrying ({}/{})", attempt + 1, attempts)
            time.sleep(2 * (attempt + 1))
    if last_exc:
        raise last_exc


def _copy_trace_observations_paged(client, trace_id) -> None:
    offset = 0
    columns = [col.strip() for col in _LANGFUSE_OBSERVATION_COLUMNS.split(",")]
    while True:
        result = _query_with_retry(
            client,
            f"""
            SELECT {_LANGFUSE_OBSERVATION_COLUMNS}
            FROM trace_observations
            WHERE trace_uuid = {{id:UUID}}
            ORDER BY span_id
            LIMIT {_LANGFUSE_OBS_COPY_PAGE} OFFSET {offset}
            SETTINGS {_COPY_SETTINGS_SQL}
            """,
            parameters={"id": trace_id},
        )
        rows = list(result.result_rows)
        if not rows:
            return
        _insert_with_retry(client, _LANGFUSE_OBSERVATIONS_TABLE, rows, columns)
        if len(rows) < _LANGFUSE_OBS_COPY_PAGE:
            return
        offset += _LANGFUSE_OBS_COPY_PAGE


def _copy_trace_observations(client, trace_ids) -> None:
    if not trace_ids:
        return
    try:
        _command_with_retry(
            client,
            f"""
            INSERT INTO langfuse_observations ({_LANGFUSE_OBSERVATION_COLUMNS})
            SELECT {_LANGFUSE_OBSERVATION_COLUMNS}
            FROM trace_observations
            WHERE trace_uuid IN {{ids:Array(UUID)}}
            SETTINGS {_COPY_SETTINGS_SQL}
            """,
            parameters={"ids": list(trace_ids)},
            attempts=3,
        )
        return
    except Exception as exc:
        if not _is_memory_limit(exc):
            raise
        if len(trace_ids) == 1:
            logger.warning("Langfuse observation copy falling back to pages for {}", trace_ids[0])
            _copy_trace_observations_paged(client, trace_ids[0])
            return
        mid = max(1, len(trace_ids) // 2)
        _copy_trace_observations(client, trace_ids[:mid])
        _copy_trace_observations(client, trace_ids[mid:])


def _migrate_imported_langfuse_rows(client) -> None:
    live_headers = _count(client, "SELECT count() FROM call_traces WHERE source = 'langfuse'")
    if live_headers == 0:
        return

    logger.info("Copying {} imported Langfuse headers into langfuse_traces", live_headers)
    _command_with_retry(
        client,
        f"""
        INSERT INTO langfuse_traces ({_LANGFUSE_HEADER_COLUMNS})
        SELECT {_LANGFUSE_HEADER_COLUMNS}
        FROM call_traces
        WHERE source = 'langfuse'
          AND (trace_uuid, started_at) NOT IN (
            SELECT trace_uuid, started_at FROM langfuse_traces
          )
        SETTINGS {_COPY_SETTINGS_SQL}
        """,
    )

    live_obs = _count(
        client,
        "SELECT uniqExact(trace_uuid, span_id) FROM trace_observations WHERE trace_uuid IN "
        "(SELECT trace_uuid FROM call_traces WHERE source = 'langfuse')",
    )
    if live_obs:
        id_rows = _query_with_retry(
            client,
            "SELECT DISTINCT trace_uuid FROM call_traces WHERE source = 'langfuse' "
            f"SETTINGS {_COPY_SETTINGS_SQL}",
        )
        trace_ids = [row[0] for row in id_rows.result_rows]
        copied = 0
        for offset in range(0, len(trace_ids), 32):
            batch = trace_ids[offset : offset + 32]
            source_counts = _trace_counts(client, "trace_observations", batch)
            dest_counts = _trace_counts(client, "langfuse_observations", batch)
            pending = [
                trace_id
                for trace_id in batch
                if dest_counts.get(trace_id, 0) < source_counts.get(trace_id, 0)
            ]
            if pending:
                _copy_trace_observations(client, pending)
                copied += len(pending)
                if copied % 500 < len(pending):
                    logger.info("Copied Langfuse observations for {} traces", copied)

    live_keys = _count(
        client,
        "SELECT uniqExact(trace_uuid, started_at) FROM call_traces WHERE source = 'langfuse'",
    )
    copied_keys = _count(
        client,
        "SELECT uniqExact(trace_uuid, started_at) FROM langfuse_traces",
    )
    if copied_keys < live_keys:
        raise RuntimeError(
            f"Langfuse header copy incomplete: live={live_keys} copied={copied_keys}"
        )

    copied_obs = _count(
        client,
        "SELECT uniqExact(trace_uuid, span_id) FROM langfuse_observations",
    )
    if live_obs and copied_obs < live_obs:
        raise RuntimeError(
            f"Langfuse observation copy incomplete: live={live_obs} copied={copied_obs}"
        )

    _command_with_retry(
        client,
        "ALTER TABLE trace_observations DELETE WHERE trace_uuid IN "
        "(SELECT trace_uuid FROM call_traces WHERE source = 'langfuse')",
    )
    _command_with_retry(client, "ALTER TABLE call_traces DELETE WHERE source = 'langfuse'")
    _wait_for_mutations(client, "trace_observations")
    _wait_for_mutations(client, "call_traces")
    logger.info("Imported Langfuse rows moved to dedicated tables")


def ensure_schema() -> None:
    if not clickhouse_enabled():
        return
    client = get_client()
    client.command(f"CREATE DATABASE IF NOT EXISTS {client.database}")
    client.command(CALL_TRACES_DDL)
    client.command(TRACE_OBSERVATIONS_DDL)
    client.command(LANGFUSE_TRACES_DDL)
    client.command(LANGFUSE_OBSERVATIONS_DDL)
    _migrate_trace_observations_engine(client)
    for stmt in _TRACE_INDEX_ALTER_STATEMENTS:
        try:
            client.command(stmt)
        except Exception as exc:
            logger.debug("ClickHouse index alter skipped: {}", exc)
    _migrate_imported_langfuse_rows(client)
    logger.info("ClickHouse trace schema ready (database=%s)", client.database)
