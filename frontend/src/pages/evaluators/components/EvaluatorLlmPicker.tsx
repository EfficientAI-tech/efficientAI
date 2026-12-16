import { useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { apiClient } from '../../../lib/api'
import { ModelProvider, type AIProvider } from '../../../types/api'
import { Brain, Info } from 'lucide-react'
import { getProviderLabel } from '../../../config/providers'
import AnchoredSelect from '../../../components/shared/AnchoredSelect'
import { INTEGRATION_LLM_PLATFORMS } from '../../../lib/integrationLlmPlatforms'
import { buildLLMProviderKeys, resolveLLMModelsForCredential } from '../../../lib/llmModelOptions'
import { resolveActiveAIProvider } from '../../../lib/gatewayRouting'

interface Props {
  llmProvider: ModelProvider | null
  llmModel: string
  onProviderChange: (provider: ModelProvider | null) => void
  onModelChange: (model: string) => void
  title?: string
  description?: string
  /** Tighter layout for wizards / modals (title + tooltip, less padding). */
  compact?: boolean
}

const PROVIDER_LABELS: Record<string, string> = {
  openai: 'OpenAI',
  anthropic: 'Anthropic',
  openrouter: 'OpenRouter',
  xai: 'xAI',
  fireworks: 'Fireworks AI',
  google: 'Google',
  cohere: 'Cohere',
  mistral: 'Mistral',
  sarvam: 'Sarvam',
  custom: 'Custom',
}

function providerDisplayLabel(key: string): string {
  const enumVal = Object.values(ModelProvider).find((p) => p === key)
  if (enumVal) return getProviderLabel(enumVal)
  return PROVIDER_LABELS[key] || key
}

export default function EvaluatorLlmPicker({
  llmProvider,
  llmModel,
  onProviderChange,
  onModelChange,
  title = 'Evaluation LLM',
  description = 'Required — select the provider and model used for post-call transcript evaluation.',
  compact = false,
}: Props) {
  const { data: aiProviders = [], isLoading: aiLoading } = useQuery<AIProvider[]>({
    queryKey: ['ai-providers'],
    queryFn: () => apiClient.listAIProviders(),
    staleTime: 60_000,
  })

  const { data: integrations = [], isLoading: integrationsLoading } = useQuery({
    queryKey: ['integrations'],
    queryFn: () => apiClient.listIntegrations(),
    staleTime: 60_000,
  })

  const credentialsLoading = aiLoading || integrationsLoading

  const configuredProviderKeys = useMemo(() => {
    const integrationKeys = integrations
      .filter(
        (i) => i.is_active && INTEGRATION_LLM_PLATFORMS.has((i.platform || '').toLowerCase()),
      )
      .map((i) => (i.platform || '').toLowerCase())
    return buildLLMProviderKeys(aiProviders, integrationKeys)
  }, [aiProviders, integrations])

  const providerKey = llmProvider?.toLowerCase() ?? ''

  const { data: modelOptions, isFetching: modelsLoading } = useQuery({
    queryKey: ['model-options', providerKey],
    queryFn: () => apiClient.getModelOptions(providerKey),
    enabled: Boolean(providerKey),
    staleTime: 5 * 60 * 1000,
  })

  const activeCredential = useMemo(() => {
    if (!llmProvider) return undefined
    return resolveActiveAIProvider(aiProviders, llmProvider, null)
  }, [aiProviders, llmProvider])

  const resolvedModels = useMemo(() => {
    if (!llmProvider) return []
    const catalog = modelOptions?.llm ?? []
    const resolved = resolveLLMModelsForCredential(activeCredential, catalog)
    if (resolved.mode === 'gateway_direct') return [resolved.model]
    return resolved.models
  }, [llmProvider, modelOptions?.llm, activeCredential])

  const providerOptions = useMemo(
    () => [
      { value: '', label: 'Select provider' },
      ...configuredProviderKeys.map((key) => ({
        value: key,
        label: providerDisplayLabel(key),
      })),
    ],
    [configuredProviderKeys],
  )

  const modelOptionsList = useMemo(() => {
    if (!llmProvider) {
      return [{ value: '', label: 'Select provider first' }]
    }
    if (modelsLoading && resolvedModels.length === 0) {
      return [{ value: '', label: 'Loading models…' }]
    }
    if (resolvedModels.length === 0) {
      return [{ value: '', label: 'No models for this credential' }]
    }
    return resolvedModels.map((model) => ({ value: model, label: model }))
  }, [llmProvider, modelsLoading, resolvedModels])

  const handleProviderSelect = (value: string) => {
    if (!value) {
      onProviderChange(null)
      onModelChange('')
      return
    }
    const provider = value as ModelProvider
    onProviderChange(provider)
    onModelChange('')
  }

  const shellClass = compact
    ? 'space-y-2 rounded-lg border border-purple-200 bg-purple-50 px-3 py-2'
    : 'space-y-3 rounded-lg border border-purple-200 bg-purple-50 p-4'
  const gridGap = compact ? 'gap-2 sm:grid-cols-2' : 'gap-4 md:grid-cols-2'

  return (
    <div className={shellClass}>
      <div className="flex items-center gap-1.5">
        <Brain className="h-3.5 w-3.5 shrink-0 text-purple-600" />
        <h4 className="text-sm font-semibold text-gray-900">{title}</h4>
        {compact ? (
          <button
            type="button"
            className="text-gray-400 hover:text-gray-600"
            title={description}
            aria-label={description}
          >
            <Info className="h-3.5 w-3.5" />
          </button>
        ) : null}
      </div>
      {!compact ? <p className="text-xs text-gray-500">{description}</p> : null}

      {credentialsLoading ? (
        <div className={`grid grid-cols-1 ${gridGap}`} aria-busy="true">
          <div className="space-y-1">
            <div className="h-3 w-16 rounded bg-purple-100" />
            <div className="h-9 rounded-lg border border-purple-100 bg-white/80 animate-pulse" />
          </div>
          <div className="space-y-1">
            <div className="h-3 w-12 rounded bg-purple-100" />
            <div className="h-9 rounded-lg border border-purple-100 bg-white/80 animate-pulse" />
          </div>
        </div>
      ) : (
        <>
          <div className={`grid grid-cols-1 ${gridGap}`}>
            <AnchoredSelect
              label="Provider"
              value={llmProvider ?? ''}
              options={providerOptions}
              onChange={handleProviderSelect}
              placeholder="Select provider"
            />
            <AnchoredSelect
              label="Model"
              value={llmModel}
              options={modelOptionsList}
              onChange={onModelChange}
              disabled={!llmProvider || (modelsLoading && resolvedModels.length === 0)}
              placeholder="Select model"
              maxMenuHeight={320}
            />
          </div>
          {configuredProviderKeys.length === 0 ? (
            <p className="text-xs text-gray-600">
              Add an LLM credential under{' '}
              <span className="font-medium">Configurations → AI Providers</span> to
              evaluate with your own models.
            </p>
          ) : null}
        </>
      )}
    </div>
  )
}
