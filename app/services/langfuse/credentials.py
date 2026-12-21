"""Load decrypted Langfuse credentials from an Integration row."""

from __future__ import annotations

from typing import Any, Dict, Tuple

from app.core.encryption import decrypt_api_key
from app.models.database import Integration
from app.services.langfuse.client import LangfuseClient, normalize_host
from app.services.langfuse.constants import CLOUD_HOSTS, DEFAULT_HOST, LANGFUSE_PLATFORM


def integration_settings(integration: Integration) -> Dict[str, Any]:
    raw = integration.settings or {}
    return dict(raw) if isinstance(raw, dict) else {}


def resolve_host(integration: Integration) -> str:
    settings = integration_settings(integration)
    region = str(settings.get("region") or "").lower()
    if integration.api_base_url:
        return normalize_host(integration.api_base_url)
    return CLOUD_HOSTS.get(region, DEFAULT_HOST)


def build_client(integration: Integration) -> LangfuseClient:
    platform = (
        integration.platform.value
        if hasattr(integration.platform, "value")
        else str(integration.platform)
    )
    if platform.lower() != LANGFUSE_PLATFORM:
        raise ValueError("Integration is not a Langfuse connection")
    settings = integration_settings(integration)
    project_id = str(settings.get("project_id") or "").strip()
    secret = decrypt_api_key(integration.api_key)
    public_key = integration.public_key
    if public_key:
        try:
            public_key = decrypt_api_key(public_key)
        except Exception:
            public_key = integration.public_key
    return LangfuseClient(
        secret_key=secret,
        public_key=public_key,
        project_id=project_id,
        host=resolve_host(integration),
    )


def project_id_of(integration: Integration) -> str:
    return str(integration_settings(integration).get("project_id") or "").strip()
