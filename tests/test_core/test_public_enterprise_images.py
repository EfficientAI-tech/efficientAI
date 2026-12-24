"""Public image and license docs stay open-source and ignore a license key."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_public_api_image_installs_only_the_public_package():
    dockerfile = (REPO_ROOT / "docker" / "Dockerfile.api").read_text(encoding="utf-8")
    assert "efficientai_enterprise" not in dockerfile
    assert "efficientai-enterprise" not in dockerfile
    assert 'CMD ["uvicorn", "app.main:app"' in dockerfile
    assert "rm -rf src/enterprise" in dockerfile


def test_public_worker_image_installs_only_the_public_package():
    dockerfile = (REPO_ROOT / "docker" / "Dockerfile.worker").read_text(encoding="utf-8")
    assert "efficientai_enterprise" not in dockerfile
    assert "app.workers.celery_app" in dockerfile


def test_public_compose_publishes_the_public_images():
    compose = (REPO_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "ghcr.io/efficientai-tech/efficientai-api:" in compose
    assert "ghcr.io/efficientai-tech/efficientai-worker:" in compose
    assert "efficientai-enterprise" not in compose


def test_enterprise_license_doc_describes_the_private_build():
    license_doc = (REPO_ROOT / "enterprise" / "LICENSE.md").read_text(encoding="utf-8")
    assert "private" in license_doc.lower()
    assert "JWT unlocks" not in license_doc
    assert "Unlock enterprise product capabilities according to the features encoded" not in license_doc
    assert "EFFICIENTAI_LICENSE" in license_doc


def test_public_license_module_has_no_jwt_verification():
    source = (REPO_ROOT / "app" / "core" / "license.py").read_text(encoding="utf-8")
    assert "BEGIN PUBLIC KEY" not in source
    assert "RS256" not in source
    assert "jwt.decode" not in source
    assert "pyjwt" not in source
    assert "EFFICIENTAI_LICENSE_PUBLIC_KEY" not in source


def test_public_edition_ignores_a_configured_license(monkeypatch):
    from app.config import settings
    from app.core.edition import reset_edition
    from app.core.license import has_valid_license, is_feature_enabled
    from app.core.usage_entitlement import has_enterprise_entitlement

    reset_edition()
    monkeypatch.setattr(settings, "EFFICIENTAI_LICENSE", "not-a-real-token", raising=False)
    monkeypatch.setenv("EFFICIENTAI_LICENSE", "not-a-real-token")

    assert has_valid_license() is False
    assert is_feature_enabled("alerts") is False
    assert is_feature_enabled("harbor_simulations") is False
    assert has_enterprise_entitlement() is False
