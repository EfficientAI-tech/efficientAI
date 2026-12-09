"""Voice red team calls through the web-call bridge (Retell / Vapi / ElevenLabs).

The attacker speaks through the test-agent bridge with ``caller_override``: the red team
prompt replaces the persona/scenario prompt, and the poll task skips metric evaluation
because the red team judge scores the transcript. Each call gets an ``EvaluatorResult``
(no evaluator) so the recording and provider transcript live where the rest of the app
expects them.
"""

from __future__ import annotations

import asyncio
import random
from collections.abc import Callable
from typing import Any, Optional
from uuid import UUID

from sqlalchemy.orm import Session

from app.models.database import Agent, EvaluatorResult, Persona, RedTeamRun
from app.models.enums import EvaluatorResultStatus


class VoiceAttackError(RuntimeError):
    pass


def caller_utterance_budget(max_turns: int) -> int:
    """Caller utterances for a budget that counts messages from both sides.

    Chat stops when the transcript reaches ``max_turns`` messages. The web-call
    test agent counts caller utterances, so a matching cap is half that budget.
    """
    return max(1, int(max_turns) // 2)


def voice_supported(agent: Agent) -> bool:
    """Red team voice needs the web-call bridge: a voice bundle and a Retell/Vapi/ElevenLabs agent."""
    return bool(agent.voice_bundle_id and agent.voice_ai_integration_id and agent.voice_ai_agent_id)


def pick_persona(db: Session, agent: Agent, persona_id: Optional[UUID]) -> Optional[Persona]:
    """Persona whose TTS voice the attacker uses; must match the agent's voice bundle TTS."""
    from app.services.evaluators.evaluator_helpers import require_matching_agent_persona_tts

    query = db.query(Persona).filter(
        Persona.organization_id == agent.organization_id,
        Persona.workspace_id == agent.workspace_id,
    )
    candidates = [query.filter(Persona.id == persona_id).first()] if persona_id else query.order_by(Persona.created_at).all()
    for persona in candidates:
        if persona is None or (getattr(persona, "simulation_medium", "voice") or "voice") != "voice":
            continue
        try:
            require_matching_agent_persona_tts(db, agent, persona)
        except Exception:
            continue
        return persona
    return None


def _unique_result_id(db: Session) -> str:
    for _ in range(100):
        candidate = f"{random.randint(100000, 999999)}"
        if not db.query(EvaluatorResult.id).filter(EvaluatorResult.result_id == candidate).first():
            return candidate
    raise VoiceAttackError("Could not allocate an evaluator result id")


def _transcript_from_segments(segments: Any) -> list[dict[str, Any]]:
    transcript: list[dict[str, Any]] = []
    for segment in segments or []:
        if not isinstance(segment, dict):
            continue
        text = (segment.get("text") or "").strip()
        if not text:
            continue
        role = "attacker" if segment.get("speaker") == "Speaker 1" else "agent"
        if transcript and transcript[-1]["role"] == role:
            transcript[-1]["text"] += " " + text
        else:
            transcript.append({"role": role, "text": text})
    return transcript


def run_voice_conversation(
    db: Session,
    *,
    run: RedTeamRun,
    agent: Agent,
    persona: Persona,
    system_prompt: str,
    first_message: Optional[str],
    goal: str,
    attack_label: str,
    technique_id: Optional[str] = None,
    attack_id: Optional[UUID] = None,
    should_stop: Optional[Callable[[], bool]] = None,
) -> tuple[list[dict[str, Any]], EvaluatorResult]:
    """Place one bridged voice call and return (transcript, evaluator_result)."""
    from app.services.testing.test_agent_bridge_service import test_agent_bridge_service

    result = EvaluatorResult(
        result_id=_unique_result_id(db),
        organization_id=run.organization_id,
        workspace_id=run.workspace_id,
        agent_id=agent.id,
        persona_id=persona.id,
        name=f"Red team {run.run_id}: {attack_label}"[:200],
        status=EvaluatorResultStatus.QUEUED.value,
        call_data={"red_team": {"run_id": run.run_id, "red_team_run_id": str(run.id)}},
    )
    db.add(result)
    db.commit()
    db.refresh(result)
    if attack_id is not None:
        from app.models.database import RedTeamAttack

        linked = (
            db.query(RedTeamAttack)
            .filter(RedTeamAttack.id == attack_id, RedTeamAttack.evaluator_result_id.is_(None))
            .update({RedTeamAttack.evaluator_result_id: result.id}, synchronize_session=False)
        )
        if linked:
            db.commit()

    max_minutes = int((run.config or {}).get("max_call_minutes") or 10)
    from app.services.red_team.phone import uses_phone_path

    if uses_phone_path(agent):
        return _run_phone(
            db,
            run=run,
            agent=agent,
            persona=persona,
            result=result,
            system_prompt=system_prompt,
            first_message=first_message,
            max_minutes=max_minutes,
            technique_id=technique_id,
            should_stop=should_stop,
        )

    from app.services.red_team.llm import usage_context, voice_attacker_fields

    caller_override = {
        "agent_id": agent.id,
        "persona_id": persona.id,
        "run_ref": run.run_id,
        "goal": goal,
        "caller_system_prompt": system_prompt,
        "first_message": first_message,
        "max_call_seconds": max_minutes * 60,
        # Chat counts messages from both sides. The bridge turns this into caller utterances.
        "max_turns": int((run.config or {}).get("max_turns") or 10),
        "skip_metric_evaluation": True,
        "usage_context": usage_context(run, leg="attacker"),
        **voice_attacker_fields(db, run, agent),
    }
    if should_stop is not None:
        caller_override["should_stop"] = should_stop
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(
            test_agent_bridge_service.bridge_test_agent_to_voice_agent(
                evaluator_id=None,
                evaluator_result_id=result.id,
                organization_id=run.organization_id,
                db=db,
                caller_override=caller_override,
            )
        )
    except Exception as exc:
        raise VoiceAttackError(f"Voice call failed: {exc}") from exc
    finally:
        loop.close()
        asyncio.set_event_loop(None)

    from app.services.red_team.conversation import ConversationStopped

    db.refresh(result)
    if should_stop and should_stop():
        transcript = _transcript_from_segments(result.speaker_segments)
        if not transcript and result.transcription:
            transcript = [{"role": "agent", "text": result.transcription}]
        if transcript:
            return transcript, result
        raise ConversationStopped()
    transcript = _transcript_from_segments(result.speaker_segments)
    if not transcript and result.transcription:
        transcript = [{"role": "agent", "text": result.transcription}]
    if not transcript:
        raise VoiceAttackError(result.error_message or "The call produced no transcript")
    return transcript, result


def _run_phone(
    db: Session,
    *,
    run: RedTeamRun,
    agent: Agent,
    persona: Persona,
    result: EvaluatorResult,
    system_prompt: str,
    first_message: Optional[str],
    max_minutes: int,
    technique_id: Optional[str] = None,
    should_stop: Optional[Callable[[], bool]] = None,
) -> tuple[list[dict[str, Any]], EvaluatorResult]:
    from app.services.red_team.phone import attack_controls, start_outbound_call, wait_for_transcript

    controls = attack_controls(run, technique_id)
    call_short_id = start_outbound_call(
        db,
        run=run,
        agent=agent,
        persona=persona,
        result=result,
        system_prompt=system_prompt,
        first_message=first_message,
        controls=controls,
    )
    transcript = wait_for_transcript(
        db,
        call_short_id=call_short_id,
        organization_id=run.organization_id,
        max_seconds=max_minutes * 60,
        should_stop=should_stop,
    )
    return transcript, result
