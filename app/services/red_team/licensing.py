"""Red team intensity entitlements (OSS Quick vs Enterprise depths)."""

from __future__ import annotations

from uuid import UUID

from app import dependencies as app_dependencies
from app.services.red_team.presets import INTENSITIES

FULL_INTENSITY_FEATURE = "red_team_full"
CUSTOM_FEATURE = "red_team_custom"

ENTITLEMENT_ERROR = "enterprise_feature_required"


def full_red_team_allowed(organization_id: UUID) -> bool:
    """True when Standard, Thorough, and Custom intensities are licensed."""
    return bool(
        app_dependencies.is_feature_enabled(FULL_INTENSITY_FEATURE, organization_id)
        or app_dependencies.is_feature_enabled(CUSTOM_FEATURE, organization_id)
    )


def allowed_intensities(organization_id: UUID) -> list[str]:
    if full_red_team_allowed(organization_id):
        return list(INTENSITIES)
    return ["quick"]


def intensity_allowed(organization_id: UUID, intensity: str) -> bool:
    return (intensity or "").strip().lower() in allowed_intensities(organization_id)