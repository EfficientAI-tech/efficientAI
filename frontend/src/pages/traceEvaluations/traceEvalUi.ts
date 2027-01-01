import { isVoiceOnlyMetric } from '../../lib/voiceOnlyMetrics'
import type { MetricRow } from '../evaluators/components/metricSelectionUtils'

export type TraceEvalConfig = {
  enabled?: boolean
  name?: string
  selected_metric_ids: string[]
  selected_metric_groups?: Record<string, string[]> | null
  llm_provider?: string | null
  llm_model?: string | null
  llm_credential_id?: string | null
  llm_config?: Record<string, unknown> | null
  metric_llm_overrides?: Record<string, unknown> | null
  discover_new_metrics?: boolean
  inference_mode?: 'sync' | 'batch'
  classification_provider?: string | null
  classification_model?: string | null
}

export type TraceMetricScore = {
  value?: unknown
  metric_name?: string
  rationale?: string
  type?: string
  error?: unknown
}

export type TraceEvaluationSummary = {
  id?: string
  row_id?: string
  run_id?: string | null
  status?: string
  inference_mode?: string
  total_rows?: number
  completed_rows?: number
  failed_rows?: number
  skipped_rows?: number
  pass_count?: number
  fail_count?: number
  scored_count?: number
  flagged_count?: number
  metric_scores?: Record<string, TraceMetricScore>
  error_message?: string | null
}

export function isEvalJudgeComplete(config: TraceEvalConfig): boolean {
  const provider = (config.llm_provider || '').trim()
  const model = (config.llm_model || '').trim()
  return Boolean(provider && (model || config.llm_credential_id))
}

export function isUnsupportedTraceMetric(metric: MetricRow): boolean {
  const scoring = String(metric.scoring_method || 'llm').toLowerCase()
  if (scoring === 'user_wer' || scoring === 'user_cer') return true
  if (metric.compare_transcripts) return true
  return isVoiceOnlyMetric(metric)
}

export function formatMetricScoreValue(score?: TraceMetricScore | null): string {
  if (!score) return '—'
  if (score.error) return 'Error'
  const value = score.value
  if (value === undefined || value === null || value === '') return '—'
  if (typeof value === 'boolean') return value ? 'Pass' : 'Fail'
  if (typeof value === 'number') {
    return Number.isInteger(value) ? String(value) : value.toFixed(2)
  }
  const text = String(value)
  if (text.toLowerCase() === 'true') return 'Pass'
  if (text.toLowerCase() === 'false') return 'Fail'
  return text
}

export function metricScoreEntries(scores?: Record<string, TraceMetricScore> | null) {
  if (!scores) return []
  return Object.entries(scores).filter(([key]) => !key.startsWith('__'))
}

export function evaluationBadgeLabel(summary?: TraceEvaluationSummary | null): string {
  if (!summary?.status) return '—'
  if (summary.status === 'pending' || summary.status === 'running') return 'Evaluating'
  if (summary.status === 'skipped') return 'Skipped'
  if (summary.status === 'failed') return 'Failed'
  const entries = metricScoreEntries(summary.metric_scores)
  if (entries.length) {
    return entries
      .slice(0, 3)
      .map(([, score]) => formatMetricScoreValue(score))
      .join(' · ')
  }
  if (typeof summary.scored_count === 'number' && summary.scored_count > 0) {
    return `${summary.pass_count ?? 0} pass · ${summary.fail_count ?? 0} fail`
  }
  return summary.status
}

export function emptyEvalConfig(): TraceEvalConfig {
  return {
    enabled: false,
    selected_metric_ids: [],
    discover_new_metrics: false,
    inference_mode: 'sync',
  }
}

export function formatWhen(iso?: string | null): string {
  if (!iso) return '—'
  const date = new Date(iso)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString()
}
