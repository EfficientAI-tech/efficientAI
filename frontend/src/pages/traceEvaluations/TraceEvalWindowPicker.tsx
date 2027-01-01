import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Calendar, Clock } from 'lucide-react'
import { usageTheme } from '../usage/usageTheme'
import { formatUsageTimezoneLabel, getUsageTimezone } from '../usage/usageTimezone'
import InlineMonthCalendar, {
  parseDateInput,
  type DateRangeValue,
} from '../../components/date/InlineMonthCalendar'
import { toDatetimeLocalValue } from '../langfuse/PlatformImportWindowPicker'

const PRESETS = [
  { id: '1d', label: '1d', days: 1 },
  { id: '7d', label: '7d', days: 7 },
  { id: '30d', label: '30d', days: 30 },
  { id: '90d', label: '90d', days: 90 },
] as const

const RELATIVE_DAY_OPTIONS = [1, 7, 14, 30, 60, 90] as const

type Mode = 'relative' | 'absolute'
type WindowField = 'start' | 'end'

type Props = {
  windowStart: string
  windowEnd: string
  activePreset: string
  onPreset: (presetId: string, days: number) => void
  onRangeChange: (start: string, end: string) => void
}

function splitDatetimeLocal(value: string): { date: string; time: string } {
  if (!value) return { date: '', time: '00:00' }
  const [date, time] = value.split('T')
  return { date: date || '', time: (time || '00:00').slice(0, 5) }
}

function joinDatetimeLocal(date: string, time: string): string {
  if (!date) return ''
  return `${date}T${time || '00:00'}`
}

function formatWindowLabel(value: string): string {
  if (!value) return 'Select date and time'
  const parsed = new Date(value)
  if (Number.isNaN(parsed.getTime())) return value
  return parsed.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

export default function TraceEvalWindowPicker({
  windowStart,
  windowEnd,
  activePreset,
  onPreset,
  onRangeChange,
}: Props) {
  const [open, setOpen] = useState(false)
  const [mode, setMode] = useState<Mode>('absolute')
  const [activeField, setActiveField] = useState<WindowField>('start')
  const [popoverPos, setPopoverPos] = useState({ top: 0, left: 0, width: 360 })
  const rootRef = useRef<HTMLDivElement>(null)
  const popoverRef = useRef<HTMLDivElement>(null)
  const startParts = splitDatetimeLocal(windowStart)
  const endParts = splitDatetimeLocal(windowEnd)
  const [dateRange, setDateRange] = useState<DateRangeValue>({
    start: startParts.date,
    end: endParts.date,
  })
  const [startTime, setStartTime] = useState(startParts.time)
  const [endTime, setEndTime] = useState(endParts.time)
  const [calendarMonth, setCalendarMonth] = useState(() => parseDateInput(startParts.date) ?? new Date())

  const maxEndDate = useMemo(() => new Date(), [])
  const customActive = Boolean(windowStart && windowEnd && !activePreset)

  useEffect(() => {
    if (!open) return
    const start = splitDatetimeLocal(windowStart)
    const end = splitDatetimeLocal(windowEnd)
    setDateRange({ start: start.date, end: end.date })
    setStartTime(start.time)
    setEndTime(end.time)
    const monthDate = parseDateInput(activeField === 'end' ? end.date : start.date)
    if (monthDate) setCalendarMonth(monthDate)
  }, [open, windowStart, windowEnd, activeField])

  const updatePopoverPosition = useCallback(() => {
    if (!open || !rootRef.current) return
    const margin = 12
    const rect = rootRef.current.getBoundingClientRect()
    const width = Math.min(380, window.innerWidth - margin * 2)
    let left = rect.left
    if (left + width > window.innerWidth - margin) left = window.innerWidth - width - margin
    left = Math.max(margin, left)
    const popoverHeight = popoverRef.current?.offsetHeight ?? 460
    const spaceBelow = window.innerHeight - rect.bottom - margin
    const spaceAbove = rect.top - margin
    let top = rect.bottom + 8
    if (popoverHeight > spaceBelow && spaceAbove > spaceBelow) {
      top = rect.top - Math.min(popoverHeight, 460) - 8
    }
    top = Math.max(margin, top)
    setPopoverPos({ top, left, width })
  }, [open])

  useLayoutEffect(() => {
    if (!open) return
    updatePopoverPosition()
    const id = requestAnimationFrame(() => updatePopoverPosition())
    window.addEventListener('resize', updatePopoverPosition)
    window.addEventListener('scroll', updatePopoverPosition, true)
    return () => {
      cancelAnimationFrame(id)
      window.removeEventListener('resize', updatePopoverPosition)
      window.removeEventListener('scroll', updatePopoverPosition, true)
    }
  }, [open, mode, dateRange.start, dateRange.end, startTime, endTime, updatePopoverPosition])

  useEffect(() => {
    const onDoc = (event: MouseEvent) => {
      const target = event.target as Node
      if (rootRef.current?.contains(target)) return
      const pop = document.getElementById('trace-eval-window-popover')
      if (pop?.contains(target)) return
      setOpen(false)
    }
    document.addEventListener('mousedown', onDoc)
    return () => document.removeEventListener('mousedown', onDoc)
  }, [])

  const pillClass = (active: boolean) =>
    `cursor-pointer rounded-md px-2.5 py-1 text-xs font-medium transition-colors border ${active ? usageTheme.pillActive : usageTheme.pillInactive
    }`

  const draftStart = joinDatetimeLocal(dateRange.start, startTime)
  const draftEnd = joinDatetimeLocal(dateRange.end, endTime)
  const canApply = Boolean(dateRange.start && dateRange.end) && draftEnd > draftStart

  const openFor = (field: WindowField) => {
    setActiveField(field)
    setMode('absolute')
    setOpen(true)
  }

  const applyAbsolute = () => {
    if (!canApply) return
    onRangeChange(draftStart, draftEnd)
    setOpen(false)
  }

  const applyRelativeDays = (days: number) => {
    const end = new Date()
    const start = new Date(end)
    start.setDate(start.getDate() - days)
    onRangeChange(toDatetimeLocalValue(start), toDatetimeLocalValue(end))
    setOpen(false)
  }

  const fieldButtonClass = (field: WindowField) =>
    `flex w-full cursor-pointer items-center gap-2 rounded-lg border px-3 py-2 text-left text-sm transition ${open && activeField === field
      ? 'border-[#facc15] bg-[#fefce8] text-[#854d0e]'
      : 'border-gray-300 bg-white text-gray-800 hover:border-[#facc15] hover:bg-[#fefce8]'
    }`

  return (
    <div ref={rootRef} className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex items-center gap-0.5 rounded-lg border border-[#fde047]/50 bg-white/80 p-0.5">
          {PRESETS.map((preset) => (
            <button
              key={preset.id}
              type="button"
              onClick={() => onPreset(preset.id, preset.days)}
              className={pillClass(activePreset === preset.id)}
            >
              {preset.label}
            </button>
          ))}
          <button
            type="button"
            onClick={() => openFor('start')}
            className={pillClass(open || customActive)}
          >
            <Calendar className="mr-1 inline h-3.5 w-3.5" />
            Custom
          </button>
        </div>
        <span className="hidden text-xs text-gray-500 sm:inline">
          {formatUsageTimezoneLabel(getUsageTimezone())}
        </span>
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <p className="mb-1 text-sm font-medium text-gray-700">Window start</p>
          <button type="button" onClick={() => openFor('start')} className={fieldButtonClass('start')}>
            <Calendar className="h-4 w-4 shrink-0 text-gray-400" />
            <span className="min-w-0 truncate">{formatWindowLabel(windowStart)}</span>
          </button>
        </div>
        <div>
          <p className="mb-1 text-sm font-medium text-gray-700">Window end</p>
          <button type="button" onClick={() => openFor('end')} className={fieldButtonClass('end')}>
            <Calendar className="h-4 w-4 shrink-0 text-gray-400" />
            <span className="min-w-0 truncate">{formatWindowLabel(windowEnd)}</span>
          </button>
        </div>
      </div>

      {open && typeof document !== 'undefined'
        ? createPortal(
          <div
            ref={popoverRef}
            id="trace-eval-window-popover"
            style={{ top: popoverPos.top, left: popoverPos.left, width: popoverPos.width }}
            className="fixed z-[10060] rounded-xl border border-[#fde047]/60 bg-white p-3 shadow-xl ring-1 ring-[#fef9c3]"
          >
            <div className="mb-2 flex gap-1.5">
              <button
                type="button"
                onClick={() => setMode('absolute')}
                className={`cursor-pointer rounded-full border px-3 py-1 text-xs font-medium ${mode === 'absolute' ? usageTheme.pillActive : usageTheme.pillMuted
                  }`}
              >
                Absolute
              </button>
              <button
                type="button"
                onClick={() => setMode('relative')}
                className={`cursor-pointer rounded-full border px-3 py-1 text-xs font-medium ${mode === 'relative' ? usageTheme.pillActive : usageTheme.pillMuted
                  }`}
              >
                Relative
              </button>
            </div>

            {mode === 'relative' ? (
              <div className="flex flex-wrap gap-1.5">
                {RELATIVE_DAY_OPTIONS.map((days) => (
                  <button
                    key={days}
                    type="button"
                    onClick={() => applyRelativeDays(days)}
                    className="cursor-pointer rounded-md border border-gray-200 px-2.5 py-1.5 text-xs font-medium hover:border-[#facc15] hover:bg-[#fefce8]"
                  >
                    Last {days}d
                  </button>
                ))}
              </div>
            ) : (
              <div className="space-y-2.5">
                <div className="grid grid-cols-2 gap-2">
                  <button
                    type="button"
                    onClick={() => setActiveField('start')}
                    className={`cursor-pointer rounded-lg border px-2.5 py-1.5 text-left text-xs ${activeField === 'start'
                        ? 'border-[#facc15] bg-[#fefce8] text-[#854d0e]'
                        : 'border-gray-200 text-gray-600'
                      }`}
                  >
                    Start window
                  </button>
                  <button
                    type="button"
                    onClick={() => setActiveField('end')}
                    className={`cursor-pointer rounded-lg border px-2.5 py-1.5 text-left text-xs ${activeField === 'end'
                        ? 'border-[#facc15] bg-[#fefce8] text-[#854d0e]'
                        : 'border-gray-200 text-gray-600'
                      }`}
                  >
                    End window
                  </button>
                </div>
                <InlineMonthCalendar
                  month={calendarMonth}
                  onMonthChange={setCalendarMonth}
                  range={dateRange}
                  onRangeChange={(next) => {
                    setDateRange(next)
                    if (activeField === 'start' && next.start && next.start === next.end) {
                      setActiveField('end')
                    }
                  }}
                  maxDate={maxEndDate}
                />
                <div className="grid grid-cols-2 gap-2">
                  <label className="flex flex-col gap-1">
                    <span className="text-[11px] font-medium text-gray-500">Start time</span>
                    <input
                      type="time"
                      value={startTime}
                      onChange={(event) => setStartTime(event.target.value)}
                      className="rounded-lg border border-gray-200 px-2 py-1.5 text-sm"
                    />
                  </label>
                  <label className="flex flex-col gap-1">
                    <span className="text-[11px] font-medium text-gray-500">End time</span>
                    <input
                      type="time"
                      value={endTime}
                      onChange={(event) => setEndTime(event.target.value)}
                      className="rounded-lg border border-gray-200 px-2 py-1.5 text-sm"
                    />
                  </label>
                </div>
                <p className="flex items-center gap-1.5 text-[11px] text-gray-500">
                  <Clock className="h-3.5 w-3.5 text-gray-400" />
                  Click a day for the start, then the end ({formatUsageTimezoneLabel(getUsageTimezone())}).
                </p>
                {!canApply && dateRange.start && dateRange.end ? (
                  <p className="text-[11px] text-amber-700">End window must be after the start window.</p>
                ) : null}
                <div className="flex justify-end gap-2 border-t border-gray-100 pt-2">
                  <button
                    type="button"
                    onClick={() => setOpen(false)}
                    className="cursor-pointer px-3 py-1.5 text-sm font-medium text-gray-600"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    disabled={!canApply}
                    onClick={applyAbsolute}
                    className={`${usageTheme.applyBtn} cursor-pointer disabled:cursor-not-allowed`}
                  >
                    Apply
                  </button>
                </div>
              </div>
            )}
          </div>,
          document.body,
        )
        : null}
    </div>
  )
}
