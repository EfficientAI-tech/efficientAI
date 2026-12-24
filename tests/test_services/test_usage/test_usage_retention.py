"""Tests for OSS usage history pruning."""

from datetime import date, timedelta
from unittest.mock import MagicMock
from uuid import uuid4

from app.core.edition import Edition, install_edition, reset_edition
from app.core.usage_entitlement import OSS_USAGE_HISTORY_DAYS
from app.services.usage.retention import oss_usage_cutoff_date, prune_oss_usage_history


class _RetentionEdition(Edition):
    enterprise = True

    def __init__(self, org_id=None):
        self._org_id = org_id

    def has_entitlement(self, organization_id=None) -> bool:
        if self._org_id is None:
            return True
        return organization_id is not None and str(organization_id) == str(self._org_id)

    def licensed_org_id(self):
        return None if self._org_id is None else str(self._org_id)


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
