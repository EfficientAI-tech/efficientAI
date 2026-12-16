import { Clock } from 'lucide-react'

export type BatchInferenceOptionProps = {
  id: string
  checked: boolean
  disabled: boolean
  blockReason: string | null
  onChange: (checked: boolean) => void
  className?: string
}

export function BatchInferenceOption({
  id,
  checked,
  disabled,
  blockReason,
  onChange,
  className = '',
}: BatchInferenceOptionProps) {
  const active = checked && !disabled

  return (
    <div
      className={[
        'rounded-lg border p-3 transition-colors',
        disabled
          ? 'border-gray-200 bg-gray-50/80'
          : active
            ? 'border-amber-300 bg-amber-50'
            : 'border-amber-200 bg-amber-50/40',
        className,
      ].join(' ')}
    >
      <label
        htmlFor={id}
        className={[
          'flex items-start gap-3',
          disabled ? 'cursor-not-allowed' : 'cursor-pointer',
        ].join(' ')}
      >
        <input
          id={id}
          type="checkbox"
          className="mt-0.5 h-4 w-4 rounded border-gray-300 text-amber-600 focus:ring-amber-500 disabled:opacity-50"
          checked={active}
          disabled={disabled}
          onChange={(event) => onChange(event.target.checked)}
        />
        <span className="min-w-0 flex-1 text-xs">
          <span className="flex items-center gap-1.5 font-semibold text-gray-900">
            <Clock className="h-3.5 w-3.5 shrink-0 text-amber-700" aria-hidden />
            Provider batch inference
          </span>
          <span className="mt-1 block text-gray-600">
            ~50% lower token cost; LLM scores in up to 24 hours (not live).
          </span>
          {blockReason ? (
            <span className="mt-1.5 block text-amber-900">{blockReason}</span>
          ) : null}
        </span>
      </label>
    </div>
  )
}