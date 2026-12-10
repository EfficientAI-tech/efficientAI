import type { AIProvider } from '../../types/api'

const BATCH_PROVIDERS = new Set(['openai', 'anthropic', 'google'])

function isJevOrTevModel(model: string | null | undefined): boolean {
  const lowered = (model || '').toLowerCase()
  return lowered.includes('jev') || lowered.includes('tev')
}

function gatewayManagedReason(
  credentialId: string | null | undefined,
  aiProviders: AIProvider[] | undefined,
): string | null {
  if (!credentialId || !aiProviders?.length) return null
  const row = aiProviders.find((item) => item.id === credentialId)
  if (row?.gateway_managed) {
    return 'Gateway-managed credentials cannot use provider batch inference.'
  }
  return null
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
    const gateway = gatewayManagedReason(bucket.credential_id, input.aiProviders)
    if (gateway) return gateway
    if (isJevOrTevModel(bucket.model)) {
      return `${bucket.model} is a JEV/TEV classifier and cannot use batch inference.`
    }
    if (!BATCH_PROVIDERS.has(bucket.provider)) {
      return `${bucket.provider} does not support batch inference. Choose OpenAI, Anthropic, or Google.`
    }
    if (
      bucket.provider === 'google' &&
      !bucket.model.toLowerCase().includes('gemini')
    ) {
      return `${bucket.model} is not a Gemini model, so it cannot use the Gemini batch API.`
    }
  }
  return null
}

export function resolveBatchEligibility(input: BatchInferenceEligibilityInput): {
  allowed: boolean
  reason: string | null
} {
  const reason = batchInferenceBlockReason(input)
  return { allowed: reason == null, reason }
}