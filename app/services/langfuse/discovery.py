"""Discover Langfuse project volume before a staged import."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from app.services.langfuse.client import LangfuseClient, LangfuseClientError
from app.services.langfuse.constants import (
    BLOB_EXPORT_THRESHOLD,
    PLAN_REQUESTS_PER_MINUTE,
    SAMPLE_PAGE_LIMIT,
    V2_PAGE_LIMIT,
)


def _iso(value: datetime) -> str:
    aware = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return aware.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _metric_count(row: Dict[str, Any]) -> int:
    for key in ("count_count", "count", "uniq_count"):
        if row.get(key) is not None:
            try:
                return int(row[key])
            except (TypeError, ValueError):
                continue
    return 0


def _parse_bound(value: Optional[str], fallback: datetime) -> datetime:
    if not value:
        return fallback
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def discover_project(
    client: LangfuseClient,
    *,
    plan: str = "pro",
    lookback_days: int = 3650,
    range_start: Optional[str] = None,
    range_end: Optional[str] = None,
) -> Dict[str, Any]:
    project = client.test_connection()
    api_version = client.probe_observations_api()
    now = datetime.now(timezone.utc)
    start = _parse_bound(range_start, now - timedelta(days=lookback_days))
    end = _parse_bound(range_end, now)

    daily: List[Dict[str, Any]] = []
    observation_count = 0
    total_cost = 0.0
    metrics_available = False
    if api_version == "v2":
        try:
            daily = client.query_metrics_v2(
                {
                    "view": "observations",
                    "metrics": [
                        {"measure": "count", "aggregation": "count"},
                        {"measure": "totalCost", "aggregation": "sum"},
                    ],
                    "dimensions": [],
                    "filters": [],
                    "fromTimestamp": _iso(start),
                    "toTimestamp": _iso(end),
                    "timeDimension": {"granularity": "day"},
                    "config": {"row_limit": 1000},
                }
            )
            metrics_available = True
            observation_count = sum(_metric_count(row) for row in daily)
            for row in daily:
                try:
                    total_cost += float(row.get("sum_totalCost") or 0)
                except (TypeError, ValueError):
                    pass
        except LangfuseClientError:
            metrics_available = False

    sample = client.list_observations(
        from_start=_iso(start),
        to_start=_iso(end),
        limit=SAMPLE_PAGE_LIMIT,
        fields="core,basic,time,model,usage,trace_context",
    )
    sample_rows = sample.get("data") or []
    if not observation_count:
        observation_count = len(sample_rows)

    stamps = [
        row.get("startTime") or row.get("start_time")
        for row in sample_rows
        if row.get("startTime") or row.get("start_time")
    ]
    discovered_start = min(stamps) if stamps else _iso(start)
    discovered_end = max(stamps) if stamps else _iso(end)
    if daily:
        days = [str(row.get("time_dimension") or "")[:10] for row in daily if row.get("time_dimension")]
        if days:
            discovered_start = f"{min(days)}T00:00:00Z"
            discovered_end = _iso(end)
    if range_start:
        discovered_start = _iso(start)
    if range_end:
        discovered_end = _iso(end)

    rpm = PLAN_REQUESTS_PER_MINUTE.get(plan, PLAN_REQUESTS_PER_MINUTE["pro"])
    pages = max(1, (observation_count + V2_PAGE_LIMIT - 1) // V2_PAGE_LIMIT)
    eta_minutes = round(pages / max(rpm, 1), 1)
    recommended_mode = "blob" if observation_count >= BLOB_EXPORT_THRESHOLD else "api"

    return {
        "project": {
            "id": project.get("id") or client.project_id,
            "name": project.get("name"),
        },
        "observations_api": api_version,
        "metrics_available": metrics_available,
        "observation_count": observation_count,
        "trace_count": None,
        "total_cost": total_cost,
        "range_start": discovered_start,
        "range_end": discovered_end,
        "daily_counts": daily,
        "sample_observations": sample_rows,
        "recommended_mode": recommended_mode,
        "eta_minutes": eta_minutes,
        "plan": plan,
        "requests_per_minute": rpm,
    }
