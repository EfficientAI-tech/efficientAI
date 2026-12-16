"""Unit tests for ``app.services.credentials.resolver``.

The resolver is the single source of truth used by every runtime caller
(LLM service, transcription service, telephony service, WebRTC bridge).
We exercise the three precedence rules:

    1. Explicit ``credential_id`` (when valid for that provider) wins.
    2. Otherwise the row marked ``is_default`` is preferred.
    3. Otherwise the most recently updated active row is used.

We also cover the helper that clears stale ``is_default`` flags when a
new default is being promoted.
"""

from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest

from app.models.database import (
    AIProvider,
    Integration,
    Organization,
    TelephonyIntegration,
)
from app.services.credentials.resolver import (
    clear_other_defaults,
    credential_id_usable_for_provider,
    credential_provider_error,
    resolve_ai_provider,
    resolve_integration,
    resolve_telephony_integration,
)


@pytest.fixture
def org(db_session):
    organization = Organization(id=uuid4(), name="Resolver Org")
    db_session.add(organization)
    db_session.commit()
    return organization


def _make_ai_provider(
    db_session,
    org,
    *,
    name,
    provider="openai",
    is_default=False,
    is_active=True,
    age_minutes=0,
):
    row = AIProvider(
        id=uuid4(),
        organization_id=org.id,
        provider=provider,
        api_key="enc",
        name=name,
        is_active=is_active,
        is_default=is_default,
    )
    db_session.add(row)
    db_session.commit()
    db_session.refresh(row)
    if age_minutes:
        row.updated_at = datetime.now(timezone.utc) - timedelta(minutes=age_minutes)
        db_session.commit()
        db_session.refresh(row)
    return row


def test_resolve_ai_provider_prefers_default(db_session, org):
    older = _make_ai_provider(db_session, org, name="Older", age_minutes=30)
    default_row = _make_ai_provider(db_session, org, name="Default", is_default=True, age_minutes=60)

    resolved = resolve_ai_provider("openai", db_session, org.id)

    assert resolved is not None
    assert resolved.id == default_row.id
    assert resolved.id != older.id


def test_resolve_ai_provider_falls_back_to_most_recent_active_when_no_default(db_session, org):
    older = _make_ai_provider(db_session, org, name="Older", age_minutes=30)
    newer = _make_ai_provider(db_session, org, name="Newer", age_minutes=0)

    resolved = resolve_ai_provider("openai", db_session, org.id)

    assert resolved is not None
    assert resolved.id == newer.id
    assert resolved.id != older.id


def test_resolve_ai_provider_ignores_credential_id_for_other_provider(db_session, org):
    openrouter = _make_ai_provider(
        db_session,
        org,
        name="OpenRouter",
        provider="openrouter",
        is_default=True,
    )
    google = _make_ai_provider(db_session, org, name="Google", provider="google")

    resolved = resolve_ai_provider(
        "google",
        db_session,
        org.id,
        credential_id=openrouter.id,
    )

    assert resolved is not None
    assert resolved.id == google.id


def test_credential_helpers_reject_a_key_from_another_provider(db_session, org):
    openrouter = _make_ai_provider(
        db_session, org, name="OpenRouter", provider="openrouter"
    )
    google = _make_ai_provider(db_session, org, name="Google", provider="google")

    assert (
        credential_provider_error(
            db_session,
            organization_id=org.id,
            credential_id=openrouter.id,
            provider="google",
        )
        == "This credential belongs to openrouter, not google."
    )
    assert (
        credential_id_usable_for_provider(
            db_session,
            organization_id=org.id,
            provider="google",
            credential_id=openrouter.id,
        )
        is None
    )
    assert (
        credential_id_usable_for_provider(
            db_session,
            organization_id=org.id,
            provider="google",
            credential_id=google.id,
        )
        == str(google.id)
    )


def test_resolve_metric_llm_config_does_not_reuse_run_key_across_providers():
    from types import SimpleNamespace

    from app.workers.tasks.evaluate_call_import_row_core import resolve_metric_llm_config

    metric = SimpleNamespace(id="metric-1")
    provider, _model, _cfg, credential_id = resolve_metric_llm_config(
        metric,
        overrides={"metric-1": {"provider": "google", "model": "gemini-3-flash"}},
        run_provider="openrouter",
        run_model="google/gemini-3.5-flash",
        run_llm_config=None,
        run_credential_id="openrouter-key",
    )
    assert provider == "google"
    assert credential_id is None

    _provider, _model, _cfg, same_provider_key = resolve_metric_llm_config(
        metric,
        overrides={},
        run_provider="openrouter",
        run_model="google/gemini-3.5-flash",
        run_llm_config=None,
        run_credential_id="openrouter-key",
    )
    assert same_provider_key == "openrouter-key"


def test_resolve_ai_provider_explicit_credential_id_wins(db_session, org):
    _default_row = _make_ai_provider(db_session, org, name="Default", is_default=True)
    other = _make_ai_provider(db_session, org, name="Other")

    resolved = resolve_ai_provider(
        "openai", db_session, org.id, credential_id=other.id
    )
    assert resolved is not None
    assert resolved.id == other.id

    # When an explicit credential_id is passed but doesn't match any row, the
    # resolver returns None - the caller is asking for that specific credential,
    # so silently substituting a different one would be surprising.
    bogus_id = uuid4()
    assert (
        resolve_ai_provider("openai", db_session, org.id, credential_id=bogus_id)
        is None
    )


def test_resolve_ai_provider_returns_none_when_no_credentials(db_session, org):
    assert resolve_ai_provider("openai", db_session, org.id) is None


def test_resolve_integration_prefers_default(db_session, org):
    older = Integration(
        id=uuid4(),
        organization_id=org.id,
        platform="retell",
        api_key="enc",
        name="Older",
        is_active=True,
        is_default=False,
    )
    default_row = Integration(
        id=uuid4(),
        organization_id=org.id,
        platform="retell",
        api_key="enc",
        name="Default",
        is_active=True,
        is_default=True,
    )
    db_session.add_all([older, default_row])
    db_session.commit()

    resolved = resolve_integration("retell", db_session, org.id)
    assert resolved is not None
    assert resolved.id == default_row.id


def test_resolve_telephony_integration_explicit_id(db_session, org):
    default_row = TelephonyIntegration(
        id=uuid4(),
        organization_id=org.id,
        provider="exotel",
        auth_id="enc",
        auth_token="enc",
        is_active=True,
        is_default=True,
    )
    secondary = TelephonyIntegration(
        id=uuid4(),
        organization_id=org.id,
        provider="exotel",
        auth_id="enc",
        auth_token="enc",
        is_active=True,
        is_default=False,
    )
    db_session.add_all([default_row, secondary])
    db_session.commit()

    resolved = resolve_telephony_integration(
        "exotel", db_session, org.id, credential_id=secondary.id
    )
    assert resolved is not None
    assert resolved.id == secondary.id


def test_clear_other_defaults_only_touches_matching_provider(db_session, org):
    # Postgres enforces at most one default per (org, provider) at insert time,
    # so seed the pre-promotion state: one existing default, one candidate row.
    keep = _make_ai_provider(db_session, org, name="Keep", is_default=False)
    other = _make_ai_provider(db_session, org, name="Other", is_default=True)
    anthropic_default = AIProvider(
        id=uuid4(),
        organization_id=org.id,
        provider="anthropic",
        api_key="enc",
        name="Anthropic Default",
        is_active=True,
        is_default=True,
    )
    db_session.add(anthropic_default)
    db_session.commit()

    clear_other_defaults(
        AIProvider,
        db_session,
        org.id,
        keep_id=keep.id,
        provider_field="provider",
        provider_value="openai",
    )
    keep.is_default = True
    db_session.commit()

    db_session.refresh(keep)
    db_session.refresh(other)
    db_session.refresh(anthropic_default)
    assert keep.is_default is True
    assert other.is_default is False
    assert anthropic_default.is_default is True
