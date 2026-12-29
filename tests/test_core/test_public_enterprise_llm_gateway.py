"""Public build leaves LLM gateway routing to the private edition."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from app.services.ai.llm_gateway import apply_llm_gateway, resolve_effective_routing

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_moved_llm_gateway_route_is_absent_from_public_tree():
    assert not (REPO_ROOT / "app" / "api" / "v1" / "routes" / "llm_gateway.py").exists()


def test_public_api_does_not_register_llm_gateway_router():
    api_source = (REPO_ROOT / "app" / "api" / "v1" / "api.py").read_text(encoding="utf-8")
    assert "llm_gateway" not in api_source
    assert "include_router(llm_gateway" not in api_source


def test_public_keeps_direct_routing_stub_and_migrations():
    stub = (REPO_ROOT / "app" / "services" / "ai" / "llm_gateway.py").read_text(encoding="utf-8")
    assert "direct" in stub
    assert (REPO_ROOT / "app" / "migrations" / "050_llm_gateway_settings.py").exists()
    assert (REPO_ROOT / "frontend" / "src" / "lib" / "gatewayRouting.ts").exists()


def test_public_hot_path_always_routes_direct():
    org_id = uuid4()
    db = SimpleNamespace(query=lambda *_args, **_kwargs: SimpleNamespace(filter=lambda *_a, **_k: SimpleNamespace(first=lambda: None)))
    config, routing = resolve_effective_routing(org_id, db)
    assert config is None
    assert routing == "direct"
    kwargs = {"model": "gpt-4o-mini", "api_key": "sk-test"}
    assert apply_llm_gateway(kwargs, organization_id=org_id, db=db) == kwargs


def test_public_frontend_uses_llm_gateway_fallback():
    integrations = (
        REPO_ROOT / "frontend" / "src" / "pages" / "configurations" / "Integrations.tsx"
    ).read_text(encoding="utf-8")
    fallback_root = REPO_ROOT / "frontend" / "src" / "_fallbacks" / "enterprise"
    fallback_modal = fallback_root / "llm_gateway" / "LlmGatewaySettingsModal.tsx"

    assert "@enterprise/llm_gateway" in integrations
    assert fallback_modal.exists()
    fallback_source = fallback_modal.read_text(encoding="utf-8")
    assert "onClose" in fallback_source
    assert "onClick={onClose}" in fallback_source
