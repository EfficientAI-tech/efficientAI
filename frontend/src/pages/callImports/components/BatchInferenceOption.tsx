import { Clock } from 'lucide-react'

const BATCH_SIZE_HINT = 1000

export type BatchInferenceOptionProps = {
  id: string
  checked: boolean
  disabled: boolean
  blockReason: string | null
  onChange: (checked: boolean) => void
  /** Import or run size. Hover mentions it when it is at or under the recommended size. */
  rowCount?: number | null
  className?: string
}

function batchSizeHover(rowCount: number | null | undefined): string {
  const base = `Best for more than ${BATCH_SIZE_HINT.toLocaleString()} rows.`
  if (rowCount == null || rowCount > BATCH_SIZE_HINT) return base
  return `${base} This import has ${rowCount.toLocaleString()}.`
}

export function BatchInferenceOption({
  id,
  checked,
  disabled,
  blockReason,
  onChange,
  rowCount,
  className = '',
}: BatchInferenceOptionProps) {
  const blocked = checked && Boolean(blockReason)

  return (
    <div
      className={[
        'rounded-lg border p-3 transition-colors',
        blocked
          ? 'border-amber-300 bg-amber-50'
          : checked
            ? 'border-amber-300 bg-amber-50'
            : 'border-amber-200 bg-amber-50/40',
        className,
      ].join(' ')}
    >
      <label
        htmlFor={id}
        title={batchSizeHover(rowCount)}
        className="flex cursor-pointer items-start gap-3"
      >
        <input
          id={id}
          type="checkbox"
          className="mt-0.5 h-4 w-4 rounded border-gray-300 text-amber-600 focus:ring-amber-500"
          checked={checked}
          disabled={disabled}
          onChange={(event) => onChange(event.target.checked)}
        />
        <span className="min-w-0 flex-1 text-xs">
          <span className="flex items-center gap-1.5 font-semibold text-gray-900">
            <Clock className="h-3.5 w-3.5 shrink-0 text-amber-700" aria-hidden />
            Provider batch inference
          </span>
          <span className="mt-1 block text-gray-600">
            ~50% lower token cost. Scores are not immediate.
          </span>
          {blocked ? (
            <span className="mt-1.5 block text-amber-950">{blockReason}</span>
          ) : null}
        </span>
      </label>
    </div>
  )
}