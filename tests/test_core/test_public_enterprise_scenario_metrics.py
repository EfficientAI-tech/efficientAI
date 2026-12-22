"""Public build leaves scenario metrics to the private edition."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_moved_scenario_metrics_modules_are_absent_from_public_tree():
    missing = [
        REPO_ROOT / "app" / "api" / "v1" / "routes" / "scenario_metrics.py",
        REPO_ROOT / "app" / "services" / "testing" / "scenario_metric_generation.py",
        REPO_ROOT / "frontend" / "src" / "pages" / "scenarios" / "ScenarioMetricsFromScenariosModal.tsx",
    ]
    for path in missing:
        assert not path.exists(), f"{path} should live in the private edition"


def test_public_api_does_not_register_scenario_metrics_router():
    api_source = (REPO_ROOT / "app" / "api" / "v1" / "api.py").read_text(encoding="utf-8")
    assert "scenario_metrics" not in api_source
    assert "include_router(scenario_metrics" not in api_source


def test_public_keeps_oss_metric_scenario_scope():
    assert (REPO_ROOT / "app" / "services" / "metrics" / "scenario_scope.py").exists()
    assert (REPO_ROOT / "app" / "api" / "v1" / "routes" / "metrics.py").exists()


def test_public_frontend_uses_scenario_metrics_fallbacks():
    scenarios_source = (
        REPO_ROOT / "frontend" / "src" / "pages" / "scenarios" / "Scenarios.tsx"
    ).read_text(encoding="utf-8")
    fallback_root = REPO_ROOT / "frontend" / "src" / "_fallbacks" / "enterprise"

    assert "@enterprise/scenario_metrics" in scenarios_source
    assert "./ScenarioMetricsFromScenariosModal" not in scenarios_source
    assert (fallback_root / "scenario_metrics" / "index.ts").exists()
    fallback_modal = (
        fallback_root / "scenario_metrics" / "ScenarioMetricsFromScenariosModal.tsx"
    )
    assert fallback_modal.exists()
    fallback_source = fallback_modal.read_text(encoding="utf-8")
    assert "onClose" in fallback_source
    assert "onClick={onClose}" in fallback_source
