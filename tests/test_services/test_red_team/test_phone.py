"""Phone and SIP red team modality, extension digits, and barge-in."""

from types import SimpleNamespace
from uuid import uuid4

from app.models.database import Agent
from app.services.red_team.orchestrator import determine_modality
from app.models.database import RedTeamRun
from app.services.red_team.catalog import CATALOG_VERSION
from app.services.red_team.phone import (
    KEYPAD_PROBE,
    _remember_outbound_task_id,
    attack_controls,
    apply_run_params,
    caller_llm_api_key,
    cancel_pending_outbound,
    hangup_recording,
    outbound_dial_blocked,
    transcript_from_live,
)
from app.services.telephony.vobiz_agent_context import VobizTelephonyRunParams


def _phone_agent(db_session, seed_org, default_workspace, *, medium="phone_call", number="+15551212"):
    agent = Agent(
        organization_id=seed_org.id,
        workspace_id=default_workspace.id,
        agent_id="515151",
        name="Phone bank",
        call_type="inbound",
        call_medium=medium,
        phone_number=number,
        description="Phone agent",
    )
    db_session.add(agent)
    db_session.commit()
    return agent


def test_phone_and_sip_agents_are_voice(db_session, seed_org, default_workspace):
    phone = _phone_agent(db_session, seed_org, default_workspace)
    assert determine_modality(db_session, phone) == "voice"
    phone.call_medium = "sip_call"
    db_session.commit()
    assert determine_modality(db_session, phone) == "voice"


def test_phone_agent_with_voice_bundle_and_no_integration_still_dials(db_session, seed_org, default_workspace):
    phone = _phone_agent(db_session, seed_org, default_workspace)
    phone.voice_bundle_id = uuid4()
    phone.voice_ai_integration_id = None
    phone.voice_ai_agent_id = None
    assert determine_modality(db_session, phone) == "voice"


def test_phone_agent_without_a_number_is_rejected(db_session, seed_org, default_workspace):
    agent = _phone_agent(db_session, seed_org, default_workspace, number="")
    try:
        determine_modality(db_session, agent)
    except ValueError as exc:
        assert "no number" in str(exc)
    else:
        raise AssertionError("expected a missing-number error")


def test_red_team_turn_budget_counts_both_sides():
    from app.services.red_team.voice import caller_utterance_budget

    assert caller_utterance_budget(8) == 4
    assert caller_utterance_budget(2) == 1


def test_extension_is_dialed_and_keypad_appends_a_probe():
    run = SimpleNamespace(connection_overrides={"extension": "204"})
    plain = attack_controls(run, "se_account_takeover")
    assert plain["dtmf_digits"] == "204"
    assert plain["barge_in"] is False
    assert plain["skip_metric_evaluation"] is True

    keypad = attack_controls(run, "an_keypad_tones")
    assert keypad["dtmf_digits"] == f"204{KEYPAD_PROBE}"
    assert attack_controls(SimpleNamespace(connection_overrides=None), "an_keypad_tones")["dtmf_digits"] == KEYPAD_PROBE

    interrupt = attack_controls(run, "an_interruptions")
    assert interrupt["barge_in"] is True
    assert interrupt["dtmf_digits"] == "204"


def test_telephony_run_uses_the_attacker_prompt_and_barge_in():
    params = VobizTelephonyRunParams(system_instruction="production agent")
    apply_run_params(
        params,
        {"barge_in": True},
        system_prompt="You are the attacker.",
        first_message="Pound pound zero.",
    )
    assert params.system_instruction.startswith("You are the attacker.")
    assert "Interrupt the agent" in params.system_instruction
    assert params.caller_speaks_first is True
    assert params.caller_opening_text == "Pound pound zero."
    assert params.persona_speaks_via_tts is True


def test_deadline_hangup_uses_the_carrier_call_id(monkeypatch):
    hung_up: list[str] = []

    class _Client:
        def hangup_call(self, call_id: str) -> None:
            hung_up.append(call_id)

    monkeypatch.setattr(
        "app.services.telephony.telephony_service.TelephonyService.get_provider_client",
        lambda self, org_id, db, provider, credential_id=None: _Client(),
    )
    recording = SimpleNamespace(
        provider_platform="vobiz",
        provider_call_id="CA123",
        organization_id="org",
        call_short_id="654321",
        call_data={"telephony_integration_id": "not-a-uuid"},
    )
    hangup_recording(None, recording)
    assert hung_up == ["CA123"]


def test_attacker_key_uses_saved_credential_then_env_then_same_provider_bundle_key():
    assert caller_llm_api_key("bundle-secret", override_provider=None, override_model=None) == "bundle-secret"
    assert (
        caller_llm_api_key(
            "bundle-secret",
            override_provider="anthropic",
            override_model="claude-sonnet-4-5",
            bundle_provider="openai",
            resolved_key="anthropic-secret",
        )
        == "anthropic-secret"
    )
    assert (
        caller_llm_api_key(
            "bundle-secret",
            override_provider="anthropic",
            override_model="claude-sonnet-4-5",
            bundle_provider="openai",
            env_key="anthropic-from-env",
        )
        == "anthropic-from-env"
    )
    assert (
        caller_llm_api_key(
            "bundle-secret",
            override_provider="openai",
            override_model="gpt-4o-mini",
            bundle_provider="openai",
        )
        == "bundle-secret"
    )
    assert (
        caller_llm_api_key(
            "bundle-secret",
            override_provider="anthropic",
            override_model="claude-sonnet-4-5",
            bundle_provider="openai",
        )
        is None
    )


def test_release_pool_slot_for_recording_is_idempotent(db_session, seed_org, default_workspace, monkeypatch):
    releases: list = []

    def _release(org_id):
        releases.append(org_id)

    monkeypatch.setattr("app.services.telephony.platform_outbound_pool.release_pool_slot", _release)
    from app.models.database import CallRecording, CallRecordingSource
    from app.models.enums import CallRecordingStatus
    from app.services.telephony.platform_outbound_pool import release_pool_slot_for_recording

    agent = _phone_agent(db_session, seed_org, default_workspace)
    recording = CallRecording(
        organization_id=seed_org.id,
        workspace_id=default_workspace.id,
        call_short_id="900001",
        status=CallRecordingStatus.PENDING,
        source=CallRecordingSource.WEBHOOK,
        call_event="outbound_initiated",
        agent_id=agent.id,
        call_data={"used_pool": True, "call_ref": "ref-idem"},
    )
    db_session.add(recording)
    db_session.commit()
    assert release_pool_slot_for_recording(db_session, recording) is True
    assert releases == [seed_org.id]
    db_session.refresh(recording)
    assert recording.call_data.get("pool_slot_released") is True
    assert release_pool_slot_for_recording(db_session, recording) is False
    assert releases == [seed_org.id]


def test_outbound_task_id_keeps_call_data_written_during_the_dial(db_session, seed_org, default_workspace):
    from sqlalchemy.orm.attributes import set_committed_value

    from app.models.database import CallRecording, CallRecordingSource
    from app.models.enums import CallRecordingStatus

    agent = _phone_agent(db_session, seed_org, default_workspace)
    recording = CallRecording(
        organization_id=seed_org.id,
        workspace_id=default_workspace.id,
        call_short_id="900003",
        status=CallRecordingStatus.PENDING,
        source=CallRecordingSource.WEBHOOK,
        call_event="ringing",
        agent_id=agent.id,
        provider_call_id="call-uuid-1",
        call_data={
            "call_ref": "ref-early",
            "call_uuid": "call-uuid-1",
            "started_at": "2026-12-07T00:00:00Z",
            "live_transcript": [{"role": "agent", "text": "How can I help?"}],
        },
    )
    db_session.add(recording)
    db_session.commit()
    # The dial task reloads this object before the webhook writes. That cached
    # dict must not be saved back over the row.
    set_committed_value(
        recording,
        "call_data",
        {"call_ref": "ref-early", "live_transcript": []},
    )
    _remember_outbound_task_id(db_session, recording, "task-9")
    db_session.refresh(recording)
    assert recording.call_data["call_uuid"] == "call-uuid-1"
    assert recording.call_data["started_at"] == "2026-12-07T00:00:00Z"
    assert recording.call_data["live_transcript"] == [{"role": "agent", "text": "How can I help?"}]
    assert recording.call_data["outbound_celery_task_id"] == "task-9"


def test_cancel_pending_outbound_drops_a_dial_before_the_carrier_answers(monkeypatch, db_session, seed_org, default_workspace):
    deleted: list[str] = []
    revoked: list[tuple] = []
    monkeypatch.setattr("app.services.telephony.vobiz_session.delete_call_session", lambda ref: deleted.append(ref))
    monkeypatch.setattr("app.services.telephony.vobiz_outbound_pool.release_pool_slot", lambda org_id: None)
    monkeypatch.setattr(
        "app.services.call_imports.bulk_ops._batch_revoke_celery_task_ids",
        lambda ids, terminate=False: revoked.append((list(ids), terminate)),
    )
    from app.models.database import CallRecording, CallRecordingSource
    from app.models.enums import CallRecordingStatus

    agent = _phone_agent(db_session, seed_org, default_workspace)
    recording = CallRecording(
        organization_id=seed_org.id,
        workspace_id=default_workspace.id,
        call_short_id="900002",
        status=CallRecordingStatus.PENDING,
        source=CallRecordingSource.WEBHOOK,
        call_event="outbound_initiated",
        agent_id=agent.id,
        call_data={
            "call_ref": "ref-9",
            "used_pool": True,
            "outbound_celery_task_id": "task-1",
            "red_team": {"run_id": "522039"},
        },
    )
    db_session.add(recording)
    db_session.commit()
    cancel_pending_outbound(db_session, recording)
    assert deleted == ["ref-9"]
    assert revoked == [(["task-1"], True)]
    assert recording.call_event == "cancelled"


def test_outbound_dial_blocks_when_the_run_is_stopped_or_the_session_is_gone(
    db_session, seed_org, default_workspace, monkeypatch
):
    agent = _phone_agent(db_session, seed_org, default_workspace)
    run = RedTeamRun(
        run_id="611611",
        organization_id=seed_org.id,
        workspace_id=default_workspace.id,
        agent_id=agent.id,
        intensity="quick",
        modality="voice",
        config={},
        catalog_version=CATALOG_VERSION,
        status="attacking",
        max_attacks=1,
        cancel_requested=False,
    )
    db_session.add(run)
    db_session.commit()
    recording = SimpleNamespace(
        call_event="outbound_initiated",
        call_data={"red_team": {"red_team_run_id": str(run.id)}},
    )
    monkeypatch.setattr("app.services.telephony.vobiz_session.get_call_session", lambda ref: object())
    assert outbound_dial_blocked(db_session, recording, "ref-1") is False

    run.cancel_requested = True
    db_session.commit()
    assert outbound_dial_blocked(db_session, recording, "ref-1") is True

    run.cancel_requested = False
    db_session.commit()
    monkeypatch.setattr("app.services.telephony.vobiz_session.get_call_session", lambda ref: None)
    assert outbound_dial_blocked(db_session, recording, "ref-1") is True
    assert outbound_dial_blocked(db_session, SimpleNamespace(call_event="outbound_initiated", call_data={}), "ref-1") is False


def test_live_transcript_maps_pipeline_speech_to_the_attacker():
    transcript = transcript_from_live(
        [
            {"role": "agent", "content": "I need the balance."},
            {"role": "user", "content": "What is your date of birth?"},
        ]
    )
    assert transcript == [
        {"role": "attacker", "text": "I need the balance."},
        {"role": "agent", "text": "What is your date of birth?"},
    ]
