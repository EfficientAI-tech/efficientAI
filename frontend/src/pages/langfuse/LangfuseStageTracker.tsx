import { Check, Clock, Copy, Flag } from 'lucide-react'

type StageState = 'done' | 'active' | 'pending' | 'failed' | 'paused'

const STAGES: Array<{
  index: 1 | 2 | 3
  label: string
  description: string
  Icon: typeof Clock
}> = [
  {
    index: 1,
    label: 'Queued',
    description: 'Import is waiting for a worker.',
    Icon: Clock,
  },
  {
    index: 2,
    label: 'Copying observations',
    description: 'Windows are copied into this workspace.',
    Icon: Copy,
  },
  {
    index: 3,
    label: 'Complete',
    description: 'Traces are ready to inspect.',
    Icon: Flag,
  },
]

function stageState(
  index: 1 | 2 | 3,
  status: string,
): StageState {
  if (status === 'completed') return 'done'
  if (status === 'pending') {
    if (index === 1) return 'active'
    return 'pending'
  }
  if (index === 1) return 'done'
  if (index === 3) return 'pending'
  if (status === 'failed') return 'failed'
  if (status === 'paused') return 'paused'
  return 'active'
}

export default function LangfuseStageTracker({
  status,
  windowsCompleted,
  windowsTotal,
  currentWindowStatus,
  embedded = false,
}: {
  status: string
  windowsCompleted?: number
  windowsTotal?: number
  currentWindowStatus?: string | null
  embedded?: boolean
}) {
  const effectiveStatus =
    currentWindowStatus === 'failed' && status !== 'completed' ? 'failed' : status
  return (
    <div className={embedded ? '' : 'rounded-lg bg-white p-4 shadow'}>
      <ol className="flex items-start gap-3">
        {STAGES.map((stage) => {
          const state = stageState(stage.index, effectiveStatus)
          const Icon = stage.Icon
          const copyingCaption =
            stage.index === 2 && windowsTotal
              ? `${windowsCompleted ?? 0}/${windowsTotal} windows`
              : stage.description
          return (
            <li key={stage.index} className="min-w-0 flex-1">
              <div className="flex items-center gap-3">
                <div
                  className={`flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-full ${
                    state === 'done'
                      ? 'bg-green-100 text-green-700'
                      : state === 'failed'
                        ? 'bg-red-100 text-red-700'
                        : state === 'paused'
                          ? 'bg-amber-100 text-amber-800'
                          : state === 'active'
                            ? 'bg-primary-100 text-primary-700'
                            : 'bg-gray-100 text-gray-400'
                  }`}
                >
                  {state === 'done' ? <Check className="h-4 w-4" /> : <Icon className="h-4 w-4" />}
                </div>
                <div className="min-w-0">
                  <div
                    className={`text-sm font-semibold ${
                      state === 'pending' ? 'text-gray-500' : 'text-gray-900'
                    }`}
                  >
                    {stage.index}. {stage.label}
                    {state === 'failed' ? ' · Failed' : ''}
                    {state === 'paused' ? ' · Paused' : ''}
                  </div>
                  <p className="mt-0.5 truncate text-xs text-gray-500">{copyingCaption}</p>
                </div>
              </div>
              <div
                className={`ml-9 mt-3 h-0.5 ${
                  state === 'done' ? 'bg-green-300' : 'bg-gray-200'
                }`}
                aria-hidden="true"
              />
            </li>
          )
        })}
      </ol>
    </div>
  )
}
