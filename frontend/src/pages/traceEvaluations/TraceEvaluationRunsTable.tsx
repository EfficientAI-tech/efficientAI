import { useNavigate } from 'react-router-dom'
import { XCircle } from 'lucide-react'
import Button from '../../components/Button'
import StatusBadge from '../../components/shared/StatusBadge'
import { formatWhen, formatWindowRange } from './traceEvalUi'

export default function TraceEvaluationRunsTable({
  runs,
  detailPath,
  onCancel,
  cancellingRunId,
}: {
  runs: Array<Record<string, any>>
  detailPath: (run: Record<string, any>) => string
  onCancel?: (runId: string) => void
  cancellingRunId?: string | null
}) {
  const navigate = useNavigate()
  if (!runs.length) {
    return (
      <div className="p-10 text-center text-sm text-gray-500">
        No evaluation runs yet. Use Run Evaluation to start one.
      </div>
    )
  }
  return (
    <div className="overflow-x-auto">
      <table className="min-w-full divide-y divide-gray-200">
        <thead className="bg-gray-50">
          <tr>
            <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
              Evaluation
            </th>
            <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">Run by</th>
            <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">Metrics</th>
            <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">Progress</th>
            <th className="px-4 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">Status</th>
            <th className="w-0 px-2 py-3" aria-hidden />
          </tr>
        </thead>
        <tbody className="divide-y divide-gray-200 bg-white">
          {runs.map((run) => {
            const headerLabel = run.name?.trim() ? run.name : `Evaluation ${String(run.id).slice(0, 8)}`
            const windowLabel = formatWindowRange(run.window_start, run.window_end)
            const inFlight = ['pending', 'materializing', 'running'].includes(run.status)
            return (
              <tr
                key={run.id}
                role="link"
                tabIndex={0}
                onClick={() => navigate(detailPath(run))}
                onKeyDown={(event) => {
                  if (event.key === 'Enter' || event.key === ' ') {
                    event.preventDefault()
                    navigate(detailPath(run))
                  }
                }}
                className="group cursor-pointer hover:bg-gray-50"
              >
                <td className="min-w-[10rem] px-4 py-4 align-top">
                  <div className="truncate text-sm font-medium text-gray-900 group-hover:text-primary-700">
                    {headerLabel}
                  </div>
                  <div className="mt-0.5 font-mono text-xs text-gray-400">{String(run.id).slice(0, 8)}</div>
                  {windowLabel ? (
                    <div className="mt-0.5 text-xs text-gray-500">{windowLabel}</div>
                  ) : null}
                  {run.created_at ? (
                    <div className="mt-0.5 text-[11px] text-gray-400">{formatWhen(run.created_at)}</div>
                  ) : null}
                </td>
                <td className="max-w-[12rem] px-4 py-4 align-top text-sm text-gray-700">
                  <span className="break-all">{run.created_by_email || '—'}</span>
                </td>
                <td className="px-4 py-4 align-top text-sm text-gray-600">
                  {(run.selected_metric_ids || []).length}
                </td>
                <td className="whitespace-nowrap px-4 py-4 align-top text-sm text-gray-600">
                  {(run.completed_rows ?? 0) + (run.skipped_rows ?? 0)}/{run.total_rows ?? 0} rows
                  {(run.skipped_rows ?? 0) > 0 ? (
                    <div className="text-[11px] text-gray-400">{run.skipped_rows} skipped</div>
                  ) : null}
                </td>
                <td className="whitespace-nowrap px-4 py-4 align-top">
                  <StatusBadge status={run.status} size="sm" />
                  {run.inference_mode === 'batch' && (
                    <span className="ml-1.5 inline-flex items-center rounded-full bg-amber-100 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-900 ring-1 ring-inset ring-amber-200">
                      Batch
                    </span>
                  )}
                </td>
                <td className="whitespace-nowrap px-2 py-4 text-right align-top" onClick={(event) => event.stopPropagation()}>
                  {onCancel && inFlight && (
                    <Button
                      variant="ghost"
                      size="sm"
                      leftIcon={<XCircle className="h-4 w-4" />}
                      isLoading={cancellingRunId === run.id}
                      disabled={Boolean(cancellingRunId)}
                      onClick={(event) => {
                        event.stopPropagation()
                        onCancel(run.id)
                      }}
                      className="text-amber-700 hover:bg-amber-50 hover:text-amber-800"
                    >
                      Abort
                    </Button>
                  )}
                </td>
              </tr>
            )
          })}
        </tbody>
      </table>
    </div>
  )
}
