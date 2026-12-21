"""Tests for public auth configuration validation."""

import pytest

from app.config import settings, validate_auth_configuration


def test_validate_auth_configuration_allows_api_key_only(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_PROVIDERS", ["api_key"])
    validate_auth_configuration()


def test_validate_auth_configuration_ignores_oidc_settings_on_public_edition(monkeypatch):
    monkeypatch.setattr(settings, "AUTH_PROVIDERS", ["api_key", "external_oidc"])
    monkeypatch.setattr(settings, "AUTH_OIDC_ISSUER", None)
    monkeypatch.setattr(settings, "AUTH_OIDC_AUDIENCE", None)
    validate_auth_configuration()


def test_validate_auth_configuration_rejects_weak_secret_when_not_debug(monkeypatch):
    monkeypatch.setattr(settings, "DEBUG", False)
    monkeypatch.setattr(settings, "SECRET_KEY", "your-secret-key-here-change-in-production")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        validate_auth_configuration()


def test_validate_auth_requires_trusted_hosts_when_not_debug(monkeypatch):
    monkeypatch.setattr(settings, "DEBUG", False)
    monkeypatch.setattr(settings, "SECRET_KEY", "x" * 32)
    monkeypatch.setattr(settings, "FRONTEND_BASE_URL", "")
    monkeypatch.setattr(settings, "PUBLIC_BASE_URL", "https://api.example.com")
    monkeypatch.setattr(settings, "TRUSTED_HOSTS", [])
    monkeypatch.setattr(settings, "TRUSTED_HOSTS_AUTO_FROM_FRONTEND", False)
    monkeypatch.setattr(settings, "TRUSTED_HOSTS_EXPLICIT", [])
    monkeypatch.setattr(settings, "TRUSTED_HOSTS_FROM_ENV", [])
    monkeypatch.setattr(settings, "AUTH_PROVIDERS", ["api_key"])
    for name in (
        "TWILIO_WEBHOOK_BASE_URL",
        "TELNYX_WEBHOOK_BASE_URL",
        "META_WHATSAPP_WEBHOOK_BASE_URL",
        "PLIVO_WEBHOOK_BASE_URL",
        "VOBIZ_WEBHOOK_BASE_URL",
    ):
        monkeypatch.setattr(settings, name, "")
    with pytest.raises(RuntimeError, match="TRUSTED_HOSTS"):
        validate_auth_configuration()


def test_validate_auth_allows_api_only_with_public_base_and_trusted_host(monkeypatch):
    monkeypatch.setattr(settings, "DEBUG", False)
    monkeypatch.setattr(settings, "SECRET_KEY", "x" * 32)
    monkeypatch.setattr(settings, "FRONTEND_BASE_URL", "")
    monkeypatch.setattr(settings, "PUBLIC_BASE_URL", "https://api.example.com")
    monkeypatch.setattr(settings, "TRUSTED_HOSTS_AUTO_FROM_FRONTEND", True)
    monkeypatch.setattr(settings, "TRUSTED_HOSTS_EXPLICIT", [])
    monkeypatch.setattr(settings, "TRUSTED_HOSTS_FROM_ENV", [])
    monkeypatch.setattr(settings, "AUTH_PROVIDERS", ["api_key"])
    validate_auth_configuration()
    assert "api.example.com" in settings.TRUSTED_HOSTS


def test_validate_auth_rejects_wildcard_trusted_hosts_when_not_debug(monkeypatch):
    monkeypatch.setattr(settings, "DEBUG", False)
    monkeypatch.setattr(settings, "SECRET_KEY", "x" * 32)
    monkeypatch.setattr(settings, "TRUSTED_HOSTS", ["*"])
    monkeypatch.setattr(settings, "TRUSTED_HOSTS_AUTO_FROM_FRONTEND", False)
    monkeypatch.setattr(settings, "TRUSTED_HOSTS_FROM_ENV", [])
    monkeypatch.setattr(settings, "TRUSTED_HOSTS_EXPLICIT", ["*"])
    monkeypatch.setattr(settings, "AUTH_PROVIDERS", ["api_key"])
    with pytest.raises(RuntimeError, match="must not contain '\\*'"):
        validate_auth_configuration()
