import { useEffect, useMemo, useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { AlertCircle, ArrowLeft, Loader, RefreshCw, Trash2 } from 'lucide-react'
import { apiClient } from '../../lib/api'
import { getApiErrorMessage } from '../../lib/apiErrors'
import Button from '../../components/Button'
import ConfirmModal from '../../components/ConfirmModal'
import StatusBadge from '../../components/shared/StatusBadge'
import { AuditMetaChip } from '../../components/callImports/AuditMetaChips'
import TableListPagination from '../../components/TableListPagination'
import CallImportProgressBar from '../callImports/components/CallImportProgressBar'
import { useToast } from '../../hooks/useToast'
import LangfuseStageTracker from './LangfuseStageTracker'
import LangfuseTraceDrawer from './LangfuseTraceDrawer'
import { formatDuration, formatWhen, type LangfuseTraceListItem } from './langfuseUi'

const PAGE_SIZE_OPTIONS = [50, 100, 200] as const
const DEFAULT_PAGE_SIZE = 50
const ACTIVE_STATUSES = new Set(['pending', 'running', 'paused'])

type ImportJob = {
  id: string
  name?: string | null
  dataset?: string | null
  mode: string
  status: string
  observations_total: number
  observations_written: number
  traces_written: number
  range_start?: string | null
  range_end?: string | null
  created_at?: string | null
  finished_at?: string | null
  created_by_email?: string | null
  last_error?: string | null
  windows_total?: number
  windows_completed?: number
  current_window_status?: string | null
  discovery?: { project?: { name?: string; id?: string } }
}

function importPercent(job?: ImportJob | null): number {
  if (!job) return 0
  if (job.status === 'completed') return 100
  const total = Math.max(job.observations_total || 0, 0)
  if (total <= 0) return 0
  return Math.min(100, Math.round((Math.max(job.observations_written || 0, 0) / total) * 100))
}

export default function LangfuseImportDetail() {
  const { jobId } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { showToast, ToastContainer } = useToast()
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState<(typeof PAGE_SIZE_OPTIONS)[number]>(DEFAULT_PAGE_SIZE)
  const [search, setSearch] = useState('')
  const [environment, setEnvironment] = useState('all')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [pendingTrace, setPendingTrace] = useState<LangfuseTraceListItem | null>(null)
  const [selectedTraceId, setSelectedTraceId] = useState<string | null>(null)
  const [confirmDeleteImport, setConfirmDeleteImport] = useState(false)

  useEffect(() => {
    const handle = window.setTimeout(() => setDebouncedSearch(search.trim()), 300)
    return () => window.clearTimeout(handle)
  }, [search])

  const jobQuery = useQuery({
    queryKey: ['langfuse-import', jobId],
    queryFn: () => apiClient.getLangfuseImport(jobId || ''),
    enabled: Boolean(jobId),
    staleTime: 5_000,
    refetchInterval: (query) => {
      const status = query.state.data?.status
      return status && ACTIVE_STATUSES.has(status) ? 4000 : false
    },
  })
  const job = jobQuery.data as ImportJob | undefined
  const inFlight = Boolean(job?.status && ACTIVE_STATUSES.has(job.status))
  const tracesQuery = useQuery({
    queryKey: ['langfuse-import-traces', jobId, page, pageSize, debouncedSearch, environment],
    queryFn: () =>
      apiClient.listLangfuseImportTraces(jobId || '', {
        skip: (page - 1) * pageSize,
        limit: pageSize,
        search: debouncedSearch || undefined,
        environment: environment === 'all' ? undefined : environment,
      }),
    enabled: Boolean(jobId),
    placeholderData: keepPreviousData,
    staleTime: 10_000,
    refetchInterval: inFlight ? 30_000 : false,
  })

  useEffect(() => {
    if (inFlight) return
    void queryClient.invalidateQueries({ queryKey: ['langfuse-import-traces', jobId] })
  }, [inFlight, jobId, queryClient])

  const traces = (tracesQuery.data?.items || []) as LangfuseTraceListItem[]
  const total = tracesQuery.data?.total || 0
  const pageCount = Math.max(1, Math.ceil(total / pageSize))
  const environments = useMemo(() => {
    const values = new Set((tracesQuery.data?.environments || []) as string[])
    if (environment !== 'all') values.add(environment)
    return Array.from(values)
  }, [tracesQuery.data?.environments, environment])

  useEffect(() => {
    if (page > pageCount) setPage(pageCount)
  }, [page, pageCount])
  const importTitle = job?.name || job?.discovery?.project?.name || 'Langfuse import'
  const retrying =
    Boolean(job?.last_error) &&
    (job?.status === 'running' || job?.status === 'pending') &&
    /retrying import/i.test(job?.last_error || '')
  const canResume =
    job?.status === 'paused' ||
    job?.status === 'failed' ||
    (job?.status === 'running' && job?.current_window_status === 'failed')

  const deleteTraceMutation = useMutation({
    mutationFn: (id: string) => apiClient.deleteLangfuseTrace(id),
    onSuccess: () => {
      showToast('Trace deleted')
      if (pendingTrace?.id && pendingTrace.id === selectedTraceId) {
        setSelectedTraceId(null)
      }
      setPendingTrace(null)
      void queryClient.invalidateQueries({ queryKey: ['langfuse-import-traces', jobId] })
      void queryClient.invalidateQueries({ queryKey: ['langfuse-import', jobId] })
    },
    onError: (error) => showToast(getApiErrorMessage(error, 'Failed to delete trace.'), 'error'),
  })
  const deleteImportMutation = useMutation({
    mutationFn: () => apiClient.deleteLangfuseImport(jobId || ''),
    onSuccess: () => {
      showToast('Import deleted')
      void queryClient.invalidateQueries({ queryKey: ['langfuse-imports'] })
      navigate('/observability/calls?view=langfuse')
    },
    onError: (error) => showToast(getApiErrorMessage(error, 'Failed to delete import.'), 'error'),
  })

  return (
    <div className="space-y-4">
      <ToastContainer />
      <div className="flex items-center justify-between">
        <Link
          to="/observability/calls?view=langfuse"
          className="inline-flex items-center gap-1 text-sm text-primary-600 hover:text-primary-700"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to Langfuse imports
        </Link>
        <div className="flex items-center gap-2">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => {
              void jobQuery.refetch()
              void tracesQuery.refetch()
            }}
            leftIcon={<RefreshCw className="h-4 w-4" />}
          >
            Refresh
          </Button>
          {job?.status === 'running' && (
            <Button
              variant="outline"
              size="sm"
              onClick={() =>
                apiClient.pauseLangfuseImport(job.id).then(() => {
                  void queryClient.invalidateQueries({ queryKey: ['langfuse-import', jobId] })
                })
              }
            >
              Pause
            </Button>
          )}
          {canResume && (
            <Button
              variant="primary"
              size="sm"
              onClick={() =>
                apiClient.resumeLangfuseImport(job.id).then(() => {
                  void queryClient.invalidateQueries({ queryKey: ['langfuse-import', jobId] })
                })
              }
            >
              Resume
            </Button>
          )}
          <Button
            variant="ghost"
            size="sm"
            leftIcon={<Trash2 className="h-4 w-4" />}
            onClick={() => setConfirmDeleteImport(true)}
            className="text-red-600 hover:bg-red-50 hover:text-red-700"
          >
            Delete Import
          </Button>
        </div>
      </div>

      {jobQuery.isLoading ? (
        <div className="rounded-lg border border-gray-200 bg-white p-12 text-center text-sm text-gray-500">
          <Loader className="mx-auto mb-2 h-5 w-5 animate-spin text-primary-500" />
          Loading import…
        </div>
      ) : (
        <>
          <div className="rounded-lg bg-white p-4 shadow">
            <div className="min-w-0">
              <h1 className="truncate text-2xl font-bold text-gray-900">{importTitle}</h1>
              <div className="mt-2 flex min-w-0 max-w-full flex-wrap items-baseline gap-x-3 gap-y-1 text-sm text-gray-600">
                {job?.status && <StatusBadge status={job.status} />}
                <AuditMetaChip
                  label="Project"
                  value={job?.discovery?.project?.name || job?.discovery?.project?.id}
                />
                <AuditMetaChip label="Dataset" value={job?.dataset} />
                <AuditMetaChip label="Created" value={formatWhen(job?.created_at)} />
                <AuditMetaChip label="Created by" value={job?.created_by_email} />
                {job?.finished_at ? (
                  <AuditMetaChip label="Finished" value={formatWhen(job.finished_at)} />
                ) : null}
              </div>
            </div>

            {job?.status && (
              <div className="mt-4">
                <LangfuseStageTracker
                  embedded
                  status={job.status}
                  windowsCompleted={job.windows_completed}
                  windowsTotal={job.windows_total}
                  currentWindowStatus={job.current_window_status}
                />
              </div>
            )}

            <div className="mt-4 rounded-lg border border-slate-200 bg-slate-50/80 p-3 shadow-sm">
              <div className="mb-2.5 flex items-center justify-between border-b border-slate-200 pb-2">
                <h3 className="text-sm font-semibold text-slate-900">Observation import</h3>
                <span className="text-sm font-semibold text-slate-900">{importPercent(job)}%</span>
              </div>
              <CallImportProgressBar
                total={job?.observations_total ?? 0}
                completed={job?.observations_written ?? 0}
                failed={job?.status === 'failed' ? 1 : 0}
              />
              {job?.current_window_status && job.status !== 'completed' ? (
                <p className="mt-2 text-xs text-gray-600">
                  Current window {job.current_window_status}
                  {job.status === 'paused' ? ' · paused' : ''}
                </p>
              ) : null}
              <div className="mt-2.5 grid grid-cols-3 gap-2 text-center text-xs">
                <div className="rounded-md border border-slate-100 bg-white p-2">
                  <div className="text-gray-500">Total</div>
                  <div className="font-semibold text-gray-900">{job?.observations_total ?? 0}</div>
                </div>
                <div className="rounded-md border border-green-100 bg-white p-2">
                  <div className="text-green-700">Written</div>
                  <div className="font-semibold text-green-800">{job?.observations_written ?? 0}</div>
                </div>
                <div className="rounded-md border border-slate-100 bg-white p-2">
                  <div className="text-gray-500">Traces</div>
                  <div className="font-semibold text-gray-900">{job?.traces_written ?? 0}</div>
                </div>
              </div>
            </div>
          </div>

          {job?.last_error && (
            <div
              className={`flex items-start gap-3 rounded-lg border px-4 py-3 text-sm ${retrying
                  ? 'border-amber-200 bg-amber-50 text-amber-900'
                  : 'border-red-200 bg-red-50 text-red-800'
                }`}
            >
              <AlertCircle className="mt-0.5 h-4 w-4 flex-shrink-0" />
              <div className="min-w-0">
                <div className="font-medium">{retrying ? 'Import is retrying' : 'Import needs attention'}</div>
                <p className="mt-1">{job.last_error}</p>
                {canResume && (
                  <p className="mt-1 text-xs">Resume continues from the last copied window.</p>
                )}
              </div>
            </div>
          )}

          <div className="overflow-hidden rounded-lg border border-gray-200 bg-white shadow">
            <div className="flex flex-col gap-3 border-b border-gray-200 px-6 py-3 lg:flex-row lg:items-center lg:justify-between">
              <h2 className="text-lg font-semibold text-gray-900">Traces in this import</h2>
              <div className="flex flex-wrap items-center gap-2">
                <input
                  type="search"
                  value={search}
                  onChange={(e) => {
                    setSearch(e.target.value)
                    setPage(1)
                  }}
                  placeholder="Search name or ID…"
                  className="rounded-md border border-gray-300 px-3 py-1.5 text-sm"
                />
                <select
                  value={environment}
                  onChange={(e) => {
                    setEnvironment(e.target.value)
                    setPage(1)
                  }}
                  className="rounded-md border border-gray-300 px-3 py-1.5 text-sm"
                >
                  <option value="all">All environments</option>
                  {environments.map((value) => (
                    <option key={value} value={value}>
                      {value}
                    </option>
                  ))}
                </select>
                <select
                  value={pageSize}
                  onChange={(e) => {
                    setPageSize(Number(e.target.value) as (typeof PAGE_SIZE_OPTIONS)[number])
                    setPage(1)
                  }}
                  className="rounded-md border border-gray-300 px-3 py-1.5 text-sm"
                  aria-label="Traces per page"
                >
                  {PAGE_SIZE_OPTIONS.map((size) => (
                    <option key={size} value={size}>
                      {size} / page
                    </option>
                  ))}
                </select>
              </div>
            </div>
            {tracesQuery.isLoading ? (
              <div className="p-10 text-center text-sm text-gray-500">Loading traces…</div>
            ) : traces.length === 0 ? (
              <div className="p-10 text-center text-sm text-gray-500">
                {job?.status === 'running' || job?.status === 'pending'
                  ? 'Traces will appear here as this import writes them.'
                  : search || environment !== 'all'
                    ? 'No traces match this filter.'
                    : 'No traces were written for this import.'}
              </div>
            ) : (
              <>
                <div className="overflow-hidden">
                  <table className="w-full table-fixed divide-y divide-gray-200">
                    <thead className="bg-gray-50">
                      <tr>
                        <th className="w-[34%] px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                          Trace
                        </th>
                        <th className="w-[16%] px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                          Environment
                        </th>
                        <th className="w-[14%] px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                          Duration
                        </th>
                        <th className="w-[18%] px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                          Started
                        </th>
                        <th className="w-[10%] px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                          Observations
                        </th>
                        <th className="w-[8%] px-4 py-3 text-right text-xs font-medium uppercase tracking-wider text-gray-500">
                          Actions
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-200 bg-white">
                      {traces.map((trace) => (
                        <tr
                          key={trace.id}
                          className="cursor-pointer hover:bg-gray-50"
                          onClick={() => setSelectedTraceId(trace.id)}
                        >
                          <td className="px-4 py-3">
                            <div className="truncate text-sm font-semibold text-gray-900">
                              {trace.name || 'Untitled trace'}
                            </div>
                          </td>
                          <td className="truncate px-4 py-3 text-sm text-gray-700">
                            {trace.environment || '—'}
                          </td>
                          <td className="truncate px-4 py-3 text-sm text-gray-700">
                            {formatDuration(trace.duration_ms)}
                          </td>
                          <td className="truncate px-4 py-3 text-sm text-gray-500">
                            {formatWhen(trace.started_at)}
                          </td>
                          <td className="truncate px-4 py-3 text-sm text-gray-700">
                            {trace.span_count ?? 0}
                          </td>
                          <td
                            className="px-4 py-3 text-right"
                            onClick={(e) => e.stopPropagation()}
                          >
                            <button
                              type="button"
                              aria-label={`Delete ${trace.name || 'trace'}`}
                              className="rounded-lg p-1.5 text-gray-400 hover:bg-rose-50 hover:text-rose-600"
                              onClick={() => setPendingTrace(trace)}
                            >
                              <Trash2 className="h-4 w-4" />
                            </button>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <TableListPagination
                  page={page}
                  pageCount={pageCount}
                  total={total}
                  pageSize={pageSize}
                  onPrev={() => setPage((current) => Math.max(1, current - 1))}
                  onNext={() => setPage((current) => Math.min(pageCount, current + 1))}
                />
              </>
            )}
          </div>
        </>
      )}

      <LangfuseTraceDrawer
        open={Boolean(selectedTraceId)}
        traceId={selectedTraceId}
        onClose={() => setSelectedTraceId(null)}
      />

      <ConfirmModal
        isOpen={Boolean(pendingTrace)}
        title="Delete imported trace?"
        description={`“${pendingTrace?.name || pendingTrace?.external_trace_id || 'This trace'}” and its observations will be permanently removed from this workspace.`}
        confirmLabel="Delete"
        confirmPhrase="confirm"
        variant="danger"
        isLoading={deleteTraceMutation.isPending}
        onCancel={() => {
          if (!deleteTraceMutation.isPending) setPendingTrace(null)
        }}
        onConfirm={() => pendingTrace && deleteTraceMutation.mutate(pendingTrace.id)}
      />
      <ConfirmModal
        isOpen={confirmDeleteImport}
        title="Delete Langfuse import?"
        description="This permanently deletes the import job and every trace it wrote into this workspace. This cannot be undone."
        confirmLabel="Delete"
        confirmPhrase="confirm"
        variant="danger"
        isLoading={deleteImportMutation.isPending}
        onCancel={() => {
          if (!deleteImportMutation.isPending) setConfirmDeleteImport(false)
        }}
        onConfirm={() => deleteImportMutation.mutate()}
      />
    </div>
  )
}
