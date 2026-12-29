import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from 'recharts'
import { METRIC_COST_COLORS } from '../../lib/callDetailTheme'
import {
  formatDuration,
  formatLangfuseCost,
  type LangfuseTraceCost,
} from './langfuseUi'

const SLICE_COLORS = [
  METRIC_COST_COLORS.llm,
  METRIC_COST_COLORS.stt,
  METRIC_COST_COLORS.tts,
  METRIC_COST_COLORS.analysis,
  METRIC_COST_COLORS.knowledge,
  METRIC_COST_COLORS.other,
]

function slicesFromMap(values: Record<string, number> | undefined) {
  return Object.entries(values || {})
    .filter(([, value]) => value > 0)
    .sort((a, b) => b[1] - a[1])
    .map(([label, value], index) => ({
      key: label,
      label,
      value,
      color: SLICE_COLORS[index % SLICE_COLORS.length],
    }))
}

export default function LangfuseCostTab({
  cost,
  durationMs,
}: {
  cost: LangfuseTraceCost
  durationMs?: number | null
}) {
  const modelSlices = slicesFromMap(cost.by_model)
  const typeSlices = slicesFromMap(cost.by_type)
  const slices = modelSlices.length ? modelSlices : typeSlices
  const total = cost.total ?? slices.reduce((sum, slice) => sum + slice.value, 0)
  const topDriver = slices[0] || null
  const observations = cost.observations || []

  if ((cost.total == null || cost.total === 0) && !observations.length && !cost.input_tokens && !cost.output_tokens) {
    return <p className="py-12 text-center text-sm text-gray-500">No cost data available for this trace.</p>
  }

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div className="rounded-xl border border-gray-200 bg-white p-4">
          <p className="text-xs font-medium text-gray-500">Total cost</p>
          <p className="mt-1 text-2xl font-bold text-gray-900">{formatLangfuseCost(cost.total)}</p>
        </div>
        <div className="rounded-xl border border-gray-200 bg-white p-4">
          <p className="text-xs font-medium text-gray-500">Duration</p>
          <p className="mt-1 text-2xl font-bold text-gray-900">{formatDuration(durationMs)}</p>
        </div>
        <div className="rounded-xl border border-gray-200 bg-white p-4">
          <p className="text-xs font-medium text-gray-500">Input tokens</p>
          <p className="mt-1 text-2xl font-bold text-gray-900">
            {(cost.input_tokens || 0).toLocaleString()}
          </p>
        </div>
        <div className="rounded-xl border border-gray-200 bg-white p-4">
          <p className="text-xs font-medium text-gray-500">Output tokens</p>
          <p className="mt-1 text-2xl font-bold text-gray-900">
            {(cost.output_tokens || 0).toLocaleString()}
          </p>
        </div>
      </div>

      {slices.length > 0 ? (
        <div className="grid gap-4 lg:grid-cols-[220px_1fr]">
          <div className="relative flex items-center justify-center rounded-xl border border-gray-200 bg-white p-4">
            <ResponsiveContainer width="100%" height={200}>
              <PieChart>
                <Pie
                  data={slices}
                  dataKey="value"
                  nameKey="label"
                  cx="50%"
                  cy="50%"
                  innerRadius={52}
                  outerRadius={78}
                  paddingAngle={2}
                  stroke="none"
                >
                  {slices.map((slice) => (
                    <Cell key={slice.key} fill={slice.color} />
                  ))}
                </Pie>
                <Tooltip formatter={(value: number) => formatLangfuseCost(value)} />
              </PieChart>
            </ResponsiveContainer>
            <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
              <p className="text-lg font-bold text-gray-900">{formatLangfuseCost(total)}</p>
              <p className="text-[10px] uppercase tracking-wider text-gray-400">Total</p>
            </div>
          </div>

          <div className="space-y-2 rounded-xl border border-gray-200 bg-white p-4">
            {slices.map((slice) => {
              const pct = total > 0 ? (slice.value / total) * 100 : 0
              return (
                <div key={slice.key} className="flex items-center gap-3">
                  <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: slice.color }} />
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center justify-between gap-2 text-sm">
                      <span className="truncate text-gray-700">{slice.label}</span>
                      <span className="shrink-0 font-medium text-gray-900">{formatLangfuseCost(slice.value)}</span>
                    </div>
                    <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-gray-100">
                      <div className="h-full rounded-full" style={{ width: `${pct}%`, backgroundColor: slice.color }} />
                    </div>
                    <p className="mt-0.5 text-[10px] text-gray-400">{pct.toFixed(1)}% of total</p>
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      ) : null}

      {topDriver ? (
        <div className="rounded-xl border border-violet-100 bg-violet-50/60 px-4 py-3 text-sm text-violet-900">
          <span className="font-medium">Top driver:</span> {topDriver.label} accounts for{' '}
          {total > 0 ? ((topDriver.value / total) * 100).toFixed(1) : '0'}% ({formatLangfuseCost(topDriver.value)})
        </div>
      ) : null}

      {observations.length > 0 ? (
        <div className="overflow-hidden rounded-xl border border-gray-200 bg-white">
          <div className="border-b border-gray-100 px-4 py-3">
            <p className="text-sm font-semibold text-gray-900">Cost by observation</p>
          </div>
          <div className="overflow-x-auto">
            <table className="min-w-full text-sm">
              <thead className="bg-gray-50 text-left text-[10px] font-semibold uppercase tracking-wider text-gray-500">
                <tr>
                  <th className="px-4 py-2">Observation</th>
                  <th className="px-4 py-2">Type</th>
                  <th className="px-4 py-2">Model</th>
                  <th className="px-4 py-2 text-right">Cost</th>
                </tr>
              </thead>
              <tbody>
                {observations.map((row) => (
                  <tr key={row.span_id} className="border-t border-gray-100">
                    <td className="px-4 py-2.5 font-medium text-gray-900">{row.name || row.span_id}</td>
                    <td className="px-4 py-2.5 text-gray-600">{row.type || '—'}</td>
                    <td className="px-4 py-2.5 font-mono text-xs text-gray-600">{row.model || '—'}</td>
                    <td className="px-4 py-2.5 text-right font-semibold text-gray-900">
                      {formatLangfuseCost(row.cost)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}
    </div>
  )
}
