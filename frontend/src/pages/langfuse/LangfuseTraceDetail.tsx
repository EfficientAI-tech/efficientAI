import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, Loader, Trash2 } from 'lucide-react'
import { apiClient } from '../../lib/api'
import { getApiErrorMessage } from '../../lib/apiErrors'
import Button from '../../components/Button'
import ConfirmModal from '../../components/ConfirmModal'
import TableListPagination from '../../components/TableListPagination'
import { useToast } from '../../hooks/useToast'
import ObservationPayload from './ObservationPayload'
import {
  OBSERVATION_TYPES,
  TYPE_STYLES,
  buildObservationTree,
  flattenObservationTree,
  formatDuration,
  formatWhen,
  observationCost,
  observationModel,
  observationType,
  observationUsage,
  spanDurationMs,
  traceTimeBounds,
  type LangfuseSpan,
  type LangfuseTraceDetail as TraceDetail,
} from './langfuseUi'

const OBSERVATION_PAGE_SIZE = 40

export default function LangfuseTraceDetail() {
  const { traceId } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { showToast, ToastContainer } = useToast()
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [typeFilter, setTypeFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [page, setPage] = useState(1)
  const query = useQuery({
    queryKey: ['langfuse-trace', traceId],
    queryFn: () => apiClient.getLangfuseTrace(traceId || ''),
    enabled: Boolean(traceId),
    staleTime: 30_000,
  })

  const trace = query.data as TraceDetail | undefined
  const tree = useMemo(() => buildObservationTree(trace?.spans || []), [trace?.spans])
  const rows = useMemo(() => flattenObservationTree(tree), [tree])
  const bounds = useMemo(() => traceTimeBounds(trace?.spans || []), [trace?.spans])
  const visibleRows = useMemo(() => {
    const needle = search.trim().toLowerCase()
    return rows.filter((row) => {
      if (typeFilter !== 'all' && observationType(row) !== typeFilter) return false
      if (!needle) return true
      return (
        (row.name || '').toLowerCase().includes(needle) ||
        row.span_id.toLowerCase().includes(needle) ||
        (observationModel(row) || '').toLowerCase().includes(needle)
      )
    })
  }, [rows, search, typeFilter])
  const pageCount = Math.max(1, Math.ceil(visibleRows.length / OBSERVATION_PAGE_SIZE))
  const pagedRows = visibleRows.slice((page - 1) * OBSERVATION_PAGE_SIZE, page * OBSERVATION_PAGE_SIZE)
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const selectedSummary =
    pagedRows.find((row) => row.span_id === selectedId) ||
    visibleRows.find((row) => row.span_id === selectedId) ||
    pagedRows[0] ||
    visibleRows[0] ||
    rows[0]
  const observationQuery = useQuery({
    queryKey: ['langfuse-observation', traceId, selectedSummary?.span_id],
    queryFn: () => apiClient.getLangfuseObservation(traceId || '', selectedSummary?.span_id || ''),
    enabled: Boolean(traceId && selectedSummary?.span_id),
    staleTime: 60_000,
  })
  const selected = (observationQuery.data as LangfuseSpan | undefined) || selectedSummary
  const attrs = selected?.attributes || {}
  const usage = selected ? observationUsage(selected) : null
  const cost = selected ? observationCost(selected) : null

  useEffect(() => {
    setPage(1)
  }, [search, typeFilter, traceId])

  useEffect(() => {
    if (page > pageCount) setPage(pageCount)
  }, [page, pageCount])

  const deleteMutation = useMutation({
    mutationFn: () => apiClient.deleteLangfuseTrace(traceId || ''),
    onSuccess: () => {
      showToast('Trace deleted')
      void queryClient.invalidateQueries({ queryKey: ['langfuse-import-traces'] })
      void queryClient.invalidateQueries({ queryKey: ['langfuse-imports'] })
      navigate(
        trace?.import_job_id
          ? `/observability/calls/langfuse/imports/${trace.import_job_id}`
          : '/observability/calls?view=langfuse',
      )
    },
    onError: (error) => {
      showToast(getApiErrorMessage(error, 'Failed to delete trace.'), 'error')
    },
  })

  return (
    <div className="space-y-6">
      <ToastContainer />
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <Link
            to={
              trace?.import_job_id
                ? `/observability/calls/langfuse/imports/${trace.import_job_id}`
                : '/observability/calls?view=langfuse'
            }
            className="inline-flex items-center gap-1 text-sm text-primary-600 hover:underline"
          >
            <ArrowLeft className="h-4 w-4" />
            {trace?.import_job_id ? 'Back to import' : 'Back to Langfuse imports'}
          </Link>
          <h1 className="mt-3 text-2xl font-bold text-gray-900">
            {trace?.name || trace?.external_trace_id || traceId}
          </h1>
          <div className="mt-1 font-mono text-xs text-gray-500">{trace?.external_trace_id || traceId}</div>
          <div className="mt-3 flex flex-wrap items-baseline gap-x-3 gap-y-1 text-sm text-gray-600">
            <span>
              Observations:{' '}
              <span className="font-medium text-gray-800">{trace?.span_count || 0}</span>
            </span>
            <span>
              Duration:{' '}
              <span className="font-medium text-gray-800">{formatDuration(trace?.duration_ms)}</span>
            </span>
            <span>
              Started:{' '}
              <span className="font-medium text-gray-800">{formatWhen(trace?.started_at)}</span>
            </span>
          </div>
        </div>
        <Button
          variant="outline"
          leftIcon={<Trash2 className="h-4 w-4" />}
          onClick={() => setConfirmDelete(true)}
        >
          Delete trace
        </Button>
      </div>

      {query.isLoading && (
        <div className="rounded-lg border border-gray-200 bg-white p-12 text-center text-sm text-gray-500">
          <Loader className="mx-auto mb-2 h-5 w-5 animate-spin text-primary-500" />
          Loading trace…
        </div>
      )}

      {!query.isLoading && rows.length === 0 && (
        <div className="rounded-lg border border-gray-200 bg-white p-12 text-center text-sm text-gray-500">
          No observations on this trace.
        </div>
      )}

      {rows.length > 0 && selected && (
        <div className="grid gap-4 lg:grid-cols-[minmax(300px,380px)_1fr]">
          <div className="overflow-hidden rounded-lg border border-gray-200 bg-white shadow">
            <div className="space-y-3 border-b border-gray-200 px-4 py-3">
              <h2 className="text-sm font-semibold text-gray-900">Observation tree</h2>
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
            <div className="max-h-[70vh] overflow-auto py-2">
              {pagedRows.length === 0 ? (
                <p className="px-4 py-8 text-center text-sm text-gray-500">No observations match this filter.</p>
              ) : (
                pagedRows.map((row) => {
                  const type = observationType(row)
                  const active = row.span_id === selected.span_id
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
                    <button
                      key={row.span_id}
                      type="button"
                      onClick={() => setSelectedId(row.span_id)}
                      className={`flex w-full flex-col gap-1 px-4 py-2 text-left transition-colors ${active ? 'bg-primary-50' : 'hover:bg-gray-50'
                        }`}
                      style={{ paddingLeft: 16 + row.depth * 16 }}
                    >
                      <span className="flex items-start gap-2">
                        <span
                          className={`mt-0.5 rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase ${TYPE_STYLES[type] || TYPE_STYLES.SPAN
                            }`}
                        >
                          {type}
                        </span>
                        <span className="min-w-0">
                          <span className="block truncate text-sm font-medium text-gray-900">
                            {row.name || row.span_id}
                          </span>
                          <span className="block text-xs text-gray-500">
                            {formatDuration(spanDurationMs(row))}
                            {observationModel(row) ? ` · ${observationModel(row)}` : ''}
                          </span>
                        </span>
                      </span>
                      <span className="relative mt-1 h-1.5 overflow-hidden rounded-full bg-gray-100">
                        <span
                          className="absolute inset-y-0 rounded-full bg-primary-400"
                          style={{ left: `${left}%`, width: `${width}%` }}
                        />
                      </span>
                    </button>
                  )
                })
              )}
            </div>
            <TableListPagination
              page={page}
              pageCount={pageCount}
              total={visibleRows.length}
              pageSize={OBSERVATION_PAGE_SIZE}
              onPrev={() => setPage((current) => Math.max(1, current - 1))}
              onNext={() => setPage((current) => Math.min(pageCount, current + 1))}
            />
          </div>

          <div className="space-y-4">
            <div className="rounded-lg border border-gray-200 bg-white p-5 shadow">
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={`rounded border px-2 py-0.5 text-xs font-semibold uppercase ${TYPE_STYLES[observationType(selected)] || TYPE_STYLES.SPAN
                    }`}
                >
                  {observationType(selected)}
                </span>
                <h2 className="text-lg font-semibold text-gray-900">{selected.name}</h2>
              </div>
              <dl className="mt-4 grid gap-3 sm:grid-cols-2">
                <div>
                  <dt className="text-xs uppercase tracking-wide text-gray-500">Observation ID</dt>
                  <dd className="mt-1 font-mono text-sm text-gray-900">{selected.span_id}</dd>
                </div>
                <div>
                  <dt className="text-xs uppercase tracking-wide text-gray-500">Model</dt>
                  <dd className="mt-1 text-sm text-gray-900">{observationModel(selected) || '—'}</dd>
                </div>
                <div>
                  <dt className="text-xs uppercase tracking-wide text-gray-500">Latency</dt>
                  <dd className="mt-1 text-sm text-gray-900">{formatDuration(spanDurationMs(selected))}</dd>
                </div>
                <div>
                  <dt className="text-xs uppercase tracking-wide text-gray-500">Status</dt>
                  <dd className="mt-1 text-sm text-gray-900">{selected.status?.code || 'OK'}</dd>
                </div>
                <div>
                  <dt className="text-xs uppercase tracking-wide text-gray-500">Usage</dt>
                  <dd className="mt-1 text-sm text-gray-900">
                    {usage
                      ? `${usage.input ?? usage.input_tokens ?? '—'} in · ${usage.output ?? usage.output_tokens ?? '—'} out`
                      : '—'}
                  </dd>
                </div>
                <div>
                  <dt className="text-xs uppercase tracking-wide text-gray-500">Cost</dt>
                  <dd className="mt-1 text-sm text-gray-900">{cost || '—'}</dd>
                </div>
              </dl>
            </div>

            <div className="grid gap-4 md:grid-cols-2">
              <ObservationPayload
                title="Input"
                value={attrs.input}
                truncated={Boolean(attrs['langfuse.input_truncated'])}
              />
              <ObservationPayload
                title="Output"
                value={attrs.output}
                truncated={Boolean(attrs['langfuse.output_truncated'])}
              />
            </div>
            {attrs.input == null && attrs.output == null && (
              <div className="rounded-lg border border-gray-200 bg-white p-6 text-sm text-gray-500 shadow">
                This observation has no input or output payload.
              </div>
            )}

            <div className="rounded-lg border border-gray-200 bg-white p-4 shadow">
              <h3 className="text-sm font-semibold text-gray-900">Metadata</h3>
              <dl className="mt-3 grid gap-3 sm:grid-cols-2">
                {(
                  [
                    ['Session', attrs['langfuse.session_id']],
                    ['User', attrs['langfuse.user_id']],
                    ['Environment', attrs['langfuse.environment']],
                    ['Prompt', attrs['langfuse.prompt_name']],
                  ] as Array<[string, unknown]>
                ).map(([label, value]) => (
                  <div key={String(label)}>
                    <dt className="text-xs uppercase tracking-wide text-gray-500">{label}</dt>
                    <dd className="mt-1 text-sm text-gray-900">{value ? String(value) : '—'}</dd>
                  </div>
                ))}
              </dl>
              {Array.isArray(attrs['langfuse.tags']) && attrs['langfuse.tags'].length > 0 && (
                <div className="mt-3 flex flex-wrap gap-2">
                  {(attrs['langfuse.tags'] as unknown[]).map((tag) => (
                    <span key={String(tag)} className="rounded-full border border-gray-200 px-2 py-0.5 text-xs">
                      {String(tag)}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      <ConfirmModal
        isOpen={confirmDelete}
        title="Delete imported trace?"
        description="This permanently removes the imported Langfuse trace and its observations from this workspace. The original Langfuse project is unchanged."
        confirmLabel="Delete"
        confirmPhrase="confirm"
        variant="danger"
        isLoading={deleteMutation.isPending}
        onCancel={() => {
          if (!deleteMutation.isPending) setConfirmDelete(false)
        }}
        onConfirm={() => deleteMutation.mutate()}
      />
    </div>
  )
}
