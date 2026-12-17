import { Hourglass, Loader2 } from 'lucide-react'
import {
  batchRunPhaseLabel,
  batchRunPhaseUsesSpinner,
  type BatchRunPhase,
} from '../../pages/callImports/batchRunPhase'
import StatusBadge from './StatusBadge'

interface EvaluationStatusBadgeProps {
  status: string
  /** From ``deriveBatchRunPhase`` or ``latestEvaluationBatchPhase``; null renders the plain status. */
  batchPhase: BatchRunPhase | null
  provider?: string | null
  size?: 'sm' | 'md'
}

const PHASE_STYLES: Record<BatchRunPhase, string> = {
  preparing: 'bg-blue-100 text-blue-800',
  submitting: 'bg-blue-100 text-blue-800',
  at_provider: 'bg-sky-100 text-sky-800',
  writing_scores: 'bg-blue-100 text-blue-800',
}

export default function EvaluationStatusBadge({
  status,
  batchPhase,
  provider,
  size = 'md',
}: EvaluationStatusBadgeProps) {
  if (!batchPhase) {
    return <StatusBadge status={status} size={size} />
  }

  const iconClass = size === 'sm' ? 'w-2.5 h-2.5' : 'w-3 h-3'
  const paddingClass = size === 'sm' ? 'px-2 py-0.5' : 'px-2.5 py-1'
  const textClass = size === 'sm' ? 'text-[10px]' : 'text-xs'

  return (
    <span
      className={`inline-flex items-center gap-1 ${paddingClass} rounded-full ${textClass} font-medium ${PHASE_STYLES[batchPhase]}`}
      title={
        batchPhase === 'at_provider'
          ? 'Provider batch inference: results arrive within 24 hours'
          : undefined
      }
    >
      {batchRunPhaseUsesSpinner(batchPhase) ? (
        <Loader2 className={`${iconClass} animate-spin`} />
      ) : (
        <Hourglass className={iconClass} />
      )}
      {batchRunPhaseLabel(batchPhase, provider)}
    </span>
  )
}
