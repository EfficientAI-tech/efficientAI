import { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { AlertCircle } from 'lucide-react'
import { apiClient } from '../../lib/api'
import { isClassificationMetric, isLLMSelectionComplete, isLLMSelectionPartial } from '../../lib/llmModelOptions'
import ProviderModelPicker, { type ProviderModelValue } from '../../components/providers/ProviderModelPicker'
import {
  getTopLevelMetrics,
  isCategorizationParent,
  getEnabledChildren,
  normalizeSelectedMetricIds,
  toggleMetricSelection,
  flattenMetrics,
  type MetricRow,
} from '../evaluators/components/metricSelectionUtils'
import { isUnsupportedTraceMetric, type TraceEvalConfig } from './traceEvalUi'

export default function TraceEvaluationConfigForm({
  value,
  onChange,
  showName = true,
  showBatch = true,
  suggestedName,
  disabled = false,
}: {
  value: TraceEvalConfig
  onChange: (next: TraceEvalConfig) => void
  showName?: boolean
  showBatch?: boolean
  suggestedName?: string
  disabled?: boolean
}) {
  const { data: metrics = [] } = useQuery({
    queryKey: ['metrics', 'trace-eval'],
    queryFn: () => apiClient.listMetrics(undefined, true),
  })
  const { data: aiProviders = [] } = useQuery({
    queryKey: ['aiproviders', 'trace-eval'],
    queryFn: () => apiClient.listAIProviders(),
  })
  const metricRows = metrics as MetricRow[]
  const topLevel = getTopLevelMetrics(metricRows).filter((metric) => metric.enabled !== false)
  const orderedMetrics = useMemo(() => {
    const usable = topLevel.filter((metric) => !isUnsupportedTraceMetric(metric))
    const unsupported = topLevel.filter((metric) => isUnsupportedTraceMetric(metric))
    return [...usable, ...unsupported]
  }, [topLevel])
  const selected = normalizeSelectedMetricIds(value.selected_metric_ids || [], metricRows)
  const selectableIds = useMemo(
    () =>
      topLevel
        .filter((metric) => !isUnsupportedTraceMetric(metric))
        .flatMap((metric) =>
          isCategorizationParent(metric)
            ? [metric.id, ...getEnabledChildren(metric).map((child) => child.id)]
            : [metric.id],
        ),
    [topLevel],
  )
  const allSelected = selectableIds.length > 0 && selectableIds.every((id) => selected.includes(id))
  const selectedMetrics = flattenMetrics(metricRows).filter((metric) => selected.includes(metric.id))
  const hasClassificationSelected = selectedMetrics.some((metric) => isClassificationMetric(metric))
  const rationaleMetrics = selectedMetrics.filter((metric) => metric.capture_rationale)

  const judgeValue: ProviderModelValue = {
    provider: value.llm_provider || null,
    model: value.llm_model || null,
    credential_id: value.llm_credential_id || null,
    llm_config: (value.llm_config as ProviderModelValue['llm_config']) || null,
  }
  const classificationValue: ProviderModelValue = {
    provider: value.classification_provider || (value.llm_config?.classification_provider as string) || null,
    model: value.classification_model || (value.llm_config?.classification_model as string) || null,
  }
  const judgeComplete = isLLMSelectionComplete(
    {
      provider: judgeValue.provider,
      model: judgeValue.model,
      credential_id: judgeValue.credential_id,
    },
    aiProviders as any[],
  )
  const judgePartial = isLLMSelectionPartial(
    {
      provider: judgeValue.provider,
      model: judgeValue.model,
      credential_id: judgeValue.credential_id,
    },
    aiProviders as any[],
  )

  return (
    <div className="space-y-4">
      {showName && (
        <div>
          <label htmlFor="trace-eval-name" className="mb-1 block text-xs font-medium text-gray-700">
            Name this run <span className="font-normal text-gray-400">(optional)</span>
          </label>
          <input
            id="trace-eval-name"
            type="text"
            value={value.name || ''}
            placeholder={suggestedName || 'e.g. March QA pass'}
            maxLength={255}
            disabled={disabled}
            onChange={(event) => onChange({ ...value, name: event.target.value })}
            className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:border-transparent focus:ring-2 focus:ring-primary-500 disabled:opacity-60"
          />
        </div>
      )}

      {topLevel.length === 0 ? (
        <div className="space-y-2 rounded-md border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
          <p className="font-medium">No enabled metrics yet.</p>
          <p>Evaluations only run against metrics that are enabled for this workspace.</p>
          <Link to="/metrics-management" className="inline-block font-medium text-amber-900 underline hover:text-amber-700">
            Open Metrics →
          </Link>
        </div>
      ) : (
        <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-2">
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2">
              <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                Enabled metrics ({topLevel.filter((metric) => !isUnsupportedTraceMetric(metric)).length})
                <span className="ml-1 text-red-600 normal-case" aria-label="required">
                  *
                </span>
              </p>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  className="text-[11px] text-primary-600 hover:text-primary-700 disabled:opacity-50"
                  disabled={disabled}
                  onClick={() =>
                    onChange({
                      ...value,
                      selected_metric_ids: allSelected ? [] : selectableIds,
                    })
                  }
                >
                  {allSelected ? 'Clear all' : 'Select all'}
                </button>
                {selected.length === 0 ? (
                  <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-medium text-amber-700 ring-1 ring-inset ring-amber-200">
                    <AlertCircle className="h-3 w-3" />
                    Pick at least one
                  </span>
                ) : (
                  <span className="text-[10px] font-medium text-gray-500">{selected.length} selected</span>
                )}
              </div>
            </div>
            <div className="h-[calc(90vh-18rem)] min-h-[16rem] divide-y divide-gray-100 overflow-y-auto rounded-lg border border-gray-200">
              {orderedMetrics.map((metric) => {
                const unsupported = isUnsupportedTraceMetric(metric)
                const checked = selected.includes(metric.id)
                return (
                  <label
                    key={metric.id}
                    className={`flex items-center gap-3 px-3 py-2 ${unsupported ? 'bg-gray-50 opacity-60' : 'cursor-pointer hover:bg-gray-50'}`}
                  >
                    <input
                      type="checkbox"
                      className="h-4 w-4 rounded border-gray-300 text-primary-600"
                      disabled={disabled || unsupported}
                      checked={checked}
                      title={unsupported ? 'This metric needs audio or paired transcripts' : undefined}
                      onChange={() =>
                        onChange({
                          ...value,
                          selected_metric_ids: toggleMetricSelection(metric, selected, metricRows),
                        })
                      }
                    />
                    <span className="min-w-0">
                      <span className="text-sm font-medium text-gray-900">{metric.name}</span>
                      {metric.capture_rationale && !unsupported ? (
                        <span className="ml-2 text-[10px] font-medium uppercase tracking-wide text-gray-400">
                          Rationale
                        </span>
                      ) : null}
                      {unsupported && (
                        <span className="ml-2 text-xs text-amber-700">Audio or dual-transcript metric</span>
                      )}
                    </span>
                  </label>
                )
              })}
            </div>
            {rationaleMetrics.length > 0 ? (
              <p className="text-[11px] text-gray-500">
                LLM rationale is on for {rationaleMetrics.map((metric) => metric.name).join(', ')}. Those columns appear
                in the evaluation rows table.
              </p>
            ) : (
              <p className="text-[11px] text-gray-500">
                Rationale is enabled per metric in Metrics, the same way call imports capture it.
              </p>
            )}
          </div>

          <div className="space-y-3">
            {hasClassificationSelected ? (
              <div className="space-y-2 rounded-md border border-gray-200 bg-gray-50 p-3">
                <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">Classification model</p>
                <p className="text-[11px] text-gray-500">Used for the selected classification metrics.</p>
                <ProviderModelPicker
                  kind="llm"
                  value={classificationValue}
                  autoSelectFirstModel={false}
                  onChange={(next) =>
                    onChange({
                      ...value,
                      classification_provider: next.provider,
                      classification_model: next.model,
                      llm_config: {
                        ...(value.llm_config || {}),
                        classification_provider: next.provider,
                        classification_model: next.model,
                      },
                    })
                  }
                />
              </div>
            ) : null}

            <div
              className={`space-y-2 rounded-md border p-3 ${judgePartial || (!judgeComplete && (value.llm_provider || value.llm_model || value.llm_credential_id))
                  ? 'border-red-300 bg-red-50/40'
                  : 'border-gray-200 bg-gray-50'
                }`}
            >
              <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                Model provider
                <span className="ml-1 text-red-600 normal-case" aria-label="required">
                  *
                </span>
              </p>
              <p className="text-[11px] text-gray-500">Pick the provider and model that score every selected metric.</p>
              <ProviderModelPicker
                kind="llm"
                value={judgeValue}
                allowCredentialPick
                autoSelectFirstModel={false}
                onChange={(next) =>
                  onChange({
                    ...value,
                    llm_provider: next.provider,
                    llm_model: next.model,
                    llm_credential_id: next.credential_id,
                    llm_config: {
                      ...(value.llm_config || {}),
                      ...(next.llm_config || {}),
                    },
                  })
                }
              />
              {!judgeComplete ? (
                <p className="flex items-start gap-1 text-[11px] font-medium text-red-700">
                  <AlertCircle className="mt-0.5 h-3 w-3 flex-shrink-0" />
                  <span>Select a provider and model before starting this evaluation.</span>
                </p>
              ) : null}
            </div>

            <label className="flex items-center gap-2 text-sm text-gray-700">
              <input
                type="checkbox"
                disabled={disabled}
                checked={Boolean(value.discover_new_metrics)}
                onChange={(event) => onChange({ ...value, discover_new_metrics: event.target.checked })}
              />
              Discover new metrics
            </label>

            {showBatch && (
              <div className="space-y-2">
                <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">Inference</p>
                <div className="grid grid-cols-2 gap-2">
                  {(
                    [
                      ['sync', 'Live scoring'],
                      ['batch', 'Batch inference'],
                    ] as Array<['sync' | 'batch', string]>
                  ).map(([mode, label]) => {
                    const active = (value.inference_mode || 'sync') === mode
                    return (
                      <button
                        key={mode}
                        type="button"
                        disabled={disabled}
                        onClick={() => onChange({ ...value, inference_mode: mode })}
                        className={`rounded-lg border px-3 py-2 text-left text-sm ${active ? 'border-primary-500 bg-primary-50 text-primary-900' : 'border-gray-200 hover:border-gray-300'
                          }`}
                      >
                        {label}
                      </button>
                    )
                  })}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
