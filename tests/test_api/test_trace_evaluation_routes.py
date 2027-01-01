"""API coverage for trace evaluation routes."""

from uuid import uuid4


def test_preview_window_returns_counts(authenticated_client):
    response = authenticated_client.post("/api/v1/trace-evaluations/preview-window", json={})
    assert response.status_code == 200
    payload = response.json()
    assert "trace_count" in payload
    assert "webhook_count" in payload
    assert payload["total"] == payload["trace_count"] + payload["webhook_count"]


def test_list_runs_empty_for_workspace(authenticated_client):
    response = authenticated_client.get("/api/v1/trace-evaluations/runs")
    assert response.status_code == 200
    payload = response.json()
    assert payload["items"] == []
    assert payload["total"] == 0


def test_create_run_rejects_missing_metrics(authenticated_client):
    response = authenticated_client.post(
        "/api/v1/trace-evaluations/runs",
        json={
            "source_type": "observability_window",
            "selected_metric_ids": [],
            "enabled": True,
        },
    )
    assert response.status_code == 400


def test_auto_evaluation_round_trip(authenticated_client):
    get_response = authenticated_client.get("/api/v1/observability/auto-evaluation")
    assert get_response.status_code == 200
    assert get_response.json()["enabled"] is False

    put_response = authenticated_client.put(
        "/api/v1/observability/auto-evaluation",
        json={
            "enabled": False,
            "modality_filter": "voice",
            "sampling_rate": 0.5,
            "selected_metric_ids": [],
        },
    )
    assert put_response.status_code == 200
    assert put_response.json()["modality_filter"] == "voice"


def test_missing_run_returns_404(authenticated_client):
    response = authenticated_client.get(f"/api/v1/trace-evaluations/runs/{uuid4()}")
    assert response.status_code == 404


def test_source_insights_returns_kpis(authenticated_client):
    response = authenticated_client.get(
        "/api/v1/trace-evaluations/insights",
        params={"source_type": "observability"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert "total_rows" in payload
    assert "evaluation_count" in payload
    assert "metrics" in payload
    assert "mix_counts" in payload
