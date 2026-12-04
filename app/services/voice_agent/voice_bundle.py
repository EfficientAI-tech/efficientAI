#
# Copyright (c) 2024–2025, Daily
#
# SPDX-License-Identifier: BSD 2-Clause License
#

"""Voice bundle pipeline for STT+LLM+TTS over WebSocket.

This module uses lazy imports to avoid loading heavy AI service dependencies
at module import time. Services are only loaded when actually used.
"""

import os
import time

from dotenv import load_dotenv
from loguru import logger

load_dotenv(override=True)


def _get_core_imports():
    """Lazy import core efficientai dependencies (no provider SDKs).
    
    Returns a dict with core pipeline classes. Provider-specific services
    are loaded separately via _get_service() to avoid loading unused SDKs.
    """
    from efficientai.audio.vad.silero import SileroVADAnalyzer
    from efficientai.audio.vad.vad_analyzer import VADParams
    from efficientai.frames.frames import LLMRunFrame
    from efficientai.pipeline.pipeline import Pipeline
    from efficientai.pipeline.runner import PipelineRunner
    from efficientai.pipeline.task import PipelineParams, PipelineTask
    from efficientai.processors.aggregators.llm_context import LLMContext
    from efficientai.processors.aggregators.llm_response_universal import LLMContextAggregatorPair
    from efficientai.processors.frameworks.rtvi import RTVIConfig, RTVIObserver, RTVIProcessor
    from efficientai.runner.types import RunnerArguments
    from efficientai.runner.utils import create_transport
    from efficientai.serializers.protobuf import ProtobufFrameSerializer
    from efficientai.transports.websocket.fastapi import FastAPIWebsocketParams, FastAPIWebsocketTransport
    from efficientai.transports.base_transport import BaseTransport, TransportParams
    from efficientai.turns.bot.turn_analyzer_bot_turn_start_strategy import TurnAnalyzerBotTurnStartStrategy
    from efficientai.turns.turn_start_strategies import TurnStartStrategies
    
    return {
        "SileroVADAnalyzer": SileroVADAnalyzer,
        "VADParams": VADParams,
        "LLMRunFrame": LLMRunFrame,
        "Pipeline": Pipeline,
        "PipelineRunner": PipelineRunner,
        "PipelineParams": PipelineParams,
        "PipelineTask": PipelineTask,
        "LLMContext": LLMContext,
        "LLMContextAggregatorPair": LLMContextAggregatorPair,
        "RTVIConfig": RTVIConfig,
        "RTVIObserver": RTVIObserver,
        "RTVIProcessor": RTVIProcessor,
        "RunnerArguments": RunnerArguments,
        "create_transport": create_transport,
        "ProtobufFrameSerializer": ProtobufFrameSerializer,
        "FastAPIWebsocketParams": FastAPIWebsocketParams,
        "FastAPIWebsocketTransport": FastAPIWebsocketTransport,
        "BaseTransport": BaseTransport,
        "TransportParams": TransportParams,
        "TurnAnalyzerBotTurnStartStrategy": TurnAnalyzerBotTurnStartStrategy,
        "TurnStartStrategies": TurnStartStrategies,
    }


# Cache for core imports
_core_imports_cache = None

# Cache for provider services (keyed by service name)
_service_cache = {}


def _get_imports():
    """Get cached core imports."""
    global _core_imports_cache
    if _core_imports_cache is None:
        _core_imports_cache = _get_core_imports()
    return _core_imports_cache


def _get_service(service_name: str):
    """Get a provider service class by name (lazy loaded).
    
    Each provider's SDK is only loaded when that specific service is requested.
    This allows the voice agent to work even if some provider SDKs are not installed,
    as long as you don't try to use those providers.
    """
    global _service_cache
    
    if service_name in _service_cache:
        return _service_cache[service_name]
    
    service_class = None
    
    # STT Services
    if service_name == "DeepgramSTTService":
        from efficientai.services.deepgram.stt import DeepgramSTTService
        service_class = DeepgramSTTService
    elif service_name == "OpenAISTTService":
        from efficientai.services.openai.stt import OpenAISTTService
        service_class = OpenAISTTService
    elif service_name == "ElevenLabsRealtimeSTTService":
        from efficientai.services.elevenlabs.stt import ElevenLabsRealtimeSTTService
        service_class = ElevenLabsRealtimeSTTService
    elif service_name == "SarvamSTTService":
        from efficientai.services.sarvam.stt import SarvamSTTService
        service_class = SarvamSTTService
    elif service_name == "SmallestSTTService":
        from efficientai.services.smallest.stt import SmallestSTTService
        service_class = SmallestSTTService
    
    # TTS Services
    elif service_name == "CartesiaTTSService":
        from efficientai.services.cartesia.tts import CartesiaTTSService
        service_class = CartesiaTTSService
    elif service_name == "OpenAITTSService":
        from efficientai.services.openai.tts import OpenAITTSService
        service_class = OpenAITTSService
    elif service_name == "ElevenLabsHttpTTSService":
        from efficientai.services.elevenlabs.tts import ElevenLabsHttpTTSService
        service_class = ElevenLabsHttpTTSService
    elif service_name == "MurfTTSService":
        from efficientai.services.murf.tts import MurfTTSService
        service_class = MurfTTSService
    elif service_name == "SarvamTTSService":
        from efficientai.services.sarvam.tts import SarvamTTSService
        service_class = SarvamTTSService
    elif service_name == "VoiceMakerTTSService":
        from efficientai.services.voicemaker.tts import VoiceMakerTTSService
        service_class = VoiceMakerTTSService
    elif service_name == "SmallestTTSService":
        from efficientai.services.smallest.tts import SmallestTTSService
        service_class = SmallestTTSService
    
    # LLM Services
    elif service_name == "OpenAILLMService":
        from efficientai.services.openai.llm import OpenAILLMService
        service_class = OpenAILLMService
    elif service_name == "GoogleLLMService":
        from efficientai.services.google.llm import GoogleLLMService
        service_class = GoogleLLMService
    elif service_name == "AzureLLMService":
        from efficientai.services.azure.llm import AzureLLMService
        service_class = AzureLLMService
    elif service_name == "AnthropicLLMService":
        from efficientai.services.anthropic.llm import AnthropicLLMService
        service_class = AnthropicLLMService
    elif service_name == "FireworksLLMService":
        from efficientai.services.fireworks.llm import FireworksLLMService
        service_class = FireworksLLMService
    elif service_name == "GrokLLMService":
        from efficientai.services.grok.llm import GrokLLMService
        service_class = GrokLLMService
    elif service_name == "MistralLLMService":
        from efficientai.services.mistral.llm import MistralLLMService
        service_class = MistralLLMService
    elif service_name == "TogetherLLMService":
        from efficientai.services.together.llm import TogetherLLMService
        service_class = TogetherLLMService
    elif service_name == "PerplexityLLMService":
        from efficientai.services.perplexity.llm import PerplexityLLMService
        service_class = PerplexityLLMService
    elif service_name == "OpenRouterLLMService":
        from efficientai.services.openrouter.llm import OpenRouterLLMService
        service_class = OpenRouterLLMService
    elif service_name == "AWSBedrockLLMService":
        from efficientai.services.aws.llm import AWSBedrockLLMService
        service_class = AWSBedrockLLMService
    
    # Optional: Smart Turn Analyzer
    elif service_name == "LocalSmartTurnAnalyzerV3":
        try:
            from efficientai.audio.turn.smart_turn.local_smart_turn_v3 import LocalSmartTurnAnalyzerV3
            service_class = LocalSmartTurnAnalyzerV3
        except Exception as e:
            logger.warning(
                "LocalSmartTurnAnalyzerV3 unavailable (missing optional deps). Error: %s", e
            )
            service_class = None
    
    else:
        raise ValueError(f"Unknown service: {service_name}")
    
    _service_cache[service_name] = service_class
    return service_class

# ---------------------------------------------------------------------------
# Provider Registries  (STT & TTS)
# ---------------------------------------------------------------------------
# Each entry contains:
#   - "env_key"        : environment variable name for the API key
#   - "default_model"  : fallback model name (None if the service doesn't need one)
#   - "factory"        : callable(**kwargs) -> service instance
#
# TTS entries additionally have:
#   - "default_voice"  : fallback voice ID when the voice bundle doesn't specify one
#
# To add a new provider, simply add a dict entry to the relevant registry.
# ---------------------------------------------------------------------------


def _elevenlabs_realtime_stt_factory(api_key, model, base_url=None):
    from app.services.voice_providers.elevenlabs_api_url import elevenlabs_realtime_stt_host

    return _get_service("ElevenLabsRealtimeSTTService")(
        api_key=api_key,
        base_url=elevenlabs_realtime_stt_host(base_url),
        **({"model": model} if model else {}),
    )


def _deepgram_stt_factory(api_key, model):
    # DeepgramSTTService has no ``model`` kwarg; it must go through LiveOptions.
    kwargs = {}
    if model:
        from deepgram import LiveOptions

        kwargs["live_options"] = LiveOptions(model=model)
    return _get_service("DeepgramSTTService")(api_key=api_key, **kwargs)


def _get_stt_providers():
    """Get STT provider registry with truly lazy-loaded service classes.
    
    Each provider's SDK is only loaded when that provider is actually used.
    """
    return {
        "deepgram": {
            "env_key": "DEEPGRAM_API_KEY",
            "default_model": None,
            "factory": _deepgram_stt_factory,
        },
        "openai": {
            "env_key": "OPENAI_API_KEY",
            "default_model": "gpt-4o-transcribe",
            "factory": lambda api_key, model: _get_service("OpenAISTTService")(
                api_key=api_key,
                **({"model": model} if model else {}),
            ),
        },
        "elevenlabs": {
            "env_key": "ELEVENLABS_API_KEY",
            "default_model": "scribe_v2_realtime",
            "factory": _elevenlabs_realtime_stt_factory,
        },
        "sarvam": {
            "env_key": "SARVAM_API_KEY",
            "default_model": "saaras:v3",
            "factory": lambda api_key, model: _get_service("SarvamSTTService")(
                api_key=api_key,
                model=model if model else "saaras:v3",
            ),
        },
        "smallest": {
            "env_key": "SMALLEST_API_KEY",
            "default_model": "pulse-v4",
            "factory": lambda api_key, model: _get_service("SmallestSTTService")(
                api_key=api_key,
                model=model if model else "pulse-v4",
            ),
        },
    }


def _get_tts_providers():
    """Get TTS provider registry with truly lazy-loaded service classes.
    
    Each provider's SDK is only loaded when that provider is actually used.
    """
    return {
        "cartesia": {
            "env_key": "CARTESIA_API_KEY",
            "default_voice": "9626c31c-bec5-4cca-baa8-f8ba9e84c8bc",
            "default_model": None,
        },
        "elevenlabs": {
            "env_key": "ELEVENLABS_API_KEY",
            "default_voice": "JBFqnCBsd6RMkjVDRZzb",
            "default_model": "eleven_multilingual_v2",
        },
        "openai": {
            "env_key": "OPENAI_API_KEY",
            "default_voice": "alloy",
            "default_model": "gpt-4o-mini-tts",
        },
        "murf": {
            "env_key": "MURF_API_KEY",
            "default_voice": "en-US-natalie",
            "default_model": "GEN2",
        },
        "sarvam": {
            "env_key": "SARVAM_API_KEY",
            "default_voice": "ritu",
            "default_model": "bulbul:v3",
        },
        "voicemaker": {
            "env_key": "VOICEMAKER_API_KEY",
            "default_voice": "ai3-Jony",
            "default_model": "neural",
        },
        "smallest": {
            "env_key": "SMALLEST_API_KEY",
            "default_voice": "daniel",
            "default_model": "lightning-v3.1",
        },
    }


def _instantiate_tts_service(
    provider: str,
    tts_cfg: dict,
    *,
    api_key: str,
    voice_id: str,
    model: str | None,
    sample_rate: int,
    elevenlabs_api_base_url: str | None = None,
):
    """Build a streaming TTS service for the voice bundle pipeline."""
    from app.services.voice_agent.tts_sample_rate import provider_accepts_sample_rate_kwarg

    sr_kw = {"sample_rate": sample_rate} if provider_accepts_sample_rate_kwarg(provider) else {}
    provider = provider.strip().lower()

    if provider == "cartesia":
        return _get_service("CartesiaTTSService")(
            api_key=api_key,
            voice_id=voice_id,
            **sr_kw,
        )
    if provider == "elevenlabs":
        from app.services.voice_providers.elevenlabs_api_url import elevenlabs_http_origin

        return _get_service("ElevenLabsHttpTTSService")(
            api_key=api_key,
            voice_id=voice_id,
            model=model,
            base_url=elevenlabs_http_origin(elevenlabs_api_base_url),
            aiohttp_session=__import__("aiohttp").ClientSession(),
            **sr_kw,
        )
    if provider == "openai":
        return _get_service("OpenAITTSService")(
            api_key=api_key,
            voice=voice_id,
            model=model,
            **sr_kw,
        )
    if provider == "murf":
        return _get_service("MurfTTSService")(
            api_key=api_key,
            voice_id=voice_id,
            model=model if model else "GEN2",
            **sr_kw,
        )
    if provider == "sarvam":
        tts_model = model if model else "bulbul:v3"
        effective_voice = voice_id
        if tts_model == "bulbul:v4-flash" and effective_voice in (
            None,
            "",
            tts_cfg.get("default_voice"),
        ):
            effective_voice = "shubh_enhi_ads"
        return _get_service("SarvamTTSService")(
            api_key=api_key,
            voice_id=effective_voice,
            model=tts_model,
            **sr_kw,
        )
    if provider == "voicemaker":
        return _get_service("VoiceMakerTTSService")(
            api_key=api_key,
            voice_id=voice_id,
            model=model if model else "neural",
            **sr_kw,
        )
    if provider == "smallest":
        return _get_service("SmallestTTSService")(
            api_key=api_key,
            voice_id=voice_id if voice_id else "daniel",
            model=model if model else "lightning-v3.1",
            **sr_kw,
        )
    raise ValueError(f"Unsupported TTS provider '{provider}'")


def _get_llm_providers():
    """Get LLM provider registry with truly lazy-loaded service classes."""
    from app.services.voice_agent.llm_voice_providers import get_llm_provider_registry

    return get_llm_provider_registry(_get_service)


DEFAULT_STT_PROVIDER = None
DEFAULT_TTS_PROVIDER = None
DEFAULT_LLM_PROVIDER = None


def _dtmf_frames(digits: str | None) -> list:
    """Keypad frames for digits the red-team caller sends when the call connects."""
    if not digits:
        return []
    from efficientai.audio.dtmf.types import KeypadEntry
    from efficientai.frames.frames import OutputDTMFFrame

    frames = []
    for char in digits:
        try:
            frames.append(OutputDTMFFrame(button=KeypadEntry(char)))
        except ValueError:
            continue
    return frames


def _resolve_provider(voice_bundle, attr: str, default: str | None = None) -> str:
    """Return the normalised provider name from a voice bundle attribute.

    Raises ValueError when the voice bundle has no provider set and no default is given.
    """
    raw = getattr(voice_bundle, attr, None)
    if raw is None:
        if default is not None:
            return default
        raise ValueError(
            f"Voice bundle is missing required field '{attr}'. "
            f"Please configure the provider in the voice bundle settings."
        )
    value = raw.value if hasattr(raw, "value") else str(raw)
    return value.lower()


def _get_transport_params():
    """Get transport params with lazy-loaded classes."""
    imports = _get_imports()
    return {
        "twilio": lambda: imports["FastAPIWebsocketParams"](
            audio_in_enabled=True,
            audio_out_enabled=True,
            vad_analyzer=imports["SileroVADAnalyzer"](params=imports["VADParams"](stop_secs=0.2)),
        ),
        "webrtc": lambda: imports["TransportParams"](
            audio_in_enabled=True,
            audio_out_enabled=True,
            vad_analyzer=imports["SileroVADAnalyzer"](params=imports["VADParams"](stop_secs=0.2)),
        ),
    }


async def run_bot(transport, runner_args):
    """Run the bot pipeline with the given transport."""
    imports = _get_imports()
    
    logger.info(f"Starting bot")

    # Use _get_service for provider-specific classes
    DeepgramSTTService = _get_service("DeepgramSTTService")
    CartesiaTTSService = _get_service("CartesiaTTSService")
    OpenAILLMService = _get_service("OpenAILLMService")
    
    stt = DeepgramSTTService(api_key=os.getenv("DEEPGRAM_API_KEY"))

    tts = CartesiaTTSService(
        api_key=os.getenv("CARTESIA_API_KEY"),
        voice_id="71a7ad14-091c-4e8e-a314-022ece01c121",  # British Reading Lady
    )

    llm = OpenAILLMService(api_key=os.getenv("OPENAI_API_KEY"))

    messages = [
        {
            "role": "system",
            "content": "You are a helpful LLM in a WebRTC call. Your goal is to demonstrate your capabilities in a succinct way. Your output will be spoken aloud, so avoid special characters that can't easily be spoken, such as emojis or bullet points. Respond to what the user said in a creative and helpful way.",
        },
    ]

    context = imports["LLMContext"](messages)
    context_aggregator = imports["LLMContextAggregatorPair"](context)

    pipeline = imports["Pipeline"](
        [
            transport.input(),  # Transport user input
            stt,
            context_aggregator.user(),  # User responses
            llm,  # LLM
            tts,  # TTS
            transport.output(),  # Transport bot output
            context_aggregator.assistant(),  # Assistant spoken responses
        ]
    )

    bot_turn_strategies = []
    LocalSmartTurnAnalyzerV3 = _get_service("LocalSmartTurnAnalyzerV3")
    if LocalSmartTurnAnalyzerV3:
        bot_turn_strategies = [imports["TurnAnalyzerBotTurnStartStrategy"](turn_analyzer=LocalSmartTurnAnalyzerV3())]
    else:
        logger.info("Running without LocalSmartTurnAnalyzerV3 (optional dependency not installed).")

    task = imports["PipelineTask"](
        pipeline,
        params=imports["PipelineParams"](
            enable_metrics=True,
            enable_usage_metrics=True,
            turn_start_strategies=imports["TurnStartStrategies"](bot=bot_turn_strategies),
        ),
        idle_timeout_secs=runner_args.pipeline_idle_timeout_secs,
    )

    @transport.event_handler("on_client_connected")
    async def on_client_connected(transport, client):
        logger.info(f"Client connected")
        # Kick off the conversation.
        messages.append({"role": "system", "content": "Please introduce yourself to the user."})
        await task.queue_frames([imports["LLMRunFrame"]()])

    @transport.event_handler("on_client_disconnected")
    async def on_client_disconnected(transport, client):
        logger.info(f"Client disconnected")
        await task.cancel()

    runner = imports["PipelineRunner"](handle_sigint=runner_args.handle_sigint)

    await runner.run(task)


async def bot(runner_args):
    """Main bot entry point compatible with efficientai Cloud."""
    imports = _get_imports()
    transport_params = _get_transport_params()
    transport = await imports["create_transport"](runner_args, transport_params)
    await run_bot(transport, runner_args)


async def run_voice_bundle_fastapi(
    websocket_client,
    system_instruction: str | None = None,
    organization_id: str | None = None,
    workspace_id: str | None = None,
    agent_id: str | None = None,
    persona_id: str | None = None,
    scenario_id: str | None = None,
    evaluator_id: str | None = None,
    result_id: str | None = None,
    voice_bundle=None,
    persona=None,
    stt_api_key: str | None = None,
    tts_api_key: str | None = None,
    stt_elevenlabs_api_base_url: str | None = None,
    tts_elevenlabs_api_base_url: str | None = None,
    llm_api_key: str | None = None,
    llm_endpoint_url: str | None = None,
    llm_base_url: str | None = None,
    serializer=None,
    telephony_mode: bool = False,
    call_short_id: str | None = None,
    silence_hangup_secs: float | None = None,
    caller_speaks_first: bool = True,
    caller_opening_text: str | None = None,
    call_direction: str = "outbound",
    persona_speaks_via_tts: bool = False,
    tracing_task_kwargs: dict | None = None,
    enable_knowledge_base_tools: bool = False,
    enable_production_knowledge_tools: bool = False,
    allow_interruptions: bool = True,
    dtmf_digits: str | None = None,
    llm_provider_override: str | None = None,
    llm_model_override: str | None = None,
    usage_product_section: str | None = None,
    usage_resource_id: str | None = None,
    usage_resource_type: str | None = None,
):
    """
    Run the STT+LLM+TTS voice bundle pipeline over a FastAPI WebSocket.
    Records dual-track WAV via AudioRecorder and merges/uploads after the call.
    """
    use_kb_tools = False
    kb_tool_calls_log: list[dict] = []
    kb_notifier = None

    # Lazy load all efficientai dependencies
    imports = _get_imports()
    STT_PROVIDERS = _get_stt_providers()
    TTS_PROVIDERS = _get_tts_providers()
    LLM_PROVIDERS = _get_llm_providers()

    call_start_time = time.time()
    s3_key_result = None
    duration_result = None
    transcript_text = None
    conversation_turns = []

    # Resolve STT provider config from the registry
    stt_provider_value = _resolve_provider(voice_bundle, "stt_provider", DEFAULT_STT_PROVIDER)
    stt_cfg = STT_PROVIDERS.get(stt_provider_value)
    if stt_cfg is None:
        supported = ", ".join(sorted(STT_PROVIDERS.keys()))
        raise ValueError(
            f"Unsupported STT provider '{stt_provider_value}'. Supported providers: {supported}"
        )

    # Resolve TTS provider config from the registry
    tts_provider_value = _resolve_provider(voice_bundle, "tts_provider", DEFAULT_TTS_PROVIDER)
    tts_cfg = TTS_PROVIDERS.get(tts_provider_value)
    if tts_cfg is None:
        supported = ", ".join(sorted(TTS_PROVIDERS.keys()))
        raise ValueError(
            f"Unsupported TTS provider '{tts_provider_value}'. Supported providers: {supported}"
        )

    # Resolve LLM provider config from the registry
    llm_provider_value = _resolve_provider(voice_bundle, "llm_provider", DEFAULT_LLM_PROVIDER)
    if (llm_provider_override or "").strip() and (llm_model_override or "").strip():
        llm_provider_value = llm_provider_override.strip().lower()
    llm_cfg = LLM_PROVIDERS.get(llm_provider_value)
    if llm_cfg is None:
        supported = ", ".join(sorted(LLM_PROVIDERS.keys()))
        raise ValueError(
            f"Unsupported LLM provider '{llm_provider_value}'. Supported providers: {supported}"
        )

    # Resolve API keys: prefer provided values, otherwise fall back to environment
    stt_api_key = stt_api_key or os.getenv(stt_cfg["env_key"])
    tts_api_key = tts_api_key or os.getenv(tts_cfg["env_key"])
    llm_api_key = llm_api_key or os.getenv(llm_cfg["env_key"])

    missing = []
    if not stt_api_key:
        missing.append(stt_cfg["env_key"])
    if not tts_api_key:
        missing.append(tts_cfg["env_key"])
    if not llm_api_key:
        missing.append(llm_cfg["env_key"])
    if missing:
        raise ValueError(f"Missing required API keys for voice bundle: {', '.join(missing)}")

    try:
        from app.services.voice_agent.tts_sample_rate import (
            resolve_tts_sample_rate_hz,
            resolve_websocket_audio_in_sample_rate_hz,
            resolve_websocket_audio_out_sample_rate_hz,
        )

        transport_serializer = serializer or imports["ProtobufFrameSerializer"]()
        tts_sample_rate = resolve_tts_sample_rate_hz(
            voice_bundle,
            tts_provider_value,
            telephony_mode=telephony_mode,
        )
        transport_in_sample_rate = resolve_websocket_audio_in_sample_rate_hz(
            telephony_mode=telephony_mode,
        )
        transport_out_sample_rate = resolve_websocket_audio_out_sample_rate_hz(
            telephony_mode=telephony_mode,
        )
        ambient_mixer = None
        ambient_input_processor = None
        if persona is not None and telephony_mode:
            from app.services.audio.ambient_telephony import resolve_ambient_for_telephony
            from app.services.audio.ambient_input_processor import get_ambient_input_processor_class

            ambient_config = await resolve_ambient_for_telephony(
                persona,
                call_direction=call_direction,
                input_sample_rate=transport_in_sample_rate,
                output_sample_rate=transport_out_sample_rate,
                persona_speaks_via_tts=persona_speaks_via_tts,
            )
            ambient_mixer = ambient_config.output_mixer
            if ambient_config.input_bed is not None:
                AmbientInputProcessor = get_ambient_input_processor_class()
                ambient_input_processor = AmbientInputProcessor(ambient_config.input_bed)
        elif persona is not None:
            from app.services.audio.ambient_catalog import resolve_ambient_mixer

            ambient_mixer = await resolve_ambient_mixer(persona, transport_out_sample_rate)
        ws_transport = imports["FastAPIWebsocketTransport"](
            websocket=websocket_client,
            params=imports["FastAPIWebsocketParams"](
                audio_in_enabled=True,
                audio_out_enabled=True,
                add_wav_header=False,
                audio_in_sample_rate=transport_in_sample_rate,
                audio_out_sample_rate=transport_out_sample_rate,
                vad_analyzer=imports["SileroVADAnalyzer"](params=imports["VADParams"](stop_secs=0.2)),
                serializer=transport_serializer,
                audio_out_mixer=ambient_mixer,
            ),
        )

        # Instantiate STT service from the provider registry
        stt_model = getattr(voice_bundle, "stt_model", None) or stt_cfg["default_model"]
        if stt_provider_value == "elevenlabs":
            stt = stt_cfg["factory"](
                api_key=stt_api_key,
                model=stt_model,
                base_url=stt_elevenlabs_api_base_url,
            )
        else:
            stt = stt_cfg["factory"](api_key=stt_api_key, model=stt_model)

        # Instantiate TTS service from the provider registry
        from app.services.voice_agent.resolve_tts_voice import (
            log_effective_tts_voice,
            persona_bundle_tts_providers_mismatch,
            resolve_effective_tts_voice_id,
        )

        allow_persona_voice = True
        if (call_direction or "outbound").strip().lower() == "inbound":
            if persona_bundle_tts_providers_mismatch(persona, voice_bundle):
                allow_persona_voice = False

        tts_voice_id = resolve_effective_tts_voice_id(
            persona=persona,
            voice_bundle=voice_bundle,
            default_voice=tts_cfg["default_voice"],
            allow_persona_voice=allow_persona_voice,
        )
        log_effective_tts_voice(
            logger,
            path_name="run_voice_bundle_fastapi",
            persona=persona,
            voice_bundle=voice_bundle,
            resolved_voice_id=tts_voice_id,
            allow_persona_voice=allow_persona_voice,
        )
        tts_model = getattr(voice_bundle, "tts_model", None) or tts_cfg["default_model"]
        tts = _instantiate_tts_service(
            tts_provider_value,
            tts_cfg,
            api_key=tts_api_key,
            voice_id=tts_voice_id,
            model=tts_model,
            sample_rate=tts_sample_rate,
            elevenlabs_api_base_url=(
                tts_elevenlabs_api_base_url if tts_provider_value == "elevenlabs" else None
            ),
        )

        llm_model = (
            llm_model_override.strip()
            if (llm_model_override or "").strip()
            else getattr(voice_bundle, "llm_model", None) or llm_cfg["default_model"]
        )
        from app.services.ai.llm_generation_config import (
            build_efficientai_input_params,
            merge_llm_config,
        )
        from app.services.ai.llm_service import (
            _azure_deployment_name,
            _azure_openai_v1_api_base,
            _azure_uses_openai_v1_routing,
            _normalize_azure_endpoint,
        )

        llm_params = build_efficientai_input_params(
            llm_provider_value,
            merge_llm_config(
                getattr(voice_bundle, "llm_config", None),
                legacy_temperature=getattr(voice_bundle, "llm_temperature", None),
                legacy_max_tokens=getattr(voice_bundle, "llm_max_tokens", None),
            ),
        )
        if llm_provider_value == "azure":
            if not llm_endpoint_url:
                raise ValueError(
                    "Azure LLM requires an endpoint URL on the AI provider credential "
                    "(Integrations → AI Provider → Azure → Azure Endpoint URL)."
                )
            api_base, version_hint = _normalize_azure_endpoint(llm_endpoint_url)
            deployment_model = _azure_deployment_name(llm_model)
            if _azure_uses_openai_v1_routing(None, version_hint):
                llm = _get_service("OpenAILLMService")(
                    api_key=llm_api_key,
                    model=deployment_model,
                    base_url=_azure_openai_v1_api_base(api_base),
                    params=llm_params,
                )
            else:
                llm = _get_service("AzureLLMService")(
                    api_key=llm_api_key,
                    endpoint=api_base,
                    model=deployment_model,
                    api_version=version_hint or "2024-08-01-preview",
                    params=llm_params,
                )
        else:
            from app.services.voice_agent.llm_voice_providers import instantiate_llm_service

            llm = instantiate_llm_service(
                llm_provider_value,
                get_service=_get_service,
                api_key=llm_api_key,
                model=llm_model,
                params=llm_params,
                base_url=llm_base_url,
            )

        # Build context with provided system instruction or a default
        base_instruction = (
            system_instruction.strip()
            if system_instruction
            else "You are a helpful voice assistant. Keep responses concise and speakable."
        )
        kb_tools_enabled = enable_knowledge_base_tools or enable_production_knowledge_tools
        if kb_tools_enabled and agent_id and organization_id and workspace_id:
            from uuid import UUID

            from app.database import SessionLocal
            from app.services.knowledge_bases.prompt import append_knowledge_base_instructions
            from app.services.knowledge_bases.agent_links import (
                KB_ROLE_PRODUCTION,
                KB_ROLE_TEST,
            )
            from app.services.knowledge_bases.retrieval import agent_has_ready_knowledge

            # Telephony runs the production agent; the playground bundle plays the caller.
            kb_role = KB_ROLE_PRODUCTION if telephony_mode else KB_ROLE_TEST
            kb_db = SessionLocal()
            try:
                use_kb_tools = agent_has_ready_knowledge(
                    kb_db, agent_id=UUID(agent_id), role=kb_role
                )
            finally:
                kb_db.close()
            if use_kb_tools:
                base_instruction = append_knowledge_base_instructions(
                    base_instruction,
                    simulated_caller=not telephony_mode,
                )
                from app.services.knowledge_bases.tool_call_logging import KnowledgeBaseVoiceNotifier

                kb_notifier = KnowledgeBaseVoiceNotifier(
                    agent_id=str(agent_id),
                    llm_model=llm_model,
                    tool_calls_log=kb_tool_calls_log,
                )
                logger.info(
                    "[KnowledgeBase] voice_bundle tools enabled agent_id={} llm={}/{}",
                    agent_id,
                    llm_provider_value,
                    llm_model,
                )
            elif kb_tools_enabled:
                logger.info(
                    "[KnowledgeBase] voice_bundle KB tools requested but no ready documents "
                    "for agent_id={}",
                    agent_id,
                )

        # Sarvam TTS rejects text containing emojis / non-language characters,
        # so we inject a guardrail into the system instructions.
        if tts_provider_value == "sarvam":
            base_instruction += (
                "\n\nIMPORTANT: Your output will be spoken aloud by a text-to-speech engine "
                "that only supports plain text in Indian languages and English. "
                "You MUST NOT use any emojis, emoticons, bullet points, asterisks, "
                "or special Unicode characters. Use only plain spoken words."
            )

        messages = [{"role": "system", "content": base_instruction}]
        if caller_speaks_first:
            bootstrap = (
                f"Say your opening line now, in character, word for word if possible: "
                f"\"{caller_opening_text.strip()}\""
                if caller_opening_text and caller_opening_text.strip()
                else "Introduce yourself using your name from the system prompt, then begin the scenario naturally."
            )
            messages.append({"role": "user", "content": bootstrap})

        context = imports["LLMContext"](messages)
        context_aggregator = imports["LLMContextAggregatorPair"](context)

        kb_inject_processor = None
        if use_kb_tools and agent_id and organization_id and workspace_id:
            from app.services.knowledge_bases.voice_tools import register_voice_bundle_knowledge_tools
            from app.services.voice_agent.knowledge_base_inject_processor import (
                create_knowledge_base_inject_processor,
            )

            register_voice_bundle_knowledge_tools(
                llm,
                context,
                organization_id=str(organization_id),
                workspace_id=str(workspace_id),
                agent_id=str(agent_id),
                kb_notifier=kb_notifier,
                role=kb_role,
            )
            kb_inject_processor = create_knowledge_base_inject_processor(
                context,
                organization_id=str(organization_id),
                workspace_id=str(workspace_id),
                agent_id=str(agent_id),
                kb_notifier=kb_notifier,
                role=kb_role,
            )
            logger.info("[KnowledgeBase] voice_bundle auto-inject processor enabled")

        from app.services.voice_agent.audio_recorder import get_audio_recorder_class
        from app.services.voice_agent.telephony_recording_paths import telephony_recording_temp_path

        AudioRecorder = get_audio_recorder_class()
        user_audio_path = telephony_recording_temp_path(suffix=".wav")
        bot_audio_path = telephony_recording_temp_path(suffix=".wav")
        recording_start_time = time.time()
        recording_ambient_bed = None
        if ambient_mixer is not None:
            recording_ambient_bed = ambient_mixer.bed.clone()
        user_recorder = AudioRecorder(
            user_audio_path,
            recording_start_time,
            target_sample_rate=tts_sample_rate,
            recorder_name="UserAudioRecorder",
            alignment_mode="wall_clock",
            capture="input",
        )
        bot_recorder = AudioRecorder(
            bot_audio_path,
            recording_start_time,
            target_sample_rate=tts_sample_rate,
            recorder_name="BotAudioRecorder",
            alignment_mode="playout",
            capture="output",
            ambient_bed=recording_ambient_bed,
        )

        pipeline_task_ref: list = []
        sut_latency_observer = None

        async def on_silence_hangup():
            if pipeline_task_ref:
                await pipeline_task_ref[0].cancel()

        silence_hangup_processor = None
        if silence_hangup_secs is not None and silence_hangup_secs > 0:
            from app.services.voice_agent.call_silence_hangup import CallSilenceHangupProcessor

            silence_hangup_processor = CallSilenceHangupProcessor(
                timeout_secs=silence_hangup_secs,
                on_hangup=on_silence_hangup,
            )

        pipeline_task_params = imports["PipelineParams"](
            enable_metrics=True,
            enable_usage_metrics=True,
            audio_in_sample_rate=transport_in_sample_rate,
            audio_out_sample_rate=transport_out_sample_rate,
            allow_interruptions=allow_interruptions,
        )

        pipeline_processors = [ws_transport.input()]
        if ambient_input_processor:
            pipeline_processors.append(ambient_input_processor)
        if silence_hangup_processor:
            pipeline_processors.append(silence_hangup_processor)
        pipeline_processors.extend([user_recorder, stt])
        if kb_inject_processor is not None:
            pipeline_processors.append(kb_inject_processor)
        if telephony_mode and call_short_id:
            from app.services.voice_agent.live_transcript_processor import create_live_transcript_processor

            user_transcript_processor = create_live_transcript_processor(call_short_id)
            agent_transcript_processor = create_live_transcript_processor(call_short_id)
            if user_transcript_processor:
                pipeline_processors.append(user_transcript_processor)
        else:
            user_transcript_processor = None
            agent_transcript_processor = None

        pipeline_processors.append(context_aggregator.user())
        pipeline_processors.append(llm)

        if telephony_mode and call_short_id and agent_transcript_processor:
            pipeline_processors.append(agent_transcript_processor)

        from app.services.usage.voice_usage_processor import create_llm_usage_recorder

        agent_usage_section = usage_product_section or (
            "agents"
            if agent_id
            else ("telephony" if telephony_mode else "voice_playground")
        )
        usage_resource = usage_resource_id or agent_id
        usage_type = usage_resource_type or ("agent" if usage_resource else None)
        usage_recorder = create_llm_usage_recorder(
            organization_id=organization_id,
            workspace_id=workspace_id,
            product_section=agent_usage_section,
            resource_id=usage_resource,
            resource_type=usage_type,
        )

        pipeline_processors.extend([
            tts,
        ])
        if usage_recorder:
            pipeline_processors.append(usage_recorder)
        pipeline_processors.extend([
            ws_transport.output(),
            bot_recorder,
            context_aggregator.assistant(),
        ])

        pipeline = imports["Pipeline"](pipeline_processors)

        if telephony_mode:
            from app.services.voice_agent.sut_latency_observer import SutLatencyObserver

            sut_latency_observer = SutLatencyObserver()
            task = imports["PipelineTask"](
                pipeline,
                params=pipeline_task_params,
                observers=[sut_latency_observer],
                **(tracing_task_kwargs or {}),
            )
            pipeline_task_ref.append(task)

            @ws_transport.event_handler("on_client_connected")
            async def on_client_connected(transport, client):
                logger.info("Vobiz telephony client connected via WebSocket (voice bundle)")
                frames = _dtmf_frames(dtmf_digits)
                if caller_speaks_first:
                    frames.append(imports["LLMRunFrame"]())
                if frames:
                    await task.queue_frames(frames)

            @ws_transport.event_handler("on_client_disconnected")
            async def on_client_disconnected(transport, client):
                logger.info("Vobiz telephony client disconnected (voice bundle)")
                await task.cancel()
        else:
            rtvi = imports["RTVIProcessor"](config=imports["RTVIConfig"](config=[]))
            if kb_notifier is not None:
                kb_notifier.bind_rtvi(rtvi)

            rtvi_processors = [ws_transport.input()]
            if ambient_input_processor:
                rtvi_processors.append(ambient_input_processor)
            if silence_hangup_processor:
                rtvi_processors.append(silence_hangup_processor)
            rtvi_processors.extend([
                user_recorder,
                rtvi,
                stt,
            ])
            if kb_inject_processor is not None:
                rtvi_processors.append(kb_inject_processor)
            rtvi_processors.extend([
                context_aggregator.user(),
                llm,
                tts,
            ])
            usage_recorder = create_llm_usage_recorder(
                organization_id=organization_id,
                workspace_id=workspace_id,
                product_section=agent_usage_section,
                resource_id=usage_resource,
                resource_type=usage_type,
            )
            if usage_recorder:
                rtvi_processors.append(usage_recorder)
            rtvi_processors.extend([
                ws_transport.output(),
                bot_recorder,
                context_aggregator.assistant(),
            ])
            pipeline = imports["Pipeline"](rtvi_processors)
            task = imports["PipelineTask"](
                pipeline,
                params=pipeline_task_params,
                observers=[imports["RTVIObserver"](rtvi)],
                **(tracing_task_kwargs or {}),
            )
            if silence_hangup_processor:
                pipeline_task_ref.append(task)

            @rtvi.event_handler("on_client_ready")
            async def on_client_ready(rtvi):
                await rtvi.set_bot_ready()
                frames = _dtmf_frames(dtmf_digits)
                if caller_speaks_first:
                    frames.append(imports["LLMRunFrame"]())
                elif not frames:
                    logger.info("Caller waits for production agent — skipping initial LLM run")
                if frames:
                    await task.queue_frames(frames)

            @ws_transport.event_handler("on_client_connected")
            async def on_client_connected(transport, client):
                logger.info("efficientai client connected via WebSocket (voice bundle)")

            @ws_transport.event_handler("on_client_disconnected")
            async def on_client_disconnected(transport, client):
                logger.info("efficientai Client disconnected (voice bundle)")
                await task.cancel()

        if websocket_client.client_state.name != "CONNECTED":
            raise Exception(f"WebSocket is not in CONNECTED state: {websocket_client.client_state.name}")

        runner = imports["PipelineRunner"](handle_sigint=False)

        try:
            await runner.run(task)
        finally:
            duration_result = time.time() - call_start_time

            try:
                raw_messages = context.messages if hasattr(context, "messages") else []
                conversation_turns = []
                transcript_parts = []
                elapsed = 0.0
                for msg in raw_messages:
                    role = msg.get("role", "")
                    content = msg.get("content", "")
                    if not content or role == "system":
                        continue
                    from app.services.telephony.call_recording_lifecycle import is_bootstrap_user_message

                    if role == "user" and is_bootstrap_user_message(content):
                        continue
                    speaker = "user" if role == "user" else "assistant"
                    turn_duration = max(1.0, len(content.split()) * 0.4)
                    conversation_turns.append({
                        "speaker": speaker,
                        "text": content,
                        "start": round(elapsed, 2),
                        "end": round(elapsed + turn_duration, 2),
                    })
                    transcript_parts.append(f"{speaker}: {content}")
                    elapsed += turn_duration
                transcript_text = "\n".join(transcript_parts) if transcript_parts else None
                logger.info(f"Captured {len(conversation_turns)} conversation turns from live pipeline")
            except Exception as ctx_err:
                logger.warning(f"Failed to extract conversation context: {ctx_err}")
                conversation_turns = []
                transcript_text = None

            await user_recorder.cleanup()
            await bot_recorder.cleanup()

            if telephony_mode and call_short_id:
                trace_turns = (
                    sut_latency_observer.get_turns() if sut_latency_observer else None
                )
                try:
                    from app.workers.celery_app import finalize_telephony_recording_task

                    finalize_telephony_recording_task.delay(
                        call_short_id=call_short_id,
                        user_audio_path=user_audio_path,
                        bot_audio_path=bot_audio_path,
                        call_start_time=call_start_time,
                        organization_id=organization_id,
                        evaluator_id=evaluator_id,
                        result_id=result_id,
                        conversation_turns=conversation_turns,
                        transcript_text=transcript_text,
                        duration=duration_result,
                        call_direction=call_direction,
                        trace_turns=trace_turns,
                    )
                    logger.info(
                        "Queued finalize_telephony_recording for call_short_id={} "
                        "user_audio={} bot_audio={}",
                        call_short_id,
                        user_audio_path,
                        bot_audio_path,
                    )
                except Exception as celery_err:
                    logger.warning(
                        "Celery unavailable for post-call recording finalize ({}); running inline",
                        celery_err,
                    )
                    from app.services.voice_agent.utils.audio_merge import merge_and_upload_audio
                    from app.database import SessionLocal
                    from app.services.telephony.call_recording_lifecycle import (
                        persist_telephony_call_artifacts,
                    )

                    s3_key_result, duration_result = merge_and_upload_audio(
                        user_audio_path=user_audio_path,
                        bot_audio_path=bot_audio_path,
                        call_start_time=call_start_time,
                        organization_id=organization_id,
                        evaluator_id=evaluator_id,
                        result_id=result_id,
                        call_direction=call_direction,
                        user_audio_frames=user_recorder.audio_frames_received,
                        bot_audio_frames=bot_recorder.audio_frames_received,
                    )
                    db = SessionLocal()
                    try:
                        persist_telephony_call_artifacts(
                            db,
                            call_short_id=call_short_id,
                            conversation_turns=conversation_turns,
                            transcript_text=transcript_text,
                            s3_key=s3_key_result,
                            duration=duration_result,
                            trace_turns=trace_turns,
                        )
                    finally:
                        db.close()
            elif user_audio_path and bot_audio_path:
                from app.services.voice_agent.utils.audio_merge import merge_and_upload_audio

                s3_key_result, duration_result = merge_and_upload_audio(
                    user_audio_path=user_audio_path,
                    bot_audio_path=bot_audio_path,
                    call_start_time=call_start_time,
                    organization_id=organization_id,
                    evaluator_id=evaluator_id,
                    result_id=result_id,
                    call_direction=call_direction if telephony_mode else None,
                    user_audio_frames=user_recorder.audio_frames_received,
                    bot_audio_frames=bot_recorder.audio_frames_received,
                )

            if telephony_mode and call_short_id:
                # region agent log
                from app.utils.debug_agent_log import agent_debug_log

                agent_debug_log(
                    "voice_bundle.py:finally",
                    "voice bundle cleanup complete",
                    {
                        "call_short_id": call_short_id,
                        "conversation_turns_count": len(conversation_turns),
                        "s3_key_set": bool(s3_key_result),
                        "aligned_recorders": True,
                    },
                    "H4",
                )
                # endregion
                
    except Exception as e:
        logger.error(f"Error in run_voice_bundle_fastapi: {e}", exc_info=True)
        return {
            "s3_key": s3_key_result,
            "duration": duration_result,
            "agent_id": agent_id,
            "persona_id": persona_id,
            "scenario_id": scenario_id,
            "transcription": transcript_text,
            "speaker_segments": conversation_turns if conversation_turns else None,
            "error": str(e),
        }

    metadata = {
        "s3_key": s3_key_result,
        "duration": duration_result,
        "agent_id": agent_id,
        "persona_id": persona_id,
        "scenario_id": scenario_id,
        "transcription": transcript_text,
        "speaker_segments": conversation_turns if conversation_turns else None,
        "knowledge_base_tools_enabled": bool(use_kb_tools),
    }
    if kb_tool_calls_log:
        metadata["knowledge_base_tool_calls"] = kb_tool_calls_log
    if not s3_key_result and not transcript_text:
        metadata["error"] = "No audio file was uploaded and no transcript captured"
    return metadata


if __name__ == "__main__":
    from efficientai.runner.run import main

    main()