"""Public build leaves alerting to the private edition."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_moved_alert_modules_are_absent_from_public_tree():
    missing = [
        REPO_ROOT / "app" / "api" / "v1" / "routes" / "alerts.py",
        REPO_ROOT / "app" / "api" / "v1" / "routes" / "alert_settings.py",
        REPO_ROOT / "app" / "services" / "alerts",
        REPO_ROOT / "app" / "workers" / "tasks" / "evaluate_alerts.py",
        REPO_ROOT / "app" / "workers" / "tasks" / "evaluate_alerts_for_org.py",
        REPO_ROOT / "app" / "workers" / "tasks" / "send_alert_notifications.py",
        REPO_ROOT / "frontend" / "src" / "pages" / "alerting",
        REPO_ROOT / "frontend" / "src" / "components" / "integrations" / "AlertingSyncSettingsCard.tsx",
    ]
    for path in missing:
        assert not path.exists(), f"{path} should live in the private edition"


def test_public_api_does_not_register_alert_routers():
    api_source = (REPO_ROOT / "app" / "api" / "v1" / "api.py").read_text(encoding="utf-8")
    assert "alerts.router" not in api_source
    assert "alert_settings" not in api_source
    assert "include_router(alerts" not in api_source


def test_public_workers_do_not_schedule_alert_evaluation():
    tasks_init = (REPO_ROOT / "app" / "workers" / "tasks" / "__init__.py").read_text(
        encoding="utf-8"
    )
    config_source = (REPO_ROOT / "app" / "workers" / "config.py").read_text(encoding="utf-8")
    assert "evaluate_alerts" not in tasks_init
    assert "send_alert_notifications" not in tasks_init
    assert "evaluate-alerts" not in config_source


def test_public_frontend_uses_alert_fallbacks():
    app_source = (REPO_ROOT / "frontend" / "src" / "App.tsx").read_text(encoding="utf-8")
    integrations = (
        REPO_ROOT / "frontend" / "src" / "pages" / "configurations" / "Integrations.tsx"
    ).read_text(encoding="utf-8")
    fallback_root = REPO_ROOT / "frontend" / "src" / "_fallbacks" / "enterprise"

    assert "@enterprise/alerting" in app_source
    assert "./pages/alerting/" not in app_source
    assert "@enterprise/integrations/AlertingSyncSettingsCard" in integrations
    assert (fallback_root / "alerting" / "index.ts").exists()
    assert (fallback_root / "alerting" / "Alerts.tsx").exists()
    assert (fallback_root / "alerting" / "AlertHistory.tsx").exists()
    assert (fallback_root / "alerting" / "AlertDetail.tsx").exists()
    assert (fallback_root / "integrations" / "AlertingSyncSettingsCard.tsx").exists()
