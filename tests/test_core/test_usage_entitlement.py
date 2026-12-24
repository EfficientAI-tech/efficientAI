"""Tests for usage enterprise entitlement."""

from uuid import uuid4

from app.core import usage_entitlement as ue
from app.core.edition import Edition, install_edition, reset_edition


def test_has_enterprise_entitlement_deployment_wide():
    class _Edition(Edition):
        enterprise = True

        def has_entitlement(self, organization_id=None) -> bool:
            return True

    install_edition(_Edition())
    try:
        assert ue.has_enterprise_entitlement() is True
        assert ue.has_enterprise_entitlement(uuid4()) is True
    finally:
        reset_edition()


def test_has_enterprise_entitlement_org_scoped():
    org_id = uuid4()

    class _Edition(Edition):
        enterprise = True

        def has_entitlement(self, organization_id=None) -> bool:
            return organization_id == org_id

    install_edition(_Edition())
    try:
        assert ue.has_enterprise_entitlement(org_id) is True
        assert ue.has_enterprise_entitlement(uuid4()) is False
    finally:
        reset_edition()


def test_has_enterprise_entitlement_no_license():
    reset_edition()
    assert ue.has_enterprise_entitlement(uuid4()) is False


def test_get_usage_policy_oss(monkeypatch):
    monkeypatch.setattr(ue, "has_enterprise_entitlement", lambda _oid=None: False)
    policy = ue.get_usage_policy(uuid4())
    assert policy.extended_history is False
    assert policy.max_history_days == ue.OSS_USAGE_HISTORY_DAYS
