import { formatMetricScoreValue, type TraceEvaluationSummary } from './traceEvalUi'

export default function TraceEvaluationScores({
  summary,
  onReevaluate,
}: {
  summary?: TraceEvaluationSummary | null
  onReevaluate?: () => void
}) {
  const scores = summary?.metric_scores || {}
  const entries = Object.entries(scores).filter(([key]) => !key.startsWith('__'))
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <div className="text-sm font-medium text-gray-900">
            {summary?.status ? `Status: ${summary.status}` : 'No evaluation yet'}
          </div>
          {summary?.error_message && <p className="mt-1 text-sm text-red-600">{summary.error_message}</p>}
        </div>
        {onReevaluate && (
          <button
            type="button"
            className="rounded-md bg-primary-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-primary-700"
            onClick={onReevaluate}
          >
            Re-evaluate trace
          </button>
        )}
      </div>
      {entries.length === 0 ? (
        <p className="text-sm text-gray-500">Scores appear here after this trace is evaluated.</p>
      ) : (
        <div className="space-y-2">
          {entries.map(([metricId, payload]) => (
            <div key={metricId} className="rounded-lg border border-gray-200 p-3">
              <div className="flex items-center justify-between gap-3">
                <div className="text-sm font-medium text-gray-900">{payload.metric_name || metricId}</div>
                <div className="text-sm tabular-nums text-gray-700">{formatMetricScoreValue(payload)}</div>
              </div>
              {payload.rationale && <p className="mt-1 text-xs text-gray-500">{payload.rationale}</p>}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
