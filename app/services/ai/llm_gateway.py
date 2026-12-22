"""
Public LLM gateway stub.

The open-source hot path always routes directly to providers. Licensed private
boots overlay the enterprise Bifrost / LiteLLM Proxy implementation onto this
module before the public app imports it.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Dict, Literal, Optional, Tuple
from urllib.parse import urlparse
from uuid import UUID

from loguru import logger
from sqlalchemy.orm import Session

from app.config import settings

GatewayType = Literal["bifrost", "litellm_proxy"]
GatewayTypeOverride = Literal["inherit", "bifrost", "litellm_proxy"]
GatewayInterface = Literal["litellm_shim", "native_openai"]
GatewayInterfaceOverride = Literal["inherit", "litellm_shim", "native_openai"]
RoutingMode = Literal["inherit", "gateway", "direct"]
EffectiveRouting = Literal["direct", "bifrost", "litellm_proxy"]

GATEWAY_MANAGED_KEY_SENTINEL = "__bifrost_gateway_managed__"
LITELLM_GATEWAY_PLACEHOLDER_API_KEY = "gateway-managed"


def gateway_managed_credentials_enabled() -> bool:
    """Public builds never treat provider keys as gateway-managed."""
    return False


def is_gateway_managed_stored_key(encrypted_api_key: str) -> bool:
    """Return True when the stored credential is the gateway-managed placeholder."""
    try:
        from app.core.encryption import decrypt_api_key

        return decrypt_api_key(encrypted_api_key) == GATEWAY_MANAGED_KEY_SENTINEL
    except Exception:
        return False


@dataclass(frozen=True)
class CredentialRoutingContext:
    """Per-credential routing preferences."""

    routing_mode: RoutingMode = "inherit"
    gateway_model: Optional[str] = None
    gateway_type: GatewayTypeOverride = "inherit"
    gateway_interface: GatewayInterfaceOverride = "inherit"
    gateway_base_url: Optional[str] = None
    gateway_auth_header: Optional[str] = None
    gateway_auth_secret_env: Optional[str] = None
    gateway_auth_secret: Optional[str] = None
    gateway_extra_headers: Optional[Dict[str, str]] = None


def _normalize_routing_mode(value: Any) -> RoutingMode:
    mode = value.value if hasattr(value, "value") else value
    mode = str(mode or "inherit").strip().lower()
    if mode in ("inherit", "gateway", "direct"):
        return mode  # type: ignore[return-value]
    return "inherit"


def _normalize_gateway_interface(value: Any) -> GatewayInterfaceOverride:
    iface = value.value if hasattr(value, "value") else value
    iface = str(iface or "inherit").strip().lower()
    if iface in ("inherit", "litellm_shim", "native_openai"):
        return iface  # type: ignore[return-value]
    return "inherit"


def _normalize_gateway_type(value: Any) -> GatewayTypeOverride:
    gtype = value.value if hasattr(value, "value") else value
    gtype = str(gtype or "inherit").strip().lower()
    if gtype in ("inherit", "bifrost", "litellm_proxy"):
        return gtype  # type: ignore[return-value]
    return "inherit"


def _normalize_gateway_extra_headers(value: Any) -> Optional[Dict[str, str]]:
    if not value or not isinstance(value, dict):
        return None
    normalized: Dict[str, str] = {}
    for raw_key, raw_val in value.items():
        key = str(raw_key).strip()
        if not key:
            continue
        normalized[key] = str(raw_val)
    return normalized or None


def _decrypt_gateway_auth_secret(encrypted: Any) -> Optional[str]:
    if not encrypted:
        return None
    try:
        from app.core.encryption import decrypt_api_key

        return decrypt_api_key(encrypted)
    except Exception as exc:
        logger.warning("Failed to decrypt credential gateway auth secret: {}", exc)
        return None


def routing_context_from_ai_provider(provider: Any) -> CredentialRoutingContext:
    """Build routing context from an ``AIProvider`` row."""
    gateway_model = getattr(provider, "gateway_model", None)
    if gateway_model:
        gateway_model = str(gateway_model).strip() or None
    gateway_base_url = getattr(provider, "gateway_base_url", None)
    if gateway_base_url:
        gateway_base_url = str(gateway_base_url).strip() or None
    gateway_auth_header = getattr(provider, "gateway_auth_header", None)
    if gateway_auth_header:
        gateway_auth_header = str(gateway_auth_header).strip() or None
    gateway_auth_secret_env = getattr(provider, "gateway_auth_secret_env", None)
    if gateway_auth_secret_env:
        gateway_auth_secret_env = str(gateway_auth_secret_env).strip() or None
    return CredentialRoutingContext(
        routing_mode=_normalize_routing_mode(getattr(provider, "routing_mode", "inherit")),
        gateway_model=gateway_model,
        gateway_type=_normalize_gateway_type(getattr(provider, "gateway_type", "inherit")),
        gateway_interface=_normalize_gateway_interface(
            getattr(provider, "gateway_interface", "inherit")
        ),
        gateway_base_url=gateway_base_url,
        gateway_auth_header=gateway_auth_header,
        gateway_auth_secret_env=gateway_auth_secret_env,
        gateway_auth_secret=_decrypt_gateway_auth_secret(
            getattr(provider, "gateway_auth_secret", None)
        ),
        gateway_extra_headers=_normalize_gateway_extra_headers(
            getattr(provider, "gateway_extra_headers", None)
        ),
    )


def routing_context_from_integration(integration: Any) -> CredentialRoutingContext:
    """Build routing context from a voice-platform ``Integration`` row."""
    return CredentialRoutingContext(
        routing_mode=_normalize_routing_mode(getattr(integration, "routing_mode", "inherit")),
    )


def resolve_litellm_model(
    *,
    workload_model_str: str,
    gateway_active: bool,
    credential: Optional[CredentialRoutingContext],
) -> str:
    """Public stub ignores gateway model aliases and uses the workload model."""
    from app.services.ai.llm_service import canonical_litellm_model_id

    if gateway_active and credential and credential.gateway_model:
        return canonical_litellm_model_id(credential.gateway_model)
    return workload_model_str


def resolve_litellm_api_key(
    organization_id: UUID,
    db: Session,
    ai_provider: Any,
    *,
    credential: Optional[CredentialRoutingContext] = None,
) -> Optional[str]:
    """Decrypt the org credential. Public routing is always direct."""
    from app.core.encryption import decrypt_api_key

    ctx = credential or routing_context_from_ai_provider(ai_provider)
    try:
        raw_key = decrypt_api_key(ai_provider.api_key)
    except Exception as exc:
        raise RuntimeError(
            f"Failed to decrypt API key for provider {ai_provider.provider}: {exc}"
        ) from exc

    _, effective = resolve_effective_routing(organization_id, db, ctx)
    if effective == "direct" and raw_key == GATEWAY_MANAGED_KEY_SENTINEL:
        raise RuntimeError(
            "AI provider is configured for gateway-managed credentials, "
            "but routing is set to direct. Add a provider API key or "
            "change routing mode to gateway."
        )
    return raw_key


@dataclass(frozen=True)
class LLMGatewayConfig:
    """Resolved gateway settings for a single LiteLLM call."""

    gateway_type: GatewayType
    gateway_interface: GatewayInterface
    api_base: str
    virtual_key: Optional[str]
    auth_header: Optional[str]
    extra_headers: Optional[Dict[str, str]]
    master_key: Optional[str]
    passthrough_provider_keys: bool


def normalize_bifrost_url(base_url: str) -> str:
    """Ensure the Bifrost LiteLLM proxy URL is well-formed."""
    url = (base_url or "").strip().rstrip("/")
    if not url:
        return ""
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        raise ValueError(
            "Bifrost base_url must be an absolute URL including scheme and host "
            "(e.g. http://localhost:8080/litellm)."
        )
    if not url.endswith("/litellm"):
        logger.warning(
            "Bifrost base_url '{}' does not end with '/litellm'; appending suffix.",
            url,
        )
        url = f"{url}/litellm"
    return url


_NATIVE_OPENAI_PATH_SUFFIXES = (
    "/v1/chat/completions",
    "/v1/completions",
    "/chat/completions",
    "/litellm",
)


def normalize_bifrost_native_url(base_url: str) -> str:
    """Ensure a Bifrost native OpenAI-compatible URL is well-formed."""
    url = (base_url or "").strip().rstrip("/")
    if not url:
        return ""
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        raise ValueError(
            "Bifrost base_url must be an absolute URL including scheme and host "
            "(e.g. http://localhost:8080)."
        )
    original = url
    stripped_paths = False
    while True:
        stripped = False
        for suffix in _NATIVE_OPENAI_PATH_SUFFIXES:
            if url.endswith(suffix):
                url = url[: -len(suffix)]
                stripped = True
                stripped_paths = True
                break
        if not stripped:
            break
    if not url.endswith("/v1"):
        url = f"{url}/v1"
    if stripped_paths:
        logger.warning(
            "Normalized native Bifrost base_url '{}' -> '{}'. "
            "Use the host root only (e.g. http://localhost:8080); "
            "/v1 is appended automatically for LiteLLM.",
            original,
            url,
        )
    return url


def normalize_litellm_proxy_url(base_url: str) -> str:
    """Ensure a LiteLLM Proxy URL is well-formed."""
    url = (base_url or "").strip().rstrip("/")
    if not url:
        return ""
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        raise ValueError(
            "LiteLLM proxy base_url must be an absolute URL including scheme and host "
            "(e.g. http://localhost:4000)."
        )
    return url


def _platform_config() -> Dict[str, Any]:
    gateway_type = (settings.LLM_GATEWAY_TYPE or "bifrost").strip().lower()
    if gateway_type not in ("bifrost", "litellm_proxy"):
        gateway_type = "bifrost"
    return {
        "enabled": bool(settings.LLM_GATEWAY_ENABLED),
        "gateway_type": gateway_type,
        "base_url": (settings.LLM_GATEWAY_BASE_URL or "").strip() or None,
        "virtual_key": (settings.LLM_GATEWAY_VIRTUAL_KEY or "").strip() or None,
        "master_key": (settings.LLM_GATEWAY_MASTER_KEY or "").strip() or None,
        "passthrough_provider_keys": bool(settings.LLM_GATEWAY_PASSTHROUGH_PROVIDER_KEYS),
        "gateway_interface": (settings.LLM_GATEWAY_INTERFACE or "litellm_shim").strip().lower(),
    }


def _get_org_raw_settings(organization_id: UUID, db: Session) -> Dict[str, Any]:
    from app.models.database import Organization

    org = db.query(Organization).filter(Organization.id == organization_id).first()
    if not org:
        return {}
    raw = org.llm_gateway_settings
    return dict(raw) if isinstance(raw, dict) else {}


def org_gateway_settings_for_call(organization_id: UUID, db: Session) -> Dict[str, Any]:
    """``llm_gateway_settings`` for the LLM call path, without a DB read per call."""
    import copy

    from app.services.ai.llm_call_scope import scoped
    from app.services.ai.llm_credential_version import (
        cache_ttl_seconds,
        read_llm_config_version,
    )
    from app.workers.catalog_cache import cached_catalog_fetch

    def _cached() -> Dict[str, Any]:
        version = read_llm_config_version(organization_id)
        if version is None:
            return _get_org_raw_settings(organization_id, db)
        return cached_catalog_fetch(
            "llmcfg_org",
            f"{organization_id}:{version}",
            lambda: _get_org_raw_settings(organization_id, db),
            ttl_seconds=cache_ttl_seconds(),
        )

    return copy.deepcopy(scoped(("org", str(organization_id)), _cached))


def _format_gateway_auth_header_value(header_name: str, secret: str) -> str:
    if header_name.lower() == "authorization":
        if secret.lower().startswith("bearer "):
            return secret
        return f"Bearer {secret}"
    return secret


def resolve_effective_routing(
    organization_id: UUID,
    db: Session,
    credential: Optional[CredentialRoutingContext] = None,
) -> Tuple[Optional[LLMGatewayConfig], EffectiveRouting]:
    """Public builds always call providers directly."""
    return None, "direct"


def resolve_llm_gateway(
    organization_id: UUID,
    db: Session,
    *,
    credential: Optional[CredentialRoutingContext] = None,
) -> Optional[LLMGatewayConfig]:
    """Return effective LLM gateway config, or ``None`` for direct routing."""
    return None


def _credential_routing_context(credential: Any) -> CredentialRoutingContext:
    if isinstance(credential, CredentialRoutingContext):
        return credential
    if hasattr(credential, "provider"):
        return routing_context_from_ai_provider(credential)
    if hasattr(credential, "platform"):
        return routing_context_from_integration(credential)
    return CredentialRoutingContext(
        routing_mode=_normalize_routing_mode(credential),
    )


def get_credential_effective_gateway_interface(
    organization_id: UUID,
    db: Session,
    credential: Any,
) -> GatewayInterface:
    ctx = _credential_routing_context(credential)
    if ctx.gateway_interface in ("litellm_shim", "native_openai"):
        return ctx.gateway_interface
    platform = _platform_config()
    iface = platform.get("gateway_interface", "litellm_shim")
    if iface == "native_openai":
        return "native_openai"
    return "litellm_shim"


def get_credential_effective_gateway_type(
    organization_id: UUID,
    db: Session,
    credential: Any,
) -> GatewayType:
    ctx = _credential_routing_context(credential)
    if ctx.gateway_type in ("bifrost", "litellm_proxy"):
        return ctx.gateway_type
    platform = _platform_config()
    gtype = platform.get("gateway_type", "bifrost")
    if gtype == "litellm_proxy":
        return "litellm_proxy"
    return "bifrost"


def get_credential_effective_routing_label(
    organization_id: UUID,
    db: Session,
    credential: Any,
) -> EffectiveRouting:
    """Public builds report direct routing for every credential."""
    return "direct"


def apply_llm_gateway(
    call_kwargs: Dict[str, Any],
    *,
    organization_id: UUID,
    db: Session,
    model: Optional[str] = None,
    credential: Optional[CredentialRoutingContext] = None,
) -> Dict[str, Any]:
    """Leave LiteLLM kwargs unchanged. Private boots replace this function."""
    return call_kwargs


def litellm_completion(
    *,
    organization_id: UUID,
    db: Session,
    credential: Optional[CredentialRoutingContext] = None,
    **kwargs: Any,
):
    """Call ``litellm.completion`` on the direct provider path."""
    import litellm

    kwargs = apply_llm_gateway(
        kwargs,
        organization_id=organization_id,
        db=db,
        credential=credential,
    )
    response = litellm.completion(**kwargs)
    try:
        from app.services.usage.context import (
            LLMUsageProductSection,
            ensure_usage_context,
            reset_usage_context,
        )
        from app.services.usage.llm_usage import record_llm_usage
        from app.services.usage.normalize import (
            normalize_llm_usage,
            usage_snapshot_is_billable,
        )

        usage_token = ensure_usage_context(
            organization_id,
            product_section=LLMUsageProductSection.OTHER,
        )
        try:
            model_name = str(kwargs.get("model") or "unknown")
            if "/" in model_name:
                model_name = model_name.rsplit("/", 1)[-1]
            snapshot = normalize_llm_usage(raw_response=response)
            if usage_snapshot_is_billable(snapshot):
                record_llm_usage(
                    model_name,
                    snapshot,
                    organization_id=organization_id,
                )
        finally:
            if usage_token is not None:
                reset_usage_context(usage_token)
    except Exception as exc:
        logger.debug("litellm_completion usage record skipped: {}", exc)
    return response


@contextmanager
def litellm_batch_completion_recording(
    *,
    organization_id: UUID,
    db: Session,
    model: Optional[str] = None,
    credential: Optional[CredentialRoutingContext] = None,
):
    """Temporarily wrap litellm.batch_completion to record usage for each response."""
    import litellm

    from app.services.usage.llm_usage import record_llm_usage
    from app.services.usage.normalize import (
        normalize_llm_usage,
        usage_snapshot_is_billable,
    )

    original = litellm.batch_completion

    def _recording_batch(**kwargs: Any):
        kwargs = apply_llm_gateway(
            kwargs,
            organization_id=organization_id,
            db=db,
            model=model or kwargs.get("model"),
            credential=credential,
        )
        responses = original(**kwargs)
        model_name = str(kwargs.get("model") or model or "unknown")
        if "/" in model_name:
            model_name = model_name.rsplit("/", 1)[-1]
        items = responses if isinstance(responses, list) else [responses]
        for resp in items:
            if resp is None:
                continue
            try:
                snapshot = normalize_llm_usage(raw_response=resp)
                if not usage_snapshot_is_billable(snapshot):
                    continue
                record_llm_usage(
                    model_name,
                    snapshot,
                    organization_id=organization_id,
                )
            except Exception as exc:
                logger.debug("litellm batch usage record skipped: {}", exc)
        return responses

    litellm.batch_completion = _recording_batch
    try:
        yield
    finally:
        litellm.batch_completion = original
