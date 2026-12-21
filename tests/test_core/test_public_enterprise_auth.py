"""Public build keeps local login and leaves enterprise auth to the private edition."""

from __future__ import annotations

from pathlib import Path

from app.core.auth.providers import get_provider_registry, reset_provider_registry
from app.core.edition import Edition, get_edition

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_public_edition_auth_hooks_are_empty():
    edition = Edition()
    assert edition.extra_auth_providers() == []
    assert edition.extend_auth_config([], {"external_oidc"}) == []
    assert edition.has_auth_feature("oidc_sso") is False
    edition.validate_auth_configuration()


def test_public_registry_does_not_load_external_oidc(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "AUTH_PROVIDERS", ["api_key", "local_password", "external_oidc"])
    reset_provider_registry()
    names = get_provider_registry().names()
    reset_provider_registry()

    assert "api_key" in names
    assert "local_password" in names
    assert "external_oidc" not in names
    assert get_edition().enterprise is False


def test_moved_oidc_modules_are_absent_from_public_tree():
    assert not (REPO_ROOT / "app" / "core" / "auth" / "external_oidc.py").exists()
    assert not (REPO_ROOT / "app" / "core" / "auth" / "oidc_common.py").exists()
    assert not (REPO_ROOT / "frontend" / "src" / "lib" / "oidc.ts").exists()
    assert not (REPO_ROOT / "frontend" / "src" / "pages" / "auth" / "LoginCallback.tsx").exists()

    auth_source = (REPO_ROOT / "app" / "api" / "v1" / "routes" / "auth.py").read_text(encoding="utf-8")
    assert "/oidc/session" not in auth_source
    assert "external_oidc" not in auth_source


def test_public_frontend_uses_enterprise_alias_and_fallbacks():
    vite = (REPO_ROOT / "frontend" / "vite.config.ts").read_text(encoding="utf-8")
    makefile = (REPO_ROOT / "Makefile").read_text(encoding="utf-8")
    fallback_dir = REPO_ROOT / "frontend" / "src" / "_fallbacks" / "enterprise"

    assert "@enterprise" in vite
    assert "VITE_IS_ENTERPRISE" in vite
    assert "frontend/src/enterprise" in makefile
    assert (fallback_dir / "oidc.ts").exists()
    assert (fallback_dir / "LoginCallback.tsx").exists()
