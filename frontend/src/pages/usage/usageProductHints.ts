/** Product areas shown separately from call-import drill-down. */
export const CALL_IMPORT_PRODUCT_SECTIONS = new Set([
  'call_imports',
  'call_import_evaluations',
])

/** Short table headline per product section (workspace composite rows). */
export const PRODUCT_SECTION_HEADLINES: Record<string, string> = {
  voice_playground: 'Voice playground',
  playground: 'Playground',
  chat: 'Chat',
  telephony: 'Telephony',
  evaluators: 'Evaluators',
  metrics: 'Metrics',
  judge_alignment: 'Judge alignment',
  prompt_optimization: 'Prompt optimization',
  personas: 'Personas',
  agents: 'Agents',
  prompt_partials: 'Prompt partials',
  conversation_evaluations: 'Conversation evaluations',
  test_agent: 'Test agent',
  red_team: 'Red team',
  call_import_evaluations: 'Call import evaluations',
  call_imports: 'Call imports',
  trace_evaluations: 'Traces evaluation',
  langfuse_trace_evaluations: 'Traces evaluation',
  live_trace_evaluations: 'Traces evaluation',
  other: 'Other',
}

export const CALL_IMPORT_BATCH_HEADLINE = 'Call import batch'

export const PRODUCT_SECTION_HINTS: Record<string, string> = {
  voice_playground: 'Voice agent playground — LLM, STT, and TTS',
  playground: 'Text playground and experiments',
  chat: 'Chat conversations',
  telephony: 'Telephony and live calls',
  evaluators: 'Evaluator definitions and runs',
  metrics: 'Metrics and scoring',
  judge_alignment: 'Judge alignment workflows',
  prompt_optimization: 'Prompt optimization jobs',
  personas: 'Persona generation',
  agents: 'Agent configuration',
  prompt_partials: 'Prompt partials',
  conversation_evaluations: 'Conversation evaluations',
  test_agent: 'Test agent sessions',
  red_team: 'Red team runs',
  trace_evaluations: 'Traces evaluation — Langfuse traces and live traces',
  langfuse_trace_evaluations: 'Traces evaluation — Langfuse traces',
  live_trace_evaluations: 'Traces evaluation — live traces',
  other: 'Other product usage',
}

export const TRACE_EVAL_PRODUCT_SECTIONS = new Set([
  'trace_evaluations',
  'langfuse_trace_evaluations',
  'live_trace_evaluations',
])

export const TRACE_EVAL_CHILD_LABELS: Record<string, string> = {
  langfuse_trace_evaluations: 'Langfuse traces',
  live_trace_evaluations: 'Live traces',
}

export const CALL_IMPORT_HINT =
  'Call import batch — CSV upload or manual audio recordings'

/** Prefix for product-area rows in the Source filter (not a resource UUID). */
export const USAGE_SECTION_SOURCE_PREFIX = 'section:'
