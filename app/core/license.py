"""
Enterprise license validation for EfficientAI.

License keys are JWT tokens signed with RS256 (asymmetric RSA).
The private key is held by the EfficientAI team.
The public key below is used to verify licenses — it cannot be used to forge them.

Customers set the license via the EFFICIENTAI_LICENSE env var, .env, or config.yml.

JWT payload:
    {
        "features": ["voice_playground", ...],
        "org": "customer-org-name",
        "org_id": "uuid-or-null",       # optional — restricts to a specific org
        "exp": <unix-timestamp>
    }

Behaviour:
    - org_id omitted/null  → license applies to the entire deployment (self-hosted)
    - org_id set            → license only applies to that organization (multi-tenant)
    - the signature is verified once per process; exp is compared to the clock on every read
    - exp is required; a key with no exp is rejected
    - a signature-valid expired key closes access and does not delete stored usage rows
"""

import os
import threading
import time
from dataclasses import dataclass
from typing import Dict, Any, List, Optional
from uuid import UUID
from loguru import logger

# Clock skew allowed after the JWT exp before entitlement closes.
_LICENSE_EXP_LEEWAY_SECONDS = 60

_license_lock = threading.Lock()
_license_cache: Dict[str, Any] | None = None
_license_token_cached: str | None = None
# Set when the configured token verifies but exp is past. Distinct from "no license".
_license_expired_exp: float | None = None
_license_expiry_logged = False
_license_missing_exp_logged = False

FEATURE_CATALOG: Dict[str, Dict[str, str]] = {
    "voice_playground": {
        "title": "Voice Playground",
        "description": "A/B test TTS providers with blind tests and quality analytics.",
        "category": "playground",
    },
    "call_imports": {
        "title": "Call Imports",
        "description": "Bulk-import production call recordings via CSV and run batch evaluations on them.",
        "category": "evaluation",
    },
    "evaluation_clustering": {
        "title": "Evaluation Failure Clustering",
        "description": "Cluster failed evaluation runs from LLM rationales to surface recurring failure patterns.",
        "category": "evaluation",
    },
    "alerts": {
        "title": "Alerting",
        "description": "Threshold-based alerts on evaluation metrics with email and webhook notifications.",
        "category": "monitoring",
    },
    "metric_studio": {
        "title": "Metric Studio",
        "description": "Batch ad-hoc metric scoring runs against evaluation results and call imports.",
        "category": "evaluation",
    },
    "scenario_metrics": {
        "title": "Scenario Metrics",
        "description": "Auto-generate evaluation metrics from agent scenarios and push them into Metrics after review.",
        "category": "evaluation",
    },
    "db_sharding": {
        "title": "Call Import DB Sharding",
        "description": "Horizontally shard call-import row storage across multiple database nodes. Controlled by deployment config, not by the license.",
        "category": "operations",
    },
    "llm_gateway": {
        "title": "LLM Gateway",
        "description": "Route batch LLM workloads through Bifrost or LiteLLM Proxy from Integrations.",
        "category": "integrations",
    },
    "harbor_simulations": {
        "title": "Harbor Simulations",
        "description": "Run Harbor-based simulation batches against production agents.",
        "category": "evaluation",
    },
    "hosted_agents": {
        "title": "Hosted Agents",
        "description": "Create hosted agents from scratch with AI-assisted prompts and test setup.",
        "category": "agents",
    },
    "enterprise_platform": {
        "title": "Enterprise Platform",
        "description": "Unlocks default enterprise offerings (alerts, metric studio, sharding, gateway).",
        "category": "platform",
    },
    "gepa_optimization": {
        "title": "Prompt Optimization",
        "description": "Self-improving voice agents via reflective prompt evolution (GEPA). Open source — catalog entry kept for legacy JWT compatibility.",
        "category": "optimization",
    },
    "red_team_custom": {
        "title": "Red Teaming: Custom Intensity",
        "description": "Set red team attempts per attack family (up to 20 each) instead of the Quick / Standard / Thorough presets.",
        "category": "evaluation",
    },
    "red_team_full": {
        "title": "Red Teaming: Full coverage",
        "description": "Standard, Thorough, and Custom presets with full depth. Open source includes Quick only.",
        "category": "evaluation",
    },
    # --- Authentication features (gate pluggable auth providers) ---
    "oidc_sso": {
        "title": "Enterprise SSO (OIDC)",
        "description": "Bring your own identity provider: Okta, Azure AD, Google Workspace, AWS Cognito, Auth0, Ping, etc.",
        "category": "auth",
    },
    "saml_sso": {
        "title": "SAML SSO",
        "description": "Sign in via SAML 2.0 assertions from an enterprise IdP.",
        "category": "auth",
    },
    "scim_provisioning": {
        "title": "SCIM User Provisioning",
        "description": "Automated user and group sync from your IdP over SCIM 2.0.",
        "category": "auth",
    },
    "mfa_enforce": {
        "title": "Enforced MFA",
        "description": "Require multi-factor authentication for all human sign-ins.",
        "category": "auth",
    },
    "audit_export": {
        "title": "Audit Log Export",
        "description": "Stream authentication and access events to SIEM via S3 or webhook.",
        "category": "auth",
    },
}

# Auth-category features (kept in sync with FEATURE_CATALOG). Used by the
# pluggable auth providers to short-circuit with a helpful error message.
AUTH_FEATURES: List[str] = [
    "oidc_sso",
    "saml_sso",
    "scim_provisioning",
    "mfa_enforce",
    "audit_export",
]

# Backward-compatible export used by existing API response shape.
ENTERPRISE_FEATURES = list(FEATURE_CATALOG.keys())

# Included with any valid enterprise contract (JWT with at least one catalog feature).
DEFAULT_ENTERPRISE_OFFERINGS: List[str] = [
    "alerts",
    "metric_studio",
    "scenario_metrics",
    "llm_gateway",
    "red_team_custom",
    "red_team_full",
]

# RSA public key used to verify enterprise license JWTs.
# The corresponding private key is kept offline by the EfficientAI team.
# Even though this key is visible in the source, it can only VERIFY — not sign — tokens.
EFFICIENTAI_LICENSE_PUBLIC_KEY = """-----BEGIN PUBLIC KEY-----
MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAl6UAH0skICj4UytmqzKJ
jUGj6AFEmOT+NirCEp5nNnqQV7tIPr6GidNju0IWH8/q9QJww18To9PU++BliLi4
3Tjy4fk6EgqbLIP/3ed9SMV2ChiS65QCt8nAhybJbspEjN5ViQy0Vfv9ZlVuR7Bs
nVE9nKi743y9RM6cDhEvKGlMEnHl+5EfG65rzDBbuX3F/U7QbGSi77i5SSxeW+Ac
KcRD+/5rpwuIK6C0BJgzR+zh73vPdfLxa3t3H2u2AzrFmYWxeTYjHZojVi7lp9u+
/O0Ic4T0FliF/6XblXxMmsZ+af1PQfkZtSPHeHLRNAJR7BkeMtS09u0UbJk6MU2/
UwIDAQAB
-----END PUBLIC KEY-----"""


def _get_license_token() -> str | None:
    """Resolve the license token from config.yml, .env, or environment variable."""
    try:
        from app.config import settings
        if settings.EFFICIENTAI_LICENSE:
            return settings.EFFICIENTAI_LICENSE
    except Exception:
        pass
    return os.getenv("EFFICIENTAI_LICENSE")


def _exp_value(payload: Dict[str, Any]) -> Optional[float]:
    """Return a numeric exp claim, or None when the claim is absent or not a number."""
    exp = payload.get("exp")
    if isinstance(exp, bool) or not isinstance(exp, (int, float)):
        return None
    return float(exp)


def _exp_is_past(exp: float, now: float) -> bool:
    return now > exp + _LICENSE_EXP_LEEWAY_SECONDS


def _decode_license() -> Dict[str, Any]:
    """Verify the license JWT signature once. Returns the payload or an empty dict.

    Expiry is not decided here. Callers compare the cached exp to the clock so a
    long-running process stops entitling features when exp passes, without
    another signature check.
    """
    token = _get_license_token()
    if not token:
        return {}

    try:
        import jwt as pyjwt
        from jwt import PyJWTError as JWTError

        payload = pyjwt.decode(
            token,
            EFFICIENTAI_LICENSE_PUBLIC_KEY,
            algorithms=["RS256"],
            options={"verify_exp": False},
        )
        exp = _exp_value(payload)
        if exp is not None and not _exp_is_past(exp, time.time()):
            logger.info(
                "EfficientAI Enterprise license validated — "
                f"org={payload.get('org', 'unknown')}, "
                f"org_id={payload.get('org_id', 'all')}, "
                f"features={payload.get('features', [])}"
            )
        return payload

    except (JWTError, Exception) as e:
        logger.warning(f"Invalid EfficientAI Enterprise license: {e}")
        return {}


def _entitlement_from_cached_claims() -> Dict[str, Any]:
    """Apply exp to the already-verified payload. Empty dict means not entitled."""
    global _license_expired_exp, _license_expiry_logged, _license_missing_exp_logged

    payload = _license_cache or {}
    if not payload:
        _license_expired_exp = None
        return {}

    exp = _exp_value(payload)
    if exp is None:
        _license_expired_exp = None
        if not _license_missing_exp_logged:
            logger.warning(
                "EfficientAI Enterprise license has no exp claim and is not accepted. "
                "Issue a new key with an expiry and restart the API and worker processes."
            )
            _license_missing_exp_logged = True
        return {}

    if _exp_is_past(exp, time.time()):
        _license_expired_exp = exp
        if not _license_expiry_logged:
            logger.warning(
                "EfficientAI Enterprise license has expired. "
                "Install a renewed key and restart the API and worker processes."
            )
            _license_expiry_logged = True
        return {}

    _license_expired_exp = None
    return payload


def _ensure_license_decoded() -> None:
    """Verify the current token once. Does not decide expiry."""
    global _license_cache, _license_token_cached
    global _license_expired_exp, _license_expiry_logged, _license_missing_exp_logged

    current_token = _get_license_token()
    if current_token == _license_token_cached and _license_cache is not None:
        return
    with _license_lock:
        current_token = _get_license_token()
        if current_token != _license_token_cached:
            _license_token_cached = current_token
            _license_cache = None
            _license_expired_exp = None
            _license_expiry_logged = False
            _license_missing_exp_logged = False
        if _license_cache is None:
            _license_cache = _decode_license()


def get_license_info() -> Dict[str, Any]:
    """Return the verified license payload, or an empty dict when it is not entitled.

    The RS256 signature is verified once per token per process. Later calls only
    compare the cached exp to the clock.
    """
    _ensure_license_decoded()
    return _entitlement_from_cached_claims()


def _verified_payload() -> Dict[str, Any]:
    """Cached signature-valid claims, including a past exp. Empty when invalid."""
    _ensure_license_decoded()
    payload = _license_cache or {}
    return payload


def signed_license_is_expired() -> bool:
    """True when the configured token verifies and its exp is past.

    A missing or invalid token is not expired-but-signed.
    """
    payload = _verified_payload()
    exp = _exp_value(payload)
    if not payload or exp is None:
        return False
    return _exp_is_past(exp, time.time())


@dataclass(frozen=True)
class LicenseRetentionSnapshot:
    """One clock reading of the license, for a cleanup that must not re-read it."""

    signed_expired: bool
    features: tuple[str, ...]
    org_id: Optional[str]


def license_retention_snapshot() -> LicenseRetentionSnapshot:
    """One clock reading of the verified claims.

    Expired keys still have claims in the cache. This does not use the empty
    entitlement dict, and it does not read the license a second time.
    """
    payload = _verified_payload()
    exp = _exp_value(payload)
    now = time.time()
    if not payload:
        return LicenseRetentionSnapshot(False, (), None)
    # Signed but unusable: expired, or no exp at all. Keep stored usage rows.
    if exp is None or _exp_is_past(exp, now):
        return LicenseRetentionSnapshot(True, (), None)

    raw_features = payload.get("features", [])
    if not isinstance(raw_features, list):
        features: tuple[str, ...] = ()
    else:
        features = tuple(
            feature for feature in raw_features if feature in FEATURE_CATALOG
        )
    org_id = payload.get("org_id")
    if org_id is not None:
        org_id = str(org_id)
    return LicenseRetentionSnapshot(
        signed_expired=False,
        features=features,
        org_id=org_id,
    )


def get_enabled_features() -> List[str]:
    """Return the list of enterprise features enabled by the current license."""
    licensed_features = get_license_info().get("features", [])
    if not isinstance(licensed_features, list):
        return []
    # Keep only known feature IDs to avoid accidental entitlement typos.
    return [f for f in licensed_features if f in FEATURE_CATALOG]


def get_feature_catalog() -> Dict[str, Dict[str, str]]:
    """Return metadata for all enterprise features."""
    # Return shallow copies to avoid callers mutating global state.
    return {feature: meta.copy() for feature, meta in FEATURE_CATALOG.items()}


def get_licensed_org_id() -> Optional[str]:
    """Return the org_id the license is scoped to, or None for deployment-wide."""
    return get_license_info().get("org_id")


def has_valid_license(organization_id: Optional[UUID] = None) -> bool:
    """True when EFFICIENTAI_LICENSE is a valid, non-expired JWT for this org."""
    info = get_license_info()
    if not info:
        return False

    licensed_org = info.get("org_id")
    if licensed_org is None:
        return True

    if organization_id is None:
        return False

    return str(organization_id) == str(licensed_org)


def _license_applies_to_org(organization_id: Optional[UUID] = None) -> bool:
    """True when a valid JWT is present and applies to the given organization."""
    if not get_enabled_features():
        return False

    return has_valid_license(organization_id)


def is_feature_enabled(feature: str, organization_id: Optional[UUID] = None) -> bool:
    """
    Check whether an enterprise feature is enabled.

    If the license contains an org_id, the requesting organization must match.
    If org_id is absent from the license, the feature is enabled deployment-wide.

    Features in ``DEFAULT_ENTERPRISE_OFFERINGS`` are enabled for any org with
    a valid enterprise entitlement, even when omitted from the JWT feature list.
    """
    if feature in get_enabled_features():
        return _license_applies_to_org(organization_id)

    if feature in DEFAULT_ENTERPRISE_OFFERINGS and _license_applies_to_org(
        organization_id
    ):
        return True

    return False


def get_features_enabled_for_org(organization_id: Optional[UUID] = None) -> List[str]:
    """Return all feature IDs enabled for an organization (JWT + default offerings)."""
    enabled: List[str] = []
    seen: set[str] = set()
    for feature_id in FEATURE_CATALOG:
        if is_feature_enabled(feature_id, organization_id):
            if feature_id not in seen:
                enabled.append(feature_id)
                seen.add(feature_id)
    return enabled


def has_auth_feature(feature: str) -> bool:
    """
    Check whether an auth-category enterprise feature is enabled.

    Unlike `is_feature_enabled`, this is deployment-scoped: auth features
    apply before we know which organization the caller belongs to (we're
    still in the middle of figuring that out!). A license scoped to a
    specific org is therefore treated as deployment-wide for auth.
    """
    if feature not in AUTH_FEATURES:
        return False
    return feature in get_enabled_features()


def reset_license_cache() -> None:
    """Force re-evaluation of the license (useful after env change in tests)."""
    global _license_cache, _license_token_cached
    global _license_expired_exp, _license_expiry_logged, _license_missing_exp_logged
    _license_cache = None
    _license_token_cached = None
    _license_expired_exp = None
    _license_expiry_logged = False
    _license_missing_exp_logged = False
