"""Dedicated Redis inflight leases for trace evaluation scoring."""

from __future__ import annotations

import time
from typing import Optional
from uuid import UUID

import redis

from app.config import settings

LEASE_TTL_SECONDS = 30 * 60
WS_PREFIX = "trace-eval:lease:ws:"
ORG_PREFIX = "trace-eval:lease:org:"
GLOBAL_KEY = "trace-eval:lease:global"
JOB_PREFIX = "trace-eval:lease:job:"


def _redis() -> redis.Redis:
    return redis.from_url(settings.REDIS_URL, decode_responses=True)


def _limit(name: str, default: int) -> int:
    try:
        return max(1, int(getattr(settings, name, default) or default))
    except (TypeError, ValueError):
        return default


def _prune(client: redis.Redis, key: str) -> None:
    client.zremrangebyscore(key, 0, time.time())


def acquire_trace_eval_slot(
    *,
    workspace_id: UUID,
    organization_id: UUID,
    job_id: Optional[UUID],
    lease_id: str,
) -> bool:
    client = _redis()
    now = time.time()
    expiry = now + LEASE_TTL_SECONDS
    keys = [
        (f"{WS_PREFIX}{workspace_id}", _limit("TRACE_EVAL_WORKSPACE_INFLIGHT_LIMIT", 100)),
        (f"{ORG_PREFIX}{organization_id}", _limit("TRACE_EVAL_ORG_INFLIGHT_LIMIT", 128)),
        (GLOBAL_KEY, _limit("TRACE_EVAL_GLOBAL_INFLIGHT_LIMIT", 128)),
    ]
    if job_id is not None:
        keys.append((f"{JOB_PREFIX}{job_id}", _limit("TRACE_EVAL_JOB_INFLIGHT_LIMIT", 75)))
    acquired: list[str] = []
    try:
        for key, limit in keys:
            _prune(client, key)
            if int(client.zcard(key) or 0) >= limit:
                for held in acquired:
                    client.zrem(held, lease_id)
                return False
            client.zadd(key, {lease_id: expiry})
            client.expire(key, LEASE_TTL_SECONDS + 60)
            acquired.append(key)
        return True
    except redis.RedisError:
        for held in acquired:
            try:
                client.zrem(held, lease_id)
            except redis.RedisError:
                pass
        return False


def release_trace_eval_slot(
    *,
    workspace_id: UUID,
    organization_id: UUID,
    job_id: Optional[UUID],
    lease_id: str,
) -> None:
    client = _redis()
    keys = [
        f"{WS_PREFIX}{workspace_id}",
        f"{ORG_PREFIX}{organization_id}",
        GLOBAL_KEY,
    ]
    if job_id is not None:
        keys.append(f"{JOB_PREFIX}{job_id}")
    try:
        for key in keys:
            client.zrem(key, lease_id)
    except redis.RedisError:
        pass
