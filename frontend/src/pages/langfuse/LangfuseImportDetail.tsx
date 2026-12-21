import { useEffect, useMemo, useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowLeft, Eye, Loader, RefreshCw, Trash2 } from 'lucide-react'
import { apiClient } from '../../lib/api'
import { getApiErrorMessage } from '../../lib/apiErrors'
import Button from '../../components/Button'
import ConfirmModal from '../../components/ConfirmModal'
import StatusBadge from '../../components/shared/StatusBadge'
import { AuditMetaChip } from '../../components/callImports/AuditMetaChips'
import TableListPagination from '../../components/TableListPagination'
import CallImportProgressBar from '../callImports/components/CallImportProgressBar'
import { useToast } from '../../hooks/useToast'
import { formatDuration, formatWhen, type LangfuseTraceListItem } from './langfuseUi'

const PAGE_SIZE = 15

export default function LangfuseImportDetail() {
  const { jobId } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { showToast, ToastContainer } = useToast()
  const [page, setPage] = useState(1)
  const [search, setSearch] = useState('')
  const [environment, setEnvironment] = useState('all')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [pendingTrace, setPendingTrace] = useState<LangfuseTraceListItem | null>(null)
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
      return status === 'pending' || status === 'running' || status === 'paused' ? 4000 : false
    },
  })
  const inFlight =
    jobQuery.data?.status === 'pending' ||
    jobQuery.data?.status === 'running' ||
    jobQuery.data?.status === 'paused'
  const tracesQuery = useQuery({
    queryKey: ['langfuse-import-traces', jobId, page, debouncedSearch, environment],
    queryFn: () =>
      apiClient.listLangfuseImportTraces(jobId || '', {
        skip: (page - 1) * PAGE_SIZE,
        limit: PAGE_SIZE,
        search: debouncedSearch || undefined,
        environment: environment === 'all' ? undefined : environment,
      }),
    enabled: Boolean(jobId),
    placeholderData: keepPreviousData,
    staleTime: 10_000,
    refetchInterval: inFlight ? 5000 : false,
  })

  const job = jobQuery.data
  const traces = (tracesQuery.data?.items || []) as LangfuseTraceListItem[]
  const total = tracesQuery.data?.total || 0
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const environments = useMemo(() => {
    const values = new Set((tracesQuery.data?.environments || []) as string[])
    if (environment !== 'all') values.add(environment)
    return Array.from(values)
  }, [tracesQuery.data?.environments, environment])

  useEffect(() => {
    if (page > pageCount) setPage(pageCount)
  }, [page, pageCount])
  const importTitle = job?.name || job?.discovery?.project?.name || 'Langfuse import'

  const deleteTraceMutation = useMutation({
    mutationFn: (id: string) => apiClient.deleteLangfuseTrace(id),
    onSuccess: () => {
      showToast('Trace deleted')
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
    <div className="space-y-6">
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
          {(job?.status === 'paused' || job?.status === 'failed') && (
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

      <div className="rounded-lg bg-white p-6 shadow">
        <div className="min-w-0">
          <h1 className="truncate text-2xl font-bold text-gray-900">{importTitle}</h1>
          <div className="mt-1 font-mono text-xs text-gray-500">{jobId}</div>
          <div className="mt-3 flex min-w-0 max-w-full flex-wrap items-baseline gap-x-3 gap-y-1 text-sm text-gray-600">
            {job?.status && <StatusBadge status={job.status} />}
            <AuditMetaChip label="Provider" value="Langfuse" />
            <AuditMetaChip label="Project" value={job?.discovery?.project?.name || job?.discovery?.project?.id} />
            <AuditMetaChip label="Dataset" value={job?.dataset} />
            <AuditMetaChip label="Created" value={formatWhen(job?.created_at)} />
            <AuditMetaChip label="Created by" value={job?.created_by_email} />
          </div>
        </div>
      </div>

      {jobQuery.isLoading ? (
        <div className="rounded-lg border border-gray-200 bg-white p-12 text-center text-sm text-gray-500">
          <Loader className="mx-auto mb-2 h-5 w-5 animate-spin text-primary-500" />
          Loading import…
        </div>
      ) : (
        <>
          {inFlight && (
            <div className="rounded-lg bg-white p-6 shadow">
              <h3 className="mb-2.5 border-b border-slate-200 pb-2 text-sm font-semibold text-slate-900">
                Trace import
              </h3>
              <CallImportProgressBar
                total={job?.observations_total ?? 0}
                completed={job?.observations_written ?? 0}
                failed={0}
              />
              <p className="mt-2 text-xs text-gray-600">
                {job?.traces_written ?? 0} traces written
                {job?.status === 'paused' ? ' · paused' : ''}
              </p>
            </div>
          )}
          {job?.last_error && (
            <p className="text-sm text-red-600">{job.last_error}</p>
          )}

          <div className="overflow-hidden rounded-lg border border-gray-200 bg-white shadow">
            <div className="flex flex-col gap-3 border-b border-gray-200 px-6 py-4 lg:flex-row lg:items-center lg:justify-between">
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
                        <th className="w-[36%] px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                          Trace
                        </th>
                        <th className="w-[16%] px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                          Environment
                        </th>
                        <th className="w-[14%] px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                          Duration
                        </th>
                        <th className="w-[20%] px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                          Started
                        </th>
                        <th className="w-[14%] px-4 py-3 text-right text-xs font-medium uppercase tracking-wider text-gray-500">
                          Actions
                        </th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-gray-200 bg-white">
                      {traces.map((trace) => (
                        <tr
                          key={trace.id}
                          className="cursor-pointer hover:bg-gray-50"
                          onClick={() => navigate(`/observability/calls/langfuse/${trace.id}`)}
                        >
                          <td className="px-4 py-4">
                            <div className="truncate text-sm font-semibold text-gray-900">{trace.name || 'Untitled trace'}</div>
                            <div className="mt-0.5 truncate font-mono text-xs text-primary-600">
                              {trace.external_trace_id || trace.id}
                            </div>
                          </td>
                          <td className="truncate px-4 py-4 text-sm text-gray-700">
                            {trace.environment || '—'}
                          </td>
                          <td className="truncate px-4 py-4 text-sm text-gray-700">
                            {formatDuration(trace.duration_ms)}
                          </td>
                          <td className="truncate px-4 py-4 text-sm text-gray-500">
                            {formatWhen(trace.started_at)}
                          </td>
                          <td
                            className="px-4 py-4 text-right"
                            onClick={(e) => e.stopPropagation()}
                          >
                            <div className="flex items-center justify-end gap-1">
                              <Button
                                variant="ghost"
                                size="sm"
                                leftIcon={<Eye className="h-4 w-4" />}
                                onClick={() => navigate(`/observability/calls/langfuse/${trace.id}`)}
                              >
                                View
                              </Button>
                              <button
                                type="button"
                                aria-label={`Delete ${trace.name || 'trace'}`}
                                className="rounded-lg p-1.5 text-gray-400 hover:bg-rose-50 hover:text-rose-600"
                                onClick={() => setPendingTrace(trace)}
                              >
                                <Trash2 className="h-4 w-4" />
                              </button>
                            </div>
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
                  pageSize={PAGE_SIZE}
                  onPrev={() => setPage((current) => Math.max(1, current - 1))}
                  onNext={() => setPage((current) => Math.min(pageCount, current + 1))}
                />
              </>
            )}
          </div>
        </>
      )}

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
