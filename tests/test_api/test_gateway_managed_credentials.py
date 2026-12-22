"""Public API no longer accepts LLM gateway credential routing."""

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


def test_create_aiprovider_gateway_routing_reports_direct_on_public_stub(authenticated_client):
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
    assert response.status_code == 201
    assert response.json()["effective_routing"] == "direct"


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
