"""Edition-backed enterprise feature facade for the public package.

The public edition ignores ``EFFICIENTAI_LICENSE``. JWT verification lives in
the private enterprise package. Callers keep using these helpers; they read
the installed ``Edition``.
"""

from typing import Any, Dict, List, Optional
from uuid import UUID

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


def get_license_info() -> Dict[str, Any]:
    """Return claims from the installed edition. The public edition ignores licenses."""
    from app.core.edition import get_edition

    payload = get_edition().license_payload()
    return dict(payload) if isinstance(payload, dict) else {}


def get_enabled_features() -> List[str]:
    """Return catalog features enabled by the installed edition."""
    from app.core.edition import get_edition

    edition = get_edition()
    enabled = getattr(edition, "_enabled_features", None)
    if callable(enabled):
        return [feature for feature in enabled() if feature in FEATURE_CATALOG]
    return [
        feature
        for feature in FEATURE_CATALOG
        if edition.is_feature_enabled(feature)
    ]


def get_feature_catalog() -> Dict[str, Dict[str, str]]:
    """Return metadata for all enterprise features."""
    # Return shallow copies to avoid callers mutating global state.
    return {feature: meta.copy() for feature, meta in FEATURE_CATALOG.items()}


def get_licensed_org_id() -> Optional[str]:
    """Return the org_id the installed edition is scoped to, if any."""
    from app.core.edition import get_edition

    return get_edition().licensed_org_id()


def has_valid_license(organization_id: Optional[UUID] = None) -> bool:
    """True when the installed edition entitles this organization."""
    from app.core.edition import get_edition

    return bool(get_edition().has_entitlement(organization_id))


def is_feature_enabled(feature: str, organization_id: Optional[UUID] = None) -> bool:
    """Return whether the installed edition enables this catalog feature."""
    from app.core.edition import get_edition

    return bool(get_edition().is_feature_enabled(feature, organization_id))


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
    from app.core.edition import get_edition

    return bool(get_edition().has_auth_feature(feature))


def reset_license_cache() -> None:
    """No-op on the public facade. Private verification owns the license cache."""
    return None
