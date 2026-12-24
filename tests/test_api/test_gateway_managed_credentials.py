"""Public builds reject gateway-managed credentials that cannot run."""

import pytest
from uuid import UUID

from app.config import settings
from app.models.database import AIProvider
from app.core.encryption import encrypt_api_key
from app.services.ai.llm_gateway import GATEWAY_MANAGED_KEY_SENTINEL


def _set_platform_gateway_passthrough(passthrough: bool):
    settings.LLM_GATEWAY_PASSTHROUGH_PROVIDER_KEYS = passthrough


@pytest.fixture(autouse=True)
def _reset_gateway_settings():
    original = (
        settings.LLM_GATEWAY_ENABLED,
        settings.LLM_GATEWAY_BASE_URL,
        settings.LLM_GATEWAY_PASSTHROUGH_PROVIDER_KEYS,
    )
    yield
    (
        settings.LLM_GATEWAY_ENABLED,
        settings.LLM_GATEWAY_BASE_URL,
        settings.LLM_GATEWAY_PASSTHROUGH_PROVIDER_KEYS,
    ) = original


def test_licensed_public_custom_direct_credential_is_accepted(authenticated_client):
    response = authenticated_client.post(
        "/api/v1/aiproviders",
        json={
            "provider": "custom",
            "name": "Self-hosted OpenAI compatible",
            "api_key": "sk-custom-direct",
            "routing_mode": "direct",
            "endpoint_url": "https://llm.example.com/v1",
            "enabled_models": ["openai/gpt-4o"],
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["provider"] == "custom"
    assert body["routing_mode"] == "direct"
    assert body["endpoint_url"] == "https://llm.example.com/v1"
    assert body["enabled_models"] == ["openai/gpt-4o"]
    assert body["gateway_managed"] is False
    assert body["effective_routing"] == "direct"


def test_licensed_public_custom_direct_requires_endpoint_url(authenticated_client):
    response = authenticated_client.post(
        "/api/v1/aiproviders",
        json={
            "provider": "custom",
            "name": "Missing endpoint",
            "api_key": "sk-custom-direct",
            "routing_mode": "direct",
        },
    )
    assert response.status_code == 400
    assert "endpoint_url" in response.json()["detail"]


def test_licensed_public_custom_direct_requires_enabled_models(authenticated_client):
    response = authenticated_client.post(
        "/api/v1/aiproviders",
        json={
            "provider": "custom",
            "name": "Missing models",
            "api_key": "sk-custom-direct",
            "routing_mode": "direct",
            "endpoint_url": "https://llm.example.com/v1",
        },
    )
    assert response.status_code == 400
    assert "enabled_models" in response.json()["detail"]


def test_public_custom_update_cannot_clear_endpoint_url(authenticated_client):
    created = authenticated_client.post(
        "/api/v1/aiproviders",
        json={
            "provider": "custom",
            "name": "Clear endpoint",
            "api_key": "sk-custom-direct",
            "routing_mode": "direct",
            "endpoint_url": "https://llm.example.com/v1",
            "enabled_models": ["openai/gpt-4o"],
        },
    )
    assert created.status_code == 201
    provider_id = created.json()["id"]

    response = authenticated_client.put(
        f"/api/v1/aiproviders/{provider_id}",
        json={"endpoint_url": None},
    )
    assert response.status_code == 400
    assert "endpoint_url" in response.json()["detail"]

    listed = authenticated_client.get(f"/api/v1/aiproviders/{provider_id}")
    assert listed.status_code == 200
    assert listed.json()["endpoint_url"] == "https://llm.example.com/v1"


def _insert_legacy_custom_provider(db_session, org_id, **overrides):
    row = AIProvider(
        organization_id=org_id,
        provider="custom",
        api_key=encrypt_api_key(overrides.get("api_key", "sk-legacy-custom")),
        name=overrides.get("name", "Legacy custom"),
        endpoint_url=overrides.get("endpoint_url", "https://llm.example.com/v1"),
        enabled_models=overrides.get("enabled_models"),
        gateway_model=overrides.get("gateway_model", "openai/gpt-4o"),
        routing_mode=overrides.get("routing_mode", "direct"),
        is_active=overrides.get("is_active", True),
    )
    db_session.add(row)
    db_session.commit()
    db_session.refresh(row)
    return row


def test_legacy_custom_without_enabled_models_can_be_renamed(
    authenticated_client, db_session, org_id
):
    row = _insert_legacy_custom_provider(db_session, org_id)

    response = authenticated_client.put(
        f"/api/v1/aiproviders/{row.id}",
        json={"name": "Renamed legacy custom"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Renamed legacy custom"
    assert body["endpoint_url"] == "https://llm.example.com/v1"
    assert body["enabled_models"] is None
    assert body["gateway_model"] == "openai/gpt-4o"


def test_legacy_custom_without_enabled_models_can_rotate_key(
    authenticated_client, db_session, org_id
):
    row = _insert_legacy_custom_provider(db_session, org_id)

    response = authenticated_client.put(
        f"/api/v1/aiproviders/{row.id}",
        json={"api_key": "sk-legacy-custom-rotated"},
    )
    assert response.status_code == 200
    assert response.json()["name"] == "Legacy custom"
    assert response.json()["enabled_models"] is None


def test_legacy_custom_without_enabled_models_can_be_disabled(
    authenticated_client, db_session, org_id
):
    row = _insert_legacy_custom_provider(db_session, org_id)

    response = authenticated_client.put(
        f"/api/v1/aiproviders/{row.id}",
        json={"is_active": False},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["is_active"] is False
    assert body["endpoint_url"] == "https://llm.example.com/v1"
    assert body["enabled_models"] is None


def test_legacy_custom_update_may_resubmit_empty_enabled_models(
    authenticated_client, db_session, org_id
):
    row = _insert_legacy_custom_provider(db_session, org_id)

    response = authenticated_client.put(
        f"/api/v1/aiproviders/{row.id}",
        json={"name": "Still legacy", "enabled_models": None},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "Still legacy"
    assert body["enabled_models"] is None


def test_legacy_custom_can_add_enabled_models_later(
    authenticated_client, db_session, org_id
):
    row = _insert_legacy_custom_provider(db_session, org_id)

    response = authenticated_client.put(
        f"/api/v1/aiproviders/{row.id}",
        json={"enabled_models": ["openai/gpt-4o"]},
    )
    assert response.status_code == 200
    assert response.json()["enabled_models"] == ["openai/gpt-4o"]


def test_public_custom_update_cannot_clear_enabled_models(authenticated_client):
    created = authenticated_client.post(
        "/api/v1/aiproviders",
        json={
            "provider": "custom",
            "name": "Keep models",
            "api_key": "sk-custom-direct",
            "routing_mode": "direct",
            "endpoint_url": "https://llm.example.com/v1",
            "enabled_models": ["openai/gpt-4o"],
        },
    )
    assert created.status_code == 201
    provider_id = created.json()["id"]

    response = authenticated_client.put(
        f"/api/v1/aiproviders/{provider_id}",
        json={"enabled_models": None},
    )
    assert response.status_code == 400
    assert "enabled_models" in response.json()["detail"]

    listed = authenticated_client.get(f"/api/v1/aiproviders/{provider_id}")
    assert listed.status_code == 200
    assert listed.json()["enabled_models"] == ["openai/gpt-4o"]


def test_create_aiprovider_gateway_routing_rejected_on_public_build(authenticated_client):
    response = authenticated_client.post(
        "/api/v1/aiproviders",
        json={
            "provider": "custom",
            "name": "Test",
            "routing_mode": "gateway",
            "gateway_model": "gpt-oss-120b",
            "gateway_interface": "native_openai",
            "gateway_base_url": "http://localhost:8080",
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"]["error"] == "enterprise_license_required"


def test_create_aiprovider_keyless_gateway_rejected_even_with_license(authenticated_client):
    response = authenticated_client.post(
        "/api/v1/aiproviders",
        json={
            "provider": "openai",
            "name": "Keyless gateway",
            "routing_mode": "gateway",
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"]["error"] == "enterprise_license_required"


def test_create_aiprovider_keyless_inherit_rejected_on_public_build(authenticated_client):
    _set_platform_gateway_passthrough(False)

    response = authenticated_client.post(
        "/api/v1/aiproviders",
        json={"provider": "openai", "routing_mode": "inherit"},
    )
    assert response.status_code == 400
    assert "api_key" in response.json()["detail"]


def test_create_aiprovider_inherit_with_key_allowed_on_public_build(authenticated_client):
    response = authenticated_client.post(
        "/api/v1/aiproviders",
        json={
            "provider": "openai",
            "api_key": "sk-public-inherit",
            "routing_mode": "inherit",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["gateway_managed"] is False
    assert body["effective_routing"] == "direct"


def test_license_info_hides_gateway_routing_on_public_build(authenticated_client):
    response = authenticated_client.get("/api/v1/settings/license-info")
    assert response.status_code == 200
    body = response.json()
    assert body["is_enterprise"] is True
    assert body["gateway_routing_allowed"] is False


def test_create_integration_gateway_routing_rejected_on_public_build(authenticated_client):
    response = authenticated_client.post(
        "/api/v1/integrations",
        json={
            "platform": "retell",
            "api_key": "secret-key",
            "routing_mode": "gateway",
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"]["error"] == "enterprise_license_required"


def test_create_aiprovider_direct_requires_api_key(authenticated_client):
    _set_platform_gateway_passthrough(True)

    response = authenticated_client.post(
        "/api/v1/aiproviders",
        json={"provider": "openai", "routing_mode": "direct"},
    )
    assert response.status_code == 400


def test_create_aiprovider_without_key_rejected_when_passthrough_enabled(
    authenticated_client,
):
    _set_platform_gateway_passthrough(True)

    response = authenticated_client.post(
        "/api/v1/aiproviders",
        json={"provider": "openai"},
    )
    assert response.status_code == 400


def test_llm_gateway_settings_absent_from_public_api(authenticated_client):
    response = authenticated_client.get("/api/v1/organizations/llm-gateway")
    assert response.status_code == 404


def test_enterprise_edition_still_accepts_keyless_gateway_credentials(
    authenticated_client,
):
    from app.core.edition import Edition, install_edition, reset_edition

    class _EnterpriseEdition(Edition):
        enterprise = True

        def has_entitlement(self, organization_id=None) -> bool:
            return True

    install_edition(_EnterpriseEdition())
    try:
        response = authenticated_client.post(
            "/api/v1/aiproviders",
            json={
                "provider": "openai",
                "name": "Enterprise gateway",
                "routing_mode": "gateway",
            },
        )
        assert response.status_code == 201
        assert response.json()["gateway_managed"] is True
    finally:
        reset_edition()


def test_list_aiproviders_gateway_without_base_url_returns_200(
    authenticated_client, db_session, org_id
):
    """Integrations page must not 500 when a stored gateway credential lacks base_url."""
    row = AIProvider(
        organization_id=org_id,
        provider="custom",
        api_key=encrypt_api_key(GATEWAY_MANAGED_KEY_SENTINEL),
        name="Misconfigured gateway",
        routing_mode="gateway",
        gateway_model="gpt-oss-120b",
        is_active=True,
    )
    db_session.add(row)
    db_session.commit()

    response = authenticated_client.get("/api/v1/aiproviders")
    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["effective_routing"] == "direct"
    assert UUID(body[0]["id"]) == row.id
