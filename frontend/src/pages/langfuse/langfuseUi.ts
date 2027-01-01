export type LangfuseSpan = {
  span_id: string
  parent_span_id?: string | null
  name?: string
  kind?: string | null
  start_time_unix_nano?: number
  end_time_unix_nano?: number
  attributes?: Record<string, unknown>
  status?: { code?: string; message?: string | null }
}

export type LangfuseTranscriptTurn = {
  role: 'user' | 'agent' | 'tool' | string
  text: string
  offset_ms?: number | null
  span_id?: string | null
  tool_name?: string | null
}

export type LangfuseCostObservation = {
  span_id: string
  name?: string | null
  type?: string | null
  model?: string | null
  cost?: number | null
}

export type LangfuseTraceCost = {
  total?: number | null
  input_tokens?: number | null
  output_tokens?: number | null
  by_model?: Record<string, number>
  by_type?: Record<string, number>
  observations?: LangfuseCostObservation[]
}

export type LangfuseTraceUsage = {
  input_tokens?: number | null
  output_tokens?: number | null
}

export type LangfuseTraceDetail = {
  id: string
  external_trace_id?: string | null
  import_job_id?: string | null
  name?: string | null
  environment?: string | null
  started_at?: string | null
  ended_at?: string | null
  duration_ms?: number | null
  span_count?: number
  status?: string
  user_id?: string | null
  session_id?: string | null
  tags?: string[]
  models?: string[]
  total_cost?: number | null
  cost?: LangfuseTraceCost | null
  usage?: LangfuseTraceUsage | null
  transcript?: LangfuseTranscriptTurn[]
  spans?: LangfuseSpan[]
  latest_evaluation?: {
    status?: string
    metric_scores?: Record<string, { value?: unknown; metric_name?: string; rationale?: string }>
    error_message?: string | null
  } | null
}

export type LangfuseTraceListItem = {
  id: string
  external_trace_id?: string | null
  import_job_id?: string | null
  name?: string | null
  environment?: string | null
  started_at?: string | null
  ended_at?: string | null
  duration_ms?: number | null
  span_count?: number
  status?: string
  user_id?: string | null
  session_id?: string | null
  tags?: string[]
  models?: string[]
  input_preview?: unknown
  output_preview?: unknown
  latest_evaluation?: {
    status?: string
    pass_count?: number
    fail_count?: number
    scored_count?: number
    metric_scores?: Record<string, unknown>
  } | null
}

export type ObservationNode = LangfuseSpan & { children: ObservationNode[]; depth: number }

export type ChatMessage = {
  role: string
  content: string
}

export const OBSERVATION_TYPES = [
  'AGENT',
  'CHAIN',
  'SPAN',
  'GENERATION',
  'TOOL',
  'RETRIEVER',
  'EVENT',
  'GUARDRAIL',
  'EVALUATOR',
  'EMBEDDING',
] as const

export const TYPE_STYLES: Record<string, string> = {
  GENERATION: 'bg-violet-50 text-violet-700 border-violet-200',
  SPAN: 'bg-sky-50 text-sky-700 border-sky-200',
  EVENT: 'bg-gray-50 text-gray-700 border-gray-200',
  TOOL: 'bg-amber-50 text-amber-800 border-amber-200',
  AGENT: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  RETRIEVER: 'bg-indigo-50 text-indigo-700 border-indigo-200',
  CHAIN: 'bg-cyan-50 text-cyan-800 border-cyan-200',
  GUARDRAIL: 'bg-rose-50 text-rose-700 border-rose-200',
  EVALUATOR: 'bg-fuchsia-50 text-fuchsia-700 border-fuchsia-200',
  EMBEDDING: 'bg-lime-50 text-lime-800 border-lime-200',
}

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null
}

export function parseMaybeJson(value: unknown): unknown {
  if (typeof value !== 'string') return value
  const trimmed = value.trim()
  if (!trimmed) return value
  if (!(trimmed.startsWith('{') || trimmed.startsWith('[') || trimmed.startsWith('"'))) {
    return value
  }
  try {
    return JSON.parse(trimmed)
  } catch {
    return value
  }
}

export function observationType(span: LangfuseSpan): string {
  const attrs = span.attributes || {}
  return String(attrs['langfuse.observation_type'] || span.kind || 'SPAN').toUpperCase()
}

export function observationModel(span: LangfuseSpan): string | null {
  const attrs = span.attributes || {}
  const metadata = asRecord(attrs['langfuse.metadata'])
  const model =
    attrs['gen_ai.request.model'] ||
    attrs['langfuse.observation.model.name'] ||
    metadata?.['attributes.langfuse.observation.model.name']
  return model ? String(model) : null
}

export function observationUsage(span: LangfuseSpan): Record<string, unknown> | null {
  const attrs = span.attributes || {}
  const metadata = asRecord(attrs['langfuse.metadata'])
  const usage =
    asRecord(attrs['gen_ai.usage']) ||
    asRecord(parseMaybeJson(attrs['langfuse.observation.usage_details'])) ||
    asRecord(metadata?.['attributes.langfuse.observation.usage_details'])
  if (usage) return usage
  const input = attrs['gen_ai.usage.input_tokens']
  const output = attrs['gen_ai.usage.output_tokens']
  if (input == null && output == null) return null
  return { input, output }
}

export function observationCostAmount(span: LangfuseSpan): number | null {
  const attrs = span.attributes || {}
  const metadata = asRecord(attrs['langfuse.metadata'])
  const cost =
    asRecord(attrs['langfuse.cost']) ||
    asRecord(parseMaybeJson(attrs['langfuse.observation.cost_details'])) ||
    asRecord(metadata?.['attributes.langfuse.observation.cost_details'])
  const total = cost?.total ?? attrs['langfuse.total_cost']
  if (total == null || total === '') return null
  const amount = Number(total)
  return Number.isNaN(amount) ? null : amount
}

export function formatLangfuseCost(amount: number | null | undefined): string {
  if (amount == null || Number.isNaN(amount)) return '—'
  return `$${amount.toFixed(amount < 0.01 ? 5 : 4)}`
}

export function observationCost(span: LangfuseSpan): string | null {
  const amount = observationCostAmount(span)
  if (amount == null) return null
  return formatLangfuseCost(amount)
}

function descendantIds(spanId: string, children: Map<string, string[]>): Set<string> {
  const found = new Set<string>()
  const stack = [...(children.get(spanId) || [])]
  while (stack.length) {
    const current = stack.pop() as string
    if (found.has(current)) continue
    found.add(current)
    stack.push(...(children.get(current) || []))
  }
  return found
}

export function aggregateTraceCost(spans: LangfuseSpan[]): LangfuseTraceCost {
  const byId = new Map(spans.map((span) => [span.span_id, span]))
  const children = new Map<string, string[]>()
  for (const span of spans) {
    if (!span.parent_span_id || !byId.has(span.parent_span_id)) continue
    const list = children.get(span.parent_span_id) || []
    list.push(span.span_id)
    children.set(span.parent_span_id, list)
  }
  const valued = spans.filter((span) => observationCostAmount(span) != null)
  const counted = valued.filter((span) => {
    const descendants = descendantIds(span.span_id, children)
    return !valued.some((other) => descendants.has(other.span_id))
  })
  const byModel: Record<string, number> = {}
  const byType: Record<string, number> = {}
  const observations: LangfuseCostObservation[] = []
  let total = 0
  let inputTokens = 0
  let outputTokens = 0
  for (const span of counted) {
    const amount = observationCostAmount(span) || 0
    total += amount
    const model = observationModel(span) || 'Unknown'
    const type = observationType(span)
    byModel[model] = (byModel[model] || 0) + amount
    byType[type] = (byType[type] || 0) + amount
    observations.push({
      span_id: span.span_id,
      name: span.name,
      type,
      model: observationModel(span),
      cost: amount,
    })
  }
  observations.sort((a, b) => (b.cost || 0) - (a.cost || 0))
  for (const span of spans) {
    const usage = observationUsage(span)
    if (!usage) continue
    inputTokens += Number(usage.input ?? usage.input_tokens ?? 0) || 0
    outputTokens += Number(usage.output ?? usage.output_tokens ?? 0) || 0
  }
  return {
    total: counted.length ? total : null,
    input_tokens: inputTokens,
    output_tokens: outputTokens,
    by_model: byModel,
    by_type: byType,
    observations,
  }
}

export function resolveTraceCost(trace: LangfuseTraceDetail | undefined): LangfuseTraceCost {
  if (trace?.cost && (trace.cost.total != null || (trace.cost.observations || []).length > 0)) {
    return {
      ...trace.cost,
      input_tokens: trace.cost.input_tokens ?? trace.usage?.input_tokens ?? 0,
      output_tokens: trace.cost.output_tokens ?? trace.usage?.output_tokens ?? 0,
    }
  }
  return aggregateTraceCost(trace?.spans || [])
}

export function spanDurationMs(span: LangfuseSpan): number | null {
  const start = span.start_time_unix_nano
  const end = span.end_time_unix_nano
  if (!start || !end || end < start) return null
  return (end - start) / 1_000_000
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms == null) return '—'
  if (ms < 1000) return `${Math.round(ms)} ms`
  return `${(ms / 1000).toFixed(2)} s`
}

export function formatWhen(iso?: string | null): string {
  if (!iso) return '—'
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleString()
}

export function previewText(value: unknown, max = 88): string {
  const parsed = parseMaybeJson(value)
  if (parsed == null || parsed === '') return '—'
  if (typeof parsed === 'string') {
    return parsed.length > max ? `${parsed.slice(0, max)}…` : parsed
  }
  const messages = extractChatMessages(parsed)
  if (messages?.length) {
    const last = messages[messages.length - 1]
    const text = `${last.role}: ${last.content}`
    return text.length > max ? `${text.slice(0, max)}…` : text
  }
  try {
    const text = JSON.stringify(parsed)
    return text.length > max ? `${text.slice(0, max)}…` : text
  } catch {
    return String(parsed)
  }
}

export function extractChatMessages(value: unknown): ChatMessage[] | null {
  const parsed = parseMaybeJson(value)
  const record = asRecord(parsed)
  const list = Array.isArray(parsed)
    ? parsed
    : record?.messages && Array.isArray(record.messages)
      ? (record.messages as unknown[])
      : record && (record.role != null || record.speaker != null) && (record.content != null || record.text != null || record.message != null)
        ? [record]
        : null
  if (!list || list.length === 0) return null
  const messages: ChatMessage[] = []
  for (const item of list) {
    const row = asRecord(item)
    if (!row) return null
    const role = row.role ?? row.speaker
    const content = row.content ?? row.text ?? row.message
    if (role == null || content == null) return null
    messages.push({
      role: String(role),
      content: typeof content === 'string' ? content : prettyValue(content),
    })
  }
  return messages
}

export function buildObservationTree(spans: LangfuseSpan[]): ObservationNode[] {
  const nodes = new Map<string, ObservationNode>()
  for (const span of spans) {
    nodes.set(span.span_id, { ...span, children: [], depth: 0 })
  }
  const roots: ObservationNode[] = []
  for (const node of nodes.values()) {
    const parentId = node.parent_span_id
    if (parentId && nodes.has(parentId)) {
      nodes.get(parentId)!.children.push(node)
    } else {
      roots.push(node)
    }
  }
  const assignDepth = (node: ObservationNode, depth: number) => {
    node.depth = depth
    node.children.sort(
      (a, b) => (a.start_time_unix_nano || 0) - (b.start_time_unix_nano || 0),
    )
    node.children.forEach((child) => assignDepth(child, depth + 1))
  }
  roots.sort((a, b) => (a.start_time_unix_nano || 0) - (b.start_time_unix_nano || 0))
  roots.forEach((root) => assignDepth(root, 0))
  return roots
}

export function flattenObservationTree(nodes: ObservationNode[]): ObservationNode[] {
  const rows: ObservationNode[] = []
  const walk = (node: ObservationNode) => {
    rows.push(node)
    node.children.forEach(walk)
  }
  nodes.forEach(walk)
  return rows
}

export function flattenObservationTreeVisible(
  nodes: ObservationNode[],
  collapsedIds: Set<string>,
): ObservationNode[] {
  const rows: ObservationNode[] = []
  const walk = (node: ObservationNode) => {
    rows.push(node)
    if (collapsedIds.has(node.span_id)) return
    node.children.forEach(walk)
  }
  nodes.forEach(walk)
  return rows
}

export function observationError(span: LangfuseSpan): string | null {
  const code = String(span.status?.code || '').toUpperCase()
  const message = span.status?.message ? String(span.status.message) : ''
  if (code === 'ERROR' || code === 'STATUS_CODE_ERROR') {
    return message || 'Error'
  }
  if (message && code && code !== 'OK' && code !== 'UNSET' && code !== 'STATUS_CODE_OK') {
    return message
  }
  return null
}

export function prettyValue(value: unknown): string {
  const parsed = parseMaybeJson(value)
  if (parsed == null) return ''
  if (typeof parsed === 'string') return parsed
  try {
    return JSON.stringify(parsed, null, 2)
  } catch {
    return String(parsed)
  }
}

export function traceTimeBounds(spans: LangfuseSpan[]): { start: number; end: number } | null {
  const starts = spans.map((span) => span.start_time_unix_nano || 0).filter(Boolean)
  const ends = spans.map((span) => span.end_time_unix_nano || 0).filter(Boolean)
  if (!starts.length || !ends.length) return null
  return { start: Math.min(...starts), end: Math.max(...ends) }
}
