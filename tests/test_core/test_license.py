"""Public license helpers read the installed edition and ignore a raw key."""

from unittest.mock import MagicMock
from uuid import uuid4

from app.core import license as license_module
from app.core.edition import Edition, install_edition, reset_edition
from app.services.usage.retention import prune_oss_usage_history


class _FeatureEdition(Edition):
    enterprise = True

    def __init__(self, features, org_id=None):
        self._features = list(features)
        self._org_id = org_id

    def has_entitlement(self, organization_id=None) -> bool:
        if self._org_id is None:
            return True
        return organization_id is not None and str(organization_id) == str(self._org_id)

    def is_feature_enabled(self, feature: str, organization_id=None) -> bool:
        return feature in self._features and self.has_entitlement(organization_id)

    def has_auth_feature(self, feature: str) -> bool:
        return feature in self._features

    def licensed_org_id(self):
        return None if self._org_id is None else str(self._org_id)

    def _enabled_features(self) -> list[str]:
        return list(self._features)


def test_get_enabled_features_filters_unknown_features():
    install_edition(_FeatureEdition(["voice_playground", "gepa_optimization"]))
    try:
        enabled = license_module.get_enabled_features()
        assert "voice_playground" in enabled
        assert "gepa_optimization" in enabled
        assert "unknown_feature" not in enabled
    finally:
        reset_edition()


def test_is_feature_enabled_for_deployment_wide_license():
    install_edition(_FeatureEdition(["voice_playground"]))
    try:
        assert license_module.is_feature_enabled("voice_playground") is True
    finally:
        reset_edition()


def test_is_feature_enabled_for_org_scoped_license():
    org_id = uuid4()
    install_edition(_FeatureEdition(["voice_playground"], org_id=org_id))
    try:
        assert license_module.is_feature_enabled("voice_playground", org_id) is True
        assert license_module.is_feature_enabled("voice_playground", uuid4()) is False
        assert license_module.is_feature_enabled("voice_playground", None) is False
    finally:
        reset_edition()


def test_public_edition_ignores_license_environment(monkeypatch):
    from app.config import settings

    reset_edition()
    monkeypatch.setattr(settings, "EFFICIENTAI_LICENSE", "configured-but-ignored", raising=False)
    assert license_module.has_valid_license() is False
    assert license_module.is_feature_enabled("voice_playground") is False
    assert license_module.has_auth_feature("oidc_sso") is False


def test_deployment_entitlement_does_not_delete_usage_rows():
    install_edition(_FeatureEdition(["call_imports"]))
    mock_db = MagicMock()
    try:
        result = prune_oss_usage_history(mock_db)
        assert result == {"deleted": 0}
        mock_db.query.assert_not_called()
    finally:
        reset_edition()


def test_signed_expired_edition_does_not_delete_usage_rows():
    class _ExpiredEdition(Edition):
        def usage_retention_snapshot(self):
            from app.core.edition import UsageRetentionSnapshot

            return UsageRetentionSnapshot(
                preserve_signed_history=True,
                deployment_entitled=False,
                licensed_org_id=None,
                org_entitled=False,
            )

    install_edition(_ExpiredEdition())
    mock_db = MagicMock()
    try:
        result = prune_oss_usage_history(mock_db)
        assert result == {"deleted": 0}
        mock_db.query.assert_not_called()
    finally:
        reset_edition()


def test_missing_license_still_prunes_old_usage_rows():
    reset_edition()
    mock_query = MagicMock()
    mock_query.filter.return_value = mock_query
    mock_query.delete.return_value = 2
    mock_db = MagicMock()
    mock_db.query.return_value = mock_query
    result = prune_oss_usage_history(mock_db)
    assert result["deleted"] == 2
    mock_db.commit.assert_called_once()


def test_get_feature_catalog_returns_copy_not_global_reference():
    catalog = license_module.get_feature_catalog()
    catalog["voice_playground"]["title"] = "Mutated"

    fresh_catalog = license_module.get_feature_catalog()
    assert fresh_catalog["voice_playground"]["title"] != "Mutated"
