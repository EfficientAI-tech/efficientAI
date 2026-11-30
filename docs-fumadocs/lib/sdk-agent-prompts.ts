export type SdkAgentPromptId =
  | 'sdk-setup'
  | 'pipecat'
  | 'livekit'
  | 'custom-tracing'
  | 'simulation-trace';

export const SDK_AGENT_PROMPTS: Record<
  SdkAgentPromptId,
  { title: string; description: string; prompt: string }
> = {
  'sdk-setup': {
    title: 'Install and configure the SDK',
    description: 'Use when the repo has no EfficientAI SDK yet.',
    prompt: `Set up the EfficientAI Python SDK in this project for call observability.

1. Add the dependency: pip install "efficientai-sdk[otel]" (or the equivalent in this project's package manager).
2. Add a .env.example with:
   - EFFICIENTAI_BASE_URL (EfficientAI deployment URL, no trailing path)
   - EFFICIENTAI_API_KEY
   - EFFICIENTAI_WORKSPACE_ID
3. Load env from .env on startup without overwriting variables already set in the shell.
4. Add a one-line connectivity check using EfficientAI().verify() or AsyncEfficientAI().verify() where the agent starts.
5. Detect which voice stack this repo uses (Pipecat, LiveKit Agents, custom WebSocket, HTTP chat) and wire tracing using the matching guide:
   - Pipecat: https://docs.efficientai.cloud/docs/sdk/pipecat/
   - LiveKit: https://docs.efficientai.cloud/docs/sdk/livekit/
   - Custom: https://docs.efficientai.cloud/docs/sdk/tracing/

Do not commit real API keys. When done, list files you changed and which env vars I must fill in.`,
  },
  pipecat: {
    title: 'Pipecat voice agent',
    description: 'Wire EfficientAI into an existing Pipecat bot.py or pipeline runner.',
    prompt: `Integrate EfficientAI observability into my existing Pipecat voice agent in this repo.

Requirements:
1. Install: pip install "efficientai-sdk[otel]" (keep my existing pipecat-ai dependencies).
2. Read EFFICIENTAI_BASE_URL, EFFICIENTAI_API_KEY, and EFFICIENTAI_WORKSPACE_ID from .env.
3. Do not replace my pipeline, STT, LLM, or TTS services—only add tracing around each call.
4. Create one AsyncEfficientAI at process startup (module level or app factory).
5. Per call: async with efficientai.trace.session(...), then PipelineTask(pipeline, **task_kwargs(call)) and PipelineRunner().run(task). Use resolve_trace_transport(runner_args, transport). If the repo uses PipelineWorker instead of PipelineTask, pass **task_kwargs(call) there instead.
6. If EfficientAI test simulations connect to this bot, correlate traces using efficientai.trace.from_request(headers) or from_handshake(message)—see https://docs.efficientai.cloud/docs/sdk/simulations/

Full guide: https://docs.efficientai.cloud/docs/sdk/pipecat/

After editing, summarize files changed and how I can confirm traces under Observability → Calls.`,
  },
  livekit: {
    title: 'LiveKit Agents',
    description: 'trace_session per LiveKit job with metadata handshake support.',
    prompt: `Integrate EfficientAI call tracing into my LiveKit Agents Python worker in this repo.

Requirements:
1. pip install "efficientai-sdk[otel]" and set EFFICIENTAI_BASE_URL, EFFICIENTAI_API_KEY, EFFICIENTAI_WORKSPACE_ID in .env.
2. One AsyncEfficientAI per worker process (module level after load_dotenv).
3. Wrap each job: async with livekit.trace_session(efficientai, ctx) as call before session.start(room=..., agent=...).
4. trace_session reads job metadata handshakes automatically; pass instrument=False only if trace.instrument() already ran at startup.
5. Do not replace my agent or LiveKit session setup—only env, client init, and the trace_session wrapper.

Guide: https://docs.efficientai.cloud/docs/sdk/livekit/

List files changed and how to confirm the call under Observability → Calls.`,
  },
  'custom-tracing': {
    title: 'Custom voice or chat agent',
    description: 'Manual STT / LLM / TTS or chat turns when the framework has no helper.',
    prompt: `Add EfficientAI tracing to my custom voice or chat agent in this repo using efficientai-sdk.

1. pip install "efficientai-sdk[otel]" and configure EFFICIENTAI_BASE_URL, EFFICIENTAI_API_KEY, EFFICIENTAI_WORKSPACE_ID.
2. Use AsyncEfficientAI unless this codebase is strictly synchronous.
3. Wrap each conversation:
   async with efficientai.trace.session(transport="websocket", channel="chat") as call:
       # voice: omit channel or set transport appropriately
       with call.turn():
           with call.stt(...) as stt: stt.set_transcript(user_text)
           with call.llm(...) as llm: llm.set_output(reply).set_ttfb(ttfb_seconds)
           with call.tts(...) as tts: tts.set_text(reply)
   For chat, use channel="chat", call.user_message(), and call.llm() instead of stt/tts where appropriate.
4. If OpenTelemetry is already configured, call efficientai.trace.instrument() once at startup.
5. Reference example: sdks/python/examples/custom_agent_tracing.py in the EfficientAI GitHub repo.
6. Docs: https://docs.efficientai.cloud/docs/sdk/tracing/

Preserve my business logic; only instrument turns. Explain where Call IDs will appear in the UI.`,
  },
  'simulation-trace': {
    title: 'Link traces to an EfficientAI simulation',
    description: 'When EfficientAI runs a test call and sends a Call ID to the agent.',
    prompt: `When EfficientAI runs a simulation against this agent, attach OTLP traces to the same Call ID shown in Results.

1. Ensure efficientai-sdk[otel] is installed and env vars are set (see https://docs.efficientai.cloud/docs/sdk/).
2. Replace bare trace.session() opens with the correct correlation helper for this transport:
   - HTTP: efficientai.trace.from_request(request.headers, channel="chat" if chat)
   - WebSocket: from_request(ws_headers) or from_handshake(first_json_message)
   - Phone / SIP: EfficientAI().trace.from_sip_headers(sip_headers)
3. Record the call the same way as production tracing (stt/llm/tts or chat turns) inside the correlated session.
4. Do not start a new random Call ID when headers or handshake already contain one.

Guide: https://docs.efficientai.cloud/docs/sdk/simulations/

Identify where this codebase accepts inbound connections and apply the matching helper there only.`,
  },
};