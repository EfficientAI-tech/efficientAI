export type InferenceMode = 'sync' | 'batch' | 'openrouter_batch'

/** Filter dropdown value (batch_any → both LiteLLM and OpenRouter batch APIs). */
export type InferenceModeFilter = '' | 'sync' | 'batch_any'

export const INFERENCE_MODE_FILTER_OPTIONS: Array<{
  id: InferenceModeFilter
  label: string
}> = [
  { id: '', label: 'All inference' },
  { id: 'sync', label: 'Sync API' },
  { id: 'batch_any', label: 'Batch API' },
]

export function inferenceModeFilterLabel(value: InferenceModeFilter): string {
  return (
    INFERENCE_MODE_FILTER_OPTIONS.find((o) => o.id === value)?.label ||
    'All inference'
  )
}

export function inferenceModeBadgeLabel(mode: InferenceMode): string {
  if (mode === 'openrouter_batch') return 'Batch (OpenRouter)'
  if (mode === 'batch') return 'Batch'
  return ''
}

export function inferenceModeBadgeTitle(mode: InferenceMode): string {
  if (mode === 'batch') {
    return 'Provider batch API (LiteLLM); token rates at 50% of sync'
  }
  if (mode === 'openrouter_batch') {
    return 'OpenRouter batch API; OpenRouter-reported or :batch catalog pricing'
  }
  return 'Synchronous (live) API'
}

export function parseInferenceFilterForBar(raw: string | null): InferenceModeFilter {
  if (raw === 'sync' || raw === 'batch_any') return raw
  return ''
}

export function parseInferenceModeApiParam(raw: string | null): string {
  if (!raw) return ''
  if (
    raw === 'sync' ||
    raw === 'batch_any' ||
    raw === 'batch' ||
    raw === 'openrouter_batch'
  ) {
    return raw
  }
  return ''
}

export function isExactInferenceDrillFilter(
  raw: string | null,
): raw is InferenceMode {
  return raw === 'sync' || raw === 'batch' || raw === 'openrouter_batch'
}

export function inferenceModeChipLabel(apiParam: string): string {
  if (apiParam === 'batch_any') return 'Batch API'
  if (apiParam === 'sync') return 'Sync API'
  if (apiParam === 'batch') return 'Batch (LiteLLM)'
  if (apiParam === 'openrouter_batch') return 'Batch (OpenRouter)'
  return 'Inference'
}