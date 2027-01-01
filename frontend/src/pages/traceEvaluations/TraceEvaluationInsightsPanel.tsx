import { useQuery } from '@tanstack/react-query'
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { BarChart3 } from 'lucide-react'
import { apiClient } from '../../lib/api'
import Button from '../../components/Button'
import { getApiErrorMessage } from '../../lib/apiErrors'

export default function TraceEvaluationInsightsPanel({
  runId,
  onGenerate,
  generating = false,
  generateError,
}: {
  runId?: string | null
  onGenerate?: () => void
  generating?: boolean
  generateError?: unknown
}) {
  const runQuery = useQuery({
    queryKey: ['trace-evaluation', runId],
    queryFn: () => apiClient.getTraceEvaluationRun(runId || ''),
    enabled: Boolean(runId),
  })
  const aggregateQuery = useQuery({
    queryKey: ['trace-evaluation-aggregate', runId],
    queryFn: () => apiClient.getTraceEvaluationAggregate(runId || ''),
    enabled: Boolean(runId),
  })

  if (!runId) {
    return (
      <div className="p-10 text-center text-sm text-gray-500">
        Insights appear after an evaluation run finishes scoring traces.
      </div>
    )
  }

  const metrics = (aggregateQuery.data?.metrics || []) as Array<{
    metric_id: string
    metric_name: string
    pass_rate?: number
    pass_count?: number
    fail_count?: number
    count?: number
  }>
  const insights = runQuery.data?.tldr_summary
  const chartData = metrics.map((metric) => ({
    name: metric.metric_name,
    pass: Math.round((metric.pass_rate || 0) * 100),
  }))

  return (
    <div className="space-y-6 p-6">
      <div>
        <h2 className="text-lg font-semibold text-gray-900">Insights</h2>
        <p className="mt-0.5 text-xs text-gray-500">
          Narrative summary and metric outcomes for this evaluation run.
        </p>
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="rounded-xl border border-indigo-100 bg-gradient-to-br from-indigo-50 to-white px-3 py-2.5">
          <p className="text-[10px] uppercase tracking-wider text-gray-500">Traces scored</p>
          <p className="text-2xl font-semibold tabular-nums text-indigo-900">
            {runQuery.data?.completed_rows ?? 0}/{runQuery.data?.total_rows ?? 0}
          </p>
        </div>
        <div className="rounded-xl border border-emerald-100 bg-gradient-to-br from-emerald-50 to-white px-3 py-2.5">
          <p className="text-[10px] uppercase tracking-wider text-gray-500">Passed checks</p>
          <p className="text-2xl font-semibold tabular-nums text-emerald-900">
            {metrics.reduce((sum, metric) => sum + (metric.pass_count || 0), 0)}
          </p>
        </div>
        <div className="rounded-xl border border-amber-100 bg-gradient-to-br from-amber-50 to-white px-3 py-2.5">
          <p className="text-[10px] uppercase tracking-wider text-gray-500">Failed rows</p>
          <p className="text-2xl font-semibold tabular-nums text-amber-900">{runQuery.data?.failed_rows ?? 0}</p>
        </div>
      </div>

      <section>
        <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-gray-900">
          <BarChart3 className="h-4 w-4 text-gray-500" />
          Metric outcomes
        </h3>
        {aggregateQuery.isLoading ? (
          <p className="text-sm text-gray-500">Loading insights…</p>
        ) : chartData.length === 0 ? (
          <p className="text-sm text-gray-500">Charts appear after traces are scored.</p>
        ) : (
          <div className="h-64 rounded-xl border border-gray-200 bg-white p-3">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData}>
                <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
                <XAxis dataKey="name" tick={{ fontSize: 11 }} interval={0} />
                <YAxis domain={[0, 100]} tick={{ fontSize: 11 }} width={36} />
                <Tooltip formatter={(value) => [`${value}%`, 'Pass rate']} />
                <Bar dataKey="pass" fill="#6366f1" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        )}
      </section>

      <section className="space-y-3">
        <div className="flex items-center justify-between gap-3">
          <h3 className="text-sm font-semibold text-gray-900">Narrative insights</h3>
          {onGenerate && (
            <Button variant="primary" size="sm" onClick={onGenerate} isLoading={generating}>
              Generate insights
            </Button>
          )}
        </div>
        {generateError ? (
          <p className="text-sm text-red-600">{getApiErrorMessage(generateError, 'Could not generate insights.')}</p>
        ) : null}
        {insights?.narrative ? (
          <p className="text-sm text-gray-700">{insights.narrative}</p>
        ) : (
          <p className="text-sm text-gray-500">Generate insights to summarize patterns across this run.</p>
        )}
        <ul className="list-disc space-y-1 pl-5 text-sm text-gray-600">
          {(insights?.patterns || []).map((pattern: string) => (
            <li key={pattern}>{pattern}</li>
          ))}
        </ul>
      </section>
    </div>
  )
}
