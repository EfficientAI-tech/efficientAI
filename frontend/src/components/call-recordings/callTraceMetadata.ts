import type { OtelSpanLike } from './traceUtils'

export type CallTraceMetadata = {
  id?: string
  call_short_id?: string | null
  environment?: string | null
  transport?: string | null
  tier?: string | null
  status?: string | null
  agent_id?: string | null
  evaluator_result_id?: string | null
  persona_id?: string | null
  scenario_id?: string | null
  evaluator_id?: string | null
  provider_platform?: string | null
  call_recording_id?: string | null
  started_at?: string | null
  ended_at?: string | null
  turn_count?: number | null
  span_count?: number | null
  spans_storage?: string | null
  failure_flags?: unknown
  otel_trace_ids?: string[] | null
  pipeline_models?: Record<string, { model?: string | null; provider?: string | null }> | null
}

const SESSION_ATTR_KEYS = [
  'efficientai.call_short_id',
  'efficientai.workspace_id',
  'efficientai.environment',
  'efficientai.agent_id',
  'efficientai.evaluator_result_id',
  'efficientai.run_id',
  'efficientai.transport',
  'efficientai.channel',
  'efficientai.session_end',
  'efficientai.otel_trace_id',
]

export function rootCallSpan(spans: OtelSpanLike[]): OtelSpanLike | undefined {
  if (!spans.length) return undefined
  const conversation = spans.find((span) => span.name.toLowerCase() === 'conversation')
  if (conversation) return conversation
  const ids = new Set(spans.map((span) => span.span_id))
  return spans.find((span) => !span.parent_span_id || !ids.has(span.parent_span_id)) || spans[0]
}

export function collectSessionAttributes(spans: OtelSpanLike[]): Array<[string, unknown]> {
  const found = new Map<string, unknown>()
  for (const span of spans) {
    const attrs = span.attributes ?? {}
    for (const key of SESSION_ATTR_KEYS) {
      if (found.has(key)) continue
      const value = attrs[key]
      if (value == null || value === '') continue
      found.set(key, value)
    }
  }
  return SESSION_ATTR_KEYS.filter((key) => found.has(key)).map((key) => [key, found.get(key)])
}

export function leftoverRootAttributes(span: OtelSpanLike | undefined): Array<[string, unknown]> {
  if (!span?.attributes) return []
  return Object.entries(span.attributes).filter(([key, value]) => {
    if (value == null || value === '') return false
    if (SESSION_ATTR_KEYS.includes(key)) return false
    if (key === 'efficientai.display_turn_number') return false
    return true
  })
}

export function formatMetadataValue(value: unknown): string {
  if (value == null || value === '') return '—'
  if (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean') {
    return String(value)
  }
  try {
    return JSON.stringify(value)
  } catch {
    return String(value)
  }
}

export function failureFlagList(raw: unknown): string[] {
  if (Array.isArray(raw)) return raw.map(String).filter(Boolean)
  if (raw && typeof raw === 'object') {
    return Object.entries(raw as Record<string, unknown>)
      .filter(([, value]) => Boolean(value))
      .map(([key]) => key)
  }
  return []
}

export function pipelineModelRows(
  models: CallTraceMetadata['pipeline_models'],
): Array<{ stage: string; model: string | null; provider: string | null }> {
  if (!models) return []
  return Object.entries(models)
    .map(([stage, meta]) => ({
      stage,
      model: meta?.model ?? null,
      provider: meta?.provider ?? null,
    }))
    .filter((row) => row.model || row.provider)
}
