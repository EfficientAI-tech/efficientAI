import type { AIProvider } from '../../types/api'

/** LiteLLM async batch API (OpenAI-shaped JSONL). */
const LITELLM_BATCH_PROVIDERS = new Set([
  'openai',
  'azure',
  'aws',
  'mistral',
  'xai',
])

const NATIVE_BATCH_PROVIDERS = new Set(['anthropic', 'google'])

/** Providers supported via Bifrost / LiteLLM Proxy batch APIs when gateway-managed. */
const GATEWAY_BATCH_PROVIDERS = new Set([
  'openai',
  'azure',
  'aws',
  'anthropic',
  'google',
])

const OPENROUTER_PROVIDER = 'openrouter'

function isJevOrTevModel(model: string | null | undefined): boolean {
  const lowered = (model || '').toLowerCase()
  return lowered.includes('jev') || lowered.includes('tev')
}

function gatewayManagedReason(
  provider: string,
  credentialId: string | null | undefined,
  aiProviders: AIProvider[] | undefined,
): string | null {
  if (!credentialId || !aiProviders?.length) return null
  const row = aiProviders.find((item) => item.id === credentialId)
  if (!row?.gateway_managed) return null
  if (GATEWAY_BATCH_PROVIDERS.has(provider)) return null
  return `${providerLabel(provider)} cannot use batch inference through the LLM gateway.`
}

export type BatchInferenceEligibilityInput = {
  runProvider: string | null | undefined
  runModel: string | null | undefined
  runCredentialId?: string | null
  overrides: Record<
    string,
    { provider?: string | null; model?: string | null; credential_id?: string | null }
  >
  classification?: { provider?: string | null; model?: string | null; credential_id?: string | null } | null
  aiProviders?: AIProvider[]
  /** When false, batch is blocked (audio-only / computed-only selection). */
  hasLlmMetrics?: boolean
  /** Server-side catalog check for OpenRouter ``:batch`` models (optional). */
  openrouterBatchModelSlugs?: string[] | null
}

function providerLabel(provider: string): string {
  const known: Record<string, string> = {
    openai: 'OpenAI',
    azure: 'Azure',
    aws: 'AWS',
    mistral: 'Mistral',
    xai: 'xAI',
    anthropic: 'Anthropic',
    google: 'Google',
    openrouter: 'OpenRouter',
    fireworks: 'Fireworks',
    together: 'Together',
  }
  return known[provider] || provider.charAt(0).toUpperCase() + provider.slice(1)
}

function openrouterBatchSlug(model: string): string {
  const trimmed = model.trim()
  return trimmed.endsWith(':batch') ? trimmed : `${trimmed}:batch`
}

function openrouterBatchAllowed(
  model: string,
  catalogSlugs: string[] | null | undefined,
): boolean {
  if (catalogSlugs?.length) {
    return catalogSlugs.includes(openrouterBatchSlug(model))
  }
  return true
}

/** Why batch inference is blocked, or null when allowed. */
export function batchInferenceBlockReason(
  input: BatchInferenceEligibilityInput,
): string | null {
  if (input.hasLlmMetrics === false) {
    return 'Batch inference applies to LLM judge metrics only.'
  }
  const buckets: {
    provider: string
    model: string
    credential_id?: string | null
  }[] = []
  const runProvider = (input.runProvider || '').trim().toLowerCase()
  const runModel = (input.runModel || '').trim()
  if (!runProvider && !runModel) {
    buckets.push({
      provider: 'openai',
      model: 'gpt-4o',
      credential_id: input.runCredentialId,
    })
  } else {
    buckets.push({
      provider: runProvider || 'openai',
      model: runModel || 'gpt-4o',
      credential_id: input.runCredentialId,
    })
  }
  for (const override of Object.values(input.overrides)) {
    if (!override?.provider && !override?.model) continue
    buckets.push({
      provider: (override.provider || runProvider || 'openai').toLowerCase(),
      model: (override.model || runModel || 'gpt-4o').trim(),
      credential_id: override.credential_id,
    })
  }
  if (input.classification?.provider || input.classification?.model) {
    buckets.push({
      provider: (input.classification.provider || '').toLowerCase(),
      model: (input.classification.model || '').trim(),
      credential_id: input.classification.credential_id,
    })
  }
  for (const bucket of buckets) {
    const gateway = gatewayManagedReason(
      bucket.provider,
      bucket.credential_id,
      input.aiProviders,
    )
    if (gateway) return gateway
    if (isJevOrTevModel(bucket.model)) {
      return `${bucket.model} cannot use batch inference.`
    }
    if (bucket.provider === OPENROUTER_PROVIDER) {
      if (!openrouterBatchAllowed(bucket.model, input.openrouterBatchModelSlugs)) {
        return `${bucket.model} has no OpenRouter batch model.`
      }
      continue
    }
    if (
      !LITELLM_BATCH_PROVIDERS.has(bucket.provider) &&
      !NATIVE_BATCH_PROVIDERS.has(bucket.provider)
    ) {
      return `${providerLabel(bucket.provider)} does not support batch inference.`
    }
  }
  return null
}

export function resolveBatchEligibility(input: BatchInferenceEligibilityInput): {
  allowed: boolean
  reason: string | null
} {
  const reason = batchInferenceBlockReason(input)
  return { allowed: reason === null, reason }
}