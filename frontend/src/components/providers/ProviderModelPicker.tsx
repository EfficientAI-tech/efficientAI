/**
 * Shared provider+model picker used wherever the user has to choose an
 * AI Provider (LLM or STT) plus a model from the org's configured
 * credentials. Wraps the `listAIProviders` + `getModelOptions(provider)`
 * pair that several pages (PromptPartials, Scenarios, EvaluatorDetail,
 * VoiceBundles) had open-coded with slight variations.
 *
 * The component is intentionally headless about *what kind* of model
 * we're picking — pass `kind="stt"` to filter `getModelOptions` to the
 * `stt` array, or `kind="llm"` for the `llm` array. The UI labels and
 * empty-state hints adjust accordingly.
 *
 * Credentials live in two tables in this codebase:
 *   - `AIProvider`  — LLM-style providers (OpenAI, Anthropic, …)
 *   - `Integration` — voice / STT platforms (Deepgram, Sarvam, Smallest,
 *     ElevenLabs, etc.) added via Configurations → Integrations
 * Backend STT resolution (`TranscriptionService._get_api_key_for_provider`)
 * already checks both tables, so the picker has to merge them too —
 * otherwise users who configured Deepgram under "Voice Platforms"
 * would see only OpenAI as an STT option.
 *
 * `value` may be partially filled (provider only, no model) so callers
 * can implement an "Auto" / "Use run default" affordance by clearing
 * both fields.
 */
import { useEffect, useMemo } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Bot, AudioLines } from 'lucide-react'

import { apiClient } from '../../lib/api'
import type { AIProvider, Integration } from '../../types/api'
import LLMAdvancedOptionsPanel from './LLMAdvancedOptionsPanel'
import type { LLMGenerationConfig } from '../../config/llmGenerationParams'
import { resolveActiveAIProvider } from '../../lib/gatewayRouting'
import {
  buildLLMProviderKeys,
  formatGatewayCredentialLabel,
  credentialIdForProvider,
  resolveLLMModelsForCredential,
  shouldAlwaysShowCredentialPicker,
} from '../../lib/llmModelOptions'

const PROVIDER_LABELS: Record<string, string> = {
  openai: 'OpenAI',
  anthropic: 'Anthropic',
  openrouter: 'OpenRouter',
  xai: 'xAI',
  fireworks: 'Fireworks AI',
  google: 'Google',
  cohere: 'Cohere',
  mistral: 'Mistral',
  meta: 'Meta',
  together: 'Together',
  typesafe: 'TypeSafe',
  perplexity: 'Perplexity',
  azure: 'Azure',
  aws: 'AWS',
  custom: 'Custom',
  deepgram: 'Deepgram',
  elevenlabs: 'ElevenLabs',
  sarvam: 'Sarvam',
  smallest: 'Smallest',
}

export interface ProviderModelValue {
  provider: string | null
  model: string | null
  credential_id?: string | null
  llm_config?: LLMGenerationConfig | null
}

/** Origin of a credential row, used for de-duplication + tooltip copy. */
type CredentialSource = 'aiprovider' | 'integration'

interface CredentialRow {
  id: string
  /** Lower-cased provider key — e.g. "openai", "deepgram". */
  provider: string
  is_active: boolean
  is_default?: boolean
  name?: string | null
  source: CredentialSource
  gateway_model?: string | null
}

export interface ProviderModelPickerProps {
  /** Which model array to use from `getModelOptions` (also drives icons / labels). */
  kind: 'llm' | 'stt'
  value: ProviderModelValue
  onChange: (next: ProviderModelValue) => void
  /** Restrict providers to this allow-list (lower-cased). Useful for STT (only some providers support diarization). */
  providerAllowList?: string[]
  /** Optional placeholder shown as the first <option> when both fields are empty. */
  defaultLabel?: string
  /** Compact = side-by-side selects; default keeps that layout. */
  className?: string
  /** When true, show a "credential" row that lets the user pin a specific AIProvider row. */
  allowCredentialPick?: boolean
  disabled?: boolean
  /** Restrict selectable LLM models (e.g. System 1-only for classification metrics). */
  modelFilter?: (model: string) => boolean
  /** LLM-only diarisation: keep providers and models that can accept audio. */
  audioCapableOnly?: boolean
  /** Shown when ``modelFilter`` leaves the selected provider/credential with nothing to pick. */
  incompatibleHint?: string
  /** When false, hide the LLM advanced options panel (LLM kind only). */
  showAdvancedOptions?: boolean
  /** When false, leave the model empty until the user picks one. */
  autoSelectFirstModel?: boolean
}

const AUDIO_LLM_PROVIDERS = new Set(['openai', 'google', 'openrouter', 'custom'])

/** Models the LLM-only diariser can send audio to. */
export function isAudioCapableModel(provider: string, model: string): boolean {
  const providerKey = provider.trim().toLowerCase()
  const modelKey = model.trim().toLowerCase()
  if (!modelKey) return false
  if (providerKey === 'custom') return true
  if (providerKey === 'openai') return modelKey.includes('audio')
  if (providerKey === 'google') return modelKey.includes('gemini')
  if (providerKey === 'openrouter') {
    return modelKey.includes('gemini') || modelKey.includes('audio')
  }
  return false
}

import { INTEGRATION_LLM_PLATFORMS } from '../../lib/integrationLlmPlatforms'

export default function ProviderModelPicker({
  kind,
  value,
  onChange,
  providerAllowList,
  defaultLabel,
  className,
  allowCredentialPick = false,
  disabled = false,
  showAdvancedOptions = true,
  modelFilter,
  audioCapableOnly = false,
  incompatibleHint = 'No compatible models for this provider.',
  autoSelectFirstModel = true,
}: ProviderModelPickerProps) {
  const { data: aiProviders = [] } = useQuery<AIProvider[]>({
    queryKey: ['ai-providers'],
    queryFn: () => apiClient.listAIProviders(),
  })
  // STT credentials (Deepgram, Sarvam, Smallest, ElevenLabs, …) are
  // typically stored in the Integration table when the user adds them
  // via Configurations → Integrations → "Voice Platform". Pull those
  // too so the picker reflects every credential the backend can
  // actually resolve.
  const { data: integrations = [] } = useQuery<Integration[]>({
    queryKey: ['integrations'],
    queryFn: () => apiClient.listIntegrations(),
    enabled: kind === 'stt' || kind === 'llm',
  })

  const integrationCredentialRows: CredentialRow[] =
    kind === 'stt'
      ? integrations.map<CredentialRow>((i) => ({
        id: i.id,
        provider: (i.platform || '').toLowerCase(),
        is_active: i.is_active,
        is_default: i.is_default,
        name: i.name ?? null,
        source: 'integration',
      }))
      : integrations
        .filter((i) =>
          INTEGRATION_LLM_PLATFORMS.has((i.platform || '').toLowerCase()),
        )
        .map<CredentialRow>((i) => ({
          id: i.id,
          provider: (i.platform || '').toLowerCase(),
          is_active: i.is_active,
          is_default: i.is_default,
          name: i.name ?? null,
          source: 'integration',
        }))

  const allCredentials: CredentialRow[] = [
    ...aiProviders.map<CredentialRow>((p) => ({
      id: p.id,
      provider: (p.provider || '').toLowerCase(),
      is_active: p.is_active,
      is_default: p.is_default,
      name: p.name ?? null,
      source: 'aiprovider',
      gateway_model: p.gateway_model ?? null,
    })),
    ...integrationCredentialRows,
  ]

  const allowSet = providerAllowList
    ? new Set(providerAllowList.map((p) => p.toLowerCase()))
    : null

  const integrationLlmKeys = integrationCredentialRows.map((r) => r.provider)

  const llmProviderKeys =
    kind === 'llm'
      ? buildLLMProviderKeys(aiProviders, integrationLlmKeys, {
        providerAllowList,
      })
      : []

  const eligibleProviders = allCredentials.filter((p) => {
    if (!p.is_active) return false
    if (kind === 'llm') {
      return llmProviderKeys.includes(p.provider)
    }
    if (allowSet && !allowSet.has(p.provider)) return false
    return true
  })
  // Group rows by provider key so the dropdown shows one entry per
  // provider; credential pinning happens in the secondary select.
  const providerKeys = Array.from(
    new Set(eligibleProviders.map((p) => p.provider)),
  ).filter(
    (key) =>
      !audioCapableOnly ||
      kind !== 'llm' ||
      AUDIO_LLM_PROVIDERS.has(key),
  )

  const activeCredential = useMemo(() => {
    if (!value.provider) return undefined
    if (value.credential_id) {
      const pinned = allCredentials.find(
        (row) => row.is_active && row.id === value.credential_id,
      )
      // Voice and other Integration rows do not use an AIProvider allowlist.
      // Falling back to the same-named AIProvider hid every STT model.
      if (pinned?.source === 'integration') return undefined
      if (pinned?.source === 'aiprovider') {
        return aiProviders.find((row) => row.id === pinned.id)
      }
    }
    if (kind === 'stt') return undefined
    return resolveActiveAIProvider(aiProviders, value.provider, null)
  }, [aiProviders, allCredentials, kind, value.provider, value.credential_id])

  const { data: modelOptions } = useQuery({
    queryKey: ['model-options', value.provider],
    queryFn: () => apiClient.getModelOptions(value.provider as string),
    enabled: !!value.provider,
  })

  const rawModels =
    (kind === 'stt' ? modelOptions?.stt : modelOptions?.llm) || []

  const catalogModels = (() => {
    if (!activeCredential) {
      return { mode: 'catalog' as const, models: rawModels }
    }
    if (kind === 'llm') {
      return resolveLLMModelsForCredential(activeCredential, rawModels)
    }
    const allowlist = activeCredential.enabled_models?.filter((model) => model?.trim()) ?? []
    if (!allowlist.length) {
      return { mode: 'catalog' as const, models: rawModels }
    }
    const allowed = new Set(allowlist)
    return {
      mode: 'catalog' as const,
      models: rawModels.filter((model) => allowed.has(model)),
    }
  })()

  const resolvedGatewayDirectModel =
    catalogModels.mode === 'gateway_direct' ? catalogModels.model : null

  const unfilteredModels =
    catalogModels.mode === 'gateway_direct'
      ? []
      : catalogModels.models.filter((model) =>
        audioCapableOnly && kind === 'llm' && value.provider
          ? isAudioCapableModel(value.provider, model)
          : true,
      )
  const models =
    modelFilter && kind === 'llm' ? unfilteredModels.filter(modelFilter) : unfilteredModels
  const hasIncompatibleSelection = Boolean(
    modelFilter &&
    kind === 'llm' &&
    value.provider &&
    (resolvedGatewayDirectModel
      ? !modelFilter(resolvedGatewayDirectModel)
      : unfilteredModels.length > 0 && models.length === 0),
  )

  useEffect(() => {
    if (!audioCapableOnly || kind !== 'llm' || !value.provider) return
    if (AUDIO_LLM_PROVIDERS.has(value.provider.toLowerCase())) return
    onChange({
      provider: null,
      model: null,
      credential_id: null,
      llm_config: null,
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [audioCapableOnly, kind, value.provider])

  // Auto-pick the first model when the provider changes and the
  // currently-selected model isn't valid for it. Avoids a confusing
  // empty-model state after the user picks a provider.
  useEffect(() => {
    if (!value.provider) return
    if (resolvedGatewayDirectModel) {
      if (value.model) onChange({ ...value, model: null })
      return
    }
    if (!models.length) return
    if (value.model && models.includes(value.model)) return
    // A provider with one enabled model has no other choice. Select it so the
    // dropdown and the saved value stay in sync. Several models still require
    // an explicit pick when auto-select is off.
    if (!autoSelectFirstModel && models.length !== 1) {
      if (value.model) {
        onChange({
          ...value,
          model: null,
        })
      }
      return
    }
    onChange({
      ...value,
      model: models[0],
      credential_id: credentialIdForProvider(
        aiProviders,
        value.provider,
        value.credential_id,
      ),
    })
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value.provider, models, resolvedGatewayDirectModel, autoSelectFirstModel])

  const selectedProviderKey = value.provider?.toLowerCase() ?? ''

  const credentialRows = selectedProviderKey
    ? allCredentials.filter(
      (p) => p.is_active && p.provider === selectedProviderKey,
    )
    : []

  const aiCredentialRows = selectedProviderKey
    ? aiProviders.filter(
      (p) =>
        p.is_active &&
        p.provider.toLowerCase() === selectedProviderKey,
    )
    : []

  const showCredentialPicker =
    allowCredentialPick &&
    (credentialRows.length > 1 ||
      (value.provider &&
        shouldAlwaysShowCredentialPicker(value.provider, aiProviders)))

  const Icon = kind === 'stt' ? AudioLines : Bot

  return (
    <div className={className ?? 'space-y-2'}>
      <div className="flex gap-3">
        <div className="flex-1">
          <label className="block text-xs font-medium text-gray-600 mb-1">
            <Icon className="w-3 h-3 inline mr-1" />
            {kind === 'stt' ? 'STT Provider' : 'LLM Provider'}
          </label>
          <select
            value={value.provider ?? ''}
            disabled={disabled}
            onChange={(e) => {
              const provider = e.target.value || null
              let credential_id: string | null = null
              if (
                provider === 'custom' &&
                allowCredentialPick &&
                kind === 'llm'
              ) {
                const customCred =
                  aiProviders.find(
                    (p) =>
                      p.is_active &&
                      p.provider.toLowerCase() === 'custom' &&
                      p.is_default,
                  ) ??
                  aiProviders.find(
                    (p) =>
                      p.is_active && p.provider.toLowerCase() === 'custom',
                  )
                credential_id = customCred?.id ?? null
              }
              onChange({ provider, model: null, credential_id })
            }}
            className="w-full px-3 py-2 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 bg-white disabled:bg-gray-50"
          >
            <option value="">{defaultLabel ?? 'Select a provider'}</option>
            {providerKeys.map((p) => (
              <option key={p} value={p}>
                {PROVIDER_LABELS[p] || p}
              </option>
            ))}
          </select>
          {eligibleProviders.length === 0 && (
            <p className="mt-1 text-xs text-amber-600">
              {kind === 'stt'
                ? 'No matching STT credentials configured. Add one under Configurations → Integrations.'
                : 'No matching AI providers configured for your org.'}
            </p>
          )}
        </div>
        <div className="flex-1">
          {resolvedGatewayDirectModel ? (
            <>
              <label className="block text-xs font-medium text-gray-600 mb-1">
                Gateway model
              </label>
              <div
                className="w-full px-3 py-2 text-sm border border-gray-300 rounded-lg bg-gray-50 text-gray-700 truncate"
                title={resolvedGatewayDirectModel}
              >
                {resolvedGatewayDirectModel}
              </div>
              <p className="mt-1 text-xs text-gray-500">
                Model is fixed on the integration — Bifrost gateway routing applies.
              </p>
            </>
          ) : (
            <>
              <label className="block text-xs font-medium text-gray-600 mb-1">
                Model
              </label>
              <select
                value={value.model ?? ''}
                disabled={disabled || !value.provider}
                onChange={(e) =>
                  onChange({
                    ...value,
                    model: e.target.value || null,
                    credential_id: credentialIdForProvider(
                      aiProviders,
                      value.provider,
                      value.credential_id,
                    ),
                  })
                }
                className="w-full px-3 py-2 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 bg-white disabled:bg-gray-50 disabled:text-gray-400"
              >
                {!value.provider ? (
                  <option value="">Pick a provider first</option>
                ) : models.length === 0 ? (
                  <option value="">Loading models...</option>
                ) : (
                  <>
                    {!value.model || !models.includes(value.model) ? (
                      <option value="">Select a model</option>
                    ) : null}
                    {models.map((m) => (
                      <option key={m} value={m}>
                        {m}
                      </option>
                    ))}
                  </>
                )}
              </select>
            </>
          )}
        </div>
      </div>
      {showCredentialPicker && (
        <div>
          <label className="block text-xs font-medium text-gray-600 mb-1">
            Credential
          </label>
          <select
            value={value.credential_id ?? ''}
            disabled={disabled}
            onChange={(e) =>
              onChange({
                ...value,
                credential_id: e.target.value || null,
              })
            }
            className="w-full px-3 py-2 text-sm border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 bg-white"
          >
            <option value="">Org default</option>
            {credentialRows.map((c) => {
              const aiRow =
                c.source === 'aiprovider'
                  ? aiCredentialRows.find((p) => p.id === c.id)
                  : undefined
              const label =
                aiRow && value.provider === 'custom'
                  ? formatGatewayCredentialLabel(aiRow, PROVIDER_LABELS)
                  : [
                    c.name || c.id.slice(0, 8),
                    c.is_default ? ' (default)' : '',
                    c.source === 'integration' ? ' · Integration' : '',
                    aiRow?.gateway_model?.trim()
                      ? ` · ${aiRow.gateway_model.trim()}`
                      : '',
                  ].join('')
              return (
                <option key={`${c.source}:${c.id}`} value={c.id}>
                  {label}
                </option>
              )
            })}
          </select>
        </div>
      )}
      {hasIncompatibleSelection && (
        <p className="mt-1 text-xs text-amber-700">{incompatibleHint}</p>
      )}
      {kind === 'llm' &&
        showAdvancedOptions &&
        value.provider &&
        !resolvedGatewayDirectModel && (
          <LLMAdvancedOptionsPanel
            provider={value.provider}
            value={value.llm_config ?? null}
            disabled={disabled}
            onChange={(llm_config) => onChange({ ...value, llm_config })}
          />
        )}
    </div>
  )
}
