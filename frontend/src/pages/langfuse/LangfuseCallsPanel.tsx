import { useEffect, useState } from 'react'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useNavigate } from 'react-router-dom'
import { Download, Loader, RefreshCw, Trash2 } from 'lucide-react'
import { apiClient } from '../../lib/api'
import { getApiErrorMessage } from '../../lib/apiErrors'
import Button from '../../components/Button'
import ConfirmModal from '../../components/ConfirmModal'
import StatusBadge from '../../components/shared/StatusBadge'
import TableListPagination from '../../components/TableListPagination'
import CallImportProgressBar from './CallImportProgressBar'
import { useToast } from '../../hooks/useToast'
import { useWorkspaceStore } from '../../store/workspaceStore'
import LangfuseImportModal from './LangfuseImportModal'
import LangfuseMark from './LangfuseMark'

const PAGE_SIZE = 20
const ACTIVE_STATUSES = new Set(['pending', 'running', 'paused'])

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
  last_error?: string | null
  discovery?: { project?: { name?: string; id?: string } }
  latest_evaluation?: {
    status?: string
    total_rows?: number
    completed_rows?: number
    failed_rows?: number
    skipped_rows?: number
  } | null
}

function importLabel(job: ImportJob): string {
  return job.name || job.discovery?.project?.name || 'Langfuse import'
}

function importPercent(job: ImportJob): number {
  if (job.status === 'completed') return 100
  const total = Math.max(job.observations_total || 0, 0)
  if (total <= 0) return 0
  return Math.min(100, Math.round((Math.max(job.observations_written || 0, 0) / total) * 100))
}

export default function LangfuseCallsPanel({
  importOpen,
  onImportOpenChange,
}: {
  importOpen: boolean
  onImportOpenChange: (open: boolean) => void
}) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { showToast, ToastContainer } = useToast()
  const workspaceId = useWorkspaceStore((s) => s.activeWorkspaceId)
  const [statusFilter, setStatusFilter] = useState('all')
  const [search, setSearch] = useState('')
  const [debouncedSearch, setDebouncedSearch] = useState('')
  const [page, setPage] = useState(1)
  const [pendingDelete, setPendingDelete] = useState<ImportJob | null>(null)
  const [manualRefreshing, setManualRefreshing] = useState(false)

  useEffect(() => {
    const handle = window.setTimeout(() => setDebouncedSearch(search.trim()), 300)
    return () => window.clearTimeout(handle)
  }, [search])

  const jobsQuery = useQuery({
    queryKey: ['langfuse-imports', workspaceId, statusFilter, debouncedSearch, page],
    queryFn: () =>
      apiClient.listLangfuseImports({
        status: statusFilter === 'all' ? undefined : statusFilter,
        search: debouncedSearch || undefined,
        skip: (page - 1) * PAGE_SIZE,
        limit: PAGE_SIZE,
      }),
    placeholderData: keepPreviousData,
    staleTime: 10_000,
    refetchInterval: (query) => {
      const items = (query.state.data?.items || []) as ImportJob[]
      return items.some(
        (job) =>
          ACTIVE_STATUSES.has(job.status) ||
          ['pending', 'materializing', 'running'].includes(job.latest_evaluation?.status || ''),
      )
        ? 4000
        : false
    },
  })
  const jobs = (jobsQuery.data?.items || []) as ImportJob[]
  const total = jobsQuery.data?.total || 0
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE))

  useEffect(() => {
    if (page > pageCount) setPage(pageCount)
  }, [page, pageCount])

  const deleteMutation = useMutation({
    mutationFn: (jobId: string) => apiClient.deleteLangfuseImport(jobId),
    onSuccess: () => {
      showToast('Import deleted')
      setPendingDelete(null)
      void queryClient.invalidateQueries({ queryKey: ['langfuse-imports'] })
    },
    onError: (error) => showToast(getApiErrorMessage(error, 'Failed to delete import.'), 'error'),
  })

  return (
    <div>
      <ToastContainer />
      <LangfuseImportModal
        open={importOpen}
        onClose={() => {
          onImportOpenChange(false)
          void queryClient.invalidateQueries({ queryKey: ['langfuse-imports'] })
        }}
      />

      <div className="p-6">
        <div className="mb-4 flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div>
            <h2 className="inline-flex items-center gap-2 text-lg font-semibold text-gray-900">
              <LangfuseMark className="h-5 w-5" />
              Langfuse imports
            </h2>
            <p className="mt-1 text-sm text-gray-600">
              Each import pulls historical traces from a connected Langfuse project.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="search"
              value={search}
              onChange={(e) => {
                setSearch(e.target.value)
                setPage(1)
              }}
              placeholder="Search imports…"
              className="rounded-md border border-gray-300 px-3 py-1.5 text-sm"
            />
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value)
                setPage(1)
              }}
              className="rounded-md border border-gray-300 px-3 py-1.5 text-sm"
            >
              <option value="all">Any status</option>
              <option value="pending">Pending</option>
              <option value="running">Running</option>
              <option value="paused">Paused</option>
              <option value="completed">Completed</option>
              <option value="failed">Failed</option>
            </select>
            <Button
              variant="secondary"
              onClick={() => {
                if (manualRefreshing) return
                setManualRefreshing(true)
                void jobsQuery.refetch().finally(() => setManualRefreshing(false))
              }}
              isLoading={manualRefreshing}
              leftIcon={<RefreshCw className="h-4 w-4" />}
            >
              Refresh
            </Button>
          </div>
        </div>

        {jobsQuery.isLoading ? (
          <div className="py-12 text-center text-sm text-gray-500">
            <Loader className="mx-auto mb-2 h-6 w-6 animate-spin text-primary-500" />
            Loading imports…
          </div>
        ) : jobs.length === 0 ? (
          <div className="py-12 text-center">
            <p className="mb-3 text-sm text-gray-500">
              {debouncedSearch || statusFilter !== 'all' ? 'No imports match this filter.' : 'No Langfuse imports yet.'}
            </p>
            {!debouncedSearch && statusFilter === 'all' && (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => onImportOpenChange(true)}
                leftIcon={<Download className="h-4 w-4" />}
              >
                Import data
              </Button>
            )}
          </div>
        ) : (
          <div className="overflow-hidden rounded-lg border border-gray-200">
            <div className="overflow-x-auto">
              <table className="min-w-full divide-y divide-gray-200">
                <thead className="bg-gray-50">
                  <tr>
                    <th className="px-6 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                      Import
                    </th>
                    <th className="px-6 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                      Dataset
                    </th>
                    <th className="w-64 px-6 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                      Progress
                    </th>
                    <th className="px-6 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                      Status
                    </th>
                    <th className="px-6 py-3 text-right text-xs font-medium uppercase tracking-wider text-gray-500">
                      Actions
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-200 bg-white">
                  {jobs.map((job) => (
                    <tr
                      key={job.id}
                      className="cursor-pointer hover:bg-gray-50"
                      onClick={() => navigate(`/observability/calls/langfuse/imports/${job.id}`)}
                    >
                      <td className="px-6 py-4 whitespace-nowrap">
                        <div className="max-w-xs truncate text-sm font-medium text-gray-900">{importLabel(job)}</div>
                        {job.range_start && job.range_end && (
                          <div className="mt-0.5 text-xs text-gray-500">
                            {new Date(job.range_start).toLocaleDateString()} – {new Date(job.range_end).toLocaleDateString()}
                          </div>
                        )}
                      </td>
                      <td className="px-6 py-4 align-top">
                        {job.dataset ? (
                          <span className="inline-flex items-center rounded bg-gray-100 px-2 py-0.5 text-xs font-medium text-gray-800">
                            {job.dataset}
                          </span>
                        ) : (
                          <span className="text-xs text-gray-400">—</span>
                        )}
                        {job.tags && job.tags.length > 0 ? (
                          <div className="mt-1 flex flex-wrap gap-1">
                            {job.tags.map((tag) => (
                              <span key={tag} className="rounded-full bg-primary-50 px-2 py-0.5 text-[11px] font-medium text-primary-700">
                                {tag}
                              </span>
                            ))}
                          </div>
                        ) : null}
                      </td>
                      <td className="px-6 py-4">
                        {job.latest_evaluation && job.status === 'completed' ? (
                          <>
                            <div className="mb-1 text-xs font-medium text-gray-700">
                              Evaluation · {job.latest_evaluation.completed_rows ?? 0}/{job.latest_evaluation.total_rows ?? 0} traces
                            </div>
                            <CallImportProgressBar
                              total={job.latest_evaluation.total_rows || 0}
                              completed={(job.latest_evaluation.completed_rows || 0) + (job.latest_evaluation.skipped_rows || 0)}
                              failed={job.latest_evaluation.failed_rows || 0}
                            />
                          </>
                        ) : (
                          <>
                            <div className="mb-1 text-xs font-medium text-gray-700">{importPercent(job)}%</div>
                            <CallImportProgressBar
                              total={job.observations_total}
                              completed={job.observations_written}
                              failed={job.status === 'failed' ? 1 : 0}
                            />
                            <div className="mt-1 text-[10px] text-gray-500">
                              {job.observations_written} observations · {job.traces_written} traces
                            </div>
                          </>
                        )}
                      </td>
                      <td className="px-6 py-4 whitespace-nowrap">
                        <StatusBadge status={job.status} />
                      </td>
                      <td
                        className="px-6 py-4 whitespace-nowrap text-right text-sm"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <div className="flex items-center justify-end gap-3">
                          <button
                            type="button"
                            aria-label={`Delete ${importLabel(job)}`}
                            className="rounded-lg p-1.5 text-gray-400 hover:bg-rose-50 hover:text-rose-600"
                            onClick={() => setPendingDelete(job)}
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
          </div>
        )}
      </div>

      <ConfirmModal
        isOpen={Boolean(pendingDelete)}
        title="Delete Langfuse import?"
        description={`“${pendingDelete ? importLabel(pendingDelete) : 'This import'}” and every trace it wrote will be permanently removed from this workspace.`}
        confirmLabel="Delete"
        confirmPhrase="confirm"
        variant="danger"
        isLoading={deleteMutation.isPending}
        onCancel={() => {
          if (!deleteMutation.isPending) setPendingDelete(null)
        }}
        onConfirm={() => pendingDelete && deleteMutation.mutate(pendingDelete.id)}
      />
    </div>
  )
}
