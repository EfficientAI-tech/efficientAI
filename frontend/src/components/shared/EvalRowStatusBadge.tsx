import { Hourglass } from 'lucide-react'
import type { CallImportEvaluationRow } from '../../types/api'
import StatusBadge from './StatusBadge'

interface EvalRowStatusBadgeProps {
  row: Pick<CallImportEvaluationRow, 'status' | 'batch_waiting'>
  size?: 'sm' | 'md'
}

export default function EvalRowStatusBadge({
  row,
  size = 'md',
}: EvalRowStatusBadgeProps) {
  if (row.batch_waiting) {
    const iconClass = size === 'sm' ? 'w-2.5 h-2.5' : 'w-3 h-3'
    const paddingClass = size === 'sm' ? 'px-2 py-0.5' : 'px-2.5 py-1'
    const textClass = size === 'sm' ? 'text-[10px]' : 'text-xs'
    return (
      <span
        className={`inline-flex items-center gap-1 ${paddingClass} rounded-full ${textClass} font-medium bg-sky-100 text-sky-800`}
        title="Waiting for provider batch inference results"
      >
        <Hourglass className={iconClass} />
        Waiting on batch
      </span>
    )
  }
  return <StatusBadge status={row.status} size={size} />
}