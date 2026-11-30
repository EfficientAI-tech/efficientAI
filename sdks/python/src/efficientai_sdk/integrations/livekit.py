"""LiveKit Agents helpers.

Does not import LiveKit — pass your job's ``JobContext`` and open a trace session
before ``AgentSession.start``.

Recommended::

    client = AsyncEfficientAI()

    async def entrypoint(ctx, session):
        async with livekit.trace_session(client, ctx) as call:
            await session.start(room=ctx.room, agent=MyAgent())
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from contextlib import AbstractAsyncContextManager
from types import TracebackType
from typing import TYPE_CHECKING, Any, Optional

from efficientai_sdk.tracing.handshake import parse_trace_handshake

if TYPE_CHECKING:
    from efficientai_sdk import AsyncEfficientAI
    from efficientai_sdk.tracing.api import CallTrace

__all__ = [
    "job_handshake",
    "trace_session",
]


def _job_metadata(job_ctx: Any) -> Optional[Mapping[str, Any]]:
    job = getattr(job_ctx, "job", None)
    if job is None:
        return None
    raw = getattr(job, "metadata", None)
    if raw is None:
        return None
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return None
        return parsed if isinstance(parsed, Mapping) else None
    if isinstance(raw, Mapping):
        return raw
    return None


def job_handshake(job_ctx: Any) -> Optional[dict[str, Any]]:
    """Read an EfficientAI handshake from LiveKit job metadata when present."""
    meta = _job_metadata(job_ctx)
    if not meta:
        return None

    direct = parse_trace_handshake(meta)
    if direct:
        return direct

    for key in ("efficientai_trace_handshake", "handshake", "efficientai"):
        nested = meta.get(key)
        if isinstance(nested, Mapping):
            parsed = parse_trace_handshake(nested)
            if parsed:
                return parsed
    return None


class _LiveKitTraceSession:
    def __init__(
        self,
        client: AsyncEfficientAI,
        session_cm: AbstractAsyncContextManager[CallTrace],
        *,
        instrument: bool,
    ) -> None:
        self._client = client
        self._session_cm = session_cm
        self._instrument = instrument

    async def __aenter__(self) -> CallTrace:
        call = await self._session_cm.__aenter__()
        if self._instrument and call.enabled:
            self._client.trace.instrument()
        return call

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> bool | None:
        return await self._session_cm.__aexit__(exc_type, exc_val, exc_tb)


def trace_session(
    client: AsyncEfficientAI,
    job_ctx: Any = None,
    *,
    transport: str = "webrtc",
    handshake: Optional[Mapping[str, Any]] = None,
    headers: Optional[Mapping[str, Any]] = None,
    agent_id: Optional[str] = None,
    instrument: bool = True,
    **kwargs: Any,
) -> _LiveKitTraceSession:
    """Async context manager: open a call trace, optionally wire LiveKit OTLP spans.

    Correlation order: explicit ``handshake``, then :func:`job_handshake` on
    ``job_ctx``, then HTTP-style ``headers``.
    """
    resolved = handshake
    if resolved is None and job_ctx is not None:
        resolved = job_handshake(job_ctx)

    session_kw: dict[str, Any] = {"transport": transport, **kwargs}
    if resolved is not None:
        session_kw["handshake"] = resolved
    elif headers is not None:
        session_kw["headers"] = headers
    if agent_id is not None:
        session_kw["agent_id"] = agent_id

    return _LiveKitTraceSession(
        client,
        client.trace.session(**session_kw),
        instrument=instrument,
    )
