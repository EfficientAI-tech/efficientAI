"""Tests for OSS usage history pruning."""

from datetime import date, timedelta
from unittest.mock import MagicMock
from uuid import uuid4

from app.core.edition import Edition, UsageRetentionSnapshot, install_edition, reset_edition
from app.core.usage_entitlement import OSS_USAGE_HISTORY_DAYS
from app.services.usage.retention import oss_usage_cutoff_date, prune_oss_usage_history


class _RetentionEdition(Edition):
    enterprise = True

    def __init__(self, org_id=None, *, preserve_signed_history=False, entitled=True):
        self._org_id = org_id
        self._preserve_signed_history = preserve_signed_history
        self._entitled = entitled

    def has_entitlement(self, organization_id=None) -> bool:
        if not self._entitled or self._preserve_signed_history:
            return False
        if self._org_id is None:
            return True
        return organization_id is not None and str(organization_id) == str(self._org_id)

    def licensed_org_id(self):
        return None if self._org_id is None else str(self._org_id)

    def usage_retention_snapshot(self) -> UsageRetentionSnapshot:
        if self._preserve_signed_history:
            return UsageRetentionSnapshot(
                preserve_signed_history=True,
                deployment_entitled=False,
                licensed_org_id=self.licensed_org_id(),
                org_entitled=False,
            )
        return super().usage_retention_snapshot()


class _SnapshotOnceEdition(Edition):
    enterprise = True

    def __init__(self):
        self.calls = 0

    def usage_retention_snapshot(self) -> UsageRetentionSnapshot:
        self.calls += 1
        if self.calls == 1:
            return UsageRetentionSnapshot(
                preserve_signed_history=False,
                deployment_entitled=True,
                licensed_org_id=None,
                org_entitled=True,
            )
        return UsageRetentionSnapshot(
            preserve_signed_history=False,
            deployment_entitled=False,
            licensed_org_id=None,
            org_entitled=False,
        )


def test_oss_usage_cutoff_inclusive_window():
    cutoff = oss_usage_cutoff_date()
    assert cutoff == date.today() - timedelta(days=OSS_USAGE_HISTORY_DAYS - 1)


def test_prune_skips_deployment_wide_license():
    install_edition(_RetentionEdition())
    mock_db = MagicMock()
    try:
        result = prune_oss_usage_history(mock_db)
        assert result["deleted"] == 0
        mock_db.query.assert_not_called()
    finally:
        reset_edition()


def test_prune_deletes_old_rows_without_license():
    reset_edition()
    mock_query = MagicMock()
    mock_query.filter.return_value = mock_query
    mock_query.delete.return_value = 3
    mock_db = MagicMock()
    mock_db.query.return_value = mock_query

    result = prune_oss_usage_history(mock_db)
    assert result["deleted"] == 3
    mock_db.commit.assert_called_once()


def test_prune_skips_entitled_org_when_license_org_scoped():
    org_id = uuid4()
    install_edition(_RetentionEdition(org_id=org_id))
    mock_query = MagicMock()
    mock_query.filter.return_value = mock_query
    mock_query.delete.return_value = 0
    mock_db = MagicMock()
    mock_db.query.return_value = mock_query
    try:
        result = prune_oss_usage_history(mock_db)
        assert result["deleted"] == 0
        assert mock_query.filter.call_count == 2
    finally:
        reset_edition()


def test_signed_expired_license_does_not_delete_usage_rows():
    install_edition(_RetentionEdition(preserve_signed_history=True, entitled=False))
    mock_db = MagicMock()
    try:
        result = prune_oss_usage_history(mock_db)
        assert result == {"deleted": 0}
        mock_db.query.assert_not_called()
    finally:
        reset_edition()


def test_prune_reads_retention_snapshot_once():
    edition = _SnapshotOnceEdition()
    install_edition(edition)
    mock_db = MagicMock()
    try:
        result = prune_oss_usage_history(mock_db)
        assert result == {"deleted": 0}
        mock_db.query.assert_not_called()
        assert edition.calls == 1
    finally:
        reset_edition()


def test_public_edition_retention_snapshot_prunes():
    reset_edition()
    snapshot = Edition().usage_retention_snapshot()
    assert snapshot.preserve_signed_history is False
    assert snapshot.deployment_entitled is False
    assert snapshot.licensed_org_id is None
    assert snapshot.org_entitled is False
