"""Public build leaves metric studio to the private edition."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_moved_metric_studio_modules_are_absent_from_public_tree():
    missing = [
        REPO_ROOT / "app" / "api" / "v1" / "routes" / "metric_studio.py",
        REPO_ROOT / "app" / "services" / "metric_studio",
        REPO_ROOT / "app" / "workers" / "tasks" / "evaluate_studio_run_item.py",
        REPO_ROOT / "frontend" / "src" / "pages" / "metrics" / "MetricsStudio.tsx",
        REPO_ROOT / "frontend" / "src" / "pages" / "metrics" / "MetricsStudioRunDetail.tsx",
        REPO_ROOT / "frontend" / "src" / "pages" / "metrics" / "components" / "studioWizard",
    ]
    for path in missing:
        assert not path.exists(), f"{path} should live in the private edition"


def test_public_api_does_not_register_metric_studio_router():
    api_source = (REPO_ROOT / "app" / "api" / "v1" / "api.py").read_text(encoding="utf-8")
    assert "metric_studio" not in api_source
    assert "include_router(metric_studio" not in api_source


def test_public_workers_do_not_register_metric_studio_task():
    tasks_init = (REPO_ROOT / "app" / "workers" / "tasks" / "__init__.py").read_text(
        encoding="utf-8"
    )
    config_source = (REPO_ROOT / "app" / "workers" / "config.py").read_text(encoding="utf-8")
    assert "evaluate_studio_run_item" not in tasks_init
    assert "evaluate_studio_run_item" in config_source


def test_public_frontend_uses_metric_studio_fallbacks():
    app_source = (REPO_ROOT / "frontend" / "src" / "App.tsx").read_text(encoding="utf-8")
    fallback_root = REPO_ROOT / "frontend" / "src" / "_fallbacks" / "enterprise"

    assert "@enterprise/metric_studio" in app_source
    assert "./pages/metrics/MetricsStudio" not in app_source
    assert (fallback_root / "metric_studio" / "index.ts").exists()
    assert (fallback_root / "metric_studio" / "MetricsStudio.tsx").exists()
    assert (fallback_root / "metric_studio" / "MetricsStudioRunDetail.tsx").exists()
