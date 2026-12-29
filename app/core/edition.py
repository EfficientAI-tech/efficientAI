"""Process-wide product edition.

The public package ships the open-source edition. A private entrypoint may
replace the singleton with an enterprise edition before ``create_app()``.
The public package never imports the private package.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional
from uuid import UUID


@dataclass(frozen=True)
class UsageRetentionSnapshot:
    """One reading of entitlement used by the usage-history cleanup job."""

    preserve_signed_history: bool
    deployment_entitled: bool
    licensed_org_id: Optional[str]
    org_entitled: bool


class Edition:
    """Open-source edition. Enterprise builds subclass or replace this."""

    enterprise: bool = False

    def register(self, app) -> None:
        """Mount edition-specific routers. Public edition mounts nothing."""
        return None

    def has_entitlement(self, organization_id: Optional[UUID] = None) -> bool:
        """Public edition never entitles an organization by itself."""
        return False

    def extra_auth_providers(self) -> list[Any]:
        """Public edition registers no enterprise auth providers."""
        return []

    def extend_auth_config(self, providers: list[Any], enabled: set[str]) -> list[Any]:
        """Public edition leaves login discovery unchanged."""
        return providers

    def has_auth_feature(self, feature: str) -> bool:
        """Public edition enables no deployment-scoped auth features."""
        return False

    def is_feature_enabled(self, feature: str, organization_id: Optional[UUID] = None) -> bool:
        """Public edition enables no catalog features, even if a license is set."""
        return False

    def license_payload(self) -> dict[str, Any]:
        """Public edition exposes no license claims."""
        return {}

    def licensed_org_id(self) -> Optional[str]:
        """Public edition is never scoped to a licensed organization."""
        return None

    def usage_retention_snapshot(self) -> UsageRetentionSnapshot:
        """Read entitlement once so cleanup cannot straddle a later clock change."""
        licensed_org = self.licensed_org_id()
        if licensed_org is None:
            entitled = bool(self.has_entitlement())
            return UsageRetentionSnapshot(
                preserve_signed_history=False,
                deployment_entitled=entitled,
                licensed_org_id=None,
                org_entitled=entitled,
            )
        try:
            org_entitled = bool(self.has_entitlement(UUID(licensed_org)))
        except ValueError:
            org_entitled = False
        return UsageRetentionSnapshot(
            preserve_signed_history=False,
            deployment_entitled=False,
            licensed_org_id=licensed_org,
            org_entitled=org_entitled,
        )

    def validate_auth_configuration(self) -> None:
        """Public edition adds no extra auth configuration checks."""
        return None


_edition: Edition = Edition()


def get_edition() -> Edition:
    """Return the process edition singleton."""
    return _edition


def install_edition(edition: Edition) -> None:
    """Replace the process edition. Only a private entrypoint should call this."""
    global _edition
    _edition = edition


def reset_edition() -> None:
    """Restore the public edition. Used by tests."""
    global _edition
    _edition = Edition()
