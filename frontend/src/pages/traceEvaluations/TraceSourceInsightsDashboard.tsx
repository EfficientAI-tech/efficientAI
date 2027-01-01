import { useMemo } from 'react'
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import { Activity, Database, Layers, RefreshCw } from 'lucide-react'

const PALETTE = ['#6366f1', '#10b981', '#f59e0b', '#ef4444', '#a855f7', '#0ea5e9', '#ec4899', '#14b8a6']

type InsightsMetric = {
  metric_id: string
  metric_name: string
  metric_type?: string | null
  latest?: { count?: number; mean?: number | null; pass_rate?: number | null } | null
  trend?: Array<{ created_at?: string | null; mean?: number | null; name?: string | null }>
}

export type TraceSourceInsights = {
  total_rows?: number
  closed_rows?: number
  open_rows?: number
  evaluation_count?: number
  scored_rows?: number
  observations?: number
  mix_label?: string
  mix_counts?: Record<string, number>
  metrics?: InsightsMetric[]
}

function KpiCard({
  label,
  value,
  sub,
  tone,
}: {
  label: string
  value: string | number
  sub?: string | null
  tone: 'indigo' | 'emerald' | 'amber' | 'violet'
}) {
  const tones = {
    indigo: 'from-indigo-50 to-white border-indigo-100 text-indigo-900',
    emerald: 'from-emerald-50 to-white border-emerald-100 text-emerald-900',
    amber: 'from-amber-50 to-white border-amber-100 text-amber-900',
    violet: 'from-violet-50 to-white border-violet-100 text-violet-900',
  }
  return (
    <div className={`rounded-xl border bg-gradient-to-br px-3 py-2.5 ${tones[tone]}`}>
      <p className="text-[10px] uppercase tracking-wider text-gray-500">{label}</p>
      <p className="text-2xl font-semibold tabular-nums">{value}</p>
      {sub ? <p className="text-[10px] text-gray-500">{sub}</p> : null}
    </div>
  )
}

function MixBar({ label, counts }: { label: string; counts: Record<string, number> }) {
  const entries = Object.entries(counts)
    .filter(([, count]) => count > 0)
    .sort((a, b) => b[1] - a[1])
  const total = entries.reduce((sum, [, count]) => sum + count, 0) || 1
  if (!entries.length) return null
  return (
    <div>
      <h3 className="mb-2 text-sm font-semibold text-gray-800">{label}</h3>
      <div className="flex h-6 w-full overflow-hidden rounded-md border border-gray-200">
        {entries.map(([name, count], index) => (
          <div
            key={name}
            style={{ width: `${(count / total) * 100}%`, background: PALETTE[index % PALETTE.length] }}
            title={`${name}: ${count}`}
          />
        ))}
      </div>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1.5 text-xs text-gray-700">
        {entries.map(([name, count], index) => (
          <div key={name} className="inline-flex items-center gap-1.5">
            <span className="h-2.5 w-2.5 rounded-sm" style={{ background: PALETTE[index % PALETTE.length] }} />
            <span className="font-medium capitalize">{name}</span>
            <span className="tabular-nums text-gray-500">
              · {count} ({Math.round((count / total) * 100)}%)
            </span>
          </div>
        ))}
      </div>
    </div>
  )
}

function MetricTrendCard({ metric }: { metric: InsightsMetric }) {
  const trendData = useMemo(
    () =>
      (metric.trend || [])
        .filter((point) => point.mean != null)
        .map((point) => ({
          x: point.created_at
            ? new Date(point.created_at).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
            : '',
          mean: Number(point.mean),
          name: point.name || '',
        })),
    [metric.trend],
  )
  const latest = metric.latest
  return (
    <div className="space-y-3 rounded-xl border border-gray-200 bg-white p-4 shadow-sm">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-gray-900" title={metric.metric_name}>
            {metric.metric_name}
          </p>
          <div className="mt-1 flex flex-wrap items-center gap-1.5">
            {metric.metric_type ? (
              <span className="rounded-full bg-primary-50 px-2 py-0.5 text-[10px] font-medium capitalize text-primary-700">
                {metric.metric_type}
              </span>
            ) : null}
            {latest?.count != null ? (
              <span className="rounded-full bg-gray-100 px-2 py-0.5 text-[10px] font-medium text-gray-700">
                n = {latest.count}
              </span>
            ) : null}
          </div>
        </div>
        {latest?.mean != null ? (
          <div className="text-right">
            <p className="text-[9px] uppercase tracking-wider text-gray-500">Latest mean</p>
            <p className="text-lg font-semibold tabular-nums text-primary-700">{Number(latest.mean).toFixed(2)}</p>
          </div>
        ) : latest?.pass_rate != null ? (
          <div className="text-right">
            <p className="text-[9px] uppercase tracking-wider text-gray-500">Pass rate</p>
            <p className="text-lg font-semibold tabular-nums text-primary-700">
              {Math.round(Number(latest.pass_rate) * 100)}%
            </p>
          </div>
        ) : null}
      </div>
      {trendData.length > 1 ? (
        <div className="h-36">
          <ResponsiveContainer width="100%" height="100%">
            <AreaChart data={trendData}>
              <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
              <XAxis dataKey="x" tick={{ fontSize: 11 }} />
              <YAxis tick={{ fontSize: 11 }} width={36} />
              <Tooltip />
              <Area type="monotone" dataKey="mean" stroke="#6366f1" fill="#c7d2fe" />
            </AreaChart>
          </ResponsiveContainer>
        </div>
      ) : (
        <p className="text-xs text-gray-500">Trend appears after more than one evaluation run.</p>
      )}
    </div>
  )
}

export default function TraceSourceInsightsDashboard({
  loading,
  data,
  title = 'Insights',
  description,
}: {
  loading: boolean
  data?: TraceSourceInsights
  title?: string
  description?: string
}) {
  return (
    <div className="space-y-6 p-6">
      <div>
        <h2 className="text-lg font-semibold text-gray-900">{title}</h2>
        <p className="mt-0.5 text-xs text-gray-500">
          {description ||
            'Cross-run signals for this source. Trend lines show each metric across every evaluation.'}
        </p>
      </div>
      {loading || !data ? (
        <div className="py-12 text-center text-gray-500">
          <RefreshCw className="mx-auto mb-2 h-6 w-6 animate-spin" />
          <p>Loading insights…</p>
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <KpiCard label="Total rows" value={data.total_rows ?? 0} tone="indigo" />
            <KpiCard
              label="Closed"
              value={data.closed_rows ?? 0}
              sub={
                (data.total_rows || 0) > 0
                  ? `${Math.round(((data.closed_rows || 0) / (data.total_rows || 1)) * 100)}% closed`
                  : null
              }
              tone="emerald"
            />
            <KpiCard
              label="Still open"
              value={data.open_rows ?? 0}
              tone={(data.open_rows || 0) > 0 ? 'amber' : 'indigo'}
            />
            <KpiCard label="Eval runs" value={data.evaluation_count ?? 0} tone="violet" />
          </div>
          {data.mix_counts ? <MixBar label={data.mix_label || 'Mix'} counts={data.mix_counts} /> : null}
          {(data.metrics || []).length === 0 ? (
            <div className="rounded-xl border border-dashed border-gray-300 bg-gray-50/40 px-6 py-10 text-center">
              <Layers className="mx-auto mb-2 h-6 w-6 text-gray-400" />
              <p className="text-sm text-gray-600">Run at least one evaluation to populate metric trends.</p>
            </div>
          ) : (
            <div>
              <h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-gray-800">
                <Activity className="h-4 w-4 text-gray-500" />
                Metric trends
              </h3>
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
                {(data.metrics || []).map((metric) => (
                  <MetricTrendCard key={metric.metric_id} metric={metric} />
                ))}
              </div>
            </div>
          )}
          <p className="flex items-center gap-1 text-xs text-gray-400">
            <Database className="h-3.5 w-3.5" />
            {data.scored_rows ?? 0} traces scored across completed runs
          </p>
        </>
      )}
    </div>
  )
}
