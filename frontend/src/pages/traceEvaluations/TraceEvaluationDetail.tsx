import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeft, RefreshCw, RotateCw, XCircle } from 'lucide-react'
import { apiClient } from '../../lib/api'
import { getApiErrorMessage } from '../../lib/apiErrors'
import Button from '../../components/Button'
import ConfirmModal from '../../components/ConfirmModal'
import StatusBadge from '../../components/shared/StatusBadge'
import TableListPagination from '../../components/TableListPagination'
import CallImportProgressBar from '../langfuse/CallImportProgressBar'
import { formatWhen } from '../langfuse/langfuseUi'
import { AuditMetaChip } from '../../components/callImports/AuditMetaChips'
import { useToast } from '../../hooks/useToast'
import TraceEvaluationInsightsPanel from './TraceEvaluationInsightsPanel'
import TraceEvaluationRowDrawer from './TraceEvaluationRowDrawer'
import TraceEvaluationSplitLayout from './TraceEvaluationSplitLayout'
import TraceEvaluationVisualizationsPanel from './TraceEvaluationVisualizationsPanel'
import { formatMetricScoreValue, formatWindowRange, type TraceMetricScore } from './traceEvalUi'

type Tab = 'table' | 'visualizations' | 'insights'

function rationaleText(score?: TraceMetricScore | null): string | undefined {
  const text = score?.rationale?.trim()
  return text || undefined
}

export default function TraceEvaluationDetail() {
  const { evalId, jobId } = useParams()
  const queryClient = useQueryClient()
  const [tab, setTab] = useState<Tab>('table')
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(50)
  const [status, setStatus] = useState('all')
  const [selectedRowId, setSelectedRowId] = useState<string | null>(null)
  const [retryConfirmOpen, setRetryConfirmOpen] = useState(false)
  const [abortConfirmOpen, setAbortConfirmOpen] = useState(false)
  const [rowsNeedPoll, setRowsNeedPoll] = useState(false)
  const [exportingCsv, setExportingCsv] = useState(false)
  const { showToast, ToastContainer } = useToast()

  const runQuery = useQuery({
    queryKey: ['trace-evaluation', evalId],
    queryFn: () => apiClient.getTraceEvaluationRun(evalId || ''),
    enabled: Boolean(evalId),
    refetchInterval: (query) =>
      rowsNeedPoll || ['pending', 'materializing', 'running'].includes(query.state.data?.status) ? 3000 : false,
  })
  const rowsQuery = useQuery({
    queryKey: ['trace-evaluation-rows', evalId, page, pageSize, status],
    queryFn: () =>
      apiClient.listTraceEvaluationRows(evalId || '', {
        skip: (page - 1) * pageSize,
        limit: pageSize,
        status: status === 'all' ? undefined : status,
      }),
    enabled: Boolean(evalId),
    refetchInterval: (query) => {
      const runActive = ['pending', 'materializing', 'running'].includes(runQuery.data?.status)
      const rowActive = (query.state.data?.items || []).some((row: { status?: string }) =>
        ['pending', 'running'].includes(row.status || ''),
      )
      return runActive || rowActive ? 4000 : false
    },
  })
  const metricsQuery = useQuery({
    queryKey: ['metrics', 'trace-eval-detail'],
    queryFn: () => apiClient.listMetrics(undefined, true),
  })

  const run = runQuery.data
  useEffect(() => {
    const active = (rowsQuery.data?.items || []).some((row: { status?: string }) =>
      ['pending', 'running'].includes(row.status || ''),
    )
    setRowsNeedPoll(active)
  }, [rowsQuery.data?.items])
  const invalidateRun = () => {
    void queryClient.invalidateQueries({ queryKey: ['trace-evaluation', evalId] })
    void queryClient.invalidateQueries({ queryKey: ['trace-evaluation-rows', evalId] })
    void queryClient.invalidateQueries({ queryKey: ['trace-evaluation-aggregate', evalId] })
  }
  const retryMutation = useMutation({
    mutationFn: () => apiClient.retryTraceEvaluationRun(evalId || ''),
    onSuccess: () => {
      setRetryConfirmOpen(false)
      invalidateRun()
    },
  })
  const retryRowMutation = useMutation({
    mutationFn: (rowId: string) => apiClient.retryTraceEvaluationRow(evalId || '', rowId),
    onSuccess: invalidateRun,
  })
  const cancelMutation = useMutation({
    mutationFn: () => apiClient.cancelTraceEvaluationRun(evalId || ''),
    onSuccess: () => {
      setAbortConfirmOpen(false)
      invalidateRun()
    },
  })
  const insightsMutation = useMutation({
    mutationFn: () => apiClient.generateTraceEvaluationInsights(evalId || ''),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['trace-evaluation', evalId] }),
  })

  const backTo = jobId
    ? `/observability/calls/langfuse/imports/${jobId}?tab=evaluations`
    : '/observability/calls?section=evaluations'
  const pageCount = Math.max(1, Math.ceil((rowsQuery.data?.total || 0) / pageSize))
  const inFlight = ['pending', 'materializing', 'running'].includes(run?.status)
  const unfinishedRows = Math.max(
    0,
    (run?.total_rows || 0) - (run?.completed_rows || 0) - (run?.skipped_rows || 0),
  )
  const canRetryUnfinished = !inFlight && unfinishedRows > 0
  const metricColumns = useMemo(() => {
    const selected = (run?.selected_metric_ids || []) as string[]
    const catalog = (metricsQuery.data || []) as Array<{ id: string; name: string; capture_rationale?: boolean }>
    const names = new Map(catalog.map((metric) => [metric.id, metric.name]))
    const rationaleEnabled = new Map(catalog.map((metric) => [metric.id, Boolean(metric.capture_rationale)]))
    const fromRows = new Map<string, string>()
    for (const row of rowsQuery.data?.items || []) {
      const scores = (row.metric_scores || {}) as Record<string, TraceMetricScore>
      for (const [metricId, score] of Object.entries(scores)) {
        if (metricId.startsWith('__')) continue
        if (!fromRows.has(metricId)) fromRows.set(metricId, score.metric_name || names.get(metricId) || metricId)
      }
    }
    const ids = selected.length ? selected : Array.from(fromRows.keys())
    return ids.map((id) => {
      const hasRowRationale = (rowsQuery.data?.items || []).some((row: any) => {
        const rationale = row.metric_scores?.[id]?.rationale
        return typeof rationale === 'string' && rationale.trim()
      })
      return {
        id,
        name: names.get(id) || fromRows.get(id) || id.slice(0, 8),
        showRationale: Boolean(rationaleEnabled.get(id) || hasRowRationale),
      }
    })
  }, [metricsQuery.data, rowsQuery.data?.items, run?.selected_metric_ids])
  const rationaleColumns = metricColumns.filter((metric) => metric.showRationale)
  const selectedRow = useMemo(() => {
    if (!selectedRowId) return null
    return ((rowsQuery.data?.items || []) as Array<Record<string, any>>).find((row) => row.id === selectedRowId) || null
  }, [rowsQuery.data?.items, selectedRowId])

  const exportCsv = async () => {
    if (exportingCsv) return
    setExportingCsv(true)
    try {
      const blob = await apiClient.exportTraceEvaluationRun(evalId || '')
      const url = URL.createObjectURL(blob)
      const link = document.createElement('a')
      link.href = url
      link.download = `trace-evaluation-${evalId}.csv`
      link.click()
      URL.revokeObjectURL(url)
    } catch (error) {
      showToast(getApiErrorMessage(error, 'Could not download this evaluation CSV.'), 'error')
    } finally {
      setExportingCsv(false)
    }
  }

  const [manualRefreshing, setManualRefreshing] = useState(false)
  const refresh = async () => {
    if (manualRefreshing) return
    setManualRefreshing(true)
    try {
      await Promise.all([
        runQuery.refetch(),
        rowsQuery.refetch(),
        queryClient.invalidateQueries({ queryKey: ['trace-evaluation-aggregate', evalId] }),
      ])
    } finally {
      setManualRefreshing(false)
    }
  }

  const retryLabel =
    (run?.failed_rows || 0) > 0 && unfinishedRows === (run?.failed_rows || 0)
      ? `Retry failed (${run.failed_rows})`
      : `Retry unfinished (${unfinishedRows})`

  return (
    <div className="space-y-4">
      <ToastContainer />
      <div className="flex items-center justify-between gap-3">
        <Link to={backTo} className="inline-flex items-center gap-1 text-sm text-primary-600 hover:text-primary-700">
          <ArrowLeft className="h-4 w-4" />
          {jobId ? 'Back to import' : 'Back to Calls'}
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
          {inFlight && (
            <Button
              variant="outline"
              size="sm"
              leftIcon={<XCircle className="h-4 w-4" />}
              onClick={() => setAbortConfirmOpen(true)}
              isLoading={cancelMutation.isPending}
              className="border-amber-200 text-amber-700 hover:bg-amber-50 hover:text-amber-800"
            >
              Abort run
            </Button>
          )}
          {canRetryUnfinished && (
            <Button
              variant="outline"
              size="sm"
              leftIcon={<RotateCw className="h-4 w-4" />}
              onClick={() => setRetryConfirmOpen(true)}
              isLoading={retryMutation.isPending}
              className="border-amber-200 text-amber-700 hover:bg-amber-50 hover:text-amber-800"
            >
              {retryLabel}
            </Button>
          )}
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void exportCsv()}
            isLoading={exportingCsv}
            disabled={exportingCsv}
          >
            {exportingCsv ? 'Preparing CSV…' : 'Download CSV'}
          </Button>
        </div>
      </div>

      <div className="rounded-lg bg-white p-4 shadow">
        <h1 className="text-2xl font-bold text-gray-900">{run?.name || 'Trace evaluation'}</h1>
        <div className="mt-1 font-mono text-xs text-gray-500">{run?.id}</div>
        <div className="mt-3 flex flex-wrap items-baseline gap-x-3 gap-y-1 text-sm text-gray-600">
          {run?.status && <StatusBadge status={run.status} />}
          <AuditMetaChip
            label="Judge"
            value={run?.llm_model ? `${run.llm_provider ? `${run.llm_provider} · ` : ''}${run.llm_model}` : undefined}
          />
          <AuditMetaChip label="Run by" value={run?.created_by_email} />
          <AuditMetaChip label="Window" value={formatWindowRange(run?.window_start, run?.window_end) || undefined} />
          <AuditMetaChip label="Started" value={run?.started_at ? formatWhen(run.started_at) : undefined} />
          {run?.finished_at ? <AuditMetaChip label="Finished" value={formatWhen(run.finished_at)} /> : null}
        </div>
        {metricColumns.length > 0 && (
          <div className="mt-3 flex flex-wrap gap-1.5">
            {metricColumns.map((metric) => (
              <span key={metric.id} className="rounded-full bg-gray-100 px-2 py-0.5 text-xs font-medium text-gray-700">
                {metric.name}
              </span>
            ))}
          </div>
        )}

        <div className="mt-4 max-w-xl rounded-lg border border-emerald-200 bg-emerald-50/50 p-3 shadow-sm">
          <h3 className="mb-2.5 border-b border-emerald-200 pb-2 text-sm font-semibold text-emerald-950">
            Evaluation progress
          </h3>
          <CallImportProgressBar
            total={run?.total_rows || 0}
            completed={(run?.completed_rows || 0) + (run?.skipped_rows || 0)}
            failed={run?.failed_rows || 0}
          />
          <div className="mt-2.5 grid grid-cols-4 gap-2 text-center text-xs">
            <div className="rounded-md border border-emerald-100 bg-white p-2">
              <div className="text-gray-500">Total</div>
              <div className="font-semibold text-gray-900">{run?.total_rows ?? 0}</div>
            </div>
            <div className="rounded-md border border-green-100 bg-white p-2">
              <div className="text-green-700">Completed</div>
              <div className="font-semibold text-green-800">{run?.completed_rows ?? 0}</div>
            </div>
            <div className="rounded-md border border-amber-100 bg-white p-2">
              <div className="text-amber-700">Skipped</div>
              <div className="font-semibold text-amber-800">{run?.skipped_rows ?? 0}</div>
            </div>
            <div className="rounded-md border border-red-100 bg-white p-2">
              <div className="text-red-700">Failed</div>
              <div className="font-semibold text-red-800">{run?.failed_rows ?? 0}</div>
            </div>
          </div>
          {run?.inference_mode === 'batch' && (
            <p className="mt-2 text-center text-[11px] text-emerald-900/80">
              Batch inference {run.batch_collecting ? 'is collecting rows' : 'has been submitted to the provider'}.
            </p>
          )}
        </div>
        {runQuery.isError && (
          <p className="mt-3 text-sm text-red-600">{getApiErrorMessage(runQuery.error, 'Could not load this evaluation.')}</p>
        )}
      </div>

      <div className="rounded-lg border border-gray-200 bg-white shadow">
        <div className="flex shrink-0 gap-6 border-b border-gray-200 px-6">
          {(
            [
              ['table', 'Rows'],
              ['visualizations', 'Visualizations'],
              ['insights', 'Insights'],
            ] as Array<[Tab, string]>
          ).map(([item, label]) => (
            <button
              key={item}
              type="button"
              className={`border-b-2 py-3 text-sm font-medium ${tab === item ? 'border-primary-500 text-primary-600' : 'border-transparent text-gray-500 hover:text-gray-700'
                }`}
              onClick={() => setTab(item)}
            >
              {label}
            </button>
          ))}
        </div>
        {tab === 'table' && (
          <div>
            <div className="flex items-center justify-between gap-3 px-6 py-3">
              <p className="text-sm text-gray-500">Click a row to inspect metric scores and rationale.</p>
              <select
                className="rounded-md border border-gray-300 px-2 py-1 text-sm"
                value={status}
                onChange={(event) => {
                  setStatus(event.target.value)
                  setPage(1)
                  setSelectedRowId(null)
                }}
              >
                <option value="all">All statuses</option>
                <option value="completed">Completed</option>
                <option value="failed">Failed</option>
                <option value="skipped">Skipped</option>
                <option value="cancelled">Cancelled</option>
                <option value="running">Running</option>
                <option value="pending">Pending</option>
              </select>
            </div>
            <div className="px-4 pb-4">
              <TraceEvaluationSplitLayout
                panelOpen={Boolean(selectedRow)}
                panel={
                  selectedRow ? (
                    <TraceEvaluationRowDrawer
                      row={selectedRow}
                      runId={evalId}
                      jobId={jobId || run?.langfuse_import_job_id}
                      onClose={() => setSelectedRowId(null)}
                    />
                  ) : null
                }
                list={
                  <div className={selectedRow ? 'flex h-full min-h-0 flex-col' : 'min-h-[calc(100vh-16rem)]'}>
                    <div className={selectedRow ? 'min-h-0 flex-1 overflow-auto' : 'min-h-[calc(100vh-18rem)] overflow-x-auto'}>
                      {metricColumns.length > 1 && (
                        <p className="mb-2 text-[11px] text-gray-500">
                          Scroll the table horizontally to see each metric score and its LLM rationale.
                        </p>
                      )}
                      <table className="min-w-max w-full divide-y divide-gray-200">
                        <thead className="bg-gray-50">
                          <tr>
                            <th className="sticky left-0 z-10 bg-gray-50 px-3 py-3 text-left text-xs font-medium uppercase text-gray-500">
                              #
                            </th>
                            <th className="px-3 py-3 text-left text-xs font-medium uppercase text-gray-500">Trace</th>
                            <th className="px-3 py-3 text-left text-xs font-medium uppercase text-gray-500">Status</th>
                            {metricColumns.map((metric) => (
                              <th key={metric.id} className="px-3 py-3 text-left text-xs font-medium text-gray-500">
                                <span className="flex flex-col items-start leading-tight">
                                  <span className="max-w-[220px] truncate text-xs font-medium text-gray-700">{metric.name}</span>
                                  <span className="mt-0.5 text-[10px] font-normal uppercase text-gray-400">Score</span>
                                </span>
                              </th>
                            ))}
                            {rationaleColumns.map((metric) => (
                              <th key={`${metric.id}-rationale`} className="px-3 py-3 text-left text-xs font-medium text-gray-500">
                                <span className="flex flex-col items-start leading-tight">
                                  <span className="max-w-[240px] truncate text-xs font-medium text-gray-700">
                                    {metric.name} <span className="text-gray-400">- LLM Rationale</span>
                                  </span>
                                </span>
                              </th>
                            ))}
                            <th className="px-3 py-3 text-right text-xs font-medium uppercase text-gray-500"> </th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-gray-200 bg-white">
                          {(rowsQuery.data?.items || []).map((row: any, index: number) => (
                            <tr
                              key={row.id}
                              onClick={() => setSelectedRowId((prev) => (prev === row.id ? null : row.id))}
                              className={`cursor-pointer align-top transition hover:bg-primary-50/40 ${selectedRowId === row.id ? 'bg-primary-50/60' : ''
                                }`}
                            >
                              <td className="sticky left-0 z-10 bg-inherit px-3 py-4 text-sm text-gray-600">
                                {(page - 1) * pageSize + index + 1}
                              </td>
                              <td className="px-3 py-4">
                                <div className="max-w-[220px] truncate text-sm font-semibold text-gray-900">
                                  {row.name || row.external_ref || 'Untitled trace'}
                                </div>
                                {row.external_ref && row.name ? (
                                  <div className="mt-0.5 max-w-[220px] truncate font-mono text-[11px] text-gray-500" title={row.external_ref}>
                                    {row.external_ref}
                                  </div>
                                ) : null}
                              </td>
                              <td className="px-3 py-4 whitespace-nowrap">
                                <StatusBadge status={row.status} size="sm" />
                                {row.error_message && ['skipped', 'failed', 'cancelled'].includes(row.status) ? (
                                  <div className="mt-1 max-w-[180px] truncate text-[11px] text-gray-500" title={row.error_message}>
                                    {row.error_message}
                                  </div>
                                ) : null}
                              </td>
                              {metricColumns.map((metric) => {
                                const score = row.metric_scores?.[metric.id] as TraceMetricScore | undefined
                                return (
                                  <td key={metric.id} className="px-3 py-4 text-sm font-medium text-gray-800 whitespace-nowrap">
                                    {row.status === 'failed' || row.status === 'skipped' || row.status === 'cancelled'
                                      ? '—'
                                      : formatMetricScoreValue(score)}
                                  </td>
                                )
                              })}
                              {rationaleColumns.map((metric) => {
                                const score = row.metric_scores?.[metric.id] as TraceMetricScore | undefined
                                const rationale = rationaleText(score)
                                return (
                                  <td
                                    key={`${metric.id}-rationale`}
                                    className="max-w-xs px-3 py-4 text-sm text-gray-600"
                                    title={rationale}
                                  >
                                    {rationale ? (
                                      <span className="block whitespace-pre-wrap break-words leading-snug line-clamp-3">
                                        {rationale}
                                      </span>
                                    ) : (
                                      <span className="text-gray-300">—</span>
                                    )}
                                  </td>
                                )
                              })}
                              <td className="px-3 py-4 text-right text-sm" onClick={(event) => event.stopPropagation()}>
                                {['failed', 'cancelled', 'skipped'].includes(row.status) && (
                                  <button
                                    type="button"
                                    className="text-primary-600 hover:text-primary-700 disabled:opacity-50"
                                    disabled={retryRowMutation.isPending}
                                    onClick={() => retryRowMutation.mutate(row.id)}
                                  >
                                    {retryRowMutation.isPending && retryRowMutation.variables === row.id ? 'Retrying…' : 'Retry'}
                                  </button>
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <TableListPagination
                      page={page}
                      pageCount={pageCount}
                      total={rowsQuery.data?.total || 0}
                      pageSize={pageSize}
                      pageSizeOptions={[50, 100, 200]}
                      onPageSizeChange={(next) => {
                        setPageSize(next)
                        setPage(1)
                        setSelectedRowId(null)
                      }}
                      onPrev={() => setPage((value) => Math.max(1, value - 1))}
                      onNext={() => setPage((value) => Math.min(pageCount, value + 1))}
                    />
                  </div>
                }
              />
            </div>
          </div>
        )}
        {tab === 'visualizations' && (
          <div>
            <TraceEvaluationVisualizationsPanel runId={evalId} />
          </div>
        )}
        {tab === 'insights' && (
          <div>
            <TraceEvaluationInsightsPanel
              runId={evalId}
              onGenerate={() => insightsMutation.mutate()}
              generating={insightsMutation.isPending}
              generateError={insightsMutation.error}
            />
          </div>
        )}
      </div>

      <ConfirmModal
        isOpen={retryConfirmOpen}
        title={retryLabel}
        description="Reset failed, cancelled, and skipped rows and score them again with this run's current metrics and judge model."
        confirmLabel={retryLabel}
        cancelLabel="Cancel"
        variant="warning"
        isLoading={retryMutation.isPending}
        onCancel={() => {
          if (!retryMutation.isPending) setRetryConfirmOpen(false)
        }}
        onConfirm={() => retryMutation.mutate()}
      />
      <ConfirmModal
        isOpen={abortConfirmOpen}
        title="Abort this evaluation run?"
        description="Queued and in-flight rows stop and are marked cancelled. Completed scores stay as they are."
        confirmLabel="Abort run"
        cancelLabel="Keep running"
        variant="danger"
        isLoading={cancelMutation.isPending}
        onCancel={() => {
          if (!cancelMutation.isPending) setAbortConfirmOpen(false)
        }}
        onConfirm={() => cancelMutation.mutate()}
      />
      {inFlight && (
        <div className="flex items-center gap-2 text-xs text-gray-500">
          <RefreshCw className="h-3.5 w-3.5 animate-spin" />
          Scoring traces…
        </div>
      )}
    </div>
  )
}
