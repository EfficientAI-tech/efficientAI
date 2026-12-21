"""Langfuse client pagination and rate-limit behavior."""

import httpx
import pytest

from app.services.langfuse.client import LangfuseClient, LangfuseRateLimitError


class _FakeResponse:
    def __init__(self, status_code, payload=None, headers=None, text=""):
        self.status_code = status_code
        self._payload = payload or {}
        self.headers = headers or {}
        self.text = text

    def json(self):
        return self._payload


def test_v2_observations_keeps_cursor(monkeypatch):
    calls = []

    def fake_request(method, url, headers=None, params=None, timeout=None):
        calls.append(params)
        if params and params.get("cursor") == "abc":
            return _FakeResponse(200, {"data": [{"id": "2"}], "meta": {}})
        return _FakeResponse(200, {"data": [{"id": "1"}], "meta": {"cursor": "abc"}})

    monkeypatch.setattr(httpx, "request", fake_request)
    client = LangfuseClient(secret_key="sk-lf-test", project_id="proj")
    first = client.list_observations(
        from_start="2026-12-01T00:00:00Z",
        to_start="2026-12-02T00:00:00Z",
    )
    second = client.list_observations(
        from_start="2026-12-01T00:00:00Z",
        to_start="2026-12-02T00:00:00Z",
        cursor=first["cursor"],
    )
    assert first["cursor"] == "abc"
    assert second["data"][0]["id"] == "2"
    assert calls[1]["cursor"] == "abc"


def test_429_raises_retry_after(monkeypatch):
    def fake_request(method, url, headers=None, params=None, timeout=None):
        return _FakeResponse(429, headers={"Retry-After": "7"}, text="slow down")

    monkeypatch.setattr(httpx, "request", fake_request)
    client = LangfuseClient(secret_key="sk-lf-test", project_id="proj")
    with pytest.raises(LangfuseRateLimitError) as exc:
        client.get_projects()
    assert exc.value.retry_after == 7
