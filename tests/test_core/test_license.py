"""Unit tests for enterprise license helpers."""

from unittest.mock import MagicMock
from uuid import uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from jose import jwt
from loguru import logger

from app.core import license as license_module
from app.services.usage.retention import prune_oss_usage_history


def _rsa_pem_pair() -> tuple[str, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_pem = key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("ascii")
    public_pem = key.public_key().public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    ).decode("ascii")
    return private_pem, public_pem


def _install_license(monkeypatch, *, claims: dict, private_pem: str, public_pem: str) -> dict:
    token = jwt.encode(claims, private_pem, algorithm="RS256")
    monkeypatch.setattr(license_module, "EFFICIENTAI_LICENSE_PUBLIC_KEY", public_pem)
    monkeypatch.setattr(license_module, "_get_license_token", lambda: token)
    license_module.reset_license_cache()
    return {"now": 1_700_000_000}


def _bind_clock(monkeypatch, clock: dict) -> None:
    monkeypatch.setattr(license_module.time, "time", lambda: clock["now"])


def test_get_enabled_features_filters_unknown_features(monkeypatch):
    monkeypatch.setattr(
        license_module,
        "get_license_info",
        lambda: {"features": ["voice_playground", "unknown_feature", "gepa_optimization"]},
    )

    enabled = license_module.get_enabled_features()

    assert "voice_playground" in enabled
    assert "gepa_optimization" in enabled
    assert "unknown_feature" not in enabled


def test_is_feature_enabled_for_deployment_wide_license(monkeypatch):
    monkeypatch.setattr(
        license_module,
        "get_license_info",
        lambda: {"features": ["voice_playground"], "org_id": None},
    )

    assert license_module.is_feature_enabled("voice_playground") is True


def test_is_feature_enabled_for_org_scoped_license(monkeypatch):
    org_id = uuid4()
    monkeypatch.setattr(
        license_module,
        "get_license_info",
        lambda: {"features": ["voice_playground"], "org_id": str(org_id)},
    )

    assert license_module.is_feature_enabled("voice_playground", org_id) is True
    assert license_module.is_feature_enabled("voice_playground", uuid4()) is False
    assert license_module.is_feature_enabled("voice_playground", None) is False


def test_cached_license_stops_at_exp_without_another_signature_check(monkeypatch):
    private_pem, public_pem = _rsa_pem_pair()
    issued_at = 1_700_000_000
    exp = issued_at + 3600
    clock = _install_license(
        monkeypatch,
        claims={
            "org": "Cached Customer",
            "org_id": None,
            "features": ["voice_playground", "oidc_sso"],
            "iat": issued_at,
            "exp": exp,
        },
        private_pem=private_pem,
        public_pem=public_pem,
    )
    clock["now"] = issued_at
    _bind_clock(monkeypatch, clock)

    decode_calls = {"n": 0}
    real_decode = jwt.decode

    def counting_decode(*args, **kwargs):
        decode_calls["n"] += 1
        return real_decode(*args, **kwargs)

    monkeypatch.setattr(jwt, "decode", counting_decode)
    try:
        assert license_module.get_license_info()["org"] == "Cached Customer"
        assert license_module.has_valid_license() is True
        assert license_module.is_feature_enabled("voice_playground") is True
        assert license_module.has_auth_feature("oidc_sso") is True
        assert decode_calls["n"] == 1

        clock["now"] = exp + license_module._LICENSE_EXP_LEEWAY_SECONDS
        assert license_module.has_valid_license() is True

        clock["now"] = exp + license_module._LICENSE_EXP_LEEWAY_SECONDS + 1
        assert license_module.has_valid_license() is False
        assert license_module.is_feature_enabled("voice_playground") is False
        assert license_module.has_auth_feature("oidc_sso") is False
        assert license_module.signed_license_is_expired() is True
        assert decode_calls["n"] == 1
    finally:
        license_module.reset_license_cache()


def test_license_without_exp_is_rejected_and_warns_once(monkeypatch):
    private_pem, public_pem = _rsa_pem_pair()
    clock = _install_license(
        monkeypatch,
        claims={
            "org": "No Expiry",
            "features": ["call_imports", "oidc_sso"],
            "iat": 1_700_000_000,
        },
        private_pem=private_pem,
        public_pem=public_pem,
    )
    clock["now"] = 1_800_000_000
    _bind_clock(monkeypatch, clock)

    warnings: list[str] = []

    def sink(message):
        warnings.append(message.record["message"])

    handle = logger.add(sink, level="WARNING")
    try:
        assert license_module.has_valid_license() is False
        assert license_module.is_feature_enabled("call_imports") is False
        assert license_module.has_auth_feature("oidc_sso") is False
        assert license_module.signed_license_is_expired() is False
        license_module.get_license_info()
        expiry_warnings = [line for line in warnings if "no exp claim" in line]
        assert len(expiry_warnings) == 1
        assert "is not accepted" in expiry_warnings[0]

        mock_db = MagicMock()
        result = prune_oss_usage_history(mock_db)
        assert result == {"deleted": 0}
        mock_db.query.assert_not_called()
    finally:
        logger.remove(handle)
        license_module.reset_license_cache()


def test_expired_signed_license_does_not_delete_usage_rows(monkeypatch):
    private_pem, public_pem = _rsa_pem_pair()
    org_id = str(uuid4())
    issued_at = 1_700_000_000
    exp = issued_at + 60
    clock = _install_license(
        monkeypatch,
        claims={
            "org": "Lapsed Customer",
            "org_id": org_id,
            "features": ["call_imports"],
            "iat": issued_at,
            "exp": exp,
        },
        private_pem=private_pem,
        public_pem=public_pem,
    )
    clock["now"] = exp + license_module._LICENSE_EXP_LEEWAY_SECONDS + 5
    _bind_clock(monkeypatch, clock)

    mock_db = MagicMock()
    try:
        result = prune_oss_usage_history(mock_db)
        assert result == {"deleted": 0}
        mock_db.query.assert_not_called()
    finally:
        license_module.reset_license_cache()


def test_prune_keeps_rows_when_clock_crosses_exp_during_cleanup(monkeypatch):
    """A later clock reading must not turn one valid snapshot into a delete."""
    private_pem, public_pem = _rsa_pem_pair()
    issued_at = 1_700_000_000
    exp = issued_at + 3600
    _install_license(
        monkeypatch,
        claims={
            "org": "Crossing Expiry",
            "org_id": None,
            "features": ["call_imports"],
            "iat": issued_at,
            "exp": exp,
        },
        private_pem=private_pem,
        public_pem=public_pem,
    )
    still_valid = exp + license_module._LICENSE_EXP_LEEWAY_SECONDS
    expired = still_valid + 1
    reads = {"n": 0}

    def clock() -> float:
        reads["n"] += 1
        if reads["n"] <= 2:
            return float(still_valid)
        return float(expired)

    monkeypatch.setattr(license_module.time, "time", clock)
    mock_db = MagicMock()
    try:
        result = prune_oss_usage_history(mock_db)
        assert result == {"deleted": 0}
        mock_db.query.assert_not_called()
        assert reads["n"] == 2
    finally:
        license_module.reset_license_cache()


def test_valid_deployment_license_does_not_delete_usage_rows(monkeypatch):
    private_pem, public_pem = _rsa_pem_pair()
    issued_at = 1_700_000_000
    clock = _install_license(
        monkeypatch,
        claims={
            "org": "Current Customer",
            "features": ["call_imports"],
            "iat": issued_at,
            "exp": issued_at + 86_400,
        },
        private_pem=private_pem,
        public_pem=public_pem,
    )
    clock["now"] = issued_at
    _bind_clock(monkeypatch, clock)

    mock_db = MagicMock()
    try:
        result = prune_oss_usage_history(mock_db)
        assert result == {"deleted": 0}
        mock_db.query.assert_not_called()
    finally:
        license_module.reset_license_cache()


def test_missing_license_still_prunes_old_usage_rows(monkeypatch):
    monkeypatch.setattr(license_module, "_get_license_token", lambda: None)
    license_module.reset_license_cache()

    mock_query = MagicMock()
    mock_query.filter.return_value = mock_query
    mock_query.delete.return_value = 2
    mock_db = MagicMock()
    mock_db.query.return_value = mock_query
    try:
        result = prune_oss_usage_history(mock_db)
        assert result["deleted"] == 2
        mock_db.commit.assert_called_once()
    finally:
        license_module.reset_license_cache()


def test_get_feature_catalog_returns_copy_not_global_reference():
    catalog = license_module.get_feature_catalog()
    catalog["voice_playground"]["title"] = "Mutated"

    fresh_catalog = license_module.get_feature_catalog()
    assert fresh_catalog["voice_playground"]["title"] != "Mutated"
