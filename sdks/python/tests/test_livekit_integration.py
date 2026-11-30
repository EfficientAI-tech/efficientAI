from __future__ import annotations

from types import SimpleNamespace

import pytest
import respx

from efficientai_sdk import AsyncEfficientAI
from efficientai_sdk.integrations import livekit

BASE = "http://eai.test"
SESSIONS = f"{BASE}/api/v1/observability/traces/sessions"


def session_json(call_short_id: str = "482931") -> dict:
    return {
        "trace_id": "t-1",
        "call_short_id": call_short_id,
        "workspace_id": "ws-1",
        "transport": "webrtc",
        "status": "open",
        "otel_correlation": {"otlp_endpoint": f"{BASE}/api/v1/observability/traces"},
    }


def async_client() -> AsyncEfficientAI:
    return AsyncEfficientAI(api_key="key", workspace_id="ws-1", base_url=BASE)


def test_job_handshake_from_metadata_json() -> None:
    ctx = SimpleNamespace(
        job=SimpleNamespace(
            metadata=(
                '{"type": "efficientai_trace_handshake",'
                ' "call_short_id": "611725", "workspace_id": "ws-1"}'
            )
        )
    )
    parsed = livekit.job_handshake(ctx)
    assert parsed is not None
    assert parsed["call_short_id"] == "611725"


def test_job_handshake_nested_key() -> None:
    inner = {"type": "efficientai_trace_handshake", "call_short_id": "611725"}
    ctx = SimpleNamespace(job=SimpleNamespace(metadata={"efficientai_trace_handshake": inner}))
    parsed = livekit.job_handshake(ctx)
    assert parsed is not None
    assert parsed["call_short_id"] == "611725"


def test_job_handshake_missing() -> None:
    assert livekit.job_handshake(SimpleNamespace(job=SimpleNamespace(metadata=""))) is None


@respx.mock
@pytest.mark.asyncio
async def test_trace_session_uses_job_handshake() -> None:
    # Platform-owned test call — handshake supplies call id; no new session POST.
    ctx = SimpleNamespace(
        job=SimpleNamespace(
            metadata=(
                '{"type": "efficientai_trace_handshake",'
                ' "call_short_id": "482931", "workspace_id": "ws-1"}'
            )
        )
    )
    client = async_client()
    async with livekit.trace_session(client, ctx, instrument=False) as call:
        assert call.call_short_id == "482931"
        assert call.transport == "webrtc"


@respx.mock
@pytest.mark.asyncio
async def test_trace_session_opens_new_call() -> None:
    respx.post(SESSIONS).respond(200, json=session_json())
    respx.post(f"{SESSIONS}/482931/close").respond(200, json={})
    client = async_client()
    async with livekit.trace_session(client, instrument=False) as call:
        assert call.call_short_id == "482931"
