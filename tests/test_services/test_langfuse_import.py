"""Unit tests for Langfuse mapping, windowing, and blob parsing."""

from datetime import datetime, timezone
from uuid import UUID

from app.services.langfuse.blob import parse_export_rows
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
