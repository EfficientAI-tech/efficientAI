"""Public API no longer serves organization LLM gateway settings."""

from __future__ import annotations


def test_get_llm_gateway_settings_absent_from_public_api(authenticated_client):
    response = authenticated_client.get("/api/v1/organizations/llm-gateway")
    assert response.status_code == 404


def test_put_llm_gateway_settings_absent_from_public_api(authenticated_client):
    response = authenticated_client.put(
        "/api/v1/organizations/llm-gateway",
        json={"mode": "enabled", "gateway_type": "inherit", "gateway_interface": "inherit"},
    )
    assert response.status_code == 404
