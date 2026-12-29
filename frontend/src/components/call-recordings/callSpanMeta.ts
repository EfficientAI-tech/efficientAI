import {
  parseUnixNano,
  spanHasError,
  type OtelSpanLike,
} from './traceUtils'

export type ComponentKind = 'stt' | 'llm' | 'tts' | 's2s'
export type SpanStageKind = ComponentKind | 'tool' | 'retrieval' | null

export interface ComponentMeta {
  model?: string | null
  provider?: string | null
}

export const SPAN_STAGE_LABELS: Record<NonNullable<SpanStageKind>, string> = {
  stt: 'STT',
  llm: 'LLM',
  tts: 'TTS',
  s2s: 'S2S',
  tool: 'Tool',
  retrieval: 'Retrieval',
}

export const SPAN_STAGE_FILTERS: Array<{ id: string; label: string }> = [
  { id: 'stt', label: 'STT' },
  { id: 'llm', label: 'LLM' },
  { id: 'tts', label: 'TTS' },
  { id: 's2s', label: 'S2S' },
  { id: 'tool', label: 'Tool' },
  { id: 'retrieval', label: 'Retrieval' },
  { id: 'other', label: 'Other' },
]

export const SPAN_STAGE_STYLES: Record<string, string> = {
  stt: 'bg-sky-50 text-sky-700 border-sky-200',
  llm: 'bg-violet-50 text-violet-700 border-violet-200',
  tts: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  s2s: 'bg-cyan-50 text-cyan-800 border-cyan-200',
  tool: 'bg-amber-50 text-amber-800 border-amber-200',
  retrieval: 'bg-indigo-50 text-indigo-700 border-indigo-200',
  other: 'bg-gray-50 text-gray-700 border-gray-200',
}

const INPUT_KEYS = [
  'input',
  'gen_ai.input.messages',
  'gen_ai.prompt',
  'llm.input',
  'transcript',
]

const OUTPUT_KEYS = [
  'output',
  'text_output',
  'gen_ai.output.messages',
  'gen_ai.completion',
  'llm.output',
  'text',
]

export function shortModel(raw: unknown): string | null {
  if (raw == null) return null
  const text = String(raw).trim()
  if (!text) return null
  if (text.includes('/models/')) return text.split('/models/')[1]?.split('/')[0] ?? text
  if (text.includes('/')) return text.split('/').pop() ?? text
  return text
}

export function attrStr(attrs: Record<string, unknown> | undefined, key: string): string | null {
  const val = attrs?.[key]
  if (val == null) return null
  return String(val)
}

export function spanKind(span: OtelSpanLike): SpanStageKind {
  const op = attrStr(span.attributes, 'gen_ai.operation.name')?.toLowerCase()
  const name = span.name.toLowerCase()
  if (op === 's2s' || name === 's2s') return 's2s'
  if (op === 'stt' || name === 'stt') return 'stt'
  if (op === 'tts' || name === 'tts') return 'tts'
  if (op === 'tool' || name === 'tool' || name.startsWith('execute_tool')) return 'tool'
  if (op === 'retrieval' || name === 'retrieval') return 'retrieval'
  if (op === 'chat' || op === 'llm' || op === 'llm_response' || name === 'llm' || name === 'llm_response') {
    return 'llm'
  }
  return null
}

export function spanStageId(span: OtelSpanLike): string {
  return spanKind(span) ?? 'other'
}

export function spanStageLabel(span: OtelSpanLike): string {
  const kind = spanKind(span)
  return kind ? SPAN_STAGE_LABELS[kind] : 'Other'
}

export function metaFromSpan(span: OtelSpanLike): ComponentMeta {
  const attrs = span.attributes ?? {}
  const kind = spanKind(span)
  const model =
    shortModel(attrs['gen_ai.request.model']) ??
    shortModel(attrs['param.model']) ??
    (kind === 'tts' || kind === 'stt' ? shortModel(attrs['settings.model']) : null)
  const provider = attrStr(attrs, 'gen_ai.provider.name') ?? attrStr(attrs, 'gen_ai.system')
  return { model, provider: provider?.toLowerCase() ?? null }
}

export function spanDurationMs(span: OtelSpanLike): number | null {
  const start = parseUnixNano(span.start_time_unix_nano)
  const end = parseUnixNano(span.end_time_unix_nano)
  if (start == null || end == null) return null
  return Number((end - start) / 1_000_000n)
}

export function spanStatusLabel(span: OtelSpanLike): string {
  if (spanHasError(span)) return 'ERROR'
  const status = attrStr(span.attributes, 'otel.status_code') ?? attrStr(span.attributes, 'status')
  if (!status) return 'OK'
  return status.toUpperCase()
}

export function spanErrorText(span: OtelSpanLike): string | null {
  if (!spanHasError(span)) return null
  const attrs = span.attributes ?? {}
  const message =
    attrStr(attrs, 'exception.message') ??
    attrStr(attrs, 'error.message') ??
    attrStr(attrs, 'otel.status_description')
  if (message) return message
  for (const event of span.events ?? []) {
    const eventMessage = attrStr(event.attributes, 'exception.message') ?? attrStr(event.attributes, 'message')
    if (eventMessage) return eventMessage
  }
  return 'Error'
}

export function resolveTurnNumber(span: OtelSpanLike, byId: Map<string, OtelSpanLike>): number | null {
  const display = span.attributes?.['efficientai.display_turn_number']
  if (display != null) {
    const n = Number(display)
    if (!Number.isNaN(n)) return n
  }
  const visited = new Set<string>()
  let current: OtelSpanLike | undefined = span
  while (current) {
    const raw = current.attributes?.['turn.number']
    if (raw != null) {
      const n = Number(raw)
      if (!Number.isNaN(n)) return n
    }
    const spanId = current.span_id
    if (spanId) {
      if (visited.has(spanId)) break
      visited.add(spanId)
    }
    const parentId = current.parent_span_id
    if (!parentId) break
    current = byId.get(parentId)
  }
  return null
}

function firstAttr(attrs: Record<string, unknown>, keys: string[]): unknown {
  for (const key of keys) {
    const value = attrs[key]
    if (value == null || value === '') continue
    return value
  }
  return undefined
}

export function spanInputValue(span: OtelSpanLike): unknown {
  return firstAttr(span.attributes ?? {}, INPUT_KEYS)
}

export function spanOutputValue(span: OtelSpanLike): unknown {
  return firstAttr(span.attributes ?? {}, OUTPUT_KEYS)
}

export function prettySpanValue(value: unknown): string {
  if (value == null) return ''
  if (typeof value === 'string') {
    const trimmed = value.trim()
    if ((trimmed.startsWith('{') && trimmed.endsWith('}')) || (trimmed.startsWith('[') && trimmed.endsWith(']'))) {
      try {
        return JSON.stringify(JSON.parse(trimmed), null, 2)
      } catch {
        return value
      }
    }
    return value
  }
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}
