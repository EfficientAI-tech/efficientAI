import type { InferenceMode } from './inferenceMode'
import { inferenceModeBadgeLabel, inferenceModeBadgeTitle } from './inferenceMode'

type InferenceModeBadgeProps = {
  mode: InferenceMode
}

/** Muted suffix for batch inference only (not shown for sync). */
export default function InferenceModeBadge({ mode }: InferenceModeBadgeProps) {
  if (mode === 'sync') return null
  return (
    <span
      title={inferenceModeBadgeTitle(mode)}
      className="shrink-0 font-normal text-gray-500"
    >
      {' '}
      · {inferenceModeBadgeLabel(mode)}
    </span>
  )
}