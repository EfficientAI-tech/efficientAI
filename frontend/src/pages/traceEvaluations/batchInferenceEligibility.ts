import type { AIProvider } from '../../types/api'

const LITELLM_BATCH_PROVIDERS = new Set(['openai', 'azure', 'aws', 'mistral', 'xai'])
const NATIVE_BATCH_PROVIDERS = new Set(['anthropic', 'google'])
const GATEWAY_BATCH_PROVIDERS = new Set(['openai', 'azure', 'aws', 'anthropic', 'google'])
const OPENROUTER_PROVIDER = 'openrouter'

function isJevOrTevModel(model: string | null | undefined): boolean {
  const lowered = (model || '').toLowerCase()
  return lowered.includes('jev') || lowered.includes('tev')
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

function judgeBlockReason(
  provider: string | null | undefined,
  model: string | null | undefined,
  credentialId: string | null | undefined,
  aiProviders: AIProvider[] | undefined,
): string | null {
  const providerNorm = (provider || '').trim().toLowerCase()
  const modelNorm = (model || '').trim()
  if (!providerNorm || !modelNorm) {
    return 'Select an evaluation LLM provider and model before using batch inference.'
  }
  if (isJevOrTevModel(modelNorm)) {
    return `${modelNorm} is a JEV/TEV classifier and cannot use batch inference.`
  }
  const gatewayReason = gatewayManagedReason(providerNorm, credentialId, aiProviders)
  if (gatewayReason) return gatewayReason
  if (providerNorm === OPENROUTER_PROVIDER) return null
  if (LITELLM_BATCH_PROVIDERS.has(providerNorm) || NATIVE_BATCH_PROVIDERS.has(providerNorm)) {
    return null
  }
  return `${providerLabel(providerNorm)} does not support batch inference. Choose OpenAI, Azure, AWS, Mistral, xAI, Anthropic, Google, or OpenRouter.`
}

export function batchInferenceBlockReason(input: {
  runProvider: string | null | undefined
  runModel: string | null | undefined
  runCredentialId?: string | null
  overrides?: Record<string, { provider?: string | null; model?: string | null; credential_id?: string | null }>
  classification?: { provider?: string | null; model?: string | null; credential_id?: string | null } | null
  aiProviders?: AIProvider[]
  hasLlmMetrics?: boolean
}): string | null {
  if (input.hasLlmMetrics === false) {
    return 'Batch inference needs at least one LLM-scored metric.'
  }
  const runReason = judgeBlockReason(
    input.runProvider,
    input.runModel,
    input.runCredentialId,
    input.aiProviders,
  )
  if (runReason) return runReason
  if (input.classification?.provider || input.classification?.model) {
    const classificationReason = judgeBlockReason(
      input.classification.provider,
      input.classification.model,
      input.classification.credential_id,
      input.aiProviders,
    )
    if (classificationReason) return classificationReason
  }
  for (const override of Object.values(input.overrides || {})) {
    if (!override.provider && !override.model) continue
    const overrideReason = judgeBlockReason(
      override.provider,
      override.model,
      override.credential_id,
      input.aiProviders,
    )
    if (overrideReason) return overrideReason
  }
  return null
}
