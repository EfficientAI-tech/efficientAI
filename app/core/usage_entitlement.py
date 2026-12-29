"""Enterprise entitlement for usage history (any catalog feature, not per-feature gates)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
from uuid import UUID

from app.core.edition import get_edition

OSS_USAGE_HISTORY_DAYS = 7


@dataclass(frozen=True)
class UsagePolicySnapshot:
    extended_history: bool
    max_history_days: Optional[int] = None

    def as_dict(self) -> dict:
        return {
            "extended_history": self.extended_history,
            "max_history_days": self.max_history_days,
        }


def has_enterprise_entitlement(organization_id: Optional[UUID] = None) -> bool:
    """True when the installed edition entitles this organization."""
    return bool(get_edition().has_entitlement(organization_id))


def deployment_has_entitlement() -> bool:
    """Deployment-wide entitlement from the installed edition."""
    edition = get_edition()
    return bool(edition.has_entitlement()) and edition.licensed_org_id() is None


def get_usage_policy(organization_id: UUID) -> UsagePolicySnapshot:
    if has_enterprise_entitlement(organization_id):
        return UsagePolicySnapshot(extended_history=True, max_history_days=None)
    return UsagePolicySnapshot(
        extended_history=False,
        max_history_days=OSS_USAGE_HISTORY_DAYS,
    )
