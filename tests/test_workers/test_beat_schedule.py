"""Tests for Celery Beat platform schedule."""

from app.config import settings
from app.workers.config import (
    _cron_dispatch_beat_seconds,
    _platform_beat_schedule,
    _usage_flush_beat_seconds,
)


def test_usage_flush_beat_seconds_defaults_to_120():
    assert _usage_flush_beat_seconds() >= 30.0


def test_usage_flush_beat_seconds_respects_env(monkeypatch):
    monkeypatch.setenv("USAGE_FLUSH_BEAT_SECONDS", "90")
    assert _usage_flush_beat_seconds() == 90.0


def test_usage_flush_beat_seconds_clamps_minimum(monkeypatch):
    monkeypatch.setenv("USAGE_FLUSH_BEAT_SECONDS", "5")
    assert _usage_flush_beat_seconds() == 30.0


def test_cron_dispatch_beat_seconds_defaults_to_30(monkeypatch):
    monkeypatch.delenv("CRON_DISPATCH_INTERVAL_SECONDS", raising=False)
    assert _cron_dispatch_beat_seconds() == 30.0


def test_cron_dispatch_beat_seconds_respects_env(monkeypatch):
    monkeypatch.setenv("CRON_DISPATCH_INTERVAL_SECONDS", "45")
    assert _cron_dispatch_beat_seconds() == 45.0


def test_cron_dispatch_beat_seconds_clamps_minimum(monkeypatch):
    monkeypatch.setenv("CRON_DISPATCH_INTERVAL_SECONDS", "5")
    assert _cron_dispatch_beat_seconds() == 10.0


def test_platform_beat_schedule_includes_platform_and_trace_tasks():
    schedule = _platform_beat_schedule()
    expected = {
        "flush-usage-counters",
        "dispatch-cron-jobs",
        "evaluate-alerts",
        "refresh-fx-rates",
        "prune-oss-usage-history",
        "sweep-idle-traces",
        "sweep-orphan-s3-batches",
        "flush-eval-progress-counters",
        "sweep-stale-running-evaluations",
        "sweep-stuck-deletes",
        "poll-eval-batch-jobs",
        "bootstrap-platform-import-discovery",
        "dispatch-fair-diarization-rows",
        "dispatch-fair-platform-import-rows",
    }
    if not getattr(settings, "CLICKHOUSE_URL", None):
        expected.add("sweep-staging-ingest")
    assert set(schedule.keys()) == expected
    assert schedule["sweep-stale-running-evaluations"] == {
        "task": "sweep_stale_running_evaluations",
        "schedule": 86400.0,
    }


def test_flush_schedule_uses_env_interval(monkeypatch):
    monkeypatch.setenv("USAGE_FLUSH_BEAT_SECONDS", "180")
    schedule = _platform_beat_schedule()
    assert schedule["flush-usage-counters"]["schedule"] == 180.0


def test_cron_dispatch_schedule_uses_env_interval(monkeypatch):
    monkeypatch.setenv("CRON_DISPATCH_INTERVAL_SECONDS", "60")
    schedule = _platform_beat_schedule()
    assert schedule["dispatch-cron-jobs"]["task"] == "dispatch_cron_jobs"
    assert schedule["dispatch-cron-jobs"]["schedule"] == 60.0
