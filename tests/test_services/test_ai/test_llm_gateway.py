"""Public LLM gateway stub always routes directly."""

from types import SimpleNamespace
from uuid import uuid4

from app.services.ai.llm_gateway import (
    apply_llm_gateway,
    resolve_effective_routing,
    resolve_llm_gateway,
)


def _org_db():
    org_id = uuid4()
    org = SimpleNamespace(id=org_id, llm_gateway_settings={"enabled": True})

    class _Query:
        def filter(self, *_args, **_kwargs):
            return self

        def first(self):
            return org

    db = SimpleNamespace(query=lambda *_args, **_kwargs: _Query())
    return org_id, db


def test_public_resolve_always_returns_direct():
    org_id, db = _org_db()
    config, routing = resolve_effective_routing(org_id, db)
    assert config is None
    assert routing == "direct"
    assert resolve_llm_gateway(org_id, db) is None


def test_public_apply_leaves_provider_kwargs_unchanged():
    org_id, db = _org_db()
    kwargs = {"model": "gpt-4o-mini", "api_key": "sk-test"}
    assert apply_llm_gateway(kwargs, organization_id=org_id, db=db) == kwargs
