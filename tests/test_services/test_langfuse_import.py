"""Unit tests for Langfuse mapping, windowing, and blob parsing."""

from datetime import datetime, timezone
from uuid import UUID, uuid4

from celery.exceptions import Retry

from app.models.database import Integration, LangfuseImportJob, LangfuseImportWindow
from app.services.langfuse.blob import parse_export_rows
from app.services.langfuse.constants import (
    CLICKHOUSE_FLUSH_ROWS,
    CLICKHOUSE_FLUSH_ROWS_IO,
    CLICKHOUSE_MEMORY_RETRY_MESSAGE,
    clickhouse_flush_rows,
)
from app.services.langfuse.errors import ClickHouseMemoryLimitError, is_clickhouse_memory_limit
from app.services.langfuse.limits import acquire_global_slot, release_global_slot
from app.services.langfuse.mapper import (
    group_mapped_observations,
    langfuse_trace_uuid,
    map_observation_to_span,
)
from app.services.langfuse.windows import slice_windows


V2_GENERATION = {
    "id": "obs-1",
    "traceId": "trace-abc",
    "parentObservationId": "t-trace-abc",
    "type": "GENERATION",
    "name": "chat",
    "startTime": "2026-12-01T10:00:00Z",
    "endTime": "2026-12-01T10:00:02Z",
    "model": "gpt-4o",
    "environment": "production",
    "usageDetails": {"input": 11, "output": 7},
    "costDetails": {"total": 0.002},
    "input": "hello",
    "output": "world",
    "level": "DEFAULT",
}

V2_ROOT = {
    "id": "t-trace-abc",
    "traceId": "trace-abc",
    "type": "SPAN",
    "name": "trace-abc",
    "startTime": "2026-12-01T10:00:00Z",
    "endTime": "2026-12-01T10:00:02Z",
    "isRootObservation": True,
}


def test_map_generation_sets_gen_ai_and_langfuse_attrs():
    span = map_observation_to_span(V2_GENERATION)
    assert span is not None
    assert span["span_id"] == "obs-1"
    assert span["parent_span_id"] == "t-trace-abc"
    assert span["attributes"]["gen_ai.request.model"] == "gpt-4o"
    assert span["attributes"]["gen_ai.operation.name"] == "chat"
    assert span["attributes"]["langfuse.trace_id"] == "trace-abc"
    assert span["status"]["code"] == "OK"


def test_group_observations_builds_closed_langfuse_header():
    org = UUID("11111111-1111-1111-1111-111111111111")
    workspace = UUID("22222222-2222-2222-2222-222222222222")
    headers, spans = group_mapped_observations(
        [V2_ROOT, V2_GENERATION],
        project_id="proj-1",
        organization_id=org,
        workspace_id=workspace,
    )
    assert len(headers) == 1
    assert len(spans) == 2
    header = headers[0]
    assert header.id == langfuse_trace_uuid("proj-1", "trace-abc")
    assert header.source == "langfuse"
    assert header.external_trace_id == "trace-abc"
    assert header.import_job_id is None
    assert header.status == "closed"
    assert header.turns == []
    assert header.span_count == 2
    assert header.component_aggregates["trace_name"] == "trace-abc"
    assert header.component_aggregates["user_id"] is None
    assert header.component_aggregates["total_cost"] == 0.002
    assert header.component_aggregates["input_tokens"] == 11
    assert header.component_aggregates["output_tokens"] == 7
    assert header.component_aggregates["cost_by_model"]["gpt-4o"] == 0.002
    transcript = header.component_aggregates["transcript"]
    assert [turn["role"] for turn in transcript] == ["user", "agent"]
    assert transcript[0]["text"] == "hello"
    assert transcript[1]["text"] == "world"


def test_parent_cost_is_skipped_when_child_has_cost():
    from app.services.langfuse.aggregates import aggregate_cost_and_usage
    from app.services.langfuse.mapper import map_observation_to_span

    root = map_observation_to_span(
        {
            **V2_ROOT,
            "costDetails": {"total": 0.05},
            "totalCost": 0.05,
        }
    )
    child = map_observation_to_span(V2_GENERATION)
    assert root is not None and child is not None
    rolled = aggregate_cost_and_usage([root, child])
    assert rolled["total_cost"] == 0.002
    assert [row["span_id"] for row in rolled["observations"]] == ["obs-1"]


def test_transcript_reconstructs_chat_messages_and_tools():
    from app.services.langfuse.aggregates import reconstruct_transcript
    from app.services.langfuse.mapper import map_observation_to_span

    generation = map_observation_to_span(
        {
            **V2_GENERATION,
            "input": [
                {"role": "system", "content": "You are helpful."},
                {"role": "user", "content": "Book a table"},
            ],
            "output": {"role": "assistant", "content": "Checking availability"},
        }
    )
    tool = map_observation_to_span(
        {
            "id": "tool-1",
            "traceId": "trace-abc",
            "parentObservationId": "obs-1",
            "type": "TOOL",
            "name": "lookup_tables",
            "startTime": "2026-12-01T10:00:01Z",
            "endTime": "2026-12-01T10:00:01.200Z",
            "output": "2 seats left",
        }
    )
    followup = map_observation_to_span(
        {
            **V2_GENERATION,
            "id": "obs-2",
            "startTime": "2026-12-01T10:00:01.300Z",
            "endTime": "2026-12-01T10:00:02Z",
            "input": [
                {"role": "system", "content": "You are helpful."},
                {"role": "user", "content": "Book a table"},
                {"role": "assistant", "content": "Checking availability"},
            ],
            "output": "Booked for 7pm",
        }
    )
    assert generation and tool and followup
    turns = reconstruct_transcript([generation, tool, followup])
    assert [turn["role"] for turn in turns] == ["agent", "user", "agent", "tool", "agent"]
    assert turns[1]["text"] == "Book a table"
    assert turns[3]["tool_name"] == "lookup_tables"
    assert turns[4]["text"] == "Booked for 7pm"


def test_slice_windows_newest_first_and_hourly_when_dense():
    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    end = datetime(2026, 12, 3, tzinfo=timezone.utc)
    windows = slice_windows(
        start,
        end,
        [{"time_dimension": "2026-12-02", "count_count": 80_000}],
        dense_day_threshold=50_000,
    )
    assert windows[0][0] > windows[-1][0]
    dec2 = [window for window in windows if window[0].day == 2]
    assert len(dec2) == 24
    assert all(window[0].day == 2 for window in windows)


def test_slice_windows_keeps_offset_day_that_contains_data():
    start = datetime(2026, 11, 20, 19, 29, tzinfo=timezone.utc)
    end = datetime(2026, 12, 20, 19, 29, tzinfo=timezone.utc)
    counts = [{"time_dimension": f"2026-12-{day:02d}", "count_count": 0} for day in range(1, 20)]
    counts.append({"time_dimension": "2026-12-20", "count_count": 60})
    windows = slice_windows(start, end, counts)
    assert windows
    assert any(window[0] <= datetime(2026, 12, 20, 18, 0, tzinfo=timezone.utc) < window[1] for window in windows)


def test_parse_jsonl_export_rows():
    payload = b'{"id":"obs-1","traceId":"t1"}\n{"id":"obs-2","traceId":"t1"}\n'
    rows = parse_export_rows(payload, "observations_v2/1.jsonl")
    assert [row["id"] for row in rows] == ["obs-1", "obs-2"]


def test_map_blob_snake_case_row():
    span = map_observation_to_span(
        {
            "id": "obs-9",
            "trace_id": "trace-blob",
            "parent_observation_id": "root-1",
            "type": "GENERATION",
            "name": "chat",
            "start_time": "2026-12-20 18:39:07",
            "end_time": "2026-12-20 18:39:08",
            "provided_model_name": "gpt-4o",
            "usage_details": {"input": 3, "output": 2},
            "cost_details": {"total": 0.01},
            "total_cost": 0.01,
            "session_id": "sess-1",
            "user_id": "user-1",
            "trace_name": "Blob trace",
            "is_root_observation": False,
            "status_message": "",
            "input": "hello",
            "output": "world",
        }
    )
    assert span is not None
    assert span["trace_id"] == "trace-blob"
    assert span["parent_span_id"] == "root-1"
    assert span["attributes"]["gen_ai.request.model"] == "gpt-4o"
    assert span["attributes"]["langfuse.session_id"] == "sess-1"
    assert span["attributes"]["langfuse.user_id"] == "user-1"
    assert span["attributes"]["langfuse.trace.name"] == "Blob trace"
    assert span["attributes"]["input"] == "hello"


def test_blob_reader_looks_under_prefix_and_project_id():
    from app.services.langfuse.blob import BlobExportReader

    reader = BlobExportReader(prefix="langfuse/")
    assert reader.manifest_prefixes("proj-1") == [
        "langfuse/manifests/",
        "langfuse/proj-1/manifests/",
    ]


class _FakeRedis:
    def __init__(self):
        self.store = {}

    def set(self, key, value, nx=False, ex=None):
        if nx and key in self.store:
            return False
        self.store[key] = value
        return True

    def get(self, key):
        return self.store.get(key)

    def delete(self, key):
        self.store.pop(key, None)

    def expire(self, key, ttl):
        return key in self.store


class _FakeClickHouse:
    def __init__(self):
        self.inserts = []

    def insert(self, table, rows, column_names=None, settings=None):
        self.inserts.append(
            {
                "table": table,
                "count": len(rows),
                "settings": settings or {},
            }
        )


def test_io_flush_is_smaller_than_metadata_flush():
    assert clickhouse_flush_rows(include_io=True) == CLICKHOUSE_FLUSH_ROWS_IO
    assert clickhouse_flush_rows(include_io=False) == CLICKHOUSE_FLUSH_ROWS
    assert CLICKHOUSE_FLUSH_ROWS_IO < CLICKHOUSE_FLUSH_ROWS


def test_bulk_insert_observations_uses_requested_flush_size(monkeypatch):
    from app.services.langfuse import store

    client = _FakeClickHouse()
    monkeypatch.setattr(store, "clickhouse_enabled", lambda: True)
    monkeypatch.setattr(store, "get_client", lambda: client)
    workspace = UUID("22222222-2222-2222-2222-222222222222")
    trace_uuid = UUID("33333333-3333-3333-3333-333333333333")
    spans = [
        {
            "span_id": f"span-{index}",
            "trace_uuid": trace_uuid,
            "name": "chat",
            "attributes": {"input": "hello"},
        }
        for index in range(260)
    ]
    written = store.bulk_insert_observations(
        workspace_id=workspace,
        spans=spans,
        flush_rows=CLICKHOUSE_FLUSH_ROWS_IO,
    )
    assert written == 260
    assert [item["count"] for item in client.inserts] == [250, 10]
    assert all(item["table"] == "langfuse_observations" for item in client.inserts)
    assert all(item["settings"]["max_insert_block_size"] == 250 for item in client.inserts)


def test_memory_limit_error_is_detected():
    class _ChError(Exception):
        code = 241

    assert is_clickhouse_memory_limit(_ChError("memory"))
    assert is_clickhouse_memory_limit(Exception("Code: 241. DB::Exception: MEMORY_LIMIT_EXCEEDED"))
    wrapped = ClickHouseMemoryLimitError()
    wrapped.__cause__ = Exception("MEMORY_LIMIT_EXCEEDED")
    assert is_clickhouse_memory_limit(wrapped)


def test_global_cap_blocks_third_job():
    client = _FakeRedis()
    assert acquire_global_slot(client, "job-1", limit=2) is True
    assert acquire_global_slot(client, "job-2", limit=2) is True
    assert acquire_global_slot(client, "job-3", limit=2) is False
    release_global_slot(client, "job-1", limit=2)
    assert acquire_global_slot(client, "job-3", limit=2) is True


def test_process_api_window_memory_limit_keeps_cursor(
    db_session, org_id, default_workspace, monkeypatch
):
    from app.services.langfuse import importer

    integration = Integration(
        id=uuid4(),
        organization_id=org_id,
        platform="langfuse",
        api_key="enc",
        name="Langfuse",
        is_active=True,
        settings={"project_id": "proj-1"},
    )
    job = LangfuseImportJob(
        id=uuid4(),
        organization_id=org_id,
        workspace_id=default_workspace.id,
        integration_id=integration.id,
        mode="api",
        status="running",
        include_io=True,
        range_start=datetime(2026, 12, 1, tzinfo=timezone.utc),
        range_end=datetime(2026, 12, 2, tzinfo=timezone.utc),
        discovery={"project": {"id": "proj-1"}},
    )
    window = LangfuseImportWindow(
        id=uuid4(),
        job_id=job.id,
        window_start=datetime(2026, 12, 1, tzinfo=timezone.utc),
        window_end=datetime(2026, 12, 2, tzinfo=timezone.utc),
        cursor="cursor-keep",
        status="pending",
        rows_written=12,
    )
    db_session.add_all([integration, job, window])
    db_session.commit()

    class _FakeClient:
        observations_api = "v2"

        def probe_observations_api(self):
            return None

        def list_observations(self, **_kwargs):
            return {"data": [V2_GENERATION], "cursor": "cursor-next"}

    monkeypatch.setattr(importer, "build_client", lambda _integration: _FakeClient())
    monkeypatch.setattr(importer, "project_id_of", lambda _integration: "proj-1")

    def _boom(**_kwargs):
        raise ClickHouseMemoryLimitError()

    monkeypatch.setattr(importer, "_write_rows", _boom)

    try:
        importer.process_api_window(db_session, job_id=job.id, window_id=window.id)
        raise AssertionError("expected ClickHouseMemoryLimitError")
    except ClickHouseMemoryLimitError:
        pass

    db_session.refresh(window)
    db_session.refresh(job)
    assert window.cursor == "cursor-keep"
    assert window.status == "pending"
    assert window.rows_written == 12
    assert job.status == "running"
    assert job.last_error == CLICKHOUSE_MEMORY_RETRY_MESSAGE
    assert window.last_error == CLICKHOUSE_MEMORY_RETRY_MESSAGE


def test_celery_retries_clickhouse_memory_limit(monkeypatch):
    from app.workers.tasks import langfuse_tasks

    job_id = uuid4()
    org_id = uuid4()

    class _Job:
        def __init__(self):
            self.id = job_id
            self.organization_id = org_id
            self.status = "pending"
            self.started_at = None
            self.mode = "api"
            self.last_error = None
            self.finished_at = None

    job = _Job()

    class _Query:
        def filter(self, *_args, **_kwargs):
            return self

        def first(self):
            return job

    class _DB:
        def query(self, *_args, **_kwargs):
            return _Query()

        def commit(self):
            return None

        def refresh(self, _obj):
            return None

        def close(self):
            return None

    fake_redis = _FakeRedis()
    retried = {}

    def _retry(**kwargs):
        retried.update(kwargs)
        raise Retry()

    monkeypatch.setattr(langfuse_tasks, "SessionLocal", lambda: _DB())
    monkeypatch.setattr(langfuse_tasks, "_redis", lambda: fake_redis)
    monkeypatch.setattr(
        langfuse_tasks,
        "next_pending_window",
        lambda *_args, **_kwargs: type("Window", (), {"id": uuid4()})(),
    )
    monkeypatch.setattr(
        langfuse_tasks,
        "process_api_window",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(ClickHouseMemoryLimitError()),
    )
    monkeypatch.setattr(langfuse_tasks.run_langfuse_import_task, "retry", _retry)

    langfuse_tasks.run_langfuse_import_task.push_request(id="task-1", retries=0)
    try:
        try:
            langfuse_tasks.run_langfuse_import_task.run(str(job_id))
            raise AssertionError("expected Celery retry")
        except Retry:
            pass
    finally:
        langfuse_tasks.run_langfuse_import_task.pop_request()

    assert retried["countdown"] == 20
    assert job.status == "running"
    assert job.last_error == CLICKHOUSE_MEMORY_RETRY_MESSAGE
