"""Cluster-wide concurrency cap for Langfuse import jobs."""

from __future__ import annotations

from typing import Optional

import redis

from app.config import settings

_SLOT_TTL_SECONDS = 15 * 60


def global_inflight_limit() -> int:
    return max(1, int(getattr(settings, "LANGFUSE_IMPORT_GLOBAL_INFLIGHT_LIMIT", 2) or 2))


def _slot_key(index: int) -> str:
    return f"langfuse:import:global:{index}"


def acquire_global_slot(
    client: redis.Redis,
    job_id: str,
    *,
    limit: Optional[int] = None,
    ttl: int = _SLOT_TTL_SECONDS,
) -> bool:
    cap = global_inflight_limit() if limit is None else max(1, int(limit))
    for index in range(cap):
        key = _slot_key(index)
        if client.get(key) == job_id:
            client.expire(key, ttl)
            return True
    for index in range(cap):
        key = _slot_key(index)
        if client.set(key, job_id, nx=True, ex=ttl):
            return True
    return False


def release_global_slot(
    client: redis.Redis,
    job_id: str,
    *,
    limit: Optional[int] = None,
) -> None:
    cap = global_inflight_limit() if limit is None else max(1, int(limit))
    for index in range(cap):
        key = _slot_key(index)
        if client.get(key) == job_id:
            client.delete(key)
