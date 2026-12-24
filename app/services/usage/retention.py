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
    the licensed org. A signature-valid expired key deletes nothing: stored
    usage stays until a new key is installed. Access is already limited to
    the open-source window.

    The edition is read once. A clock change later in this function must not
    turn a licensed install into an unlicensed delete.
    """
    snapshot = get_edition().usage_retention_snapshot()
    if snapshot.preserve_signed_history:
        return {"deleted": 0}

    if snapshot.deployment_entitled:
        return {"deleted": 0}

    cutoff = oss_usage_cutoff_date()

    query = db.query(LLMUsageDaily).filter(LLMUsageDaily.usage_date < cutoff)
    if snapshot.licensed_org_id is not None and snapshot.org_entitled:
        query = query.filter(LLMUsageDaily.organization_id != snapshot.licensed_org_id)

    deleted = query.delete(synchronize_session=False)
    db.commit()

    if deleted:
        logger.info("pruned_oss_usage_history deleted_rows={} cutoff={}", deleted, cutoff)

    return {"deleted": deleted, "cutoff": cutoff.isoformat()}
