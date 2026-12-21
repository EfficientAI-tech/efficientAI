"""Process-wide product edition.

The public package ships the open-source edition. A private entrypoint may
replace the singleton with an enterprise edition before ``create_app()``.
The public package never imports the private package.
"""

from __future__ import annotations

from typing import Optional
from uuid import UUID


class Edition:
    """Open-source edition. Enterprise builds subclass or replace this."""

    enterprise: bool = False

    def register(self, app) -> None:
        """Mount edition-specific routers. Public edition mounts nothing."""
        return None

    def has_entitlement(self, organization_id: Optional[UUID] = None) -> bool:
        """Public edition never entitles an organization by itself."""
        return False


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
