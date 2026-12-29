"""API tests for Langfuse integration validation and import routes."""

import sys


def test_create_langfuse_requires_project_id(authenticated_client):
    response = authenticated_client.post(
        "/api/v1/integrations",
        json={
            "platform": "langfuse",
            "api_key": "sk-lf-test",
            "api_base_url": "https://cloud.langfuse.com",
            "settings": {},
        },
    )
    assert response.status_code == 400
    assert "project_id" in response.json()["detail"]


def test_create_langfuse_integration(authenticated_client, monkeypatch):
    class _FakeClient:
        def test_connection(self):
            return {"id": "proj-1", "name": "Demo"}

    monkeypatch.setattr(
        "app.services.langfuse.credentials.build_client",
        lambda _integration: _FakeClient(),
    )

    response = authenticated_client.post(
        "/api/v1/integrations",
        json={
            "platform": "langfuse",
            "api_key": "sk-lf-test",
            "public_key": "pk-lf-test",
            "api_base_url": "https://cloud.langfuse.com",
            "name": "Langfuse Demo",
            "settings": {"project_id": "proj-1", "region": "eu"},
        },
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["platform"] == "langfuse"
    assert body["settings"]["project_id"] == "proj-1"

    listed = authenticated_client.get("/api/v1/integrations")
    assert listed.status_code == 200
    assert any(row["platform"] == "langfuse" for row in listed.json())


def test_delete_missing_langfuse_trace_returns_404(authenticated_client, monkeypatch):
    langfuse_routes = sys.modules["app.api.v1.routes.langfuse"]
    monkeypatch.setattr(langfuse_routes, "delete_imported_trace", lambda **_kwargs: False)
    response = authenticated_client.delete(
        "/api/v1/langfuse/traces/11111111-1111-1111-1111-111111111111"
    )
    assert response.status_code == 404


def test_delete_missing_langfuse_import_returns_404(authenticated_client):
    response = authenticated_client.delete(
        "/api/v1/langfuse/imports/11111111-1111-1111-1111-111111111111"
    )
    assert response.status_code == 404


def test_langfuse_import_records_created_by_email(authenticated_client, monkeypatch):
    class _FakeClient:
        def test_connection(self):
            return {"id": "proj-1", "name": "Demo"}

    monkeypatch.setattr(
        "app.services.langfuse.credentials.build_client",
        lambda _integration: _FakeClient(),
    )
    created = authenticated_client.post(
        "/api/v1/integrations",
        json={
            "platform": "langfuse",
            "api_key": "sk-lf-test",
            "public_key": "pk-lf-test",
            "api_base_url": "https://cloud.langfuse.com",
            "name": "Langfuse Demo",
            "settings": {"project_id": "proj-1", "region": "eu"},
        },
    )
    assert created.status_code == 201, created.text
    integration_id = created.json()["id"]

    monkeypatch.setattr(
        "app.services.langfuse.jobs.discover_integration",
        lambda *_args, **_kwargs: {
            "project": {"id": "proj-1", "name": "Demo"},
            "observation_count": 0,
            "daily_counts": [],
            "range_start": "2026-12-01T00:00:00+00:00",
            "range_end": "2026-12-02T00:00:00+00:00",
        },
    )
    langfuse_routes = sys.modules["app.api.v1.routes.langfuse"]
    monkeypatch.setattr(
        langfuse_routes.run_langfuse_import_task,
        "delay",
        lambda *_args, **_kwargs: None,
    )

    started = authenticated_client.post(
        "/api/v1/langfuse/imports",
        json={
            "integration_id": integration_id,
            "name": "Creator check",
            "dataset": "qa",
            "range_start": "2026-12-01T00:00:00+00:00",
            "range_end": "2026-12-02T00:00:00+00:00",
        },
    )
    assert started.status_code == 201, started.text
    body = started.json()
    assert body["created_by_email"] == "owner@example.com"

    listed = authenticated_client.get("/api/v1/langfuse/imports")
    assert listed.status_code == 200
    payload = listed.json()
    assert payload["total"] >= 1
    match = next(row for row in payload["items"] if row["id"] == body["id"])
    assert match["created_by_email"] == "owner@example.com"

    paged = authenticated_client.get("/api/v1/langfuse/imports", params={"skip": 0, "limit": 1})
    assert paged.status_code == 200
    assert len(paged.json()["items"]) == 1
    assert paged.json()["total"] >= 1

    detail = authenticated_client.get(f"/api/v1/langfuse/imports/{body['id']}")
    assert detail.status_code == 200
    payload = detail.json()
    assert payload["created_by_email"] == "owner@example.com"
    assert "windows_total" in payload
    assert "windows_completed" in payload
    assert "current_window_status" in payload


def test_langfuse_trace_detail_includes_cost_and_transcript(authenticated_client, monkeypatch):
    langfuse_routes = sys.modules["app.api.v1.routes.langfuse"]
    monkeypatch.setattr(
        langfuse_routes,
        "get_imported_trace",
        lambda **_kwargs: {
            "id": "11111111-1111-1111-1111-111111111111",
            "name": "Demo",
            "cost": {"total": 0.004, "by_model": {"gpt-4o": 0.004}},
            "usage": {"input_tokens": 20, "output_tokens": 8},
            "transcript": [
                {"role": "user", "text": "Hi", "offset_ms": 0, "span_id": "obs-1"},
                {"role": "agent", "text": "Hello", "offset_ms": 12, "span_id": "obs-1"},
            ],
            "spans": [{"span_id": "obs-1", "attributes": {"langfuse.observation_type": "GENERATION"}}],
        },
    )
    response = authenticated_client.get(
        "/api/v1/langfuse/traces/11111111-1111-1111-1111-111111111111"
    )
    assert response.status_code == 200
    body = response.json()
    assert body["cost"]["total"] == 0.004
    assert body["transcript"][1]["text"] == "Hello"
    assert "input" not in (body["spans"][0].get("attributes") or {})
