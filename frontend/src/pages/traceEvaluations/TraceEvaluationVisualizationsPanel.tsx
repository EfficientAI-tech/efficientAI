import { useQuery } from '@tanstack/react-query'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { apiClient } from '../../lib/api'
import { getApiErrorMessage } from '../../lib/apiErrors'

const BAR_COLORS = ['#6366f1', '#0ea5e9', '#10b981', '#f59e0b', '#ef4444', '#8b5cf6']

type AggregateMetric = {
  metric_id: string
  metric_name: string
  pass_rate?: number
  pass_count?: number
  fail_count?: number
  count?: number
  value_counts?: Record<string, number>
}

function distributionRows(metric: AggregateMetric) {
  const counts = metric.value_counts && Object.keys(metric.value_counts).length > 0
    ? metric.value_counts
    : {
        Pass: metric.pass_count || 0,
        Fail: metric.fail_count || 0,
      }
  return Object.entries(counts)
    .map(([name, count]) => ({ name, count: Number(count) || 0 }))
    .sort((a, b) => b.count - a.count)
}

export default function TraceEvaluationVisualizationsPanel({ runId }: { runId?: string | null }) {
  const aggregateQuery = useQuery({
    queryKey: ['trace-evaluation-aggregate', runId],
    queryFn: () => apiClient.getTraceEvaluationAggregate(runId || ''),
    enabled: Boolean(runId),
  })

  if (!runId) {
    return (
      <div className="p-10 text-center text-sm text-gray-500">
        Visualizations appear after an evaluation run finishes scoring traces.
      </div>
    )
  }

  const metrics = (aggregateQuery.data?.metrics || []) as AggregateMetric[]

  return (
    <div className="space-y-4 p-6">
      <div>
        <h2 className="text-lg font-semibold text-gray-900">Visualizations</h2>
        <p className="mt-0.5 text-xs text-gray-500">
          Score distribution for each metric in this run.
        </p>
      </div>
      {aggregateQuery.isLoading ? (
        <p className="text-sm text-gray-500">Loading visualizations…</p>
      ) : aggregateQuery.isError ? (
        <p className="text-sm text-red-600">
          {getApiErrorMessage(aggregateQuery.error, 'Could not load visualizations.')}
        </p>
      ) : metrics.length === 0 ? (
        <p className="text-sm text-gray-500">Charts appear after traces are scored.</p>
      ) : (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
          {metrics.map((metric) => {
            const rows = distributionRows(metric)
            const passRate = Math.round((metric.pass_rate || 0) * 100)
            return (
              <section key={metric.metric_id} className="rounded-xl border border-gray-200 bg-white p-4">
                <div className="mb-3 flex items-start justify-between gap-3">
                  <div>
                    <h3 className="text-sm font-semibold text-gray-900">{metric.metric_name}</h3>
                    <p className="mt-0.5 text-xs text-gray-500">
                      {metric.count || 0} scored · {metric.pass_count || 0} pass · {metric.fail_count || 0} fail
                    </p>
                  </div>
                  <div className="text-right">
                    <div className="text-lg font-semibold tabular-nums text-indigo-900">{passRate}%</div>
                    <div className="text-[11px] uppercase tracking-wide text-gray-500">Pass rate</div>
                  </div>
                </div>
                <div className="h-52">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={rows}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
                      <XAxis dataKey="name" tick={{ fontSize: 11 }} interval={0} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11 }} width={36} />
                      <Tooltip formatter={(value) => [value, 'Traces']} />
                      <Bar dataKey="count" radius={[4, 4, 0, 0]}>
                        {rows.map((row, index) => (
                          <Cell key={row.name} fill={BAR_COLORS[index % BAR_COLORS.length]} />
                        ))}
                      </Bar>
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </section>
            )
          })}
        </div>
      )}
    </div>
  )
}
