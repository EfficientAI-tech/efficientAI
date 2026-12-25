"""ClickHouse live trace list queries stay narrow and read call_traces only."""

from datetime import datetime, timezone
from uuid import UUID

from app.services.synthetic_traces.clickhouse_store import list_traces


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

    def query(self, query, parameters=None):
        self.queries.append(query)
        sql = " ".join(query.split())
        if sql.startswith("SELECT uniqExact(trace_uuid)"):
            return _FakeResult([(1,)], ["uniqExact(trace_uuid)"])
        if "LIMIT 1 BY trace_uuid" in sql and sql.startswith("SELECT trace_uuid, started_at"):
            return _FakeResult([(TRACE_ID, STARTED)], ["trace_uuid", "started_at"])
        columns = [
            "trace_uuid",
            "organization_id",
            "workspace_id",
            "started_at",
            "status",
            "transport",
        ]
        return _FakeResult(
            [(TRACE_ID, ORG_ID, WS_ID, STARTED, "closed", "phone")],
            columns,
        )


def test_list_traces_pages_ids_then_fetches_narrow_rows(monkeypatch):
    client = _FakeClient()
    monkeypatch.setattr(
        "app.services.synthetic_traces.clickhouse_store.get_client",
        lambda: client,
    )

    rows, total, _, _ = list_traces(
        organization_id=ORG_ID,
        workspace_id=WS_ID,
        skip=0,
        limit=15,
        exclude_playground_websocket=True,
    )

    assert total == 1
    assert len(rows) == 1
    assert rows[0].id == TRACE_ID
    joined = "\n".join(client.queries)
    assert "FROM call_traces" in joined
    assert "langfuse_traces" not in joined
    assert "FROM call_traces FINAL" not in joined
    assert "source = 'live'" not in joined
    assert "transport != 'websocket' OR evaluator_result_id IS NOT NULL" in joined
    fetch_sql = client.queries[-1]
    assert "turns" not in fetch_sql
    assert "trace_uuid IN" in fetch_sql
    assert "started_at IN" in fetch_sql
