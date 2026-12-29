"""Langfuse ClickHouse store uses dedicated tables and cheap list SQL."""

from datetime import datetime, timezone
from uuid import UUID

from app.services.langfuse import store


ORG_ID = UUID("4908c016-9595-489b-a996-6d43cd8275ed")
WS_ID = UUID("d8ebf0f6-da32-4159-9e07-3b83726190e2")
TRACE_ID = UUID("aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee")
STARTED = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)


class _FakeResult:
    def __init__(self, rows, columns):
        self.result_rows = rows
        self.column_names = columns


class _FakeClient:
    def __init__(self):
        self.queries = []
        self.commands = []
        self.inserts = []

    def query(self, query, parameters=None, settings=None):
        self.queries.append(query)
        sql = " ".join(query.split())
        if sql.startswith("SELECT uniqExact(trace_uuid)"):
            return _FakeResult([(1,)], ["uniqExact(trace_uuid)"])
        if sql.startswith("SELECT 1 FROM langfuse_traces"):
            return _FakeResult([(1,)], ["1"])
        if "FROM langfuse_observations" in sql and "events" in sql:
            return _FakeResult(
                [("span-1", None, "root", "SPAN", 1, 2, "{}", "[]", None, None)],
                [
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
                ],
            )
        if "FROM langfuse_observations" in sql:
            return _FakeResult(
                [("span-1", None, "root", "SPAN", 1, 2, "{}", None, None)],
                [
                    "span_id",
                    "parent_span_id",
                    "name",
                    "kind",
                    "start_time_unix_nano",
                    "end_time_unix_nano",
                    "attributes",
                    "status_code",
                    "status_message",
                ],
            )
        if "LIMIT 1 BY trace_uuid" in sql and sql.startswith("SELECT trace_uuid, started_at"):
            return _FakeResult([(TRACE_ID, STARTED)], ["trace_uuid", "started_at"])
        columns = [
            "trace_uuid",
            "organization_id",
            "workspace_id",
            "started_at",
            "status",
            "transport",
            "source",
        ]
        return _FakeResult(
            [(TRACE_ID, ORG_ID, WS_ID, STARTED, "closed", "phone", "langfuse")],
            columns,
        )

    def command(self, query, parameters=None):
        self.commands.append(query)

    def insert(self, table, rows, column_names=None, settings=None):
        self.inserts.append(table)


def test_list_imported_traces_reads_langfuse_table_only(monkeypatch):
    client = _FakeClient()
    monkeypatch.setattr(store, "get_client", lambda: client)
    monkeypatch.setattr(store, "clickhouse_enabled", lambda: True)

    rows, total, _, _ = store.list_imported_traces(
        organization_id=ORG_ID,
        workspace_id=WS_ID,
        skip=0,
        limit=15,
        import_job_id="job-1",
    )

    assert total == 1
    assert len(rows) == 1
    joined = "\n".join(client.queries)
    assert "langfuse_traces" in joined
    assert "call_traces" not in joined
    assert "FROM langfuse_traces FINAL" not in joined
    assert "turns" not in client.queries[-1]


def test_bulk_upsert_headers_writes_langfuse_traces(monkeypatch):
    from app.services.synthetic_traces.clickhouse_store import TraceRecord

    client = _FakeClient()
    monkeypatch.setattr(store, "get_client", lambda: client)
    monkeypatch.setattr(store, "clickhouse_enabled", lambda: True)
    written = store.bulk_upsert_headers(
        [
            TraceRecord(
                id=TRACE_ID,
                organization_id=ORG_ID,
                workspace_id=WS_ID,
                source="langfuse",
                started_at=STARTED,
            )
        ]
    )
    assert written == 1
    assert client.inserts == ["langfuse_traces"]


def test_imported_detail_and_observation_reads_avoid_final(monkeypatch):
    client = _FakeClient()
    monkeypatch.setattr(store, "get_client", lambda: client)
    monkeypatch.setattr(store, "clickhouse_enabled", lambda: True)

    store.get_imported_trace(
        organization_id=ORG_ID,
        workspace_id=WS_ID,
        trace_id=TRACE_ID,
    )
    store.get_imported_observation(
        organization_id=ORG_ID,
        workspace_id=WS_ID,
        trace_id=TRACE_ID,
        span_id="span-1",
    )

    joined = "\n".join(client.queries)
    assert "FROM langfuse_traces FINAL" not in joined
    assert "FROM langfuse_observations FINAL" not in joined
    assert "turns" not in joined
    assert "SELECT 1 FROM langfuse_traces" in joined
    assert "LIMIT 1 BY span_id" in joined
    assert "component_aggregates" in joined
    tree_queries = [query for query in client.queries if "LIMIT 1 BY span_id" in query]
    assert tree_queries
    assert all("events" not in query for query in tree_queries)


def test_imported_detail_recomputes_cost_and_transcript_and_strips_io(monkeypatch):
    observation_attrs = {
        "langfuse.observation_type": "GENERATION",
        "gen_ai.request.model": "gpt-4o",
        "gen_ai.usage": {"input": 11, "output": 7},
        "langfuse.cost": {"total": 0.002},
        "input": "hello",
        "output": "world",
    }

    class _DetailClient(_FakeClient):
        def query(self, query, parameters=None, settings=None):
            sql = " ".join(query.split())
            if "FROM langfuse_observations" in sql and "LIMIT 1 BY span_id" in sql:
                self.queries.append(query)
                return _FakeResult(
                    [
                        (
                            "span-1",
                            None,
                            "chat",
                            "GENERATION",
                            1_000_000,
                            2_000_000,
                            observation_attrs,
                            None,
                            None,
                        )
                    ],
                    [
                        "span_id",
                        "parent_span_id",
                        "name",
                        "kind",
                        "start_time_unix_nano",
                        "end_time_unix_nano",
                        "attributes",
                        "status_code",
                        "status_message",
                    ],
                )
            return super().query(query, parameters=parameters, settings=settings)

    client = _DetailClient()
    monkeypatch.setattr(store, "get_client", lambda: client)
    monkeypatch.setattr(store, "clickhouse_enabled", lambda: True)

    detail = store.get_imported_trace(
        organization_id=ORG_ID,
        workspace_id=WS_ID,
        trace_id=TRACE_ID,
    )
    assert detail is not None
    assert detail["cost"]["total"] == 0.002
    assert detail["usage"]["input_tokens"] == 11
    assert detail["usage"]["output_tokens"] == 7
    assert [turn["role"] for turn in detail["transcript"]] == ["user", "agent"]
    assert detail["transcript"][0]["text"] == "hello"
    assert detail["spans"]
    assert "input" not in (detail["spans"][0].get("attributes") or {})
    assert "output" not in (detail["spans"][0].get("attributes") or {})


def test_delete_imported_traces_for_job_uses_import_job_id(monkeypatch):
    client = _FakeClient()
    monkeypatch.setattr(store, "get_client", lambda: client)
    monkeypatch.setattr(store, "clickhouse_enabled", lambda: True)

    deleted = store.delete_imported_traces_for_job(
        organization_id=ORG_ID,
        workspace_id=WS_ID,
        import_job_id="job-1",
    )

    assert deleted == 1
    joined = "\n".join(client.commands)
    assert "langfuse_observations" in joined
    assert "langfuse_traces" in joined
    assert "import_job_id" in joined
    assert "call_traces" not in joined
    assert "trace_observations" not in joined
