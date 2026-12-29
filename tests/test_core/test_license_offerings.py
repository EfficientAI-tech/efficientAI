"""Unit tests for edition-backed feature resolution."""

from uuid import uuid4

from app.core import license as license_module
from app.core.edition import Edition, install_edition, reset_edition
from app.core.license import DEFAULT_ENTERPRISE_OFFERINGS, FEATURE_CATALOG


class _LicensedEdition(Edition):
    enterprise = True

    def __init__(self, features, org_id=None):
        self._features = list(features)
        self._org_id = org_id

    def has_entitlement(self, organization_id=None) -> bool:
        if not self._features:
            return False
        if self._org_id is None:
            return True
        if organization_id is None:
            return False
        return str(organization_id) == str(self._org_id)

    def is_feature_enabled(self, feature: str, organization_id=None) -> bool:
        if feature not in FEATURE_CATALOG:
            return False
        if not self.has_entitlement(organization_id):
            return False
        if feature in self._features:
            return True
        return feature in DEFAULT_ENTERPRISE_OFFERINGS

    def _enabled_features(self) -> list[str]:
        return list(self._features)


def test_default_offerings_enabled_with_any_entitlement():
    org_id = uuid4()
    install_edition(_LicensedEdition(["call_imports"]))
    try:
        assert license_module.is_feature_enabled("alerts", org_id) is True
        assert license_module.is_feature_enabled("metric_studio", org_id) is True
        assert license_module.is_feature_enabled("scenario_metrics", org_id) is True
        assert license_module.is_feature_enabled("db_sharding", org_id) is False
        assert license_module.is_feature_enabled("llm_gateway", org_id) is True
    finally:
        reset_edition()


def test_default_offerings_absent_without_license():
    reset_edition()
    org_id = uuid4()
    assert license_module.is_feature_enabled("alerts", org_id) is False
    assert license_module.is_feature_enabled("call_imports", org_id) is False


def test_has_valid_license_without_feature_entitlements():
    org_id = uuid4()
    install_edition(_LicensedEdition([], org_id=str(org_id)))
    try:
        assert license_module.has_valid_license(org_id) is False
        assert license_module.is_feature_enabled("alerts", org_id) is False
    finally:
        reset_edition()


def test_harbor_and_hosted_agents_not_enabled_from_other_entitlements():
    org_id = uuid4()
    install_edition(_LicensedEdition(["call_imports"]))
    try:
        assert license_module.is_feature_enabled("harbor_simulations", org_id) is False
        assert license_module.is_feature_enabled("hosted_agents", org_id) is False
    finally:
        reset_edition()


def test_get_features_enabled_for_org_includes_defaults():
    org_id = uuid4()
    install_edition(_LicensedEdition(["enterprise_platform"], org_id=str(org_id)))
    try:
        enabled = license_module.get_features_enabled_for_org(org_id)
        assert "enterprise_platform" in enabled
        assert "alerts" in enabled
        assert "metric_studio" in enabled
        assert "scenario_metrics" in enabled
    finally:
        reset_edition()
