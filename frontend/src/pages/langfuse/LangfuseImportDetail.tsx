import { useEffect, useMemo, useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { AlertCircle, ArrowLeft, BarChart3, Loader, RefreshCw, Trash2 } from 'lucide-react'
import { apiClient } from '../../lib/api'
import { getApiErrorMessage } from '../../lib/apiErrors'
import Button from '../../components/Button'
import ConfirmModal from '../../components/ConfirmModal'
import StatusBadge from '../../components/shared/StatusBadge'
import { AuditMetaChip } from '../../components/callImports/AuditMetaChips'
import TableListPagination from '../../components/TableListPagination'
import CallImportProgressBar from './CallImportProgressBar'
import { useToast } from '../../hooks/useToast'
import LangfuseStageTracker from './LangfuseStageTracker'
import LangfuseTraceDrawer from './LangfuseTraceDrawer'
import { formatDuration, formatWhen, type LangfuseTraceListItem } from './langfuseUi'
import RunTraceEvaluationModal from '../traceEvaluations/RunTraceEvaluationModal'
import TraceEvaluationRunsTable from '../traceEvaluations/TraceEvaluationRunsTable'
import TraceSourceInsightsDashboard from '../traceEvaluations/TraceSourceInsightsDashboard'
import { type TraceEvaluationSummary } from '../traceEvaluations/traceEvalUi'
import LangfuseMark from './LangfuseMark'

const PAGE_SIZE_OPTIONS = [50, 100, 200] as const
const DEFAULT_PAGE_SIZE = 50
const ACTIVE_STATUSES = new Set(['pending', 'running', 'paused'])
const EVAL_IN_FLIGHT = new Set(['pending', 'materializing', 'running'])

type DetailTab = 'rows' | 'evaluations' | 'insights'

type ImportJob = {
  id: string
  name?: string | null
  dataset?: string | null
  provider?: string | null
  tags?: string[] | null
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
  include_io?: boolean
  eval_config?: { enabled?: boolean } | null
  latest_evaluation?: TraceEvaluationSummary | null
  latest_evaluation_id?: string | null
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
  const [searchParams, setSearchParams] = useSearchParams()
  const queryClient = useQueryClient()
  const { showToast, ToastContainer } = useToast()
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState<(typeof PAGE_SIZE_OPTIONS)[number]>(DEFAULT_PAGE_SIZE)
  const [evalPage, setEvalPage] = useState(1)
  const [evalPageSize, setEvalPageSize] = useState<(typeof PAGE_SIZE_OPTIONS)[number]>(DEFAULT_PAGE_SIZE)
  const [search, setSearch] = useState('')
  const [environment, setEnvironment] = useState('all')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [pendingTrace, setPendingTrace] = useState<LangfuseTraceListItem | null>(null)
  const [selectedTraceId, setSelectedTraceId] = useState<string | null>(searchParams.get('trace'))
  const [confirmDeleteImport, setConfirmDeleteImport] = useState(false)
  const tabParam = searchParams.get('tab')
  const detailTab: DetailTab = tabParam === 'evaluations' || tabParam === 'insights' ? tabParam : 'rows'
  const [evalModalOpen, setEvalModalOpen] = useState(false)

  const setDetailTab = (tab: DetailTab) => {
    const next = new URLSearchParams(searchParams)
    if (tab === 'rows') next.delete('tab')
    else next.set('tab', tab)
    setSearchParams(next, { replace: true })
  }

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
      const data = query.state.data as ImportJob | undefined
      if (data?.status && ACTIVE_STATUSES.has(data.status)) return 4000
      if (data?.latest_evaluation?.status && EVAL_IN_FLIGHT.has(data.latest_evaluation.status)) return 4000
      if (data?.status === 'completed' && data.eval_config?.enabled && !data.latest_evaluation_id) return 4000
      return false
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
    refetchInterval: inFlight || EVAL_IN_FLIGHT.has(job?.latest_evaluation?.status || '') ? 8_000 : false,
  })

  useEffect(() => {
    if (inFlight) return
    void queryClient.invalidateQueries({ queryKey: ['langfuse-import-traces', jobId] })
  }, [inFlight, jobId, queryClient])

  const traces = (tracesQuery.data?.items || []) as LangfuseTraceListItem[]
  const evaluationsQuery = useQuery({
    queryKey: ['langfuse-import-evaluations', jobId, evalPage, evalPageSize],
    queryFn: () =>
      apiClient.listTraceEvaluationRuns({
        langfuse_import_job_id: jobId,
        skip: (evalPage - 1) * evalPageSize,
        limit: evalPageSize,
      }),
    enabled: Boolean(jobId),
    refetchInterval: 5000,
  })
  const evalTotal = evaluationsQuery.data?.total || 0
  const evalPageCount = Math.max(1, Math.ceil(evalTotal / evalPageSize))
  const total = tracesQuery.data?.total || 0
  const pageCount = Math.max(1, Math.ceil(total / pageSize))
  const environments = useMemo(() => {
    const values = new Set((tracesQuery.data?.environments || []) as string[])
    if (environment !== 'all') values.add(environment)
    return Array.from(values)
  }, [tracesQuery.data?.environments, environment])

  const insightsQuery = useQuery({
    queryKey: ['langfuse-import-insights', jobId],
    queryFn: () => apiClient.getLangfuseImportInsights(jobId || ''),
    enabled: Boolean(jobId) && detailTab === 'insights',
  })

  useEffect(() => {
    if (page > pageCount) setPage(pageCount)
  }, [page, pageCount])
  useEffect(() => {
    if (evalPage > evalPageCount) setEvalPage(evalPageCount)
  }, [evalPage, evalPageCount])
  useEffect(() => {
    const traceId = searchParams.get('trace')
    if (traceId) setSelectedTraceId(traceId)
  }, [searchParams])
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
  const cancelEvalMutation = useMutation({
    mutationFn: (runId: string) => apiClient.cancelTraceEvaluationRun(runId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['langfuse-import-evaluations', jobId] })
      void queryClient.invalidateQueries({ queryKey: ['langfuse-import', jobId] })
    },
  })
  const pauseMutation = useMutation({
    mutationFn: () => apiClient.pauseLangfuseImport(jobId || ''),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['langfuse-import', jobId] }),
    onError: (error) => showToast(getApiErrorMessage(error, 'Could not pause this import.'), 'error'),
  })
  const resumeMutation = useMutation({
    mutationFn: () => apiClient.resumeLangfuseImport(jobId || ''),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['langfuse-import', jobId] }),
    onError: (error) => showToast(getApiErrorMessage(error, 'Could not resume this import.'), 'error'),
  })
  const [manualRefreshing, setManualRefreshing] = useState(false)
  const refresh = async () => {
    if (manualRefreshing) return
    setManualRefreshing(true)
    try {
      await Promise.all([
        jobQuery.refetch(),
        tracesQuery.refetch(),
        evaluationsQuery.refetch(),
        insightsQuery.refetch(),
      ])
    } finally {
      setManualRefreshing(false)
    }
  }

  return (
    <div className="space-y-4">
      <ToastContainer />
      <div className="flex items-center justify-between">
        <Link
          to="/observability/calls?view=langfuse"
          className="inline-flex items-center gap-1 text-sm text-primary-600 hover:text-primary-700"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to 3P imports
        </Link>
        <div className="flex items-center gap-2">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void refresh()}
            isLoading={manualRefreshing}
            leftIcon={<RefreshCw className="h-4 w-4" />}
          >
            Refresh
          </Button>
          {job?.status === 'running' && (
            <Button
              variant="outline"
              size="sm"
              isLoading={pauseMutation.isPending}
              onClick={() => pauseMutation.mutate()}
            >
              Pause
            </Button>
          )}
          {canResume && (
            <Button
              variant="primary"
              size="sm"
              isLoading={resumeMutation.isPending}
              onClick={() => resumeMutation.mutate()}
            >
              Resume
            </Button>
          )}
          <Button
            variant="primary"
            size="sm"
            disabled={job?.status !== 'completed' || job?.include_io === false}
            title={
              job?.status !== 'completed'
                ? 'Wait until the import finishes copying observations'
                : job?.include_io === false
                  ? 'Input and output bodies are required for evaluation'
                  : undefined
            }
            onClick={() => setEvalModalOpen(true)}
          >
            Run Evaluation
          </Button>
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
              <h1 className="flex min-w-0 items-center gap-2 truncate text-2xl font-bold text-gray-900">
                <LangfuseMark className="h-6 w-6" />
                <span className="truncate">{importTitle}</span>
              </h1>
              <div className="mt-2 flex min-w-0 max-w-full flex-wrap items-baseline gap-x-3 gap-y-1 text-sm text-gray-600">
                {job?.status && <StatusBadge status={job.status} />}
                <AuditMetaChip
                  label="Project"
                  value={job?.discovery?.project?.name || job?.discovery?.project?.id}
                />
                <span className="inline-flex items-center gap-1.5 text-sm text-gray-600">
                  <span className="text-gray-500">Provider:</span>
                  <LangfuseMark className="h-4 w-4" withLabel />
                </span>
                <AuditMetaChip label="Dataset" value={job?.dataset} />
                <AuditMetaChip label="Tags" value={job?.tags?.length ? job.tags.join(', ') : undefined} />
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
                  evaluation={job.latest_evaluation}
                />
              </div>
            )}

            <div className={`mt-4 grid gap-3 ${job?.latest_evaluation ? 'lg:grid-cols-2' : 'grid-cols-1'}`}>
              <div className="rounded-lg border border-slate-200 bg-slate-50/80 p-3 shadow-sm">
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
              {job?.latest_evaluation && (
                <div className="rounded-lg border border-emerald-200 bg-emerald-50/50 p-3 shadow-sm">
                  <h3 className="mb-2.5 border-b border-emerald-200 pb-2 text-sm font-semibold text-emerald-950">
                    Evaluation progress
                  </h3>
                  <CallImportProgressBar
                    total={job.latest_evaluation.total_rows || 0}
                    completed={(job.latest_evaluation.completed_rows || 0) + (job.latest_evaluation.skipped_rows || 0)}
                    failed={job.latest_evaluation.failed_rows || 0}
                  />
                  <div className="mt-2.5 grid grid-cols-3 gap-2 text-center text-xs">
                    <div className="rounded-md border border-emerald-100 bg-white p-2">
                      <div className="text-gray-500">Total</div>
                      <div className="font-semibold text-gray-900">{job.latest_evaluation.total_rows ?? 0}</div>
                    </div>
                    <div className="rounded-md border border-green-100 bg-white p-2">
                      <div className="text-green-700">Completed</div>
                      <div className="font-semibold text-green-800">{job.latest_evaluation.completed_rows ?? 0}</div>
                    </div>
                    <div className="rounded-md border border-red-100 bg-white p-2">
                      <div className="text-red-700">Failed</div>
                      <div className="font-semibold text-red-800">{job.latest_evaluation.failed_rows ?? 0}</div>
                    </div>
                  </div>
                </div>
              )}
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

          <div className="border-b border-gray-200">
            <nav className="-mb-px flex gap-6" aria-label="Langfuse import sections">
              <button
                type="button"
                onClick={() => setDetailTab('rows')}
                className={`whitespace-nowrap border-b-2 px-1 py-3 text-sm font-medium transition ${detailTab === 'rows'
                  ? 'border-primary-500 text-primary-600'
                  : 'border-transparent text-gray-500 hover:border-gray-300 hover:text-gray-700'
                  }`}
              >
                Rows
                <span className="ml-2 inline-flex items-center justify-center rounded-full bg-gray-100 px-2 py-0.5 text-xs font-medium text-gray-700">
                  {total}
                </span>
              </button>
              <button
                type="button"
                onClick={() => setDetailTab('evaluations')}
                className={`whitespace-nowrap border-b-2 px-1 py-3 text-sm font-medium transition ${detailTab === 'evaluations'
                  ? 'border-primary-500 text-primary-600'
                  : 'border-transparent text-gray-500 hover:border-gray-300 hover:text-gray-700'
                  }`}
              >
                Evaluations
                <span className="ml-2 inline-flex items-center justify-center rounded-full bg-gray-100 px-2 py-0.5 text-xs font-medium text-gray-700">
                  {evaluationsQuery.data?.total || 0}
                </span>
              </button>
              <button
                type="button"
                onClick={() => setDetailTab('insights')}
                className={`whitespace-nowrap border-b-2 px-1 py-3 text-sm font-medium transition ${detailTab === 'insights'
                  ? 'border-primary-500 text-primary-600'
                  : 'border-transparent text-gray-500 hover:border-gray-300 hover:text-gray-700'
                  }`}
              >
                <BarChart3 className="mr-1 -mt-0.5 inline h-3.5 w-3.5" />
                Insights
              </button>
            </nav>
          </div>

          <div className="overflow-hidden rounded-lg border border-gray-200 bg-white shadow">
            {detailTab === 'evaluations' ? (
              <div>
                <div className="border-b border-gray-200 px-6 py-4">
                  <h2 className="text-lg font-semibold text-gray-900">Evaluations</h2>
                  <p className="mt-0.5 text-xs text-gray-500">
                    Click a run to view progress, selected metrics, and scores. Use Run Evaluation to start a new run.
                  </p>
                </div>
                <TraceEvaluationRunsTable
                  runs={evaluationsQuery.data?.items || []}
                  detailPath={(run) => `/observability/calls/langfuse/imports/${jobId}/evaluations/${run.id}`}
                  onCancel={(runId) => cancelEvalMutation.mutate(runId)}
                  cancellingRunId={cancelEvalMutation.isPending ? cancelEvalMutation.variables : null}
                />
                <TableListPagination
                  page={evalPage}
                  pageCount={evalPageCount}
                  total={evalTotal}
                  pageSize={evalPageSize}
                  pageSizeOptions={PAGE_SIZE_OPTIONS}
                  onPageSizeChange={(next) => {
                    setEvalPageSize(next as (typeof PAGE_SIZE_OPTIONS)[number])
                    setEvalPage(1)
                  }}
                  onPrev={() => setEvalPage((current) => Math.max(1, current - 1))}
                  onNext={() => setEvalPage((current) => Math.min(evalPageCount, current + 1))}
                />
              </div>
            ) : detailTab === 'insights' ? (
              <TraceSourceInsightsDashboard
                loading={insightsQuery.isLoading}
                data={insightsQuery.data}
                description="Cross-run signals for this Langfuse import. Trend lines show each metric across every evaluation."
              />
            ) : (
              <>
                <div className="flex flex-col gap-3 border-b border-gray-200 px-6 py-3 lg:flex-row lg:items-center lg:justify-between">
                  <h2 className="text-lg font-semibold text-gray-900">Imported rows</h2>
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
                  </div>
                </div>
                {tracesQuery.isLoading ? (
                  <div className="p-10 text-center text-sm text-gray-500">Loading rows…</div>
                ) : traces.length === 0 ? (
                  <div className="p-10 text-center text-sm text-gray-500">
                    {job?.status === 'running' || job?.status === 'pending'
                      ? 'Rows will appear here as this import writes them.'
                      : search || environment !== 'all'
                        ? 'No rows match this filter.'
                        : 'No traces were written for this import.'}
                  </div>
                ) : (
                  <>
                    <div className="overflow-x-auto">
                      <table className="min-w-max w-full divide-y divide-gray-200">
                        <thead className="bg-gray-50">
                          <tr>
                            <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                              Trace
                            </th>
                            <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                              Environment
                            </th>
                            <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                              Duration
                            </th>
                            <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                              Started
                            </th>
                            <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                              Observations
                            </th>
                            <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                              Status
                            </th>
                            <th className="px-4 py-3 text-right text-xs font-medium uppercase tracking-wider text-gray-500">
                              Actions
                            </th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-gray-200 bg-white">
                          {traces.map((trace) => (
                            <tr
                              key={trace.id}
                              className="cursor-pointer hover:bg-gray-50"
                              onClick={() => {
                                setSelectedTraceId(trace.id)
                                const next = new URLSearchParams(searchParams)
                                next.set('trace', trace.id)
                                setSearchParams(next, { replace: true })
                              }}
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
                              <td className="px-4 py-3">
                                {trace.status ? (
                                  <StatusBadge status={trace.status} size="sm" />
                                ) : (
                                  <span className="text-sm text-gray-400">—</span>
                                )}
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
                      pageSizeOptions={PAGE_SIZE_OPTIONS}
                      onPageSizeChange={(next) => {
                        setPageSize(next as (typeof PAGE_SIZE_OPTIONS)[number])
                        setPage(1)
                      }}
                      onPrev={() => setPage((current) => Math.max(1, current - 1))}
                      onNext={() => setPage((current) => Math.min(pageCount, current + 1))}
                    />
                  </>
                )}
              </>
            )}
          </div>
        </>
      )}

      <LangfuseTraceDrawer
        open={Boolean(selectedTraceId)}
        traceId={selectedTraceId}
        onClose={() => {
          setSelectedTraceId(null)
          const next = new URLSearchParams(searchParams)
          next.delete('trace')
          setSearchParams(next, { replace: true })
        }}
        showEvaluation={false}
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
      <RunTraceEvaluationModal
        open={evalModalOpen}
        onClose={() => setEvalModalOpen(false)}
        mode="langfuse_import"
        langfuseImportJobId={jobId}
        includeIo={job?.include_io !== false}
        onStarted={() => {
          void queryClient.invalidateQueries({ queryKey: ['langfuse-import', jobId] })
          void queryClient.invalidateQueries({ queryKey: ['langfuse-import-evaluations', jobId] })
          setDetailTab('evaluations')
        }}
      />
    </div>
  )
}
