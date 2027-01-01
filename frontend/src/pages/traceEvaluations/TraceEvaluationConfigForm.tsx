import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { AlertCircle } from 'lucide-react'
import { apiClient } from '../../lib/api'
import { itemsOf } from '../../lib/safeData'
import {
  isClassificationCapableModel,
  isClassificationMetric,
  isLLMSelectionComplete,
  isLLMSelectionPartial,
  isStandardJudgeModel,
} from '../../lib/llmModelOptions'
import AIProviderModelPicker from '../../components/AIProviderModelPicker'
import type { ProviderModelValue } from '../../components/providers/ProviderModelPicker'
import {
  getEnabledChildren,
  getTopLevelMetrics,
  type MetricRow,
} from '../evaluators/components/metricSelectionUtils'
import { formatMetricScopeLabel } from '../simulations/simulationMetricScope'
import { isUnsupportedTraceMetric, type TraceEvalConfig } from './traceEvalUi'
import { batchInferenceBlockReason } from './batchInferenceEligibility'
import { BatchInferenceOption } from './BatchInferenceOption'
import RunEvaluationClassificationModel from './RunEvaluationClassificationModel'
import type { AIProvider } from '../../types/api'

type OverrideValue = {
  provider: string | null
  model: string | null
  credential_id: string | null
  llm_config?: ProviderModelValue['llm_config']
}

function enabledChildren(metric: MetricRow): MetricRow[] {
  return getEnabledChildren(metric).filter((child) => !isUnsupportedTraceMetric(child))
}

function isParentMetric(metric: MetricRow): boolean {
  return Boolean(metric.selection_mode && enabledChildren(metric).length > 0)
}

function selectedIdsOf(value: TraceEvalConfig): string[] {
  return value.selected_metric_ids || []
}

function classificationFromConfig(value: TraceEvalConfig): ProviderModelValue {
  return {
    provider: value.classification_provider || (value.llm_config?.classification_provider as string) || null,
    model: value.classification_model || (value.llm_config?.classification_model as string) || null,
    credential_id:
      value.classification_credential_id ||
      (value.llm_config?.classification_credential_id as string) ||
      null,
    llm_config: (value.llm_config as ProviderModelValue['llm_config']) || null,
  }
}

function withClassification(
  value: TraceEvalConfig,
  next: ProviderModelValue,
  classificationIds: string[],
): TraceEvalConfig {
  const overrides = { ...((value.metric_llm_overrides as Record<string, OverrideValue>) || {}) }
  for (const id of classificationIds) {
    if (next.provider && next.model) {
      overrides[id] = {
        provider: next.provider,
        model: next.model,
        credential_id: next.credential_id || null,
        llm_config: next.llm_config ?? null,
      }
    } else {
      delete overrides[id]
    }
  }
  return {
    ...value,
    classification_provider: next.provider,
    classification_model: next.model,
    classification_credential_id: next.credential_id,
    metric_llm_overrides: overrides,
    llm_config: {
      ...(value.llm_config || {}),
      classification_provider: next.provider,
      classification_model: next.model,
      classification_credential_id: next.credential_id,
    },
  }
}

export default function TraceEvaluationConfigForm({
  value,
  onChange,
  showName = true,
  showBatch = true,
  suggestedName,
  disabled = false,
  rowCount,
  compact = false,
  onNameEdited,
}: {
  value: TraceEvalConfig
  onChange: (next: TraceEvalConfig) => void
  showName?: boolean
  showBatch?: boolean
  suggestedName?: string
  disabled?: boolean
  rowCount?: number | null
  compact?: boolean
  onNameEdited?: () => void
}) {
  const [showAdvancedLLM, setShowAdvancedLLM] = useState(false)
  const { data: metrics = [] } = useQuery({
    queryKey: ['metrics', 'trace-eval'],
    queryFn: () => apiClient.listMetrics(undefined, true),
  })
  const { data: aiProviders = [] } = useQuery({
    queryKey: ['ai-providers'],
    queryFn: () => apiClient.listAIProviders(),
  })
  const { data: agentsData } = useQuery({
    queryKey: ['agents', 'trace-eval-metric-scope'],
    queryFn: () => apiClient.listAgents(0, 500),
  })
  const { data: scenariosData } = useQuery({
    queryKey: ['scenarios', 'trace-eval-metric-scope'],
    queryFn: () => apiClient.listScenarios(0, 500),
  })

  const metricRows = metrics as MetricRow[]
  const topLevel = getTopLevelMetrics(metricRows)
  const disabledMetrics = metricRows.filter((metric) => metric.enabled === false && !metric.parent_metric_id)
  const enabledMetrics = topLevel.filter((metric) => !isUnsupportedTraceMetric(metric))
  const unsupportedMetrics = topLevel.filter((metric) => isUnsupportedTraceMetric(metric))
  const selectedMetricIds = selectedIdsOf(value)
  const selectedSet = useMemo(() => new Set(selectedMetricIds), [selectedMetricIds])

  const scenarioNameById = useMemo(() => {
    const map = new Map<string, string>()
    for (const scenario of itemsOf<{ id: string; name: string }>(scenariosData)) {
      map.set(scenario.id, scenario.name)
    }
    return map
  }, [scenariosData])
  const agentNameById = useMemo(() => {
    const map = new Map<string, string>()
    for (const agent of itemsOf<{ id: string; name: string }>(agentsData)) {
      map.set(agent.id, agent.name)
    }
    return map
  }, [agentsData])
  const metricScopeHint = (metric: MetricRow) => formatMetricScopeLabel(metric, scenarioNameById, agentNameById)

  const allSelectableIds = useMemo(() => {
    const ids: string[] = []
    for (const metric of enabledMetrics) {
      ids.push(metric.id)
      if (isParentMetric(metric)) ids.push(...enabledChildren(metric).map((child) => child.id))
    }
    return ids
  }, [enabledMetrics])
  const allMetricsSelected =
    allSelectableIds.length > 0 && allSelectableIds.every((id) => selectedSet.has(id))

  const selectedMetrics = metricRows.flatMap((metric) => {
    const rows = [metric, ...(metric.children || [])]
    return rows.filter((row) => selectedSet.has(row.id))
  })
  const classificationTargets = selectedMetrics.filter((metric) => isClassificationMetric(metric))
  const classificationTargetIds = new Set(classificationTargets.map((metric) => metric.id))
  const hasClassificationSelected = classificationTargets.length > 0
  const standardTargets = selectedMetrics.filter(
    (metric) => !isClassificationMetric(metric) && !metric.selection_mode,
  )
  const hasStandardSelected = standardTargets.length > 0
  const standardTargetCount = standardTargets.length

  const overrideTargets = enabledMetrics.flatMap((metric) => {
    if (!selectedSet.has(metric.id) && !enabledChildren(metric).some((child) => selectedSet.has(child.id))) {
      return []
    }
    if (isParentMetric(metric)) {
      const selectedChildCount = enabledChildren(metric).filter((child) => selectedSet.has(child.id)).length
      return [{ id: metric.id, name: metric.name, isHierarchical: true, selectedChildCount }]
    }
    return [{ id: metric.id, name: metric.name, isHierarchical: false, selectedChildCount: 0 }]
  })

  const judgeValue: ProviderModelValue = {
    provider: value.llm_provider || null,
    model: value.llm_model || null,
    credential_id: value.llm_credential_id || null,
    llm_config: (value.llm_config as ProviderModelValue['llm_config']) || null,
  }
  const classificationValue = classificationFromConfig(value)
  const providers = aiProviders as AIProvider[]
  const classificationComplete = isLLMSelectionComplete(
    {
      provider: classificationValue.provider,
      model: classificationValue.model,
      credential_id: classificationValue.credential_id,
    },
    providers,
  )
  const hasCompatibleCredential = providers.some(
    (provider) =>
      provider.is_active &&
      (isClassificationCapableModel(provider.gateway_model ?? '') ||
        ['openrouter', 'typesafe'].includes(String(provider.provider).toLowerCase())),
  )
  const judgeComplete = isLLMSelectionComplete(
    {
      provider: judgeValue.provider,
      model: judgeValue.model,
      credential_id: judgeValue.credential_id,
    },
    providers,
  )
  const judgePartial = isLLMSelectionPartial(
    {
      provider: judgeValue.provider,
      model: judgeValue.model,
      credential_id: judgeValue.credential_id,
    },
    providers,
  )
  const metricLLMOverrides = (value.metric_llm_overrides as Record<string, OverrideValue>) || {}

  useEffect(() => {
    if (Boolean(value.classification_required) === hasClassificationSelected) return
    onChange({ ...value, classification_required: hasClassificationSelected })
  }, [hasClassificationSelected, onChange, value])

  const toggleMetric = (metricId: string) => {
    const next = new Set(selectedMetricIds)
    if (next.has(metricId)) next.delete(metricId)
    else next.add(metricId)
    onChange({ ...value, selected_metric_ids: Array.from(next) })
  }

  const toggleParentMetric = (parent: MetricRow) => {
    const childIds = enabledChildren(parent).map((child) => child.id)
    const next = new Set(selectedMetricIds)
    const parentSelected = next.has(parent.id)
    const someChildren = childIds.some((id) => next.has(id))
    if (parentSelected || someChildren) {
      next.delete(parent.id)
      for (const id of childIds) next.delete(id)
    } else {
      next.add(parent.id)
      for (const id of childIds) next.add(id)
    }
    onChange({ ...value, selected_metric_ids: Array.from(next) })
  }

  if (enabledMetrics.length === 0 && unsupportedMetrics.length === 0) {
    return (
      <div className="space-y-4">
        {showName ? (
          <NameField
            value={value}
            onChange={onChange}
            suggestedName={suggestedName}
            disabled={disabled}
            onNameEdited={onNameEdited}
          />
        ) : null}
        <div className="space-y-2 rounded-md border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
          <p className="font-medium">No enabled metrics yet.</p>
          <p>
            Evaluations only run against metrics that are <strong>enabled</strong> on your organization.
          </p>
          {disabledMetrics.length > 0 ? (
            <p>
              You have {disabledMetrics.length} disabled metric{disabledMetrics.length === 1 ? '' : 's'} (
              {disabledMetrics
                .slice(0, 3)
                .map((metric) => metric.name)
                .join(', ')}
              {disabledMetrics.length > 3 ? ', …' : ''}). Open Metrics to enable them.
            </p>
          ) : (
            <p>You don&apos;t have any metrics yet — create one in Metrics first.</p>
          )}
          <Link to="/metrics-management" className="inline-block font-medium text-amber-900 underline hover:text-amber-700">
            Open Metrics →
          </Link>
        </div>
      </div>
    )
  }

  return (
    <div className="space-y-4">
      {showName ? (
        <NameField
          value={value}
          onChange={onChange}
          suggestedName={suggestedName}
          disabled={disabled}
          onNameEdited={onNameEdited}
        />
      ) : null}

      <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-2">
        <div className="space-y-3">
          <div className="space-y-2">
            <div className="flex shrink-0 items-center justify-between gap-2">
              <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">
                Enabled metrics ({enabledMetrics.length})
                <span className="ml-1 normal-case text-red-600" aria-label="required" title="At least one metric is required">
                  *
                </span>
              </p>
              <div className="flex items-center gap-2">
                {enabledMetrics.length > 0 && (
                  <button
                    type="button"
                    className="text-[11px] text-primary-600 hover:text-primary-700 disabled:opacity-50"
                    disabled={disabled}
                    onClick={() =>
                      onChange({
                        ...value,
                        selected_metric_ids: allMetricsSelected ? [] : allSelectableIds,
                      })
                    }
                  >
                    {allMetricsSelected ? 'Clear all' : 'Select all'}
                  </button>
                )}
                {selectedMetricIds.length === 0 ? (
                  <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-medium text-amber-700 ring-1 ring-inset ring-amber-200">
                    <AlertCircle className="h-3 w-3" />
                    Pick at least one
                  </span>
                ) : (
                  <span className="text-[10px] font-medium text-gray-500">{selectedMetricIds.length} selected</span>
                )}
              </div>
            </div>
            <div className={`${compact ? 'h-[22rem]' : 'h-[calc(90vh-16rem)] min-h-[16rem]'} divide-y divide-gray-100 overflow-y-auto rounded-lg border border-gray-200`}>
              {enabledMetrics.map((metric) => {
                if (!isParentMetric(metric)) {
                  return (
                    <label
                      key={metric.id}
                      className="flex cursor-pointer items-center gap-3 px-3 py-2 text-sm hover:bg-gray-50"
                    >
                      <input
                        type="checkbox"
                        checked={selectedSet.has(metric.id)}
                        onChange={() => toggleMetric(metric.id)}
                        disabled={disabled}
                        className="h-4 w-4 shrink-0 rounded border-gray-300 text-primary-600 focus:ring-primary-500"
                      />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate font-medium text-gray-900">{metric.name}</span>
                        <span className="block truncate text-[11px] text-gray-500">{metricScopeHint(metric)}</span>
                      </span>
                    </label>
                  )
                }
                const children = enabledChildren(metric)
                const childIds = children.map((child) => child.id)
                const selectedChildCount = childIds.filter((id) => selectedSet.has(id)).length
                const allChildrenSelected = selectedChildCount === childIds.length && childIds.length > 0
                const someChildrenSelected = selectedChildCount > 0 && !allChildrenSelected
                return (
                  <label
                    key={metric.id}
                    className="flex cursor-pointer items-center gap-3 px-3 py-2 text-sm hover:bg-gray-50"
                  >
                    <input
                      type="checkbox"
                      ref={(el) => {
                        if (el) el.indeterminate = someChildrenSelected
                      }}
                      checked={allChildrenSelected || selectedSet.has(metric.id)}
                      onChange={() => toggleParentMetric(metric)}
                      disabled={disabled}
                      className="h-4 w-4 rounded border-gray-300 text-primary-600 focus:ring-primary-500"
                    />
                    <span className="min-w-0 flex-1">
                      <span className="flex items-baseline gap-2">
                        <span className="truncate font-medium text-gray-900">{metric.name}</span>
                        {someChildrenSelected ? (
                          <span className="whitespace-nowrap text-[11px] text-gray-500">
                            {selectedChildCount}/{childIds.length} labels
                          </span>
                        ) : null}
                      </span>
                      <span className="block truncate text-[11px] text-gray-500">{metricScopeHint(metric)}</span>
                    </span>
                  </label>
                )
              })}
              {unsupportedMetrics.map((metric) => (
                <label
                  key={metric.id}
                  title="This metric needs audio or paired transcripts, which traces do not have."
                  className="flex cursor-not-allowed items-center gap-3 bg-gray-50 px-3 py-2 text-sm opacity-50"
                >
                  <input
                    type="checkbox"
                    checked={false}
                    disabled
                    className="h-4 w-4 shrink-0 rounded border-gray-300 text-primary-600"
                  />
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-medium text-gray-900">{metric.name}</span>
                    <span className="block truncate text-[11px] text-gray-500">Audio or dual-transcript metric</span>
                  </span>
                </label>
              ))}
            </div>
          </div>

          {disabledMetrics.length > 0 && (
            <details className="max-h-32 shrink-0 overflow-y-auto rounded-md border border-gray-200 bg-gray-50 p-3 text-sm">
              <summary className="cursor-pointer font-medium text-gray-700">
                {disabledMetrics.length} disabled metric{disabledMetrics.length === 1 ? '' : 's'} hidden
              </summary>
              <ul className="mt-2 space-y-1 text-xs text-gray-600">
                {disabledMetrics.map((metric) => (
                  <li key={metric.id} className="flex items-baseline gap-2">
                    <span className="line-through">{metric.name}</span>
                    <span className="text-gray-400">— disabled</span>
                  </li>
                ))}
              </ul>
              <Link
                to="/metrics-management"
                className="mt-2 inline-block text-xs font-medium text-primary-700 hover:text-primary-900"
              >
                Enable them in Metrics →
              </Link>
            </details>
          )}
        </div>

        <div className="space-y-3">
          {hasClassificationSelected ? (
            <RunEvaluationClassificationModel
              value={classificationValue}
              onChange={(next) =>
                onChange(withClassification(value, next, classificationTargets.map((metric) => metric.id)))
              }
              metricNames={classificationTargets.map((metric) => metric.name)}
              hasCompatibleCredential={hasCompatibleCredential}
              complete={classificationComplete}
              disabled={disabled}
            />
          ) : null}

          <div
            className={`space-y-2 rounded-md border p-3 ${
              judgePartial ? 'border-red-300 bg-red-50/40' : 'border-gray-200 bg-gray-50'
            }`}
          >
            <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">
              {hasClassificationSelected ? 'Evaluation LLM · standard metrics' : 'Evaluation LLM'}
            </p>
            <p className="text-[11px] text-gray-500">
              {hasClassificationSelected && !hasStandardSelected
                ? 'Only classification metrics are selected — they use the System 1 model above. Pick an LLM here only if you add standard metrics.'
                : hasClassificationSelected
                  ? `Scores the ${standardTargetCount} standard metric${standardTargetCount === 1 ? '' : 's'}. Jev (classification) models are hidden here; Together Tev models are available.`
                  : 'Pick the LLM that scores every selected metric.'}
            </p>
            <AIProviderModelPicker
              provider={judgeValue.provider ?? ''}
              model={judgeValue.model ?? ''}
              credentialId={judgeValue.credential_id ?? ''}
              disabled={disabled}
              modelFilter={isStandardJudgeModel}
              incompatibleHint="This credential only exposes Jev classification models, which cannot score standard metrics. Use Together Tev or a chat model instead."
              onSelectionChange={(next) =>
                onChange({
                  ...value,
                  llm_provider: next.provider || null,
                  llm_model: next.model || null,
                  llm_credential_id: next.credentialId || null,
                })
              }
              onProviderChange={(next) => onChange({ ...value, llm_provider: next || null })}
              onCredentialIdChange={(next) => onChange({ ...value, llm_credential_id: next || null })}
              onModelChange={(next) => onChange({ ...value, llm_model: next || null })}
              llm_config={judgeValue.llm_config ?? null}
              onLLMConfigChange={(llm_config) =>
                onChange({
                  ...value,
                  llm_config: {
                    ...(value.llm_config || {}),
                    ...(llm_config || {}),
                  },
                })
              }
            />
            {judgePartial ? (
              <p className="flex items-start gap-1 text-[11px] font-medium text-red-700">
                <AlertCircle className="mt-0.5 h-3 w-3 flex-shrink-0" />
                <span>
                  {judgeValue.provider || judgeValue.credential_id
                    ? 'Pick a complete LLM credential (including Custom gateway models), or clear the selection.'
                    : 'Pick a provider for this model, or clear the model.'}
                </span>
              </p>
            ) : !judgeComplete ? (
              <p className="flex items-start gap-1 text-[11px] font-medium text-red-700">
                <AlertCircle className="mt-0.5 h-3 w-3 flex-shrink-0" />
                <span>Select a provider and model before starting this evaluation.</span>
              </p>
            ) : null}

            {showBatch ? (
              <BatchInferenceOption
                id="trace-eval-batch-inference"
                className="mt-3"
                checked={(value.inference_mode || 'sync') === 'batch'}
                disabled={disabled}
                blockReason={batchInferenceBlockReason({
                  runProvider: value.llm_provider,
                  runModel: value.llm_model,
                  runCredentialId: value.llm_credential_id,
                  overrides: Object.fromEntries(
                    Object.entries(metricLLMOverrides).filter(
                      ([metricId, override]) =>
                        selectedSet.has(metricId) && Boolean(override.provider && override.model),
                    ),
                  ),
                  classification:
                    hasClassificationSelected && hasStandardSelected
                      ? null
                      : hasClassificationSelected
                        ? classificationValue
                        : null,
                  aiProviders: providers,
                  hasLlmMetrics: enabledMetrics.length > 0,
                })}
                rowCount={rowCount}
                onChange={(checked) => onChange({ ...value, inference_mode: checked ? 'batch' : 'sync' })}
              />
            ) : null}

            {overrideTargets.length > 0 && (
              <div className="border-t border-gray-200 pt-2">
                <button
                  type="button"
                  onClick={() => setShowAdvancedLLM((current) => !current)}
                  className="text-[11px] font-medium text-primary-700 hover:text-primary-900"
                >
                  {showAdvancedLLM ? 'Hide' : 'Show'} per-metric overrides ({overrideTargets.length} metric
                  {overrideTargets.length === 1 ? '' : 's'})
                </button>
                {showAdvancedLLM && (
                  <div className="mt-2 space-y-3">
                    {overrideTargets.map((target) => {
                      const override = metricLLMOverrides[target.id] || {
                        provider: null,
                        model: null,
                        credential_id: null,
                      }
                      const updateOverride = (patch: Partial<OverrideValue>) => {
                        const copy = { ...metricLLMOverrides }
                        const updated = { ...override, ...patch }
                        const cleared =
                          !updated.provider &&
                          !updated.model?.trim() &&
                          !updated.credential_id &&
                          !updated.llm_config
                        if (cleared) delete copy[target.id]
                        else copy[target.id] = updated
                        onChange({ ...value, metric_llm_overrides: copy })
                      }
                      return (
                        <div key={target.id} className="rounded border border-gray-200 bg-white p-2">
                          <p className="mb-1 text-xs font-medium text-gray-800">
                            {target.name}
                            {target.isHierarchical ? (
                              <span className="ml-2 text-[10px] font-normal text-gray-500">
                                ({target.selectedChildCount} label
                                {target.selectedChildCount === 1 ? '' : 's'} selected)
                              </span>
                            ) : null}
                          </p>
                          <AIProviderModelPicker
                            provider={override.provider ?? ''}
                            model={override.model ?? ''}
                            credentialId={override.credential_id ?? ''}
                            disabled={disabled}
                            modelFilter={
                              classificationTargetIds.has(target.id)
                                ? isClassificationCapableModel
                                : isStandardJudgeModel
                            }
                            onProviderChange={(next) => updateOverride({ provider: next || null })}
                            onCredentialIdChange={(next) => updateOverride({ credential_id: next || null })}
                            onModelChange={(next) => updateOverride({ model: next || null })}
                            onLLMConfigChange={(llm_config) => updateOverride({ llm_config })}
                            llm_config={override.llm_config ?? null}
                            size="sm"
                          />
                        </div>
                      )
                    })}
                  </div>
                )}
              </div>
            )}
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
        </div>
      </div>
    </div>
  )
}

function NameField({
  value,
  onChange,
  suggestedName,
  disabled,
  onNameEdited,
}: {
  value: TraceEvalConfig
  onChange: (next: TraceEvalConfig) => void
  suggestedName?: string
  disabled?: boolean
  onNameEdited?: () => void
}) {
  return (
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
        onChange={(event) => {
          onNameEdited?.()
          onChange({ ...value, name: event.target.value })
        }}
        className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:border-transparent focus:ring-2 focus:ring-primary-500 disabled:opacity-60"
      />
    </div>
  )
}
