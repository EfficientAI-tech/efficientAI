"""
Pluggable authentication for EfficientAI.

This package exposes one unified `Principal` type and a single `get_principal`
FastAPI dependency that accepts credentials from any of the enabled providers:

    - api_key         (always available, backward compatible)
    - local_password  (email+password, app-signed JWT, OSS default human login)
    - enterprise providers registered by the installed Edition
      (external OIDC lives in the private package)

Configured via `auth.providers` in `config.yml`. Providers not listed there are
disabled. Enterprise providers are appended by `get_edition().extra_auth_providers()`.
"""

from app.core.auth.principal import AuthMethod, Principal
from app.core.auth.providers import (
    AuthError,
    ProviderRegistry,
    get_provider_registry,
)
from app.core.auth.dependency import (
    get_principal,
    get_optional_principal,
    get_user_principal,
    resolve_request_credentials,
)

__all__ = [
    "AuthMethod",
    "Principal",
    "AuthError",
    "ProviderRegistry",
    "get_provider_registry",
    "get_principal",
    "get_optional_principal",
    "get_user_principal",
    "resolve_request_credentials",
]
