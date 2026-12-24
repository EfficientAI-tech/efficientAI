"""Public builds keep stored gateway-managed keys detectable and route direct."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.models.enums import CredentialRoutingMode
from app.core.encryption import encrypt_api_key
from app.services.ai.llm_gateway import (
    GATEWAY_MANAGED_KEY_SENTINEL,
    gateway_managed_credentials_enabled,
    is_gateway_managed_stored_key,
    resolve_litellm_api_key,
)
from app.api.v1.routes import aiproviders as aiproviders_routes


def test_public_gateway_managed_credentials_are_disabled():
    assert gateway_managed_credentials_enabled() is False


def test_is_gateway_managed_stored_key_detects_sentinel():
    encrypted = encrypt_api_key(GATEWAY_MANAGED_KEY_SENTINEL)
    assert is_gateway_managed_stored_key(encrypted) is True
    assert is_gateway_managed_stored_key(encrypt_api_key("sk-real")) is False


def test_resolve_litellm_api_key_rejects_gateway_managed_sentinel_on_direct_stub():
    org_id = uuid4()
    provider = SimpleNamespace(
        provider="openai",
        api_key=encrypt_api_key(GATEWAY_MANAGED_KEY_SENTINEL),
    )
    db = SimpleNamespace(
        query=lambda *_args, **_kwargs: SimpleNamespace(
            filter=lambda *_a, **_k: SimpleNamespace(first=lambda: SimpleNamespace(llm_gateway_settings={}))
        )
    )

    with pytest.raises(RuntimeError, match="gateway-managed credentials"):
        resolve_litellm_api_key(org_id, db, provider)


def test_encrypt_provider_api_key_requires_value_for_direct_mode():
    with pytest.raises(HTTPException) as exc:
        aiproviders_routes._encrypt_provider_api_key(
            None,
            routing_mode=CredentialRoutingMode.DIRECT,
        )
    assert exc.value.status_code == 400
