import type {
  BatchRunPhase,
  CallImport,
  CallImportEvaluation,
} from '../../types/api'
import {
  ACTIVE_BATCH_JOB_STATUSES,
  evaluationRowsInFlight,
} from './evaluationBulkOperation'

export type { BatchRunPhase }

type BatchJob = NonNullable<CallImportEvaluation['batch_jobs']>[number]

const AT_PROVIDER_JOB_STATUSES: ReadonlySet<string> = new Set([
  'submitted',
  'in_progress',
])

export type BatchRunPhaseInput = Pick<
  CallImportEvaluation,
  | 'inference_mode'
  | 'batch_jobs'
  | 'batch_queued_rows'
  | 'bulk_operation'
  | 'total_rows'
  | 'completed_rows'
  | 'failed_rows'
> & { status: string }

function batchPhaseApplies(input: {
  status: string | null | undefined
  inference_mode?: 'sync' | 'batch' | null
  bulk_operation?: string | null
}): boolean {
  if ((input.inference_mode || 'sync') !== 'batch') return false
  if (input.bulk_operation) return false
  return input.status === 'pending' || input.status === 'running'
}

export function formatBatchProviderLabel(provider: string | null | undefined): string {
  const p = (provider || '').trim().toLowerCase()
  if (!p) return 'provider'
  if (p === 'openai') return 'OpenAI'
  if (p === 'anthropic') return 'Anthropic'
  if (p === 'google') return 'Google'
  return p.charAt(0).toUpperCase() + p.slice(1)
}

export function primaryActiveBatchProvider(jobs: BatchJob[]): string | null {
  const active = jobs.filter((j) => ACTIVE_BATCH_JOB_STATUSES.has(j.status))
  if (!active.length) return jobs[0]?.provider ?? null
  const atProvider = active.find((j) => AT_PROVIDER_JOB_STATUSES.has(j.status))
  return (atProvider ?? active[0]).provider
}

/**
 * Derived UX phase for batch-mode evaluations. Returns null unless the run
 * is batch mode, pending or running, and has no bulk operation in flight.
 */
export function deriveBatchRunPhase(
  evaluation: BatchRunPhaseInput,
): BatchRunPhase | null {
  if (!batchPhaseApplies(evaluation)) return null

  const jobs = evaluation.batch_jobs ?? []
  const total = evaluation.total_rows ?? 0
  const completed = evaluation.completed_rows ?? 0

  if (jobs.some((j) => j.status === 'ingesting')) {
    return 'writing_scores'
  }
  // Provider job finished but row counters have not caught up yet (shard finalize).
  if (
    total > 0 &&
    completed < total &&
    jobs.some(
      (j) =>
        j.status === 'completed' &&
        (j.succeeded_rows ?? 0) > 0 &&
        (j.succeeded_rows ?? 0) >= total,
    )
  ) {
    return 'writing_scores'
  }
  if (jobs.some((j) => AT_PROVIDER_JOB_STATUSES.has(j.status))) {
    return 'at_provider'
  }
  if (jobs.some((j) => j.status === 'pending_submission')) {
    return 'submitting'
  }

  const inFlight = evaluationRowsInFlight(evaluation)
  const queued = evaluation.batch_queued_rows
  if (
    jobs.length === 0 &&
    queued != null &&
    inFlight > 0 &&
    queued >= inFlight
  ) {
    return 'submitting'
  }

  return 'preparing'
}

/**
 * Import list and import header, where only the latest run's summary is
 * loaded and the server derives the phase from its active provider jobs.
 */
export function latestEvaluationBatchPhase(
  item: Pick<
    CallImport,
    | 'latest_evaluation_status'
    | 'latest_evaluation_inference_mode'
    | 'latest_evaluation_bulk_operation'
    | 'latest_evaluation_batch_phase'
  >,
): BatchRunPhase | null {
  if (
    !batchPhaseApplies({
      status: item.latest_evaluation_status,
      inference_mode: item.latest_evaluation_inference_mode,
      bulk_operation: item.latest_evaluation_bulk_operation,
    })
  ) {
    return null
  }
  return item.latest_evaluation_batch_phase ?? 'preparing'
}

export function batchRunPhaseLabel(
  phase: BatchRunPhase,
  provider?: string | null,
): string {
  switch (phase) {
    case 'preparing':
      return 'Preparing batch'
    case 'submitting':
      return 'Submitting'
    case 'at_provider':
      return `Submitted · waiting on ${formatBatchProviderLabel(provider)}`
    case 'writing_scores':
      return 'Writing scores'
  }
}

export function batchRunPhaseUsesSpinner(phase: BatchRunPhase): boolean {
  return phase !== 'at_provider'
}

export function earliestActiveJobSubmittedAt(jobs: BatchJob[]): string | null {
  const waiting = jobs.filter((j) => AT_PROVIDER_JOB_STATUSES.has(j.status))
  const candidates = waiting.length ? waiting : jobs
  let earliest: string | null = null
  for (const job of candidates) {
    const at = job.submitted_at
    if (!at) continue
    if (!earliest || at < earliest) earliest = at
  }
  return earliest
}

export function hasActiveBatchJobs(jobs: BatchJob[] | undefined): boolean {
  return (jobs ?? []).some((j) => ACTIVE_BATCH_JOB_STATUSES.has(j.status))
}
