import { Check, Copy, Play, Sparkles } from 'lucide-react'
import type { TraceEvaluationSummary } from '../traceEvaluations/traceEvalUi'

type StageState = 'done' | 'active' | 'pending' | 'failed' | 'paused'

const STAGES: Array<{
  index: 1 | 2 | 3
  label: string
  description: string
  Icon: typeof Play
}> = [
  {
    index: 1,
    label: 'Import started',
    description: 'The import job has started.',
    Icon: Play,
  },
  {
    index: 2,
    label: 'Copying observations',
    description: 'Windows are copied into this workspace.',
    Icon: Copy,
  },
  {
    index: 3,
    label: 'Evaluating traces',
    description: 'Ready to run evaluation',
    Icon: Sparkles,
  },
]

function stageState(
  index: 1 | 2 | 3,
  status: string,
  evaluation?: TraceEvaluationSummary | null,
): StageState {
  if (status === 'failed' && index <= 2) return index === 2 ? 'failed' : 'done'
  if (status === 'paused' && index === 2) return 'paused'
  if (status === 'pending') return index === 1 ? 'active' : 'pending'
  if (status === 'running') {
    if (index === 1) return 'done'
    if (index === 2) return 'active'
    return 'pending'
  }
  if (status !== 'completed') {
    if (index === 1) return 'done'
    return 'pending'
  }
  if (index <= 2) return 'done'
  const evalStatus = evaluation?.status
  if (!evalStatus) return 'pending'
  if (['pending', 'materializing', 'running'].includes(evalStatus)) return 'active'
  if (evalStatus === 'failed') return 'failed'
  return 'done'
}

export default function LangfuseStageTracker({
  status,
  windowsCompleted,
  windowsTotal,
  currentWindowStatus,
  evaluation,
  embedded = false,
}: {
  status: string
  windowsCompleted?: number
  windowsTotal?: number
  currentWindowStatus?: string | null
  evaluation?: TraceEvaluationSummary | null
  embedded?: boolean
}) {
  const effectiveStatus =
    currentWindowStatus === 'failed' && status !== 'completed' ? 'failed' : status
  return (
    <div className={embedded ? '' : 'rounded-lg bg-white p-4 shadow'}>
      <ol className="flex items-start gap-3">
        {STAGES.map((stage) => {
          const state = stageState(stage.index, effectiveStatus, evaluation)
          const Icon = stage.Icon
          let caption = stage.description
          if (stage.index === 1 && status === 'pending') {
            caption = 'Starting the import…'
          }
          if (stage.index === 2 && windowsTotal) {
            caption = `${windowsCompleted ?? 0}/${windowsTotal} windows`
          }
          if (stage.index === 2 && status === 'completed') {
            caption = windowsTotal
              ? `${windowsCompleted ?? windowsTotal}/${windowsTotal} windows copied`
              : 'Observations copied'
          }
          if (stage.index === 3) {
            if (evaluation?.status && evaluation.total_rows) {
              caption = `${evaluation.completed_rows ?? 0}/${evaluation.total_rows} traces`
              if (['completed', 'partial'].includes(evaluation.status)) {
                caption = `Completed · ${caption}`
              } else if (evaluation.status === 'failed') {
                caption = `Failed · ${caption}`
              } else if (evaluation.status === 'cancelled') {
                caption = `Cancelled · ${caption}`
              }
            } else if (status === 'completed') {
              caption = 'Ready to run evaluation'
            }
          }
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
                  <div className={`text-sm font-semibold ${state === 'pending' ? 'text-gray-500' : 'text-gray-900'}`}>
                    {stage.index}. {stage.label}
                    {state === 'failed' ? ' · Failed' : ''}
                    {state === 'paused' ? ' · Paused' : ''}
                  </div>
                  <p className="mt-0.5 truncate text-xs text-gray-500">{caption}</p>
                </div>
              </div>
              {stage.index < 3 && (
                <div
                  className={`ml-9 mt-2 h-0.5 ${state === 'done' ? 'bg-green-300' : 'bg-gray-200'}`}
                  aria-hidden="true"
                />
              )}
            </li>
          )
        })}
      </ol>
    </div>
  )
}
