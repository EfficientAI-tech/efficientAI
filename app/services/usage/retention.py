"""OSS usage rollup retention — per-org flush beyond history window."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy.orm import Session

from loguru import logger

from app.core.license import license_retention_snapshot
from app.core.usage_entitlement import OSS_USAGE_HISTORY_DAYS
from app.models.database import LLMUsageDaily


def oss_usage_cutoff_date() -> date:
    return date.today() - timedelta(days=OSS_USAGE_HISTORY_DAYS - 1)


def prune_oss_usage_history(db: Session) -> dict:
    """
    Delete rollup rows older than OSS window for non-entitled orgs.
    Deployment-wide license → no deletes. Org-scoped license → skip licensed org.
    A signature-valid expired key deletes nothing: stored usage stays until a
    new key is installed. Access is already limited to the open-source window.

    The license is read once. A clock change later in this function must not
    turn a licensed install into an unlicensed delete.
    """
    snapshot = license_retention_snapshot()
    if snapshot.signed_expired:
        return {"deleted": 0}

    if snapshot.features and snapshot.org_id is None:
        return {"deleted": 0}

    cutoff = oss_usage_cutoff_date()

    query = db.query(LLMUsageDaily).filter(LLMUsageDaily.usage_date < cutoff)
    if snapshot.features and snapshot.org_id is not None:
        query = query.filter(LLMUsageDaily.organization_id != snapshot.org_id)

    deleted = query.delete(synchronize_session=False)
    db.commit()

    if deleted:
        logger.info("pruned_oss_usage_history deleted_rows={} cutoff={}", deleted, cutoff)

    return {"deleted": deleted, "cutoff": cutoff.isoformat()}
