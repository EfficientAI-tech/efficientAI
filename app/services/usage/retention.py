"""OSS usage rollup retention — per-org flush beyond history window."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.orm import Session

from loguru import logger

from app.core.edition import get_edition
from app.core.usage_entitlement import OSS_USAGE_HISTORY_DAYS
from app.models.database import LLMUsageDaily


def oss_usage_cutoff_date() -> date:
    return date.today() - timedelta(days=OSS_USAGE_HISTORY_DAYS - 1)


def prune_oss_usage_history(db: Session) -> dict:
    """
    Delete rollup rows older than OSS window for non-entitled orgs.
    Deployment-wide entitlement → no deletes. Org-scoped entitlement → skip
    the licensed org. The public edition never entitles, so a public process
    always prunes.
    """
    edition = get_edition()
    licensed_org = edition.licensed_org_id()
    if licensed_org is None and edition.has_entitlement():
        return {"deleted": 0}

    cutoff = oss_usage_cutoff_date()

    query = db.query(LLMUsageDaily).filter(LLMUsageDaily.usage_date < cutoff)
    if licensed_org is not None:
        from uuid import UUID

        if edition.has_entitlement(UUID(licensed_org)):
            query = query.filter(LLMUsageDaily.organization_id != licensed_org)

    deleted = query.delete(synchronize_session=False)
    db.commit()

    if deleted:
        logger.info("pruned_oss_usage_history deleted_rows={} cutoff={}", deleted, cutoff)

    return {"deleted": deleted, "cutoff": cutoff.isoformat()}
