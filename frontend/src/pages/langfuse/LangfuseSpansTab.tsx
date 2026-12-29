import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { ChevronDown, ChevronRight, ChevronsDownUp, ChevronsUpDown, Loader } from 'lucide-react'
import { apiClient } from '../../lib/api'
import TableListPagination from '../../components/TableListPagination'
import ObservationPayload from './ObservationPayload'
import {
  OBSERVATION_TYPES,
  TYPE_STYLES,
  buildObservationTree,
  flattenObservationTree,
  flattenObservationTreeVisible,
  formatDuration,
  observationCost,
  observationError,
  observationModel,
  observationType,
  observationUsage,
  spanDurationMs,
  traceTimeBounds,
  type LangfuseSpan,
  type ObservationNode,
} from './langfuseUi'

const OBSERVATION_PAGE_SIZE = 40
const TREE_EXPAND_LIMIT = 80

function MetaField({ label, value }: { label: string; value: unknown }) {
  return (
    <div className="rounded-md border border-gray-100 bg-gray-50 px-3 py-2">
      <div className="text-[11px] font-medium uppercase tracking-wide text-gray-500">{label}</div>
      <div className="mt-1 break-words text-sm text-gray-900">{value ? String(value) : '—'}</div>
    </div>
  )
}

function collectParentIds(nodes: ObservationNode[]): string[] {
  const ids: string[] = []
  const walk = (node: ObservationNode) => {
    if (node.children.length > 0) ids.push(node.span_id)
    node.children.forEach(walk)
  }
  nodes.forEach(walk)
  return ids
}

export default function LangfuseSpansTab({
  traceId,
  spans,
  onSelectedChange,
}: {
  traceId: string
  spans: LangfuseSpan[]
  onSelectedChange?: (span: LangfuseSpan | null) => void
}) {
  const [typeFilter, setTypeFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const [collapsedIds, setCollapsedIds] = useState<Set<string>>(new Set())
  const [selectedId, setSelectedId] = useState<string | null>(null)

  const tree = useMemo(() => buildObservationTree(spans), [spans])
  const rows = useMemo(() => flattenObservationTree(tree), [tree])
  const bounds = useMemo(() => traceTimeBounds(spans), [spans])
  const filtering = Boolean(search.trim()) || typeFilter !== 'all'
  const visibleRows = useMemo(() => {
    const source = filtering ? rows : flattenObservationTreeVisible(tree, collapsedIds)
    const needle = search.trim().toLowerCase()
    return source.filter((row) => {
      if (typeFilter !== 'all' && observationType(row) !== typeFilter) return false
      if (!needle) return true
      return (
        (row.name || '').toLowerCase().includes(needle) ||
        row.span_id.toLowerCase().includes(needle) ||
        (observationModel(row) || '').toLowerCase().includes(needle)
      )
    })
  }, [rows, tree, collapsedIds, search, typeFilter, filtering])
  const usePaging = visibleRows.length > TREE_EXPAND_LIMIT
  const pageCount = Math.max(1, Math.ceil(visibleRows.length / OBSERVATION_PAGE_SIZE))
  const displayedRows = usePaging
    ? visibleRows.slice((page - 1) * OBSERVATION_PAGE_SIZE, page * OBSERVATION_PAGE_SIZE)
    : visibleRows
  const selectedSummary =
    displayedRows.find((row) => row.span_id === selectedId) ||
    visibleRows.find((row) => row.span_id === selectedId) ||
    displayedRows[0] ||
    visibleRows[0] ||
    rows[0]
  const observationQuery = useQuery({
    queryKey: ['langfuse-observation', traceId, selectedSummary?.span_id],
    queryFn: () => apiClient.getLangfuseObservation(traceId, selectedSummary?.span_id || ''),
    enabled: Boolean(traceId && selectedSummary?.span_id),
    staleTime: 60_000,
  })
  const selected = (observationQuery.data as LangfuseSpan | undefined) || selectedSummary
  const attrs = selected?.attributes || {}
  const usage = selected ? observationUsage(selected) : null
  const cost = selected ? observationCost(selected) : null
  const errorText = selected ? observationError(selected) : null
  const parentIds = useMemo(() => collectParentIds(tree), [tree])
  const allCollapsed = parentIds.length > 0 && parentIds.every((id) => collapsedIds.has(id))

  useEffect(() => {
    setPage(1)
    setCollapsedIds(new Set())
    setSelectedId(null)
    setSearch('')
    setTypeFilter('all')
  }, [traceId])

  useEffect(() => {
    setPage(1)
  }, [search, typeFilter])

  useEffect(() => {
    if (page > pageCount) setPage(pageCount)
  }, [page, pageCount])

  useEffect(() => {
    onSelectedChange?.(selected || null)
  }, [selected, onSelectedChange])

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
        No observations on this trace.
      </div>
    )
  }

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(300px,380px)_1fr]">
      <div className="overflow-hidden rounded-lg border border-gray-200 bg-white shadow">
        <div className="space-y-3 border-b border-gray-200 px-4 py-3">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-gray-900">Observation tree</h2>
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
            placeholder="Search observations…"
            className="w-full rounded-md border border-gray-300 px-3 py-1.5 text-sm"
          />
          <select
            value={typeFilter}
            onChange={(e) => setTypeFilter(e.target.value)}
            className="w-full rounded-md border border-gray-300 px-3 py-1.5 text-sm"
          >
            <option value="all">All types</option>
            {OBSERVATION_TYPES.map((type) => (
              <option key={type} value={type}>
                {type}
              </option>
            ))}
          </select>
        </div>
        <div className="max-h-[70vh] overflow-auto py-1">
          {displayedRows.length === 0 ? (
            <p className="px-4 py-8 text-center text-sm text-gray-500">No observations match this filter.</p>
          ) : (
            displayedRows.map((row) => {
              const type = observationType(row)
              const active = row.span_id === selected?.span_id
              const hasChildren = row.children.length > 0
              const collapsed = collapsedIds.has(row.span_id)
              const rowError = observationError(row)
              const start = row.start_time_unix_nano || 0
              const end = row.end_time_unix_nano || start
              const left =
                bounds && bounds.end > bounds.start
                  ? ((start - bounds.start) / (bounds.end - bounds.start)) * 100
                  : 0
              const width =
                bounds && bounds.end > bounds.start
                  ? Math.max(2, ((end - start) / (bounds.end - bounds.start)) * 100)
                  : 100
              return (
                <div
                  key={row.span_id}
                  className={`flex w-full items-start gap-1 px-2 py-1.5 ${active ? 'bg-primary-50' : 'hover:bg-gray-50'}`}
                  style={{ paddingLeft: 8 + row.depth * 14 }}
                >
                  {hasChildren && !filtering ? (
                    <button
                      type="button"
                      aria-label={collapsed ? `Expand ${row.name || 'observation'}` : `Collapse ${row.name || 'observation'}`}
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
                        className={`mt-0.5 rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                          TYPE_STYLES[type] || TYPE_STYLES.SPAN
                        }`}
                      >
                        {type}
                      </span>
                      <span className="min-w-0">
                        <span className="flex items-center gap-2">
                          <span className="truncate text-sm font-medium text-gray-900">{row.name || row.span_id}</span>
                          {rowError && <span className="text-[10px] font-semibold uppercase text-red-600">Error</span>}
                        </span>
                        <span className="block text-xs text-gray-500">
                          {formatDuration(spanDurationMs(row))}
                          {observationModel(row) ? ` · ${observationModel(row)}` : ''}
                        </span>
                      </span>
                    </span>
                    <span className="relative mt-1 block h-1.5 overflow-hidden rounded-full bg-gray-100">
                      <span
                        className="absolute inset-y-0 rounded-full bg-primary-400"
                        style={{ left: `${left}%`, width: `${width}%` }}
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
            pageSize={OBSERVATION_PAGE_SIZE}
            onPrev={() => setPage((current) => Math.max(1, current - 1))}
            onNext={() => setPage((current) => Math.min(pageCount, current + 1))}
          />
        )}
      </div>

      <div className="space-y-4">
        {observationQuery.isLoading && (
          <div className="rounded-lg border border-gray-200 bg-white p-8 text-center text-sm text-gray-500 shadow">
            <Loader className="mx-auto mb-2 h-5 w-5 animate-spin text-primary-500" />
            Loading observation…
          </div>
        )}
        {selected && (
          <>
            <div className="rounded-lg border border-gray-200 bg-white p-5 shadow">
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`rounded border px-2 py-0.5 text-xs font-semibold uppercase ${
                    TYPE_STYLES[observationType(selected)] || TYPE_STYLES.SPAN
                  }`}
                >
                  {observationType(selected)}
                </span>
                <h2 className="text-lg font-semibold text-gray-900">{selected.name || 'Observation'}</h2>
                {errorText && <span className="text-xs font-semibold uppercase text-red-600">Error</span>}
              </div>
              <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-gray-500">
                <span>{formatDuration(spanDurationMs(selected))}</span>
                {observationModel(selected) && <span>{observationModel(selected)}</span>}
                <span>{selected.status?.code || 'OK'}</span>
              </div>
              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                <MetaField label="Observation ID" value={selected.span_id} />
                <MetaField label="Model" value={observationModel(selected)} />
                <MetaField label="Latency" value={formatDuration(spanDurationMs(selected))} />
                <MetaField label="Status" value={selected.status?.code || 'OK'} />
              </div>
            </div>

            {errorText && (
              <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-800">
                <div className="text-xs font-semibold uppercase tracking-wide text-red-700">Error</div>
                <p className="mt-1 whitespace-pre-wrap">{errorText}</p>
              </div>
            )}

            <ObservationPayload title="Input" value={attrs.input} truncated={Boolean(attrs['langfuse.input_truncated'])} />
            <ObservationPayload title="Output" value={attrs.output} truncated={Boolean(attrs['langfuse.output_truncated'])} />

            <div className="rounded-lg border border-gray-200 bg-white p-5 shadow">
              <h3 className="text-sm font-semibold text-gray-900">Usage and cost</h3>
              <div className="mt-3 grid gap-3 sm:grid-cols-2">
                <MetaField
                  label="Usage"
                  value={
                    usage
                      ? `${usage.input ?? usage.input_tokens ?? '—'} in · ${usage.output ?? usage.output_tokens ?? '—'} out`
                      : null
                  }
                />
                <MetaField label="Cost" value={cost} />
              </div>
            </div>
          </>
        )}
      </div>
    </div>
  )
}
