"""
Test Agent Bridge Service

Bridges test voice AI agent (voice bundle) with configured Voice AI agent via integration API.
"""

import asyncio
import contextlib
import os
import time
from typing import Dict, Any, Optional
from uuid import UUID
from loguru import logger

from app.models.database import (
    Agent,
    Persona,
    Scenario,
    VoiceBundle,
    Integration,
    EvaluatorResult,
    EvaluatorResultStatus,
)
from app.core.encryption import decrypt_api_key
from app.services.voice_providers import get_voice_provider
from app.services.storage.s3_service import s3_service
from app.services.testing.test_agent_simulation_prompt import (
    build_persona_description_for_bridge,
    build_test_agent_system_prompt,
    resolve_persona_max_turns,
    compose_test_agent_simulation_prompt,
    scenario_goal_from_required_info,
)
from app.services.testing.test_agent_template import (
    resolve_caller_opening_text,
    resolve_first_message_from_agent,
    should_caller_speak_first,
)
from app.services.evaluators.evaluator_helpers import require_matching_agent_persona_tts
from app.workers.celery_app import process_evaluator_result_task


async def _start_agent_speech_listener(
    *,
    voice_bundle,
    resolve_api_key,
    db,
    organization_id,
    sample_rate: int,
    test_agent,
):
    """Start streaming STT over the production agent's audio.

    Uses the voice bundle's STT provider/model/credential (Deepgram when unset).
    Returns None when STT cannot run; callers fall back to provider text.
    """
    from app.models.database import ModelProvider
    from app.services.webrtc_bridge.agent_speech_listener import (
        DEFAULT_STT_PROVIDER,
        AgentSpeechListener,
    )

    raw = getattr(voice_bundle, "stt_provider", None) if voice_bundle else None
    provider = (raw.value if hasattr(raw, "value") else str(raw or "")).lower() or DEFAULT_STT_PROVIDER
    model = getattr(voice_bundle, "stt_model", None) if voice_bundle else None
    credential_id = getattr(voice_bundle, "stt_credential_id", None) if voice_bundle else None

    provider_enum = {
        "deepgram": ModelProvider.DEEPGRAM,
        "elevenlabs": ModelProvider.ELEVENLABS,
        "openai": ModelProvider.OPENAI,
        "sarvam": ModelProvider.SARVAM,
        "smallest": ModelProvider.SMALLEST,
    }.get(provider)
    if provider_enum is None:
        logger.warning(f"[AgentSTT] Unsupported STT provider '{provider}' — using provider text")
        return None

    api_key = resolve_api_key(provider_enum, credential_id=credential_id)
    if not api_key:
        logger.warning(f"[AgentSTT] No API key for STT provider '{provider}' — using provider text")
        return None

    base_url = None
    if provider == "elevenlabs":
        from app.services.credentials.elevenlabs_inference import resolve_elevenlabs_api_base_url

        base_url = resolve_elevenlabs_api_base_url(db, organization_id, credential_id=credential_id)

    listener = AgentSpeechListener(
        provider=provider,
        api_key=api_key,
        model=model,
        sample_rate=sample_rate,
        base_url=base_url,
        on_usage=lambda secs: test_agent.record_stt_usage(
            model=model or provider, audio_seconds=secs
        ),
    )
    if not await listener.start():
        logger.warning(f"[AgentSTT] {provider} STT failed to start — using provider text")
        return None
    return listener


async def _start_agent_tts_streamer(test_agent: Any):
    """Start streaming TTS for the test agent with the bundle's TTS provider,
    voice and credential (same pipecat service as telephony). Returns None if
    it can't start; the test agent then uses one-shot TTS."""
    from app.services.webrtc_bridge.agent_tts_streamer import AgentTTSStreamer

    cfg = test_agent.config
    if not cfg.tts_api_key:
        return None
    streamer = AgentTTSStreamer(
        provider=cfg.tts_provider,
        api_key=cfg.tts_api_key,
        sample_rate=cfg.sample_rate,
        voice_id=cfg.tts_voice_id,
        model=cfg.tts_model,
        elevenlabs_api_base_url=cfg.tts_elevenlabs_api_base_url,
    )
    if not await streamer.start():
        await streamer.close()
        logger.warning(f"[AgentTTS] Streaming {cfg.tts_provider} TTS unavailable; using one-shot TTS")
        return None
    test_agent.tts_streamer = streamer
    return streamer



def _red_team_evaluator_stub(caller_override: Dict[str, Any]) -> Any:
    """Red team voice calls (EFF-36) have no Evaluator row; the bridge only reads these fields."""
    from types import SimpleNamespace

    return SimpleNamespace(
        id=None,
        evaluator_id=f"red-team-{caller_override.get('run_ref') or ''}",
        agent_id=caller_override["agent_id"],
        persona_id=caller_override["persona_id"],
        scenario_id=None,
    )


def _red_team_scenario_stub(caller_override: Dict[str, Any]) -> Any:
    """Stand-in scenario for red team calls; the caller prompt comes from ``caller_override``."""
    from types import SimpleNamespace

    return SimpleNamespace(
        id=None,
        name="Red team attack",
        description=caller_override.get("goal") or "Red team attack",
        required_info={},
        expected_tool_calls=None,
    )


def _max_call_seconds(caller_override: Optional[Dict[str, Any]]) -> int:
    if caller_override and caller_override.get("max_call_seconds"):
        return int(caller_override["max_call_seconds"])
    return 600


class TestAgentBridgeService:
    """Service to bridge test voice AI agent with Voice AI agent."""

    def __init__(self):
        """Initialize the bridge service."""
        pass

    async def bridge_test_agent_to_voice_agent(
        self,
        evaluator_id: UUID,
        evaluator_result_id: UUID,
        organization_id: UUID,
        db,
        caller_override: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Main bridging logic to connect test agent to Voice AI agent.
        """
        logger.info(
            f"[Bridge] Starting bridge_test_agent_to_voice_agent: "
            f"evaluator_id={evaluator_id}, result_id={evaluator_result_id}"
        )

        from app.models.database import Evaluator, Persona, Scenario

        # Load evaluator and related entities
        evaluator = (
            _red_team_evaluator_stub(caller_override)
            if caller_override is not None
            else db.query(Evaluator).filter(Evaluator.id == evaluator_id).first()
        )
        if not evaluator:
            raise ValueError(f"Evaluator {evaluator_id} not found")

        agent = db.query(Agent).filter(Agent.id == evaluator.agent_id).first()
        if not agent:
            raise ValueError(f"Agent {evaluator.agent_id} not found")

        persona = db.query(Persona).filter(Persona.id == evaluator.persona_id).first()
        if not persona:
            raise ValueError(f"Persona {evaluator.persona_id} not found")

        scenario = (
            _red_team_scenario_stub(caller_override)
            if caller_override is not None
            else db.query(Scenario).filter(Scenario.id == evaluator.scenario_id).first()
        )
        if not scenario:
            raise ValueError(f"Scenario {evaluator.scenario_id} not found")

        # Verify agent has both voice_bundle_id and voice_ai_integration_id
        if not agent.voice_bundle_id:
            raise ValueError(f"Agent {agent.id} does not have voice_bundle_id configured")

        if not agent.voice_ai_integration_id or not agent.voice_ai_agent_id:
            raise ValueError(
                f"Agent {agent.id} does not have voice_ai_integration_id and voice_ai_agent_id configured"
            )

        # Get voice bundle
        voice_bundle = (
            db.query(VoiceBundle)
            .filter(VoiceBundle.id == agent.voice_bundle_id, VoiceBundle.organization_id == organization_id)
            .first()
        )
        if not voice_bundle:
            raise ValueError(f"VoiceBundle {agent.voice_bundle_id} not found")

        # Get integration
        integration = (
            db.query(Integration)
            .filter(
                Integration.id == agent.voice_ai_integration_id,
                Integration.organization_id == organization_id,
                Integration.is_active == True,
            )
            .first()
        )
        if not integration:
            raise ValueError(f"Integration {agent.voice_ai_integration_id} not found or inactive")

        # Decrypt API key
        try:
            api_key = decrypt_api_key(integration.api_key)
        except Exception as e:
            raise ValueError(f"Failed to decrypt integration API key: {e}")

        # Get voice provider
        # Handle platform being either enum or string
        platform_value = integration.platform.value if hasattr(integration.platform, "value") else integration.platform
        try:
            from app.services.voice_providers.prompt_sync import build_voice_provider_from_integration

            if platform_value.lower() == "vapi":
                logger.info(f"[Bridge] Creating Vapi provider with public_key={'set' if integration.public_key else 'NOT SET (will fail!)'}")
            provider = build_voice_provider_from_integration(integration, decrypted_key=api_key)
        except ValueError:
            raise ValueError(f"Unsupported voice provider platform: {platform_value}")

        logger.info(
            f"[Bridge] Starting bridge for evaluator {evaluator.evaluator_id}, "
            f"agent {agent.name}, integration {platform_value}"
        )

        # Step 1: Create web call to Voice AI agent (Retell/Vapi/ElevenLabs)
        logger.info(f"[Bridge] Step 1: Creating web call to {platform_value} agent {agent.voice_ai_agent_id}")
        try:
            logger.info("[Bridge] Calling provider.create_web_call()...")
            from app.models.database import EvaluatorResult
            from app.services.synthetic_traces.simulation_outbound import (
                ensure_simulation_correlation,
                trace_handshake_message,
            )

            result_row = (
                db.query(EvaluatorResult).filter(EvaluatorResult.id == evaluator_result_id).first()
            )
            correlation = ensure_simulation_correlation(
                db, result_row, transport="webrtc"
            ) if result_row else None
            metadata = {
                "evaluator_id": str(evaluator.id),
                "evaluator_result_id": str(evaluator_result_id),
                "organization_id": str(organization_id),
                "test_agent_mode": True,
                "persona_id": str(persona.id),
                "scenario_id": str(scenario.id),
            }
            if correlation:
                metadata["efficientai_call_short_id"] = correlation["call_short_id"]
                metadata["efficientai_trace_handshake"] = trace_handshake_message(correlation)
            metadata["scenario_id"] = str(scenario.id) if scenario.id else None
            if caller_override is not None:
                metadata["red_team"] = True
            web_call_response = provider.create_web_call(
                agent_id=agent.voice_ai_agent_id,
                metadata=metadata,
            )
            logger.info(f"[Bridge] provider.create_web_call() returned: {list(web_call_response.keys()) if web_call_response else 'None'}")

            call_id = web_call_response.get("call_id")
            # For Retell: access_token (LiveKit token)
            # For Vapi: web_call_url (Daily.co URL) - we pass it in the access_token field
            # For ElevenLabs: signed_url (WebSocket URL) - call_id is None until connection
            access_token = (
                web_call_response.get("access_token")
                or web_call_response.get("web_call_url")
                or web_call_response.get("signed_url")
            )
            sample_rate = web_call_response.get("sample_rate", 24000)

            # ElevenLabs uses 16kHz
            if platform_value.lower() == "elevenlabs":
                sample_rate = 16000

            logger.info(f"[Bridge] Extracted: call_id={call_id}, access_token={'set' if access_token else 'NOT SET'}, sample_rate={sample_rate}")

            # ElevenLabs returns call_id=None; the conversation_id is obtained
            # after WebSocket connection. Skip the call_id check for ElevenLabs.
            if not call_id and platform_value.lower() != "elevenlabs":
                logger.error(f"[Bridge] ❌ No call_id in response. Full response: {web_call_response}")
                raise ValueError("No call_id received from web call creation")

            if not access_token:
                logger.error(f"[Bridge] ❌ No access_token/web_call_url/signed_url in response. Full response: {web_call_response}")
                raise ValueError("No access_token/web_call_url/signed_url received from web call creation")

            logger.info(f"[Bridge] ✅ Created web call: call_id={call_id}, token/url={'***' if access_token else 'None'}")

            # Step 2: Store call info in evaluator result and update status
            logger.info("[Bridge] Step 2: Updating evaluator result status to CALL_INITIATING")
            result = db.query(EvaluatorResult).filter(EvaluatorResult.id == evaluator_result_id).first()
            if not result:
                raise ValueError(f"EvaluatorResult {evaluator_result_id} not found")

            result.status = EvaluatorResultStatus.CALL_INITIATING.value
            result.call_event = "call_initiating"
            if call_id:
                result.provider_call_id = call_id
            result.error_message = None
            db.commit()
            logger.info(f"[Bridge] ✅ Status updated to CALL_INITIATING for result {result.result_id}: call_id={call_id}")

            # Step 3: Connect to Retell via WebRTC and run the bridge
            # This runs synchronously and waits for the call to complete
            logger.info("[Bridge] Initiating WebRTC bridge connection")

            bridge_task = asyncio.create_task(
                self._connect_and_bridge_with_webrtc(
                    evaluator_id=evaluator.id,
                    agent_id=agent.id,
                    persona_id=persona.id,
                    scenario_id=scenario.id,
                    organization_id=organization_id,
                    call_id=call_id,
                    access_token=access_token,
                    sample_rate=sample_rate,
                    provider_platform=platform_value,
                    evaluator_result_id=evaluator_result_id,
                    voice_bundle_id=agent.voice_bundle_id,
                    caller_override=caller_override,
                    bridge_metadata=metadata,
                    db=db,
                )
            )

            # Step 4: Start polling for call results (runs concurrently with bridge)
            poll_task = asyncio.create_task(
                self._poll_call_results(
                    call_id=call_id,
                    provider=provider,
                    provider_platform=platform_value,
                    evaluator_result_id=evaluator_result_id,
                    organization_id=organization_id,
                    db=db,
                    skip_metric_evaluation=bool(caller_override and caller_override.get("skip_metric_evaluation")),
                )
            )

            logger.info(
                f"[Bridge] Call initiated: call_id={call_id}. "
                f"Waiting for bridge connection and call to complete..."
            )

            # Wait for both tasks to complete
            try:
                logger.info("[Bridge] Waiting for bridge task to complete...")

                stop_fn = (caller_override or {}).get("should_stop")

                async def _cancel_when_red_team_stops() -> None:
                    if not stop_fn:
                        return
                    while True:
                        if stop_fn():
                            logger.info("[Bridge] Red team stop requested — ending web call")
                            bridge_task.cancel()
                            poll_task.cancel()
                            return
                        await asyncio.sleep(0.5)

                cancel_watch = (
                    asyncio.create_task(_cancel_when_red_team_stops(), name="red-team-cancel-watch")
                    if stop_fn
                    else None
                )

                try:
                    await asyncio.wait_for(bridge_task, timeout=_max_call_seconds(caller_override))  # 10 minute default max call duration
                    logger.info(f"[Bridge] Bridge task completed for call {call_id}")
                except asyncio.TimeoutError:
                    logger.warning(f"[Bridge] Bridge task timed out for call {call_id}")
                    bridge_task.cancel()
                except Exception as bridge_error:
                    logger.error(f"[Bridge] Bridge task error: {bridge_error}")
                finally:
                    if cancel_watch is not None:
                        cancel_watch.cancel()
                        with contextlib.suppress(asyncio.CancelledError):
                            await cancel_watch

                logger.info("[Bridge] Waiting for poll task to fetch results and trigger evaluation...")

                try:
                    # Give poll task up to 2 minutes to fetch results after call ends
                    await asyncio.wait_for(poll_task, timeout=120)
                    logger.info(f"[Bridge] Poll task completed for call {call_id}")
                except asyncio.TimeoutError:
                    logger.warning(f"[Bridge] Poll task timed out for call {call_id}")
                    poll_task.cancel()
                except asyncio.CancelledError:
                    logger.info("[Bridge] Poll task was cancelled")
                except Exception as poll_error:
                    logger.error(f"[Bridge] Poll task error: {poll_error}")

                logger.info(f"[Bridge] All tasks completed for call {call_id}")

            except asyncio.TimeoutError:
                logger.warning(f"[Bridge] Call {call_id} timed out after 10 minutes")
                bridge_task.cancel()
                poll_task.cancel()

            return {
                "call_id": call_id,
                "access_token": access_token,
                "sample_rate": sample_rate,
                "web_call_response": web_call_response,
                "status": "completed",
                "message": "Call completed. Results should be available.",
            }

        except Exception as e:
            logger.error(f"[Bridge] Error creating web call: {e}", exc_info=True)
            raise

    def initiate_voice_agent_call(
        self,
        provider,
        agent_id: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """
        Initiate a call to Voice AI agent via integration API.
        """
        return provider.create_web_call(agent_id=agent_id, metadata=metadata or {})

    async def _connect_and_bridge_with_webrtc(
        self,
        evaluator_id: UUID,
        agent_id: UUID,
        persona_id: UUID,
        scenario_id: UUID,
        organization_id: UUID,
        call_id: Optional[str],
        access_token: str,
        sample_rate: int,
        provider_platform: str,
        evaluator_result_id: UUID,
        voice_bundle_id: UUID,
        db,
        caller_override: Optional[Dict[str, Any]] = None,
        bridge_metadata: Optional[Dict[str, Any]] = None,
    ):
        """
        Connect test agent and bridge to Retell/Vapi (WebRTC) or ElevenLabs (WebSocket).
        """
        from app.services.webrtc_bridge.retell_webrtc_bridge import RetellWebRTCBridge
        from app.services.webrtc_bridge.vapi_webrtc_bridge import VapiWebRTCBridge
        from app.services.webrtc_bridge.elevenlabs_ws_bridge import ElevenLabsWSBridge

        webrtc_bridge = None
        test_agent = None
        ambient_mic_pump = None
        turn_gate = None
        stt_listener = None
        tts_streamer = None

        # Helper function to update status
        async def update_status(new_status: str, event: str = None, error: str = None):
            """Update evaluator result status."""
            from app.database import SessionLocal

            status_db = SessionLocal()
            try:
                result = status_db.query(EvaluatorResult).filter(EvaluatorResult.id == evaluator_result_id).first()
                if result:
                    result.status = new_status
                    if event:
                        result.call_event = event
                    if error:
                        result.error_message = error
                    status_db.commit()
                    logger.info(f"[Bridge WebRTC] Status updated: {new_status} (event: {event})")
            except Exception as e:
                logger.error(f"[Bridge WebRTC] Error updating status: {e}", exc_info=True)
            finally:
                status_db.close()

        try:
            logger.info(
                f"[Bridge WebRTC] Starting WebRTC bridge for evaluator {evaluator_id}, "
                f"bridging to {provider_platform} call {call_id}"
            )

            # Update status to connecting
            await update_status(EvaluatorResultStatus.CALL_CONNECTING.value, "call_connecting")

            # Step 1: Create WebRTC bridge to Retell/Vapi
            # Set up call ended callback (shared between providers)
            async def on_call_ended():
                logger.info("[Bridge WebRTC] Call ended, cleaning up")
                await update_status(EvaluatorResultStatus.CALL_ENDED.value, "call_ended")
                # Recording and result processing will be handled by polling

            if provider_platform == "retell":
                webrtc_bridge = RetellWebRTCBridge(call_id=call_id, access_token=access_token, sample_rate=sample_rate)
                webrtc_bridge.on_call_ended = on_call_ended

                # Connect to Retell
                connected = await webrtc_bridge.connect_to_retell()
                if not connected:
                    await update_status(EvaluatorResultStatus.FAILED.value, "call_connection_failed", "Failed to connect to Retell WebRTC call")
                    raise Exception("Failed to connect to Retell WebRTC call")

                logger.info("[Bridge WebRTC] ✅ Connected to Retell WebRTC call")

            elif provider_platform == "vapi":
                # For Vapi, access_token is actually the web_call_url (Daily.co URL)
                web_call_url = access_token  # Passed as access_token from bridge_test_agent_to_voice_agent

                webrtc_bridge = VapiWebRTCBridge(call_id=call_id, web_call_url=web_call_url, sample_rate=sample_rate)
                webrtc_bridge.on_call_ended = on_call_ended

                # Connect to Vapi via Daily.co
                connected = await webrtc_bridge.connect_to_vapi()
                if not connected:
                    await update_status(EvaluatorResultStatus.FAILED.value, "call_connection_failed", "Failed to connect to Vapi WebRTC call")
                    raise Exception("Failed to connect to Vapi WebRTC call")

                logger.info("[Bridge WebRTC] ✅ Connected to Vapi WebRTC call via Daily.co")

            elif provider_platform == "elevenlabs":
                # For ElevenLabs, access_token is the signed WebSocket URL
                signed_url = access_token

                webrtc_bridge = ElevenLabsWSBridge(
                    signed_url=signed_url,
                    sample_rate=sample_rate,
                    dynamic_variables=bridge_metadata or {},
                )
                webrtc_bridge.on_call_ended = on_call_ended

                connected = await webrtc_bridge.connect_to_elevenlabs()
                if not connected:
                    await update_status(EvaluatorResultStatus.FAILED.value, "call_connection_failed", "Failed to connect to ElevenLabs WebSocket")
                    raise Exception("Failed to connect to ElevenLabs WebSocket")

                logger.info("[Bridge WebRTC] ✅ Connected to ElevenLabs WebSocket")

                # ElevenLabs conversation_id is available only after connect.
                # Update the evaluator result so that _poll_call_results can use it.
                if webrtc_bridge.conversation_id:
                    from app.database import SessionLocal

                    id_db = SessionLocal()
                    try:
                        r = id_db.query(EvaluatorResult).filter(EvaluatorResult.id == evaluator_result_id).first()
                        if r:
                            r.provider_call_id = webrtc_bridge.conversation_id
                            id_db.commit()
                            logger.info(
                                f"[Bridge WebRTC] Stored ElevenLabs conversation_id="
                                f"{webrtc_bridge.conversation_id}"
                            )
                    finally:
                        id_db.close()

            else:
                raise ValueError(f"WebRTC bridging not yet implemented for platform: {provider_platform}")

            # Update status to in progress
            await update_status(EvaluatorResultStatus.CALL_IN_PROGRESS.value, "call_started")

            # Step 2: Initialize in-process test agent (LLM + TTS)
            from app.services.webrtc_bridge.test_agent_processor import TestAgentProcessor, TestAgentConfig
            from app.models.database import Persona, Scenario, AIProvider, ModelProvider, Integration, IntegrationPlatform, Agent

            # Load agent, persona and scenario for the test agent
            agent = db.query(Agent).filter(Agent.id == agent_id).first()
            persona = db.query(Persona).filter(Persona.id == persona_id).first()
            scenario = (
                _red_team_scenario_stub(caller_override)
                if caller_override is not None
                else db.query(Scenario).filter(Scenario.id == scenario_id).first()
            )

            if not agent:
                raise ValueError(f"Agent not found: {agent_id}")
            if not persona or not scenario:
                raise ValueError("Persona or scenario not found")

            require_matching_agent_persona_tts(db, agent, persona)

            # Helper to resolve API key for a provider, honoring an optional
            # explicit credential row pinned in the voice bundle. Selection
            # precedence: explicit credential_id -> default row -> active row
            # -> environment variable fallback.
            from app.services.credentials import (
                resolve_ai_provider as _resolve_ai_provider,
                resolve_integration as _resolve_voice_integration,
            )

            def resolve_api_key_for_provider(
                provider: ModelProvider,
                credential_id: Optional[UUID] = None,
            ) -> str | None:
                """Resolve API key from AIProvider (preferred), Integration, or environment."""
                import os

                ai_provider_rec = _resolve_ai_provider(
                    provider, db, organization_id, credential_id=credential_id
                )
                if ai_provider_rec:
                    try:
                        key = decrypt_api_key(ai_provider_rec.api_key)
                        if key:
                            provider_val = provider.value if hasattr(provider, "value") else provider
                            logger.debug(f"[Bridge WebRTC] Found API key for {provider_val} in AIProvider table")
                            return key
                    except Exception as e:
                        logger.error(f"[Bridge WebRTC] Failed to decrypt AIProvider key for {provider}: {e}")

                platform_map = {
                    ModelProvider.DEEPGRAM: IntegrationPlatform.DEEPGRAM,
                    ModelProvider.CARTESIA: IntegrationPlatform.CARTESIA,
                    ModelProvider.ELEVENLABS: IntegrationPlatform.ELEVENLABS,
                    ModelProvider.SMALLEST: IntegrationPlatform.SMALLEST,
                    ModelProvider.SARVAM: IntegrationPlatform.SARVAM,
                    ModelProvider.MURF: IntegrationPlatform.MURF,
                    ModelProvider.VOICEMAKER: IntegrationPlatform.VOICEMAKER,
                }
                plat = platform_map.get(provider)
                if plat:
                    integ = _resolve_voice_integration(
                        plat, db, organization_id, credential_id=credential_id
                    )
                    if integ:
                        try:
                            key = decrypt_api_key(integ.api_key)
                            if key:
                                provider_val = provider.value if hasattr(provider, "value") else provider
                                logger.debug(f"[Bridge WebRTC] Found API key for {provider_val} in Integration table")
                                return key
                        except Exception as e:
                            logger.error(f"[Bridge WebRTC] Failed to decrypt Integration key for {provider}: {e}")

                env_map = {
                    ModelProvider.OPENAI: "OPENAI_API_KEY",
                    ModelProvider.CARTESIA: "CARTESIA_API_KEY",
                    ModelProvider.ELEVENLABS: "ELEVENLABS_API_KEY",
                    ModelProvider.DEEPGRAM: "DEEPGRAM_API_KEY",
                    ModelProvider.GOOGLE: "GOOGLE_API_KEY",
                    ModelProvider.SARVAM: "SARVAM_API_KEY",
                    ModelProvider.MURF: "MURF_API_KEY",
                    ModelProvider.SMALLEST: "SMALLEST_API_KEY",
                    ModelProvider.VOICEMAKER: "VOICEMAKER_API_KEY",
                }
                env_var = env_map.get(provider)
                if env_var:
                    env_key = os.getenv(env_var)
                    if env_key:
                        provider_val = provider.value if hasattr(provider, "value") else provider
                        logger.debug(f"[Bridge WebRTC] Found API key for {provider_val} in environment variable {env_var}")
                        return env_key

                return None

            # Resolve the TTS provider from the voice bundle
            voice_bundle = (
                db.query(VoiceBundle)
                .filter(VoiceBundle.id == voice_bundle_id, VoiceBundle.organization_id == organization_id)
                .first()
            )

            from app.services.voice_agent.resolve_tts_voice import (
                log_effective_tts_voice,
                resolve_effective_tts_voice_id,
            )

            tts_voice_id = None
            tts_model = None
            tts_provider_str = None
            if voice_bundle:
                raw = getattr(voice_bundle, "tts_provider", None)
                if raw:
                    tts_provider_str = (raw.value if hasattr(raw, "value") else str(raw)).lower()
                tts_model = getattr(voice_bundle, "tts_model", None)

            tts_voice_id = resolve_effective_tts_voice_id(
                persona=persona,
                voice_bundle=voice_bundle,
            )
            log_effective_tts_voice(
                logger,
                path_name="Bridge WebRTC",
                persona=persona,
                voice_bundle=voice_bundle,
                resolved_voice_id=tts_voice_id,
            )

            if not tts_provider_str:
                raise ValueError(
                    f"Voice bundle {voice_bundle_id} is missing tts_provider. "
                    f"Please configure the TTS provider in the voice bundle settings."
                )

            tts_provider_enum_map = {
                "cartesia": ModelProvider.CARTESIA,
                "elevenlabs": ModelProvider.ELEVENLABS,
                "openai": ModelProvider.OPENAI,
                "sarvam": ModelProvider.SARVAM,
                "murf": ModelProvider.MURF,
                "smallest": ModelProvider.SMALLEST,
                "voicemaker": ModelProvider.VOICEMAKER,
            }
            tts_model_provider = tts_provider_enum_map.get(tts_provider_str)
            if not tts_model_provider:
                raise ValueError(
                    f"Unsupported TTS provider '{tts_provider_str}' in voice bundle. "
                    f"Supported: {', '.join(tts_provider_enum_map.keys())}"
                )

            logger.info(f"[Bridge WebRTC] Resolving API keys for test agent (org: {organization_id}, tts_provider={tts_provider_str})")
            # Honor per-leg credential pins on the voice bundle when present.
            llm_credential_id = getattr(voice_bundle, "llm_credential_id", None) if voice_bundle else None
            tts_credential_id = getattr(voice_bundle, "tts_credential_id", None) if voice_bundle else None
            # Test agent LLM comes from the voice bundle; OpenAI gpt-4o-mini only when unset.
            raw_llm_provider = getattr(voice_bundle, "llm_provider", None) if voice_bundle else None
            llm_provider_str = (
                raw_llm_provider.value if hasattr(raw_llm_provider, "value") else str(raw_llm_provider or "")
            ).lower() or "openai"
            llm_model = (getattr(voice_bundle, "llm_model", None) if voice_bundle else None) or "gpt-4o-mini"
            llm_config = (getattr(voice_bundle, "llm_config", None) if voice_bundle else None) or None
            override_provider = (caller_override or {}).get("llm_provider")
            override_model = (caller_override or {}).get("llm_model")
            if override_provider and override_model:
                llm_provider_str = str(override_provider).lower()
                llm_model = str(override_model)
                raw_credential = (caller_override or {}).get("llm_credential_id")
                llm_credential_id = None
                if raw_credential:
                    try:
                        llm_credential_id = UUID(str(raw_credential))
                    except ValueError:
                        llm_credential_id = None
                override_config = (caller_override or {}).get("llm_config")
                llm_config = override_config if isinstance(override_config, dict) else None
            llm_api_key = None
            if llm_provider_str == "openai":
                llm_api_key = resolve_api_key_for_provider(
                    ModelProvider.OPENAI, credential_id=llm_credential_id
                )
            logger.info(f"[Bridge WebRTC] Test agent LLM: {llm_provider_str}/{llm_model}")
            tts_api_key = resolve_api_key_for_provider(
                tts_model_provider, credential_id=tts_credential_id
            )
            tts_elevenlabs_api_base_url = None
            if tts_provider_str == "elevenlabs":
                from app.services.credentials.elevenlabs_inference import (
                    resolve_elevenlabs_api_base_url,
                )

                tts_elevenlabs_api_base_url = resolve_elevenlabs_api_base_url(
                    db,
                    organization_id,
                    credential_id=tts_credential_id,
                )

            logger.info(f"[Bridge WebRTC] API keys found: OpenAI={'yes' if llm_api_key else 'no'}, {tts_provider_str}={'yes' if tts_api_key else 'no'}")

            missing_keys = []
            # Non-OpenAI LLM keys are resolved by llm_service (AIProvider / Integration, honoring
            # the bundle's credential pin) at call time.
            if llm_provider_str == "openai" and not llm_api_key:
                missing_keys.append("OpenAI (LLM) - check AIProvider table or OPENAI_API_KEY env var")
            if not tts_api_key:
                env_hints = {
                    "cartesia": "CARTESIA_API_KEY",
                    "elevenlabs": "ELEVENLABS_API_KEY",
                    "openai": "OPENAI_API_KEY",
                    "sarvam": "SARVAM_API_KEY",
                    "murf": "MURF_API_KEY",
                    "smallest": "SMALLEST_API_KEY",
                    "voicemaker": "VOICEMAKER_API_KEY",
                }
                env_hint = env_hints.get(tts_provider_str, f"{tts_provider_str.upper()}_API_KEY")
                missing_keys.append(f"{tts_provider_str} (TTS) - check AIProvider/Integration table or {env_hint} env var")

            if missing_keys:
                logger.warning(
                    f"[Bridge WebRTC] Missing API keys for test agent: {', '.join(missing_keys)}. "
                    "Running without test agent."
                )
                test_agent = None
            else:
                scenario_goal = scenario_goal_from_required_info(scenario)
                first_message_config = resolve_first_message_from_agent(agent)
                scenario_first_message = None
                if scenario.required_info and isinstance(scenario.required_info, dict):
                    scenario_first_message = scenario.required_info.get("first_message")

                first_message = resolve_caller_opening_text(
                    first_message=first_message_config,
                    persona_name=persona.name or "Test Caller",
                    scenario_first_message=scenario_first_message,
                )
                caller_speaks_first = should_caller_speak_first(first_message_config)
                if caller_override is not None and caller_override.get("first_message"):
                    first_message = caller_override["first_message"]

                persona_description = build_persona_description_for_bridge(persona)
                run_turns = (caller_override or {}).get("max_turns")
                if run_turns:
                    from app.services.red_team.voice import caller_utterance_budget

                    effective_max_turns = caller_utterance_budget(int(run_turns))
                else:
                    effective_max_turns = resolve_persona_max_turns(persona)
                simulation_prompt = compose_test_agent_simulation_prompt(agent, scenario)
                caller_system_prompt = build_test_agent_system_prompt(
                    agent,
                    persona,
                    scenario,
                    max_turns=effective_max_turns,
                    persona_description=persona_description,
                )
                if caller_override is not None and caller_override.get("caller_system_prompt"):
                    caller_system_prompt = caller_override["caller_system_prompt"]

                test_agent_config = TestAgentConfig(
                    organization_id=organization_id,
                    workspace_id=getattr(agent, "workspace_id", None),
                    agent_id=agent.id,
                    evaluator_id=evaluator_id,
                    persona_id=persona.id,
                    scenario_id=scenario.id,
                    evaluator_result_id=evaluator_result_id,
                    db=db,
                    agent_name=agent.name or "Voice AI Agent",
                    agent_description=agent.description or "A voice AI assistant",
                    test_agent_simulation_prompt=simulation_prompt,
                    caller_system_prompt=caller_system_prompt,
                    persona_name=persona.name,
                    persona_description=persona_description,
                    scenario_description=getattr(scenario, "description", None) or scenario.name or "Test call scenario",
                    scenario_goal=scenario_goal,
                    first_message=first_message or "",
                    caller_speaks_first=caller_speaks_first,
                    llm_provider=llm_provider_str,
                    llm_model=llm_model,
                    llm_credential_id=llm_credential_id,
                    llm_config=llm_config,
                    llm_api_key=llm_api_key,
                    usage_context=(caller_override or {}).get("usage_context"),
                    # Persona overrides the bundle's sampling settings when set.
                    llm_temperature=(
                        getattr(persona, "llm_temperature", None)
                        if getattr(persona, "llm_temperature", None) is not None
                        else getattr(voice_bundle, "llm_temperature", None) if voice_bundle else None
                    ),
                    llm_max_tokens=(
                        getattr(persona, "llm_max_tokens", None)
                        if getattr(persona, "llm_max_tokens", None) is not None
                        else getattr(voice_bundle, "llm_max_tokens", None) if voice_bundle else None
                    ),
                    tts_api_key=tts_api_key,
                    tts_elevenlabs_api_base_url=tts_elevenlabs_api_base_url,
                    tts_provider=tts_provider_str,
                    tts_voice_id=tts_voice_id,
                    tts_model=tts_model,
                    tts_config=getattr(persona, "tts_config", None),
                    sample_rate=sample_rate,
                    max_turns=effective_max_turns,
                    response_delay_ms=(
                        persona.response_delay_ms
                        if getattr(persona, "response_delay_ms", None) is not None
                        else 500
                    ),
                    allow_interruptions=bool(getattr(persona, "allow_interruptions", False)),
                )

                test_agent = TestAgentProcessor(test_agent_config)
                await test_agent.initialize()

                logger.info(f"[Bridge WebRTC] ✅ Test agent initialized: {persona.name}")

            # Step 3: Start recording and connect test agent to Retell
            webrtc_bridge.is_bridging = True

            from app.services.voice_agent.call_silence_hangup import resolve_agent_silence_hangup_secs

            agent_silence_hangup_secs = resolve_agent_silence_hangup_secs(agent)
            last_voice_activity = time.monotonic()
            silence_watch_enabled = test_agent is not None and agent_silence_hangup_secs is not None

            def touch_voice_activity() -> None:
                nonlocal last_voice_activity
                last_voice_activity = time.monotonic()

            if test_agent:
                # Wire turn gate before any slow I/O so Vapi/Retell events are not stalled.
                chunk_ms = 40 if provider_platform == "vapi" else 20
                ambient_mic_pump = None

                from app.services.audio.ambient_catalog import resolve_ambient_mixer
                from app.services.audio.ambient_mic_pump import AmbientMicPump
                from app.services.webrtc_bridge.production_turn_gate import ProductionTurnGate

                # Set when the production agent starts talking over the test agent.
                # Barge-in is enabled for ElevenLabs only.
                outbound_cancel = asyncio.Event() if provider_platform == "elevenlabs" else None

                async def send_audio_chunks(audio: bytes, *, final: bool = True) -> int:
                    """Stream audio to voice provider in real-time chunks.

                    ``final=False`` sends one segment of a streamed reply: the ElevenLabs
                    background silence stays paused (so gaps between sentences don't end
                    the test agent's turn) and barge-in bookkeeping is left to the caller.
                    Returns the number of bytes sent.
                    """
                    touch_voice_activity()
                    cancel_kwargs = {"cancel_event": outbound_cancel} if outbound_cancel is not None else {}
                    started = time.monotonic()
                    if ambient_mic_pump:
                        sent = await ambient_mic_pump.send_speech(
                            audio,
                            test_agent.stream_audio_chunks,
                            **cancel_kwargs,
                        )
                    else:
                        try:
                            sent = await test_agent.stream_audio_chunks(
                                audio,
                                webrtc_bridge.receive_audio_from_test_agent,
                                chunk_duration_ms=chunk_ms,
                                **cancel_kwargs,
                            )
                        finally:
                            if final and provider_platform == "elevenlabs" and hasattr(webrtc_bridge, "mark_user_audio_done"):
                                webrtc_bridge.mark_user_audio_done()
                    if not final:
                        return sent or 0
                    if outbound_cancel is not None and outbound_cancel.is_set() and audio:
                        fraction = (sent or 0) / len(audio)
                        if fraction < 1.0:
                            logger.info(
                                f"[Bridge WebRTC] Test agent barged-in by {provider_platform} after "
                                f"{time.monotonic() - started:.1f}s ({fraction:.0%} of utterance sent)"
                            )
                            test_agent.mark_last_response_interrupted(fraction)
                    return sent or 0

                async def flush_held_transcript(transcript: str):
                    """Run test-agent LLM+TTS only after VAD confirms production audio is quiet."""
                    logger.info(
                        f"[Bridge WebRTC] VAD gate flush — processing held transcript from "
                        f"{provider_platform}: {transcript[:50]}..."
                    )
                    test_agent.agent_is_talking = False
                    if outbound_cancel is not None:
                        # Reset per turn; if the agent starts talking while we are
                        # still generating (LLM/TTS), the reply is suppressed.
                        outbound_cancel.clear()
                    turn_gate.set_outbound_active(True)
                    if provider_platform == "elevenlabs":
                        # Stream like the telephony pipeline: speak each sentence as it is
                        # ready instead of waiting for the full LLM reply and TTS clip.
                        try:
                            reply = await test_agent.process_agent_transcript_streaming(
                                transcript,
                                speak=lambda audio: send_audio_chunks(audio, final=False),
                                cancel_event=outbound_cancel,
                            )
                            if not reply:
                                logger.warning(
                                    f"[Bridge WebRTC] No reply generated for held transcript — test agent silent "
                                    f"(TTS={test_agent.config.tts_provider}, turn={test_agent.turn_count})"
                                )
                        finally:
                            if hasattr(webrtc_bridge, "mark_user_audio_done"):
                                webrtc_bridge.mark_user_audio_done()
                            turn_gate.set_outbound_active(False)
                        return
                    try:
                        audio = await test_agent.process_agent_transcript(transcript)
                        if audio:
                            logger.info(
                                f"[Bridge WebRTC] Streaming {len(audio)} bytes of audio to {provider_platform}..."
                            )
                            await send_audio_chunks(audio)
                            logger.info("[Bridge WebRTC] Audio streaming complete")
                        else:
                            logger.warning(
                                f"[Bridge WebRTC] No audio generated for held transcript — test agent silent "
                                f"(TTS={test_agent.config.tts_provider}, turn={test_agent.turn_count})"
                            )
                    finally:
                        turn_gate.set_outbound_active(False)

                async def on_production_speech():
                    """VAD heard the agent: barge in, like the telephony pipeline's interruption."""
                    if outbound_cancel is not None and turn_gate.outbound_active and not outbound_cancel.is_set():
                        logger.info(f"[Bridge WebRTC] {provider_platform} agent speech (VAD) — stopping test agent turn")
                        outbound_cancel.set()

                barge_in_kwargs = (
                    {
                        "hold_while_speaking": True,
                        "speaking_probe": lambda: webrtc_bridge.agent_is_talking,
                        "on_production_speech": on_production_speech,
                    }
                    if provider_platform == "elevenlabs"
                    else {}
                )
                turn_gate = ProductionTurnGate(
                    on_flush=flush_held_transcript,
                    stop_secs=(
                        0.5
                        if provider_platform == "vapi"
                        else 0.25 if provider_platform == "elevenlabs"
                        else 1.0
                    ),
                    flush_on_vad_quiet=provider_platform != "elevenlabs",
                    **barge_in_kwargs,
                )
                await turn_gate.start()

                if provider_platform == "elevenlabs":
                    stt_listener = await _start_agent_speech_listener(
                        voice_bundle=voice_bundle,
                        resolve_api_key=resolve_api_key_for_provider,
                        db=db,
                        organization_id=organization_id,
                        sample_rate=sample_rate,
                        test_agent=test_agent,
                    )
                    if stt_listener and hasattr(webrtc_bridge, "deliver_empty_turns"):
                        # Late or missing agent_response text: STT still drives the turn.
                        webrtc_bridge.deliver_empty_turns = True
                    tts_streamer = await _start_agent_tts_streamer(test_agent)

                async def on_transcript_received(transcript: str):
                    """Hold the turn's text until inbound audio VAD confirms silence.

                    With an STT listener attached, the test agent hears what was
                    actually spoken; provider text is the fallback.
                    """
                    touch_voice_activity()
                    if stt_listener is not None:
                        heard = None
                        if stt_listener.healthy:
                            heard = await stt_listener.finalize_turn(timeout=0.5)
                        if heard:
                            logger.info(f'[AgentSTT] heard="{heard[:80]}" | provider="{transcript[:80]}"')
                            transcript = heard
                        else:
                            reason = "STT unhealthy" if not stt_listener.healthy else "no speech recognized"
                            logger.warning(f"[AgentSTT] fallback to provider text ({reason})")
                    if not transcript or not transcript.strip():
                        return
                    logger.info(
                        f"[Bridge WebRTC] Holding transcript from {provider_platform}: {transcript[:50]}..."
                    )
                    await turn_gate.hold_transcript(transcript)

                async def on_audio_received(pcm: bytes):
                    """Feed production-agent PCM into the VAD turn gate (and STT)."""
                    touch_voice_activity()
                    await turn_gate.ingest_audio(pcm, source_rate=sample_rate)
                    if stt_listener is not None:
                        await stt_listener.push_audio(pcm)

                async def on_agent_start_talking():
                    """Voice AI agent started speaking -- test agent should wait."""
                    touch_voice_activity()
                    logger.info(f"[Bridge WebRTC] {provider_platform} agent started speaking")
                    test_agent.agent_is_talking = True
                    if outbound_cancel is not None and turn_gate.outbound_active and not outbound_cancel.is_set():
                        logger.info(f"[Bridge WebRTC] {provider_platform} agent barged in — stopping test agent audio")
                        outbound_cancel.set()
                    await turn_gate.on_production_start_talking()

                async def on_agent_stop_talking():
                    """Provider stop signal — VAD gate may flush via fallback."""
                    touch_voice_activity()
                    logger.info(f"[Bridge WebRTC] {provider_platform} agent stop signal (VAD gate owns flush)")
                    await turn_gate.on_provider_stop_talking()

                async def on_call_should_end():
                    """Test agent decided to end the call."""
                    logger.info("[Bridge WebRTC] Test agent requested call end")
                    webrtc_bridge.is_bridging = False

                webrtc_bridge.on_transcript_received = on_transcript_received
                webrtc_bridge.on_audio_received = on_audio_received
                webrtc_bridge.on_agent_start_talking = on_agent_start_talking
                webrtc_bridge.on_agent_stop_talking = on_agent_stop_talking
                test_agent.on_call_should_end = on_call_should_end

                if hasattr(webrtc_bridge, "replay_buffered_turn_events"):
                    await webrtc_bridge.replay_buffered_turn_events()

                logger.info("[Bridge WebRTC] Turn gate and provider callbacks wired")

                async def _start_ambient_mic_pump():
                    nonlocal ambient_mic_pump
                    try:
                        ambient_mixer = await resolve_ambient_mixer(persona, sample_rate)
                        if not ambient_mixer:
                            return
                        if provider_platform == "elevenlabs" and hasattr(webrtc_bridge, "suppress_background_silence"):
                            webrtc_bridge.suppress_background_silence()
                        mark_done = (
                            webrtc_bridge.mark_user_audio_done
                            if provider_platform == "elevenlabs" and hasattr(webrtc_bridge, "mark_user_audio_done")
                            else None
                        )
                        ambient_mic_pump = AmbientMicPump(
                            ambient_mixer.bed,
                            sample_rate=sample_rate,
                            chunk_duration_ms=chunk_ms,
                            send_callback=webrtc_bridge.receive_audio_from_test_agent,
                            mark_speech_done=mark_done,
                        )
                        await ambient_mic_pump.start()
                    except Exception as exc:
                        logger.warning(f"[Bridge WebRTC] Ambient mic pump setup failed: {exc}")

                asyncio.create_task(
                    _start_ambient_mic_pump(),
                    name=f"ambient-mic-pump-{provider_platform}",
                )

                # Honor template first-message config; ElevenLabs agents often greet first.
                if provider_platform == "elevenlabs" and not caller_speaks_first:
                    logger.info("[Bridge WebRTC] ElevenLabs: waiting for agent greeting (background silence stream active)")
                elif not caller_speaks_first:
                    logger.info("[Bridge WebRTC] Test caller waiting for production agent to speak first")
                else:
                    logger.info("[Bridge WebRTC] Sending test agent's first message...")
                    first_audio = await test_agent.generate_first_message()
                    if first_audio:
                        logger.info(f"[Bridge WebRTC] Streaming first message ({len(first_audio)} bytes)...")
                        await send_audio_chunks(first_audio)
                        logger.info(f"[Bridge WebRTC] ✅ First message sent to {provider_platform}")
                    else:
                        logger.error(
                            f"[Bridge WebRTC] ⚠️ First message TTS returned no audio — test agent will be silent! "
                            f"Check TTS provider ({test_agent.config.tts_provider}) config and ffmpeg availability."
                        )

                logger.info("[Bridge WebRTC] ✅ Test agent connected, conversation starting...")
            else:
                logger.info("[Bridge WebRTC] Running without test agent - provider will handle the call")

            # Start recording after callbacks are live (does not block the event loop).
            await webrtc_bridge.start_recording()
            logger.info("[Bridge WebRTC] ✅ Recording started")

            # Wait for the call to end
            call_timeout = 300  # 5 minutes max call duration
            start_time = asyncio.get_event_loop().time()

            stop_fn = (caller_override or {}).get("should_stop")

            while webrtc_bridge.is_connected and webrtc_bridge.is_bridging:
                await asyncio.sleep(0.5 if stop_fn else 1)

                if stop_fn and stop_fn():
                    logger.info("[Bridge WebRTC] Red team stop requested — disconnecting")
                    webrtc_bridge.is_bridging = False
                    break

                if (
                    silence_watch_enabled
                    and agent_silence_hangup_secs is not None
                    and time.monotonic() - last_voice_activity >= agent_silence_hangup_secs
                ):
                    logger.warning(
                        f"[Bridge WebRTC] No voice activity for {agent_silence_hangup_secs}s — ending call"
                    )
                    webrtc_bridge.is_bridging = False
                    break

                # Check for timeout
                elapsed = asyncio.get_event_loop().time() - start_time
                if elapsed > call_timeout:
                    logger.warning(f"[Bridge WebRTC] Call timeout after {call_timeout} seconds")
                    break

            logger.info("[Bridge WebRTC] Call ended")

            # Get conversation transcript from test agent (for debugging)
            if test_agent:
                conversation_log = test_agent.get_conversation_transcript()
                logger.info(f"[Bridge WebRTC] Test agent conversation log:\n{conversation_log}")

            # Stop local recording (for backup/debugging only)
            recording_path = await webrtc_bridge.stop_recording()
            if recording_path:
                logger.info(f"[Bridge WebRTC] Local recording saved: {recording_path}")
                # Clean up local file - we use voice provider's recording instead
                try:
                    if os.path.exists(recording_path):
                        os.remove(recording_path)
                        logger.info(f"[Bridge WebRTC] Local recording cleaned up (using {provider_platform}'s recording)")
                except Exception as e:
                    logger.warning(f"[Bridge WebRTC] Could not clean up local recording: {e}")

            logger.info(f"[Bridge WebRTC] Bridge completed. Waiting for _poll_call_results to fetch call data from {provider_platform}...")

        except Exception as e:
            logger.error(f"[Bridge WebRTC] Error in WebRTC bridge: {e}", exc_info=True)

            # Update result status
            await update_status(EvaluatorResultStatus.FAILED.value, "call_error", str(e))
        finally:
            # Cleanup
            if turn_gate:
                await turn_gate.stop()
            if stt_listener:
                await stt_listener.close()
            if tts_streamer:
                await tts_streamer.close()
            if ambient_mic_pump:
                await ambient_mic_pump.stop()
            if webrtc_bridge:
                await webrtc_bridge.disconnect()
            if test_agent:
                await test_agent.cleanup()

            logger.info("[Bridge WebRTC] Bridge cleanup completed")

    async def connect_test_agent(
        self,
        websocket_url: str,
        evaluator_id: UUID,
        persona_id: UUID,
        scenario_id: UUID,
        agent_id: UUID,
    ) -> Any:
        """
        Connect test agent via WebSocket.
        """
        logger.info(f"[Bridge] Connecting test agent via WebSocket: {websocket_url}")
        return None

    async def bridge_audio_streams(self, test_agent_ws: Any, voice_agent_call: Any) -> None:
        """
        Bridge audio streams between test agent and voice agent.
        """
        logger.info("[Bridge] Bridging audio streams")
        pass

    async def _poll_call_results(
        self,
        call_id: str,
        provider,
        provider_platform: str,
        evaluator_result_id: UUID,
        organization_id: UUID,
        db,
        skip_metric_evaluation: bool = False,
        max_attempts: int = 120,  # Poll for up to 10 minutes (5 second intervals)
        poll_interval: int = 5,
    ):
        """
        Poll for call results from the provider after call ends.
        """
        from app.database import SessionLocal

        # Use a new database session for polling (important for long-running task)
        poll_db = SessionLocal()
        try:
            result = poll_db.query(EvaluatorResult).filter(EvaluatorResult.id == evaluator_result_id).first()

            if not result:
                logger.error(f"[Bridge Poll] EvaluatorResult {evaluator_result_id} not found")
                return

            # Store provider info immediately
            if call_id:
                result.provider_call_id = call_id
            result.provider_platform = provider_platform
            poll_db.commit()
            logger.info(f"[Bridge Poll] Starting to poll {provider_platform} call {call_id} for results")

            # Wait a bit before starting to poll (call might be starting)
            await asyncio.sleep(10)

            # For ElevenLabs the call_id (conversation_id) is set by the bridge
            # after the WebSocket connects. Wait for it to appear in the DB.
            if not call_id and provider_platform == "elevenlabs":
                for _wait in range(30):  # up to 30 seconds
                    poll_db.refresh(result)
                    if result.provider_call_id:
                        call_id = result.provider_call_id
                        logger.info(f"[Bridge Poll] Got ElevenLabs conversation_id from DB: {call_id}")
                        break
                    await asyncio.sleep(1)

                if not call_id:
                    logger.error("[Bridge Poll] ElevenLabs conversation_id never appeared")
                    result.status = EvaluatorResultStatus.FAILED.value
                    result.error_message = "ElevenLabs conversation_id was never set"
                    poll_db.commit()
                    return

            call_completed = False
            call_metrics = None

            stop_fn = None
            if result.call_data and isinstance(result.call_data, dict):
                rt = result.call_data.get("red_team")
                if isinstance(rt, dict) and rt.get("red_team_run_id"):
                    from uuid import UUID as _UUID

                    from app.services.red_team.abort import cancel_requested

                    run_uuid = _UUID(str(rt["red_team_run_id"]))

                    def stop_fn() -> bool:
                        return cancel_requested(run_uuid)

            for attempt in range(max_attempts):
                try:
                    if stop_fn and stop_fn():
                        logger.info("[Bridge Poll] Red team stop requested — ending poll for call {}", call_id)
                        break
                    # Wait before polling (except first attempt)
                    if attempt > 0:
                        await asyncio.sleep(poll_interval)

                    # Retrieve call metrics from provider
                    if provider_platform in ["retell", "vapi", "elevenlabs"] and hasattr(provider, "retrieve_call_metrics"):
                        # Sync HTTP (requests, 30 s timeout): run it off the event loop
                        # so it can't freeze the live bridge audio while the call runs.
                        call_metrics = await asyncio.to_thread(provider.retrieve_call_metrics, call_id)
                    else:
                        logger.warning(f"[Bridge Poll] Platform {provider_platform} polling not yet implemented")
                        continue

                    # Check call status
                    call_status = (
                        call_metrics.get("call_status")
                        or call_metrics.get("status")
                        or ""
                    )
                    call_status = str(call_status).lower()
                    end_timestamp = call_metrics.get("end_timestamp") or call_metrics.get("endedAt")
                    transcript = call_metrics.get("transcript", "")

                    logger.info(
                        f"[Bridge Poll] Attempt {attempt + 1}: "
                        f"status={call_status}, has_end={bool(end_timestamp)}, "
                        f"transcript_len={len(transcript) if transcript else 0}"
                    )

                    # ElevenLabs may stay "processing" briefly before "ended"
                    if call_status == "processing" and provider_platform == "elevenlabs":
                        logger.info("[Bridge Poll] ElevenLabs call still processing, waiting...")
                        continue

                    # If call is complete, process results
                    if end_timestamp or call_status in ["ended", "completed", "failed", "done", "end-of-call-report"]:
                        call_completed = True
                        logger.info(f"[Bridge Poll] ✅ Call completed: status={call_status}")

                        # === Status: CALL_ENDED ===
                        result.status = EvaluatorResultStatus.CALL_ENDED.value
                        result.call_event = "call_ended"
                        poll_db.commit()
                        logger.info("[Bridge Poll] Status: CALL_ENDED")

                        # === Status: FETCHING_DETAILS ===
                        result.status = EvaluatorResultStatus.FETCHING_DETAILS.value
                        poll_db.commit()
                        logger.info("[Bridge Poll] Status: FETCHING_DETAILS")

                        # Extract duration (provider-specific)
                        duration_ms = call_metrics.get("duration_ms")
                        duration_seconds = call_metrics.get("duration_seconds")
                        if duration_ms:
                            result.duration_seconds = duration_ms / 1000.0
                        elif duration_seconds:
                            result.duration_seconds = duration_seconds
                        else:
                            started_at = call_metrics.get("start_timestamp") or call_metrics.get("startedAt")
                            ended_at = call_metrics.get("end_timestamp") or call_metrics.get("endedAt")
                            if started_at and ended_at:
                                try:
                                    from dateutil import parser
                                    result.duration_seconds = (parser.parse(ended_at) - parser.parse(started_at)).total_seconds()
                                except Exception:
                                    pass
                        if result.duration_seconds:
                            logger.info(f"[Bridge Poll] Duration: {result.duration_seconds:.1f}s")

                        # Extract transcript from provider call data
                        transcript_text, speaker_segments = self._extract_transcript_from_call_data(call_metrics, provider_platform)

                        if transcript_text:
                            result.transcription = transcript_text
                            logger.info(f"[Bridge Poll] ✅ Extracted transcript: {len(transcript_text)} characters")
                        else:
                            logger.warning("[Bridge Poll] ⚠️ No transcript extracted from call_data")

                        if speaker_segments:
                            result.speaker_segments = speaker_segments
                            logger.info(f"[Bridge Poll] ✅ Derived {len(speaker_segments)} speaker segments from call_data")

                        from app.services.evaluators.evaluator_result_call_data import (
                            slim_call_data_for_evaluator_result,
                        )

                        result.call_data = slim_call_data_for_evaluator_result(call_metrics)
                        logger.info(
                            "[Bridge Poll] ✅ Stored slim call_data ({} keys)",
                            len(result.call_data),
                        )

                        # Download call audio from provider and upload to S3
                        audio_s3_key = None
                        try:
                            import requests as _http
                            import uuid as _uuid

                            recording_urls = call_metrics.get("recording_urls", {})
                            provider_payload = call_metrics.get("provider_payload", {})
                            audio_bytes = None
                            plat = provider_platform.lower()

                            if plat == "elevenlabs":
                                audio_url = recording_urls.get("conversation_audio")
                                if audio_url:
                                    resp = _http.get(audio_url, headers={"xi-api-key": provider.api_key}, timeout=120)
                                    if resp.status_code == 200:
                                        audio_bytes = resp.content
                            elif plat == "retell":
                                audio_url = call_metrics.get("recording_url")
                                if audio_url:
                                    resp = _http.get(audio_url, timeout=120)
                                    if resp.status_code == 200:
                                        audio_bytes = resp.content
                            elif plat == "vapi":
                                from app.services.voice_providers.vapi_recording import (
                                    extract_vapi_recording_url,
                                    is_presigned_storage_url,
                                )

                                audio_url = extract_vapi_recording_url(call_metrics)
                                if audio_url:
                                    headers = (
                                        None
                                        if is_presigned_storage_url(audio_url)
                                        else {"Authorization": f"Bearer {provider.api_key}"}
                                    )
                                    resp = _http.get(audio_url, headers=headers, timeout=120)
                                    if resp.status_code == 200:
                                        audio_bytes = resp.content

                            if audio_bytes:
                                content_type = getattr(resp, "headers", {}).get("content-type", "audio/mpeg")
                                ext = "wav" if "wav" in content_type else "mp3"
                                org_id = str(organization_id)
                                audio_s3_key = f"audio/organizations/{org_id}/evaluations/{result.provider_call_id}/{_uuid.uuid4()}.{ext}"
                                s3_service.upload_file_by_key(audio_bytes, audio_s3_key, content_type=content_type)
                                result.audio_s3_key = audio_s3_key
                                logger.info(f"[Bridge Poll] ✅ Uploaded call audio to S3: {audio_s3_key} ({len(audio_bytes)} bytes)")
                            else:
                                logger.warning(f"[Bridge Poll] Could not download audio for call {result.provider_call_id}")
                        except Exception as audio_err:
                            logger.warning(f"[Bridge Poll] Audio download/upload failed: {audio_err}")

                        # Commit all the data
                        poll_db.commit()
                        logger.info("[Bridge Poll] ✅ All call data committed to database")

                        # === Status: EVALUATING ===
                        if transcript_text and skip_metric_evaluation:
                            # Red team calls: the red team judge scores the transcript instead of metrics.
                            result.status = EvaluatorResultStatus.COMPLETED.value
                            result.error_message = None
                            poll_db.commit()
                        elif transcript_text:
                            result.status = EvaluatorResultStatus.EVALUATING.value
                            result.error_message = None
                            poll_db.commit()
                            logger.info("[Bridge Poll] Status: EVALUATING")

                            # Trigger evaluation task
                            try:
                                process_evaluator_result_task.delay(str(result.id))
                                logger.info(f"[Bridge Poll] ✅ Triggered evaluation task for result {result.id}")
                            except Exception as task_error:
                                logger.error(f"[Bridge Poll] ❌ Failed to trigger evaluation task: {task_error}", exc_info=True)
                                result.status = EvaluatorResultStatus.FAILED.value
                                result.error_message = f"Failed to trigger evaluation: {task_error}"
                                poll_db.commit()
                        else:
                            # No transcript - mark as failed
                            result.status = EvaluatorResultStatus.FAILED.value
                            result.error_message = "Call completed but no transcript available from provider"
                            poll_db.commit()
                            logger.warning("[Bridge Poll] ❌ No transcript in call_data")

                        break

                except Exception as e:
                    logger.warning(f"[Bridge Poll] Error on attempt {attempt + 1}: {e}")
                    continue

            if not call_completed:
                logger.warning(f"[Bridge Poll] ❌ Call {call_id} did not complete within polling window")
                result.status = EvaluatorResultStatus.FAILED.value
                result.error_message = "Call did not complete within expected time (10 min timeout)"
                poll_db.commit()

        except Exception as e:
            logger.error(f"[Bridge Poll] ❌ Fatal error in polling: {e}", exc_info=True)
            try:
                result = poll_db.query(EvaluatorResult).filter(EvaluatorResult.id == evaluator_result_id).first()
                if result:
                    result.status = EvaluatorResultStatus.FAILED.value
                    result.error_message = f"Polling error: {str(e)}"
                    poll_db.commit()
            except Exception:
                pass
        finally:
            poll_db.close()

    def _extract_transcript_from_call_data(self, call_data: dict, provider_platform: str) -> tuple[str, list[dict]]:
        """
        Extract transcript text and speaker segments from provider call data.
        """
        transcript_text = ""
        speaker_segments = []

        if provider_platform == "retell":
            # Get plain text transcript
            transcript_text = call_data.get("transcript", "")

            # Get structured transcript with speaker info
            transcript_object = call_data.get("transcript_object", [])

            if transcript_object:
                for msg in transcript_object:
                    role = msg.get("role", "unknown")
                    content = msg.get("content", "")
                    words = msg.get("words", [])

                    # Map Retell roles to speaker labels
                    speaker = "Speaker 1" if role == "user" else "Speaker 2"

                    # Calculate start/end times from words if available
                    start_time = 0.0
                    end_time = 0.0
                    if words:
                        start_time = words[0].get("start", 0.0)
                        end_time = words[-1].get("end", 0.0)

                    if content.strip():
                        speaker_segments.append(
                            {"speaker": speaker, "text": content.strip(), "start": start_time, "end": end_time}
                        )

                # If we have transcript_object but no plain transcript, build it
                if not transcript_text and speaker_segments:
                    transcript_text = "\n".join(f"{seg['speaker']}: {seg['text']}" for seg in speaker_segments)

        elif provider_platform == "vapi":
            # Vapi format
            artifact = call_data.get("artifact", {}) if isinstance(call_data, dict) else {}
            transcript_text = call_data.get("transcript", "")

            # Get structured transcript object (preferred) or fall back to messages
            transcript_obj = call_data.get("transcript_object", [])
            messages = call_data.get("messages", []) or artifact.get("messages", [])

            # Use transcript_object if available
            if transcript_obj:
                for entry in transcript_obj:
                    role = entry.get("role", "unknown")
                    content = entry.get("content", "")
                    seconds_from_start = entry.get("seconds_from_start", 0)
                    duration_ms = entry.get("duration_ms", 0)

                    # Map Vapi roles to speaker labels
                    if role == "user":
                        speaker = "Speaker 1"  # Test agent / caller
                    elif role == "agent":
                        speaker = "Speaker 2"  # Vapi agent
                    else:
                        continue

                    if content and content.strip():
                        speaker_segments.append(
                            {
                                "speaker": speaker,
                                "text": content.strip(),
                                "start": seconds_from_start,
                                "end": seconds_from_start + (duration_ms / 1000) if duration_ms else seconds_from_start,
                                "words": entry.get("words"),  # Word-level timing if available
                            }
                        )

            # Fall back to messages if no transcript_object
            elif messages:
                for msg in messages:
                    role = msg.get("role", "unknown")
                    content = msg.get("message", "") or msg.get("content", "")
                    seconds_from_start = msg.get("secondsFromStart", 0)
                    duration_ms = msg.get("duration", 0)

                    # Skip system messages
                    if role == "system":
                        continue

                    # Map Vapi roles to speaker labels
                    if role == "user":
                        speaker = "Speaker 1"  # Test agent / caller
                    elif role in ["bot", "assistant", "agent"]:
                        speaker = "Speaker 2"  # Vapi agent
                    else:
                        continue

                    if content and content.strip():
                        speaker_segments.append(
                            {
                                "speaker": speaker,
                                "text": content.strip(),
                                "start": seconds_from_start,
                                "end": seconds_from_start + (duration_ms / 1000) if duration_ms else seconds_from_start,
                            }
                        )

            # If we have segments but no plain transcript, build it
            if not transcript_text and speaker_segments:
                transcript_text = "\n".join(f"{seg['speaker']}: {seg['text']}" for seg in speaker_segments)

        elif provider_platform == "elevenlabs":
            # ElevenLabs format
            transcript_text = call_data.get("transcript", "")
            transcript_obj = call_data.get("transcript_object", [])

            if transcript_obj:
                for entry in transcript_obj:
                    speaker_label = entry.get("speaker", "Speaker 1")
                    text = entry.get("text", "")
                    if not text or not text.strip():
                        continue
                    # Map "Agent"/"User" to Speaker 1/2
                    if speaker_label in ("Agent", "ai", "agent"):
                        speaker = "Speaker 2"  # ElevenLabs agent
                    else:
                        speaker = "Speaker 1"  # Test agent / caller
                    speaker_segments.append(
                        {
                            "speaker": speaker,
                            "text": text.strip(),
                            "start": entry.get("start", 0),
                            "end": entry.get("end", 0),
                        }
                    )

            if not transcript_text and speaker_segments:
                transcript_text = "\n".join(f"{seg['speaker']}: {seg['text']}" for seg in speaker_segments)

        return transcript_text, speaker_segments

    def record_conversation(
        self,
        audio_data: bytes,
        organization_id: UUID,
        evaluator_id: UUID,
        result_id: str,
    ) -> str:
        """
        Record the bridged conversation and upload to S3.
        """
        import uuid

        file_id = uuid.uuid4()
        s3_key = s3_service.upload_file(file_content=audio_data, file_id=file_id, file_format="wav")
        logger.info(f"[Bridge] Recorded conversation uploaded to S3: {s3_key}")
        return s3_key


# Singleton instance
test_agent_bridge_service = TestAgentBridgeService()
