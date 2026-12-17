import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ChevronDown, ChevronRight } from 'lucide-react'
import type { CallImportEvaluation } from '../../../../types/api'
import {
  deriveBatchRunPhase,
  earliestActiveJobSubmittedAt,
  formatBatchProviderLabel,
  submitStepProviderName,
} from '../../batchRunPhase'
import { formatDateTime } from './evalDisplayUtils'

type BatchJob = NonNullable<CallImportEvaluation['batch_jobs']>[number]

function batchJobBucket(job: BatchJob): string {
  return job.bucket_key || `${job.provider}:${job.model}`
}

function batchJobIdentity(job: BatchJob): string {
  return `${batchJobBucket(job)}:${job.chunk_index}`
}

function latestBatchJobs(jobs: BatchJob[]): BatchJob[] {
  const byJob = new Map<string, BatchJob>()
  for (const job of jobs) {
    const key = batchJobIdentity(job)
    const previous = byJob.get(key)
    if (!previous || job.attempt >= previous.attempt) {
      byJob.set(key, job)
    }
  }
  return [...byJob.values()].sort((a, b) =>
    batchJobIdentity(a).localeCompare(batchJobIdentity(b)),
  )
}

function attemptsForJob(jobs: BatchJob[], job: BatchJob): number {
  const identity = batchJobIdentity(job)
  return jobs.filter((candidate) => batchJobIdentity(candidate) === identity)
    .length
}

function shortBatchError(message: string | null | undefined): string | null {
  if (!message) return null
  const quoted = message.match(/"message":\s*"([^"]+)"/)
  if (quoted?.[1]) return quoted[1]
  const line = message
    .split('\n')
    .map((part) => part.trim())
    .find((part) => part && !part.startsWith('{') && !part.startsWith('}'))
  return line ? line.slice(0, 220) : null
}

function batchJobFailed(job: BatchJob): boolean {
  return job.status === 'failed' || job.status === 'expired'
}

function batchJobTone(status: string): string {
  if (status === 'cancelled') {
    return 'bg-gray-50 text-gray-700 border-gray-200'
  }
  if (status === 'failed' || status === 'expired') {
    return 'bg-red-50 text-red-800 border-red-200'
  }
  if (status === 'completed') return 'bg-green-50 text-green-800 border-green-200'
  if (status === 'submitted' || status === 'in_progress') {
    return 'bg-sky-50 text-sky-900 border-sky-200'
  }
  return 'bg-blue-50 text-blue-900 border-blue-200'
}

function batchJobLabel(status: string): string {
  if (status === 'in_progress') return 'Processing at provider'
  if (status === 'submitted') return 'Submitted'
  if (status === 'ingesting') return 'Writing scores'
  if (status === 'pending_submission') return 'Submitting'
  if (status === 'completed') return 'Scored'
  if (status === 'failed') return 'Failed'
  if (status === 'expired') return 'Expired'
  if (status === 'cancelled') return 'Cancelled'
  return status.replace(/_/g, ' ')
}

function formatSubmittedDueLine(submittedAt: string): string {
  const submitted = new Date(submittedAt)
  const due = new Date(submitted.getTime() + 24 * 60 * 60 * 1000)
  const time = (d: Date) =>
    d.toLocaleString(undefined, {
      month: 'short',
      day: 'numeric',
      hour: 'numeric',
      minute: '2-digit',
    })
  return `Submitted ${time(submitted)} · due by ${time(due)} (usually a few hours)`
}

function BatchErrorActions({ error }: { error: string }) {
  const lower = error.toLowerCase()
  if (
    lower.includes('precondition') ||
    lower.includes('paid billing') ||
    lower.includes('billing account')
  ) {
    return (
      <p className="mt-1 text-xs">
        Enable paid billing on your Google AI project, then start a new run.{' '}
        <Link
          to="/settings/integrations"
          className="font-medium text-primary-700 hover:underline"
        >
          Integrations
        </Link>
      </p>
    )
  }
  if (
    lower.includes('direct') &&
    (lower.includes('api key') || lower.includes('gateway'))
  ) {
    return (
      <p className="mt-1 text-xs">
        Add a direct provider API key (not gateway-managed).{' '}
        <Link
          to="/settings/integrations"
          className="font-medium text-primary-700 hover:underline"
        >
          Integrations
        </Link>
      </p>
    )
  }
  return null
}

function StepSeparator() {
  return (
    <div
      className="hidden sm:flex w-8 shrink-0 items-center justify-center text-gray-300"
      aria-hidden
    >
      <ChevronRight className="h-4 w-4" strokeWidth={2} />
    </div>
  )
}

function StepPill({
  label,
  detail,
  active,
  done = false,
}: {
  label: string
  detail?: string
  active: boolean
  done?: boolean
}) {
  const detailLine = detail ?? '\u00a0'
  return (
    <div className="flex min-w-0 flex-1 flex-col justify-center sm:min-h-[2.25rem]">
      <div
        className={`text-[11px] font-semibold truncate ${active ? 'text-primary-800' : done ? 'text-green-800' : 'text-gray-500'
          }`}
      >
        {label}
      </div>
      <div
        className={`mt-0.5 text-[10px] leading-snug ${detail ? 'text-gray-600' : 'invisible'}`}
      >
        {detailLine}
      </div>
    </div>
  )
}

export function BatchInferenceSection({
  evaluation,
}: {
  evaluation: CallImportEvaluation
}) {
  const [jobsOpenChoice, setJobsOpenChoice] = useState<boolean | null>(null)
  const jobs = evaluation.batch_jobs ?? []
  const latest = latestBatchJobs(jobs)
  const phase = deriveBatchRunPhase(evaluation)
  const inFlight =
    evaluation.status === 'pending' || evaluation.status === 'running'
  const jobsOpen = jobsOpenChoice ?? latest.some(batchJobFailed)
  const scoredAtBatchRate = jobs.some(
    (j) => j.status === 'completed' && j.succeeded_rows > 0,
  )
  const showJobs =
    latest.length > 0 &&
    (inFlight || latest.some((j) => j.status !== 'completed'))

  if (!inFlight && !scoredAtBatchRate && !showJobs) return null

  const submitProviderLabel = (() => {
    const name = submitStepProviderName(phase, jobs)
    if (!name) return undefined
    const label = formatBatchProviderLabel(name)
    return label !== 'provider' ? label : undefined
  })()
  const submittedAt = earliestActiveJobSubmittedAt(jobs)
  const queued = evaluation.batch_queued_rows ?? 0
  const total = evaluation.total_rows ?? 0
  const completed = evaluation.completed_rows ?? 0

  const stepIndex =
    phase === 'submitting'
      ? 1
      : phase === 'at_provider'
        ? 2
        : phase === 'writing_scores'
          ? 3
          : 0

  const processingDetail =
    phase === 'at_provider' && submittedAt
      ? formatSubmittedDueLine(submittedAt)
      : phase === 'writing_scores'
        ? 'Downloading results'
        : undefined

  const liningUpCopy =
    evaluation.transcript_source === 'production'
      ? 'The judge job is sent once every row is lined up. Rows that still need diarisation wait for transcription first.'
      : 'Transcription and diarisation run first. The judge job is sent after those transcripts are ready.'

  return (
    <div className="mt-3 space-y-3">
      {inFlight && phase && (
        <div className="rounded-lg border border-amber-200 bg-amber-50/50 px-3 py-3 ring-1 ring-amber-100">
          <p className="text-xs font-semibold uppercase tracking-wide text-amber-950">
            Provider batch inference
          </p>
          <div className="mt-2 flex flex-col gap-2 sm:flex-row sm:items-center">
            <StepPill
              label="Prepare"
              detail={total > 0 ? `${queued} / ${total} lined up` : undefined}
              active={stepIndex === 0}
              done={stepIndex > 0}
            />
            <StepSeparator />
            <StepPill
              label="Submit to provider"
              detail={submitProviderLabel}
              active={stepIndex === 1}
              done={stepIndex > 1}
            />
            <StepSeparator />
            <StepPill
              label="Provider processing"
              detail={processingDetail}
              active={stepIndex === 2}
              done={stepIndex > 2}
            />
            <StepSeparator />
            <StepPill
              label="Scores written"
              detail={`${completed} / ${total} scored`}
              active={stepIndex === 3}
            />
          </div>
          {latest.length === 0 && (
            <p className="mt-2 text-sm text-gray-600">{liningUpCopy}</p>
          )}
          <p className="mt-2 text-xs text-gray-500">
            {phase === 'at_provider'
              ? 'You can leave this page. We check the provider every few minutes.'
              : 'You can leave this page. The run keeps going in the background.'}
          </p>
        </div>
      )}

      {showJobs && (
        <div className="rounded-lg border border-gray-200 bg-gray-50/80">
          <button
            type="button"
            className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-sm font-medium text-gray-800"
            aria-expanded={jobsOpen}
            onClick={() => setJobsOpenChoice(!jobsOpen)}
          >
            <span>Provider jobs ({latest.length})</span>
            <ChevronDown
              className={`h-4 w-4 shrink-0 transition-transform ${jobsOpen ? 'rotate-180' : ''}`}
            />
          </button>
          {jobsOpen && (
            <ul className="space-y-2 border-t border-gray-200 px-3 pb-3 pt-2">
              {latest.map((job) => {
                const tries = attemptsForJob(jobs, job)
                const error = shortBatchError(job.error_message)
                const partsInBucket = latest.filter(
                  (candidate) => batchJobBucket(candidate) === batchJobBucket(job),
                ).length
                return (
                  <li
                    key={job.id}
                    className={`rounded-md border px-3 py-2 text-sm ${batchJobTone(job.status)}`}
                  >
                    <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
                      {partsInBucket > 1 && (
                        <span className="font-medium">
                          Part {job.chunk_index + 1} of {partsInBucket}
                        </span>
                      )}
                      <span className={partsInBucket > 1 ? 'text-xs' : 'font-medium'}>
                        {formatBatchProviderLabel(job.provider)} · {job.model}
                      </span>
                      <span>{batchJobLabel(job.status)}</span>
                      <span className="text-xs">
                        {job.succeeded_rows}/{job.total_rows} scored
                        {job.failed_rows > 0 ? ` · ${job.failed_rows} failed` : ''}
                      </span>
                      {tries > 1 && (
                        <span className="text-xs" title="Separate provider batch submissions for this chunk (not poll count)">
                          {tries} submissions
                        </span>
                      )}
                      {job.submitted_at && (
                        <span className="text-xs text-gray-600">
                          {formatDateTime(job.submitted_at)}
                        </span>
                      )}
                    </div>
                    {error && (
                      <>
                        <p className="mt-1 text-xs">{error}</p>
                        <BatchErrorActions error={error} />
                      </>
                    )}
                  </li>
                )
              })}
            </ul>
          )}
        </div>
      )}
    </div>
  )
}

export function evaluationProgressBatchCaption(
  evaluation: CallImportEvaluation,
): string | null {
  const phase = deriveBatchRunPhase(evaluation)
  if (phase !== 'at_provider') return null
  const waiting = Math.max(
    0,
    (evaluation.total_rows ?? 0) -
    (evaluation.completed_rows ?? 0) -
    (evaluation.failed_rows ?? 0),
  )
  if (waiting <= 0) return null
  return `${waiting.toLocaleString()} rows waiting on the provider batch`
}
