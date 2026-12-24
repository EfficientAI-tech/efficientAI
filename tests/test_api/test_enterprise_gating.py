"""API tests for OSS vs enterprise feature gates (unlicensed client)."""

from __future__ import annotations

import json
from uuid import uuid4

import pytest

from app.core import license as license_module


@pytest.fixture
def unlicensed_client(authenticated_client, monkeypatch):
    """Authenticated client on the public edition, which ignores a license key."""
    import app.dependencies as app_dependencies
    from app.config import settings

    monkeypatch.setattr(settings, "EFFICIENTAI_LICENSE", None, raising=False)
    monkeypatch.delenv("EFFICIENTAI_LICENSE", raising=False)
    monkeypatch.setattr(license_module, "get_license_info", lambda: {})
    license_module.reset_license_cache()
    # conftest._build_session_api_app() stubs app.dependencies.is_feature_enabled;
    # require_enterprise_feature() resolves that name at call time.
    monkeypatch.setattr(
        app_dependencies,
        "is_feature_enabled",
        license_module.is_feature_enabled,
    )

    yield authenticated_client

    license_module.reset_license_cache()


def test_alerts_absent_from_public_api(unlicensed_client):
    payload = {
        "name": "OSS Alert",
        "metric_type": "number_of_calls",
        "aggregation": "sum",
        "operator": ">",
        "threshold_value": 10,
        "time_window_minutes": 60,
        "notify_frequency": "immediate",
    }
    response = unlicensed_client.post("/api/v1/alerts", json=payload)
    assert response.status_code == 404


def test_metric_studio_absent_from_public_api(unlicensed_client):
    response = unlicensed_client.get("/api/v1/metric-studio/runs")
    assert response.status_code == 404


def test_scenario_metrics_absent_from_public_api(unlicensed_client):
    payload = {
        "agent_name": "Agent",
        "production_prompt": "Help users.",
        "scenarios": [{"name": "S1", "description": "Test scenario"}],
    }
    response = unlicensed_client.post("/api/v1/metrics/generate-from-scenarios", json=payload)
    assert response.status_code == 405


def test_prompt_optimization_allowed_without_license(unlicensed_client, make_agent):
    agent = make_agent(description="GEPA OSS")
    response = unlicensed_client.post(
        "/api/v1/prompt-optimization/runs",
        json={"agent_id": str(agent.id), "config": {"max_iterations": 1}},
    )
    assert response.status_code == 201


def test_llm_gateway_enable_forbidden_without_license(unlicensed_client):
    response = unlicensed_client.put(
        "/api/v1/organizations/llm-gateway",
        json={"mode": "enabled", "gateway_type": "inherit", "gateway_interface": "inherit"},
    )
    assert response.status_code == 404


def test_voice_playground_absent_from_public_api(unlicensed_client):
    response = unlicensed_client.get("/api/v1/voice-playground/comparisons")
    assert response.status_code == 404


def test_public_blind_test_absent_from_public_api(unlicensed_client):
    response = unlicensed_client.get("/api/v1/public/blind-tests/share-token")
    assert response.status_code == 404


def test_aiprovider_gateway_routing_forbidden_without_license(unlicensed_client):
    response = unlicensed_client.post(
        "/api/v1/aiproviders",
        json={
            "provider": "openai",
            "name": "OSS should not gateway",
            "routing_mode": "gateway",
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"]["error"] == "enterprise_license_required"


def test_aiprovider_inherit_routing_forbidden_without_license(unlicensed_client):
    response = unlicensed_client.post(
        "/api/v1/aiproviders",
        json={
            "provider": "openai",
            "name": "OSS inherit blocked",
            "routing_mode": "inherit",
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"]["error"] == "enterprise_license_required"


def test_aiprovider_direct_routing_allowed_without_license(unlicensed_client):
    response = unlicensed_client.post(
        "/api/v1/aiproviders",
        json={
            "provider": "openai",
            "name": "OSS direct ok",
            "api_key": "sk-test-direct-only",
            "routing_mode": "direct",
        },
    )
    assert response.status_code == 201
    assert response.json()["routing_mode"] == "direct"


def test_custom_direct_credential_forbidden_without_license(unlicensed_client):
    response = unlicensed_client.post(
        "/api/v1/aiproviders",
        json={
            "provider": "custom",
            "name": "OSS custom",
            "api_key": "sk-custom-direct",
            "routing_mode": "direct",
            "endpoint_url": "https://llm.example.com/v1",
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"]["error"] == "enterprise_license_required"


def test_license_info_includes_oss_quotas(unlicensed_client):
    response = unlicensed_client.get("/api/v1/settings/license-info")
    assert response.status_code == 200
    body = response.json()
    assert body["quotas"]["max_user_metrics"] == 5
    assert body["quotas"]["max_agents"] == 3
    assert body["quotas"]["max_org_members"] == 1
    assert "quota_usage" in body


def test_update_gateway_aiprovider_name_allowed_without_license(
    unlicensed_client, db_session, org_id
):
    from app.core.encryption import encrypt_api_key
    from app.models.database import AIProvider
    from app.services.ai.llm_gateway import GATEWAY_MANAGED_KEY_SENTINEL

    row = AIProvider(
        organization_id=org_id,
        provider="openai",
        api_key=encrypt_api_key(GATEWAY_MANAGED_KEY_SENTINEL),
        name="Before",
        routing_mode="gateway",
        gateway_model="prod-gpt4",
        is_active=True,
    )
    db_session.add(row)
    db_session.commit()

    response = unlicensed_client.put(
        f"/api/v1/aiproviders/{row.id}",
        json={"name": "After"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["name"] == "After"
    assert body["routing_mode"] == "gateway"
    assert body["gateway_model"] == "prod-gpt4"


def test_update_gateway_aiprovider_api_key_allowed_without_license(
    unlicensed_client, db_session, org_id
):
    from app.core.encryption import encrypt_api_key
    from app.models.database import AIProvider
    from app.services.ai.llm_gateway import GATEWAY_MANAGED_KEY_SENTINEL

    row = AIProvider(
        organization_id=org_id,
        provider="openai",
        api_key=encrypt_api_key(GATEWAY_MANAGED_KEY_SENTINEL),
        name="Gateway row",
        routing_mode="inherit",
        is_active=True,
    )
    db_session.add(row)
    db_session.commit()

    response = unlicensed_client.put(
        f"/api/v1/aiproviders/{row.id}",
        json={"api_key": "sk-test-direct-key"},
    )
    assert response.status_code == 200
    assert response.json()["routing_mode"] == "inherit"


def test_update_aiprovider_gateway_field_blocked_without_license(
    unlicensed_client, db_session, org_id
):
    from app.core.encryption import encrypt_api_key
    from app.models.database import AIProvider
    from app.services.ai.llm_gateway import GATEWAY_MANAGED_KEY_SENTINEL

    row = AIProvider(
        organization_id=org_id,
        provider="openai",
        api_key=encrypt_api_key(GATEWAY_MANAGED_KEY_SENTINEL),
        name="Gateway row",
        routing_mode="gateway",
        gateway_model="prod-gpt4",
        is_active=True,
    )
    db_session.add(row)
    db_session.commit()

    response = unlicensed_client.put(
        f"/api/v1/aiproviders/{row.id}",
        json={"gateway_model": "new-production-model"},
    )
    assert response.status_code == 403
    assert response.json()["detail"]["error"] == "enterprise_license_required"


def test_update_aiprovider_routing_mode_gateway_blocked_without_license(
    unlicensed_client, db_session, org_id
):
    from app.core.encryption import encrypt_api_key
    from app.models.database import AIProvider

    row = AIProvider(
        organization_id=org_id,
        provider="openai",
        api_key=encrypt_api_key("sk-existing-direct"),
        name="Direct row",
        routing_mode="direct",
        is_active=True,
    )
    db_session.add(row)
    db_session.commit()

    response = unlicensed_client.put(
        f"/api/v1/aiproviders/{row.id}",
        json={"routing_mode": "gateway"},
    )
    assert response.status_code == 403
    assert response.json()["detail"]["error"] == "enterprise_license_required"


def test_workspace_iam_forbidden_without_license(unlicensed_client, default_workspace):
    response = unlicensed_client.get(
        f"/api/v1/workspaces/{default_workspace.id}/members"
    )
    assert response.status_code == 403
    assert response.json()["detail"]["error"] == "enterprise_license_required"


def test_harbor_simulations_forbidden_without_feature(unlicensed_client):
    response = unlicensed_client.post(
        "/api/v1/simulation-runs",
        json={
            "agent_id": str(uuid4()),
            "scenario_ids": [],
            "persona_ids": [],
            "n_attempts": 1,
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"]["error"] == "enterprise_feature_required"
    assert response.json()["detail"]["feature"] == "harbor_simulations"


def test_update_chat_agent_null_connection_forbidden_without_hosted_agents(
    unlicensed_client, make_ai_provider
):
    cred = make_ai_provider(provider="openai")
    created = unlicensed_client.post(
        "/api/v1/agents",
        json={
            "name": "API Chat Bot",
            "language": "en",
            "description": "You are a helpful support agent.",
            "provider_prompt": "You are a helpful support agent.",
            "call_type": "outbound",
            "call_medium": "chat",
            "chat_connection_type": "customer_api",
            "chat_connection_config": {"api_base_url": "https://example.com"},
        },
    )
    assert created.status_code == 201
    agent_id = created.json()["id"]

    response = unlicensed_client.put(
        f"/api/v1/agents/{agent_id}",
        json={
            "chat_connection_type": None,
            "main_llm_provider": "openai",
            "main_llm_model": "gpt-4o-mini",
            "main_llm_credential_id": str(cred.id),
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"]["feature"] == "hosted_agents"


def test_generate_production_prompt_forbidden_without_hosted_agents(unlicensed_client):
    response = unlicensed_client.post(
        "/api/v1/agents/generate-production-prompt",
        json={
            "brief": "A refunds assistant",
            "agent_name": "Refunds",
            "language": "en",
            "call_type": "inbound",
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"]["error"] == "enterprise_feature_required"
    assert response.json()["detail"]["feature"] == "hosted_agents"


def test_generate_test_prompt_allowed_without_hosted_agents(
    unlicensed_client, monkeypatch, make_ai_provider
):
    make_ai_provider(provider="openai")

    llm_payload = {
        "sections": [
            {
                "key": "complementary_goal",
                "title": "Role and Goal",
                "content": "You are a caller interacting with a support agent.",
            },
            {"key": "talking_style", "title": "Talking Style", "content": "Speak naturally."},
            {"key": "questions_to_ask", "title": "Questions to Ask", "content": "Ask about your issue."},
            {
                "key": "information_to_relay",
                "title": "Information to Relay",
                "content": "Provide account details when asked.",
            },
            {"key": "constraints", "title": "Constraints", "content": "Stay realistic."},
        ],
        "first_message": {
            "production_mode": "assistant_speaks_first",
            "production_message": "Thank you for calling support.",
        },
    }
    from app.services.testing.agent_test_setup_generation import llm_service

    monkeypatch.setattr(
        llm_service,
        "generate_response",
        lambda **_kwargs: {"text": json.dumps(llm_payload)},
    )

    response = unlicensed_client.post(
        "/api/v1/agents/generate-test-prompt",
        json={
            "production_prompt": "You are a support agent. Greet callers and help with FAQs.",
            "agent_name": "Support Bot",
            "language": "en",
            "call_type": "inbound",
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["sections"]) == 5
    assert "caller interacting with a support agent" in body["test_agent_prompt"]
    assert body["provider"] == "openai"
