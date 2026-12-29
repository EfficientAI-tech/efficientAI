import { useEffect, useMemo, useState } from 'react'
import { ChevronDown, ChevronRight, ChevronsDownUp, ChevronsUpDown } from 'lucide-react'
import TableListPagination from '../TableListPagination'
import {
  SPAN_STAGE_FILTERS,
  SPAN_STAGE_STYLES,
  metaFromSpan,
  prettySpanValue,
  resolveTurnNumber,
  spanDurationMs,
  spanErrorText,
  spanInputValue,
  spanOutputValue,
  spanStageId,
  spanStageLabel,
  spanStatusLabel,
} from './callSpanMeta'
import {
  buildCallSpanTree,
  callSpanBarStyle,
  callSpanTimeBounds,
  collectCallSpanParentIds,
  flattenCallSpanTree,
  flattenCallSpanTreeVisible,
  type CallSpanNode,
} from './callSpanTree'
import { formatMs, spanHasError, type OtelSpanLike } from './traceUtils'

const SPAN_PAGE_SIZE = 40
const TREE_EXPAND_LIMIT = 80
const JSON_BLOCK_CLASS =
  'mt-3 max-w-full min-w-0 overflow-auto whitespace-pre-wrap break-all rounded-md bg-gray-50 p-3 text-xs text-gray-800'

function MetaField({ label, value }: { label: string; value: unknown }) {
  return (
    <div className="rounded-md border border-gray-100 bg-gray-50 px-3 py-2">
      <div className="text-[11px] font-medium uppercase tracking-wide text-gray-500">{label}</div>
      <div className="mt-1 break-words text-sm text-gray-900">{value ? String(value) : '—'}</div>
    </div>
  )
}

function SpanPayload({ title, value }: { title: string; value: unknown }) {
  if (value == null || value === '') return null
  return (
    <div className="min-w-0 overflow-hidden rounded-lg border border-gray-200 bg-white p-4 shadow">
      <h3 className="text-sm font-semibold text-gray-900">{title}</h3>
      <pre className={`${JSON_BLOCK_CLASS} max-h-64`}>
        {prettySpanValue(value)}
      </pre>
    </div>
  )
}

export default function CallSpansTab({
  spans,
  resetKey,
}: {
  spans: OtelSpanLike[]
  resetKey?: string | null
}) {
  const [stageFilter, setStageFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [collapsedIds, setCollapsedIds] = useState<Set<string>>(new Set())
  const [selectedId, setSelectedId] = useState<string | null>(null)

  const tree = useMemo(() => buildCallSpanTree(spans), [spans])
  const rows = useMemo(() => flattenCallSpanTree(tree), [tree])
  const byId = useMemo(() => new Map(spans.map((span) => [span.span_id, span])), [spans])
  const bounds = useMemo(() => callSpanTimeBounds(spans), [spans])
  const filtering = Boolean(search.trim()) || stageFilter !== 'all'
  const visibleRows = useMemo(() => {
    const source = filtering ? rows : flattenCallSpanTreeVisible(tree, collapsedIds)
    const needle = search.trim().toLowerCase()
    return source.filter((row) => {
      if (stageFilter !== 'all' && spanStageId(row) !== stageFilter) return false
      if (!needle) return true
      const meta = metaFromSpan(row)
      return (
        (row.name || '').toLowerCase().includes(needle) ||
        row.span_id.toLowerCase().includes(needle) ||
        (meta.model || '').toLowerCase().includes(needle) ||
        (meta.provider || '').toLowerCase().includes(needle) ||
        spanStageLabel(row).toLowerCase().includes(needle)
      )
    })
  }, [rows, tree, collapsedIds, search, stageFilter, filtering])
  const usePaging = visibleRows.length > TREE_EXPAND_LIMIT
  const pageCount = Math.max(1, Math.ceil(visibleRows.length / SPAN_PAGE_SIZE))
  const displayedRows = usePaging
    ? visibleRows.slice((page - 1) * SPAN_PAGE_SIZE, page * SPAN_PAGE_SIZE)
    : visibleRows
  const selected =
    displayedRows.find((row) => row.span_id === selectedId) ||
    visibleRows.find((row) => row.span_id === selectedId) ||
    displayedRows[0] ||
    visibleRows[0] ||
    rows[0]
  const parentIds = useMemo(() => collectCallSpanParentIds(tree), [tree])
  const allCollapsed = parentIds.length > 0 && parentIds.every((id) => collapsedIds.has(id))
  const selectedMeta = selected ? metaFromSpan(selected) : null
  const selectedError = selected ? spanErrorText(selected) : null
  const selectedTurn = selected ? resolveTurnNumber(selected, byId) : null
  const selectedInput = selected ? spanInputValue(selected) : undefined
  const selectedOutput = selected ? spanOutputValue(selected) : undefined
  const selectedAttrs = selected?.attributes ?? {}
  const selectedEvents = selected?.events ?? []

  useEffect(() => {
    setPage(1)
    setCollapsedIds(new Set())
    setSelectedId(null)
    setSearch('')
    setStageFilter('all')
  }, [resetKey])

  useEffect(() => {
    setPage(1)
  }, [search, stageFilter])

  useEffect(() => {
    if (page > pageCount) setPage(pageCount)
  }, [page, pageCount])

  const toggleCollapsed = (spanId: string) => {
    setCollapsedIds((current) => {
      const next = new Set(current)
      if (next.has(spanId)) next.delete(spanId)
      else next.add(spanId)
      return next
    })
  }

  if (rows.length === 0) {
    return (
      <div className="rounded-lg border border-gray-200 bg-white p-12 text-center text-sm text-gray-500 shadow">
        No spans on this trace.
      </div>
    )
  }

  return (
    <div className="grid min-w-0 gap-4 lg:grid-cols-[minmax(300px,380px)_minmax(0,1fr)]">
      <div className="min-w-0 overflow-hidden rounded-lg border border-gray-200 bg-white shadow">
        <div className="space-y-3 border-b border-gray-200 px-4 py-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-gray-900">Span tree</h2>
            <div className="flex items-center gap-2">
              <span className="text-xs text-gray-500">{visibleRows.length} shown</span>
              {parentIds.length > 0 && !filtering && (
                <button
                  type="button"
                  className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-gray-600 hover:bg-gray-100"
                  onClick={() => setCollapsedIds(allCollapsed ? new Set() : new Set(parentIds))}
                >
                  {allCollapsed ? <ChevronsUpDown className="h-3.5 w-3.5" /> : <ChevronsDownUp className="h-3.5 w-3.5" />}
                  {allCollapsed ? 'Expand all' : 'Collapse all'}
                </button>
              )}
            </div>
          </div>
          <input
            type="search"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search spans…"
            className="w-full rounded-md border border-gray-300 px-3 py-1.5 text-sm"
          />
          <select
            value={stageFilter}
            onChange={(e) => setStageFilter(e.target.value)}
            className="w-full rounded-md border border-gray-300 px-3 py-1.5 text-sm"
          >
            <option value="all">All stages</option>
            {SPAN_STAGE_FILTERS.map((stage) => (
              <option key={stage.id} value={stage.id}>
                {stage.label}
              </option>
            ))}
          </select>
        </div>
        <div className="max-h-[70vh] overflow-auto py-1">
          {displayedRows.length === 0 ? (
            <p className="px-4 py-8 text-center text-sm text-gray-500">No spans match this filter.</p>
          ) : (
            displayedRows.map((row: CallSpanNode) => {
              const stage = spanStageId(row)
              const active = row.span_id === selected?.span_id
              const hasChildren = row.children.length > 0
              const collapsed = collapsedIds.has(row.span_id)
              const rowError = spanHasError(row)
              const meta = metaFromSpan(row)
              const bar = callSpanBarStyle(row, bounds)
              return (
                <div
                  key={row.span_id}
                  className={`flex w-full items-start gap-1 px-2 py-1.5 ${active ? 'bg-primary-50' : 'hover:bg-gray-50'}`}
                  style={{ paddingLeft: 8 + row.depth * 14 }}
                >
                  {hasChildren && !filtering ? (
                    <button
                      type="button"
                      aria-label={collapsed ? `Expand ${row.name || 'span'}` : `Collapse ${row.name || 'span'}`}
                      className="mt-0.5 rounded p-0.5 text-gray-500 hover:bg-gray-200 hover:text-gray-800"
                      onClick={() => toggleCollapsed(row.span_id)}
                    >
                      {collapsed ? <ChevronRight className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                    </button>
                  ) : (
                    <span className="mt-0.5 inline-block w-5" />
                  )}
                  <button type="button" onClick={() => setSelectedId(row.span_id)} className="min-w-0 flex-1 text-left">
                    <span className="flex items-start gap-2">
                      <span
                        className={`mt-0.5 rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase ${SPAN_STAGE_STYLES[stage] || SPAN_STAGE_STYLES.other
                          }`}
                      >
                        {spanStageLabel(row)}
                      </span>
                      <span className="min-w-0">
                        <span className="flex items-center gap-2">
                          <span className={`truncate text-sm font-medium ${rowError ? 'text-rose-700' : 'text-gray-900'}`}>
                            {row.name || row.span_id}
                          </span>
                          {rowError && <span className="text-[10px] font-semibold uppercase text-red-600">Error</span>}
                        </span>
                        <span className="block text-xs text-gray-500">
                          {formatMs(spanDurationMs(row))}
                          {meta.model ? ` · ${meta.model}` : meta.provider ? ` · ${meta.provider}` : ''}
                        </span>
                      </span>
                    </span>
                    <span className="relative mt-1 block h-1.5 overflow-hidden rounded-full bg-gray-100">
                      <span
                        className={`absolute inset-y-0 rounded-full ${rowError ? 'bg-rose-400' : 'bg-primary-400'}`}
                        style={{ left: `${bar.left}%`, width: `${bar.width}%` }}
                      />
                    </span>
                  </button>
                </div>
              )
            })
          )}
        </div>
        {usePaging && (
          <TableListPagination
            page={page}
            pageCount={pageCount}
            total={visibleRows.length}
            pageSize={SPAN_PAGE_SIZE}
            onPrev={() => setPage((current) => Math.max(1, current - 1))}
            onNext={() => setPage((current) => Math.min(pageCount, current + 1))}
          />
        )}
      </div>

      <div className="min-w-0 space-y-4">
        {selected && (
          <>
            <div className="min-w-0 overflow-hidden rounded-lg border border-gray-200 bg-white p-5 shadow">
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`rounded border px-2 py-0.5 text-xs font-semibold uppercase ${SPAN_STAGE_STYLES[spanStageId(selected)] || SPAN_STAGE_STYLES.other
                    }`}
                >
                  {spanStageLabel(selected)}
                </span>
                <h2 className="text-lg font-semibold text-gray-900">{selected.name || 'Span'}</h2>
                {selectedError && <span className="text-xs font-semibold uppercase text-red-600">Error</span>}
              </div>
              <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-gray-500">
                <span>{formatMs(spanDurationMs(selected))}</span>
                {selectedMeta?.model && <span>{selectedMeta.model}</span>}
                {selectedMeta?.provider && <span>{selectedMeta.provider}</span>}
                <span>{spanStatusLabel(selected)}</span>
              </div>
              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                <MetaField label="Span ID" value={selected.span_id} />
                <MetaField label="Parent span" value={selected.parent_span_id} />
                <MetaField label="Model" value={selectedMeta?.model} />
                <MetaField label="Provider" value={selectedMeta?.provider} />
                <MetaField label="Latency" value={formatMs(spanDurationMs(selected))} />
                <MetaField label="Status" value={spanStatusLabel(selected)} />
                <MetaField label="Turn" value={selectedTurn} />
                <MetaField label="Trace ID" value={selected.trace_id} />
              </div>
            </div>

            {selectedError && (
              <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
                <div className="text-xs font-semibold uppercase tracking-wide text-red-700">Error</div>
                <p className="mt-1 whitespace-pre-wrap">{selectedError}</p>
              </div>
            )}

            <SpanPayload title="Input" value={selectedInput} />
            <SpanPayload title="Output" value={selectedOutput} />

            {selectedEvents.length > 0 && (
              <div className="min-w-0 overflow-hidden rounded-lg border border-gray-200 bg-white p-5 shadow">
                <h3 className="text-sm font-semibold text-gray-900">Events</h3>
                <pre className={`${JSON_BLOCK_CLASS} max-h-64`}>
                  {prettySpanValue(selectedEvents)}
                </pre>
              </div>
            )}

            <div className="min-w-0 overflow-hidden rounded-lg border border-gray-200 bg-white p-5 shadow">
              <h3 className="text-sm font-semibold text-gray-900">Attributes</h3>
              <pre className={`${JSON_BLOCK_CLASS} max-h-80`}>
                {prettySpanValue(selectedAttrs)}
              </pre>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
