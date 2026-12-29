import { parseUnixNano, type OtelSpanLike } from './traceUtils'

export type CallSpanNode = OtelSpanLike & { children: CallSpanNode[]; depth: number }

export type CallSpanTimeBounds = { start: bigint; end: bigint }

function spanStartNs(span: OtelSpanLike): bigint {
  return parseUnixNano(span.start_time_unix_nano) ?? 0n
}

function compareSpanStart(a: OtelSpanLike, b: OtelSpanLike): number {
  const startA = spanStartNs(a)
  const startB = spanStartNs(b)
  if (startA === startB) return a.span_id.localeCompare(b.span_id)
  return startA < startB ? -1 : 1
}

export function buildCallSpanTree(spans: OtelSpanLike[]): CallSpanNode[] {
  const nodes = new Map<string, CallSpanNode>()
  for (const span of spans) {
    nodes.set(span.span_id, { ...span, children: [], depth: 0 })
  }
  const roots: CallSpanNode[] = []
  for (const node of nodes.values()) {
    const parentId = node.parent_span_id
    if (parentId && nodes.has(parentId) && parentId !== node.span_id) {
      nodes.get(parentId)!.children.push(node)
    } else {
      roots.push(node)
    }
  }
  const assignDepth = (node: CallSpanNode, depth: number) => {
    node.depth = depth
    node.children.sort(compareSpanStart)
    node.children.forEach((child) => assignDepth(child, depth + 1))
  }
  roots.sort(compareSpanStart)
  roots.forEach((root) => assignDepth(root, 0))
  return roots
}

export function flattenCallSpanTree(nodes: CallSpanNode[]): CallSpanNode[] {
  const rows: CallSpanNode[] = []
  const walk = (node: CallSpanNode) => {
    rows.push(node)
    node.children.forEach(walk)
  }
  nodes.forEach(walk)
  return rows
}

export function flattenCallSpanTreeVisible(
  nodes: CallSpanNode[],
  collapsedIds: Set<string>,
): CallSpanNode[] {
  const rows: CallSpanNode[] = []
  const walk = (node: CallSpanNode) => {
    rows.push(node)
    if (collapsedIds.has(node.span_id)) return
    node.children.forEach(walk)
  }
  nodes.forEach(walk)
  return rows
}

export function collectCallSpanParentIds(nodes: CallSpanNode[]): string[] {
  const ids: string[] = []
  const walk = (node: CallSpanNode) => {
    if (node.children.length > 0) ids.push(node.span_id)
    node.children.forEach(walk)
  }
  nodes.forEach(walk)
  return ids
}

export function callSpanTimeBounds(spans: OtelSpanLike[]): CallSpanTimeBounds | null {
  let start: bigint | null = null
  let end: bigint | null = null
  for (const span of spans) {
    const spanStart = parseUnixNano(span.start_time_unix_nano)
    const spanEnd = parseUnixNano(span.end_time_unix_nano) ?? spanStart
    if (spanStart != null && (start == null || spanStart < start)) start = spanStart
    if (spanEnd != null && (end == null || spanEnd > end)) end = spanEnd
  }
  if (start == null || end == null) return null
  return { start, end }
}

export function callSpanBarStyle(
  span: OtelSpanLike,
  bounds: CallSpanTimeBounds | null,
): { left: number; width: number } {
  if (!bounds || bounds.end <= bounds.start) return { left: 0, width: 100 }
  const start = parseUnixNano(span.start_time_unix_nano) ?? bounds.start
  const end = parseUnixNano(span.end_time_unix_nano) ?? start
  const range = bounds.end - bounds.start
  const left = Number(((start - bounds.start) * 10000n) / range) / 100
  const width = Math.max(2, Number(((end - start) * 10000n) / range) / 100)
  return {
    left: Math.max(0, Math.min(100, left)),
    width: Math.max(2, Math.min(100 - Math.max(0, left), width)),
  }
}
