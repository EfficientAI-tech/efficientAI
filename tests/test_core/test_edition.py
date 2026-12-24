"""Edition seam: public process stays OSS unless a private edition is installed."""

from __future__ import annotations

import ast
import importlib
import sys
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import APIRouter, FastAPI, HTTPException

from app.core import oss_quotas as quotas_module
from app.core import usage_entitlement as usage_module
from app.models.database import Agent

REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def _reset_edition_and_license(monkeypatch):
    from app.config import settings
    from app.core import license as license_module
    from app.core.edition import reset_edition

    monkeypatch.setattr(settings, "EFFICIENTAI_LICENSE", None, raising=False)
    monkeypatch.delenv("EFFICIENTAI_LICENSE", raising=False)
    license_module.reset_license_cache()
    reset_edition()
    yield
    reset_edition()
    license_module.reset_license_cache()


def test_default_edition_is_public_and_unentitled():
    from app.core.edition import Edition, get_edition

    edition = get_edition()
    assert isinstance(edition, Edition)
    assert edition.enterprise is False
    assert edition.has_entitlement() is False
    assert edition.has_entitlement(uuid4()) is False
    assert edition.register(FastAPI()) is None


def test_install_edition_replaces_process_singleton():
    from app.core.edition import Edition, get_edition, install_edition

    class _PrivateEdition(Edition):
        enterprise = True

        def has_entitlement(self, organization_id=None) -> bool:
            return True

    install_edition(_PrivateEdition())
    installed = get_edition()
    assert installed.enterprise is True
    assert installed.has_entitlement(uuid4()) is True


def test_has_enterprise_entitlement_reads_installed_edition():
    from app.core.edition import Edition, install_edition

    org_id = uuid4()

    class _OrgEdition(Edition):
        enterprise = True

        def has_entitlement(self, organization_id=None) -> bool:
            return organization_id == org_id

    install_edition(_OrgEdition())
    assert usage_module.has_enterprise_entitlement(org_id) is True
    assert usage_module.has_enterprise_entitlement(uuid4()) is False


def test_public_edition_keeps_jwt_entitlement_until_private_package_owns_verification(
    monkeypatch,
):
    monkeypatch.setattr(
        usage_module,
        "get_license_info",
        lambda: {"features": ["alerts"], "org_id": None},
    )
    monkeypatch.setattr(usage_module, "get_enabled_features", lambda: ["alerts"])

    assert usage_module.has_enterprise_entitlement() is True
    assert usage_module.has_enterprise_entitlement(uuid4()) is True


def test_unlicensed_quotas_still_return_oss_quota_exceeded(
    db_session, org_id, seed_org, default_workspace
):
    for idx in range(3):
        db_session.add(
            Agent(
                id=uuid4(),
                agent_id=f"{200000 + idx}",
                organization_id=org_id,
                workspace_id=default_workspace.id,
                name=f"OSS Agent {idx}",
                language="en",
                call_type="outbound",
                call_medium="web_call",
            )
        )
    db_session.commit()

    with pytest.raises(HTTPException) as exc:
        quotas_module.enforce_oss_quota(db_session, org_id, "agents")

    assert exc.value.status_code == 403
    assert exc.value.detail["error"] == "oss_quota_exceeded"


def test_unlicensed_usage_history_is_seven_days():
    policy = usage_module.get_usage_policy(uuid4())
    assert policy.extended_history is False
    assert policy.max_history_days == usage_module.OSS_USAGE_HISTORY_DAYS
    assert policy.max_history_days == 7


def test_importing_efficientai_enterprise_fails():
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("efficientai_enterprise")


def test_public_package_does_not_import_efficientai_enterprise():
    offenders: list[str] = []
    for path in (REPO_ROOT / "app").rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.append(node.module)
            if any(
                name == "efficientai_enterprise"
                or name.startswith("efficientai_enterprise.")
                for name in names
            ):
                offenders.append(str(path.relative_to(REPO_ROOT)))
    assert offenders == []


def _stub_create_app_startup(monkeypatch) -> None:
    from app.config import settings

    monkeypatch.setattr("app.app_factory.run_migrations", lambda: None)
    monkeypatch.setattr("app.app_factory.init_db", lambda: None)
    monkeypatch.setattr("app.app_factory.check_migrations_status", lambda: (True, []))
    monkeypatch.setattr(settings, "FRONTEND_DIR", "__missing_frontend__")
    monkeypatch.setattr(settings, "OBSERVABILITY_ENABLED", False)
    monkeypatch.setattr(settings, "TRUSTED_HOSTS_AUTO_FROM_FRONTEND", False)
    monkeypatch.setattr(
        settings,
        "TRUSTED_HOSTS_FROM_ENV",
        ["testserver", "localhost", "127.0.0.1"],
    )
    monkeypatch.setattr(settings, "TRUSTED_HOSTS_EXPLICIT", [])


def test_alerts_route_absent_from_public_api():
    api_source = (REPO_ROOT / "app" / "api" / "v1" / "api.py").read_text(encoding="utf-8")
    assert "include_router(alerts.router)" not in api_source
    assert not (REPO_ROOT / "app" / "api" / "v1" / "routes" / "alerts.py").exists()


def test_metric_studio_route_absent_from_public_api():
    api_source = (REPO_ROOT / "app" / "api" / "v1" / "api.py").read_text(encoding="utf-8")
    assert "include_router(metric_studio.router)" not in api_source
    assert not (REPO_ROOT / "app" / "api" / "v1" / "routes" / "metric_studio.py").exists()


def test_scenario_metrics_route_absent_from_public_api():
    api_source = (REPO_ROOT / "app" / "api" / "v1" / "api.py").read_text(encoding="utf-8")
    assert "include_router(scenario_metrics.router)" not in api_source
    assert not (REPO_ROOT / "app" / "api" / "v1" / "routes" / "scenario_metrics.py").exists()


def test_llm_gateway_route_absent_from_public_api():
    api_source = (REPO_ROOT / "app" / "api" / "v1" / "api.py").read_text(encoding="utf-8")
    assert "include_router(llm_gateway.router)" not in api_source
    assert not (REPO_ROOT / "app" / "api" / "v1" / "routes" / "llm_gateway.py").exists()


def test_voice_playground_route_absent_from_public_api():
    api_source = (REPO_ROOT / "app" / "api" / "v1" / "api.py").read_text(encoding="utf-8")
    assert "include_router(voice_playground.router)" not in api_source
    assert "include_router(public_blind_test.router)" not in api_source
    assert not (REPO_ROOT / "app" / "api" / "v1" / "routes" / "voice_playground.py").exists()
    assert not (REPO_ROOT / "app" / "api" / "v1" / "routes" / "public_blind_test.py").exists()


def test_create_app_registers_installed_edition(monkeypatch):
    from app.core.edition import Edition, install_edition

    registered: list[FastAPI] = []

    class _RecordingEdition(Edition):
        def register(self, app) -> None:
            registered.append(app)

    install_edition(_RecordingEdition())
    _stub_create_app_startup(monkeypatch)
    monkeypatch.setitem(
        sys.modules,
        "app.api.v1.api",
        SimpleNamespace(api_router=APIRouter()),
    )

    from app.app_factory import create_app

    app = create_app()
    assert registered == [app]
