import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { TraceSection } from '../../components/call-recordings/TraceCharts'
import { CHART_BAR, METRIC_COST_COLORS, STAGE_COLORS } from '../../lib/callDetailTheme'
import {
  formatLangfuseCost,
  observationCostAmount,
  observationModel,
  observationType,
  resolveTraceCost,
  spanDurationMs,
  type LangfuseSpan,
  type LangfuseTraceDetail,
} from './langfuseUi'

const TYPE_COLORS: Record<string, string> = {
  GENERATION: STAGE_COLORS.llm,
  SPAN: STAGE_COLORS.stt,
  TOOL: STAGE_COLORS.transport,
  AGENT: STAGE_COLORS.tts,
  RETRIEVER: METRIC_COST_COLORS.knowledge,
  EMBEDDING: STAGE_COLORS.analysis,
  EVENT: METRIC_COST_COLORS.other,
  CHAIN: STAGE_COLORS.s2s,
}

const CHART_GRID = '#f3f4f6'
const CHART_AXIS = '#9ca3af'

function colorFor(key: string, index: number): string {
  return TYPE_COLORS[key] || Object.values(METRIC_COST_COLORS)[index % Object.values(METRIC_COST_COLORS).length]
}

function formatMs(value: number): string {
  return value >= 1000 ? `${(value / 1000).toFixed(1)}s` : `${Math.round(value)}ms`
}

export default function LangfuseGraphsTab({
  trace,
  spans,
}: {
  trace: LangfuseTraceDetail
  spans: LangfuseSpan[]
}) {
  const durationByType = Object.entries(
    spans.reduce<Record<string, number>>((acc, span) => {
      const type = observationType(span)
      acc[type] = (acc[type] || 0) + (spanDurationMs(span) || 0)
      return acc
    }, {}),
  )
    .filter(([, value]) => value > 0)
    .map(([name, value], index) => ({ name, value, color: colorFor(name, index) }))

  const durationRows = [...spans]
    .map((span) => {
      const fullName = span.name || span.span_id
      return {
        name: fullName.length > 10 ? `${fullName.slice(0, 9)}…` : fullName,
        fullName,
        duration: Math.round(spanDurationMs(span) || 0),
        start: span.start_time_unix_nano || 0,
      }
    })
    .filter((row) => row.duration > 0)
    .sort((a, b) => a.start - b.start)
    .slice(0, 12)

  const peak = Math.max(0, ...durationRows.map((row) => row.duration))

  const cost = resolveTraceCost(trace)
  const costByModel = Object.entries(cost.by_model || {})
    .filter(([, value]) => value > 0)
    .sort((a, b) => b[1] - a[1])
    .map(([name, value], index) => ({ name, value, color: colorFor(name, index) }))

  const durationTotal = durationByType.reduce((sum, slice) => sum + slice.value, 0)

  if (!durationByType.length && !durationRows.length && !costByModel.length) {
    return <p className="py-12 text-center text-sm text-gray-500">No overview data for this trace.</p>
  }

  return (
    <div className="space-y-8">
      <TraceSection title="Session overview" subtitle="Observation type breakdown and per-span latency">
        <div className="grid gap-4 md:grid-cols-2">
          {durationByType.length > 0 ? (
            <div className="rounded-lg border border-primary-300 bg-white p-4">
              <p className="text-xs font-semibold uppercase tracking-wider text-gray-500">Duration by type</p>
              <p className="mt-0.5 text-[11px] text-gray-400">Cumulative observation latency</p>
              <div className="relative mt-3 h-44">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={durationByType}
                      dataKey="value"
                      nameKey="name"
                      cx="50%"
                      cy="50%"
                      innerRadius={52}
                      outerRadius={72}
                      paddingAngle={2}
                      stroke="#fff"
                      strokeWidth={2}
                    >
                      {durationByType.map((slice) => (
                        <Cell key={slice.name} fill={slice.color} />
                      ))}
                    </Pie>
                    <Tooltip
                      formatter={(value: number, name: string) => [
                        `${Math.round(value)}ms (${durationTotal ? Math.round((value / durationTotal) * 100) : 0}%)`,
                        name,
                      ]}
                      contentStyle={{ fontSize: 12, borderRadius: 8, border: '1px solid #e5e7eb' }}
                    />
                  </PieChart>
                </ResponsiveContainer>
                <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
                  <span className="text-lg font-bold tabular-nums text-gray-900">
                    {durationTotal >= 1000 ? `${(durationTotal / 1000).toFixed(1)}s` : Math.round(durationTotal)}
                  </span>
                  <span className="text-[10px] text-gray-400">{durationTotal >= 1000 ? 'span time' : 'ms span time'}</span>
                </div>
              </div>
              <div className="mt-3 flex flex-wrap justify-center gap-2 text-[11px] text-gray-600">
                {durationByType.map((slice) => (
                  <span
                    key={slice.name}
                    className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-1 ${slice.name === 'GENERATION'
                      ? 'border-primary-300 bg-primary-50/60'
                      : 'border-gray-200 bg-gray-50/80'
                      }`}
                  >
                    <span className="h-2 w-2 rounded-full" style={{ backgroundColor: slice.color }} />
                    {slice.name}{' '}
                    <span className="font-semibold tabular-nums text-gray-800">{Math.round(slice.value)}ms</span>
                  </span>
                ))}
              </div>
            </div>
          ) : (
            <div className="flex items-center justify-center rounded-lg border border-gray-200 bg-white p-4 text-sm text-gray-500">
              No duration by type
            </div>
          )}

          {durationRows.length > 0 ? (
            <div className="rounded-lg border border-gray-200 bg-white p-4">
              <p className="text-xs font-semibold uppercase tracking-wider text-gray-500">Duration by observation</p>
              <p className="mt-0.5 text-[11px] text-gray-400">Latency for observations in start order</p>
              <div className="mt-3 h-52">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={durationRows} margin={{ top: 4, right: 8, left: 0, bottom: 28 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke={CHART_GRID} vertical={false} />
                    <XAxis
                      dataKey="name"
                      tick={{ fontSize: 10, fill: CHART_AXIS }}
                      axisLine={false}
                      tickLine={false}
                      interval={0}
                      angle={-30}
                      textAnchor="end"
                      height={48}
                    />
                    <YAxis
                      tick={{ fontSize: 11, fill: CHART_AXIS }}
                      axisLine={false}
                      tickLine={false}
                      width={44}
                    />
                    <Tooltip
                      formatter={(value: number, _name: string, item: { payload?: { fullName?: string } }) => [
                        `${value}ms`,
                        item?.payload?.fullName || 'Duration',
                      ]}
                      contentStyle={{ fontSize: 12, borderRadius: 8, border: '1px solid #e5e7eb' }}
                    />
                    <Bar dataKey="duration" radius={[3, 3, 0, 0]} maxBarSize={40}>
                      {durationRows.map((entry) => (
                        <Cell
                          key={`${entry.name}-${entry.start}`}
                          fill={entry.duration === peak && peak > 0 ? CHART_BAR.peak : CHART_BAR.default}
                        />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          ) : (
            <div className="flex items-center justify-center rounded-lg border border-gray-200 bg-white p-4 text-sm text-gray-500">
              No per-observation duration data
            </div>
          )}
        </div>
      </TraceSection>

      {costByModel.length > 0 ? (
        <TraceSection title="Cost" subtitle="Spend by model across this trace">
          <div className="rounded-lg border border-gray-200 bg-white p-4">
            <div className="space-y-2">
              {costByModel.map((row) => {
                const total = cost.total || costByModel.reduce((sum, item) => sum + item.value, 0)
                const pct = total > 0 ? (row.value / total) * 100 : 0
                return (
                  <div key={row.name} className="flex items-center gap-3">
                    <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: row.color }} />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2 text-sm">
                        <span className="truncate text-gray-700">{row.name}</span>
                        <span className="shrink-0 font-medium text-gray-900">{formatLangfuseCost(row.value)}</span>
                      </div>
                      <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-gray-100">
                        <div className="h-full rounded-full" style={{ width: `${pct}%`, backgroundColor: row.color }} />
                      </div>
                    </div>
                  </div>
                )
              })}
            </div>
            <p className="mt-3 text-[11px] text-gray-400">
              {spans.filter((span) => observationCostAmount(span) != null || observationModel(span)).length} observations
              with model or cost
              {durationTotal ? ` · ${formatMs(durationTotal)} span time` : ''}
            </p>
          </div>
        </TraceSection>
      ) : null}
    </div>
  )
}
