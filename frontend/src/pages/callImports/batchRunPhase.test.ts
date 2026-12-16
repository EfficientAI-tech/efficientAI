import { describe, expect, it } from 'vitest'
import {
  batchRunPhaseLabel,
  deriveBatchRunPhase,
  formatBatchProviderLabel,
  hasActiveBatchJobs,
  latestEvaluationBatchPhase,
  primaryActiveBatchProvider,
  submitStepProviderName,
} from './batchRunPhase'

const base = {
  status: 'running' as const,
  inference_mode: 'batch' as const,
  bulk_operation: null,
  total_rows: 100,
  completed_rows: 0,
  failed_rows: 0,
  batch_queued_rows: null as number | null,
  batch_jobs: [] as {
    status: string
    provider: string
    chunk_index?: number
    attempt?: number
    submitted_at?: string | null
    completed_at?: string | null
    succeeded_rows?: number
  }[],
}

describe('deriveBatchRunPhase', () => {
  it('returns null for sync runs', () => {
    expect(
      deriveBatchRunPhase({ ...base, inference_mode: 'sync' }),
    ).toBeNull()
  })

  it('returns null for terminal runs', () => {
    expect(
      deriveBatchRunPhase({ ...base, status: 'completed' }),
    ).toBeNull()
  })

  it('returns null during bulk operation', () => {
    expect(
      deriveBatchRunPhase({ ...base, bulk_operation: 'retry' }),
    ).toBeNull()
  })

  it('returns null while the run is being deleted', () => {
    expect(
      deriveBatchRunPhase({
        ...base,
        status: 'deleting',
        batch_jobs: [{ status: 'cancelled', provider: 'openai' }],
      }),
    ).toBeNull()
  })

  it('preparing when no jobs and rows still in local work', () => {
    expect(
      deriveBatchRunPhase({
        ...base,
        batch_queued_rows: 50,
        completed_rows: 10,
      }),
    ).toBe('preparing')
  })

  it('submitting when job pending_submission', () => {
    expect(
      deriveBatchRunPhase({
        ...base,
        batch_jobs: [{ status: 'pending_submission', provider: 'openai' }],
      }),
    ).toBe('submitting')
  })

  it('submitting when all in-flight rows are queued and no jobs yet', () => {
    expect(
      deriveBatchRunPhase({
        ...base,
        batch_queued_rows: 100,
        completed_rows: 0,
        failed_rows: 0,
      }),
    ).toBe('submitting')
  })

  it('at_provider when submitted or in_progress', () => {
    expect(
      deriveBatchRunPhase({
        ...base,
        batch_jobs: [{ status: 'submitted', provider: 'openai' }],
      }),
    ).toBe('at_provider')
    expect(
      deriveBatchRunPhase({
        ...base,
        batch_jobs: [{ status: 'in_progress', provider: 'anthropic' }],
      }),
    ).toBe('at_provider')
  })

  it('writing_scores when ingesting', () => {
    expect(
      deriveBatchRunPhase({
        ...base,
        batch_jobs: [{ status: 'ingesting', provider: 'openai' }],
      }),
    ).toBe('writing_scores')
  })

  it('writing_scores when provider job finished but row counters lag', () => {
    expect(
      deriveBatchRunPhase({
        ...base,
        completed_rows: 0,
        batch_jobs: [
          { status: 'completed', provider: 'openai', succeeded_rows: 100 },
          { status: 'submitted', provider: 'openai' },
        ],
      }),
    ).toBe('writing_scores')
  })

  it('prefers writing_scores over at_provider when both present', () => {
    expect(
      deriveBatchRunPhase({
        ...base,
        batch_jobs: [
          { status: 'submitted', provider: 'openai' },
          { status: 'ingesting', provider: 'openai' },
        ],
      }),
    ).toBe('writing_scores')
  })
})

describe('latestEvaluationBatchPhase', () => {
  const listItem = {
    latest_evaluation_status: 'running',
    latest_evaluation_inference_mode: 'batch' as const,
    latest_evaluation_bulk_operation: null,
    latest_evaluation_batch_phase: 'at_provider' as const,
  }

  it('uses the server phase for in-flight batch runs', () => {
    expect(latestEvaluationBatchPhase(listItem)).toBe('at_provider')
    expect(
      latestEvaluationBatchPhase({
        ...listItem,
        latest_evaluation_batch_phase: 'writing_scores',
      }),
    ).toBe('writing_scores')
  })

  it('falls back to preparing when the server sent no phase', () => {
    expect(
      latestEvaluationBatchPhase({
        ...listItem,
        latest_evaluation_batch_phase: null,
      }),
    ).toBe('preparing')
  })

  it('returns null for sync, finished, deleting, or bulk-op runs', () => {
    expect(
      latestEvaluationBatchPhase({
        ...listItem,
        latest_evaluation_inference_mode: 'sync',
      }),
    ).toBeNull()
    expect(
      latestEvaluationBatchPhase({
        ...listItem,
        latest_evaluation_status: 'completed',
      }),
    ).toBeNull()
    expect(
      latestEvaluationBatchPhase({
        ...listItem,
        latest_evaluation_status: 'deleting',
      }),
    ).toBeNull()
    expect(
      latestEvaluationBatchPhase({
        ...listItem,
        latest_evaluation_bulk_operation: 'abort',
      }),
    ).toBeNull()
  })
})

describe('primaryActiveBatchProvider', () => {
  it('uses the most recent job when none are active', () => {
    const jobs = [
      {
        status: 'failed',
        provider: 'openrouter',
        chunk_index: 0,
        attempt: 1,
        completed_at: '2026-01-01T10:00:00Z',
      },
      {
        status: 'failed',
        provider: 'google',
        chunk_index: 0,
        attempt: 2,
        completed_at: '2026-01-01T11:00:00Z',
      },
    ]
    expect(primaryActiveBatchProvider(jobs as typeof base.batch_jobs)).toBe(
      'google',
    )
  })

  it('prefers the newest in-flight submission among actives', () => {
    const jobs = [
      {
        status: 'pending_submission',
        provider: 'openrouter',
        chunk_index: 0,
        attempt: 1,
        submitted_at: '2026-01-01T10:00:00Z',
      },
      {
        status: 'pending_submission',
        provider: 'google',
        chunk_index: 1,
        attempt: 1,
        submitted_at: '2026-01-01T11:00:00Z',
      },
    ]
    expect(primaryActiveBatchProvider(jobs as typeof base.batch_jobs)).toBe(
      'google',
    )
  })
})

describe('submitStepProviderName', () => {
  it('hides the provider while still preparing', () => {
    expect(
      submitStepProviderName('preparing', [
        {
          status: 'failed',
          provider: 'openrouter',
          chunk_index: 0,
          attempt: 1,
        },
      ] as typeof base.batch_jobs),
    ).toBeNull()
  })

  it('shows the active provider when submitting', () => {
    expect(
      submitStepProviderName('submitting', [
        {
          status: 'pending_submission',
          provider: 'google',
          chunk_index: 0,
          attempt: 1,
        },
      ] as typeof base.batch_jobs),
    ).toBe('google')
  })
})

describe('formatBatchProviderLabel', () => {
  it('formats known providers', () => {
    expect(formatBatchProviderLabel('openai')).toBe('OpenAI')
    expect(formatBatchProviderLabel('anthropic')).toBe('Anthropic')
    expect(formatBatchProviderLabel('google')).toBe('Google')
    expect(formatBatchProviderLabel('openrouter')).toBe('OpenRouter')
  })

  it('falls back to a lowercase noun when the provider is unknown', () => {
    expect(formatBatchProviderLabel(null)).toBe('provider')
    expect(batchRunPhaseLabel('at_provider', null)).toBe(
      'Submitted · waiting on provider',
    )
  })
})

describe('hasActiveBatchJobs', () => {
  it('is true only while a job is submitting, at the provider, or ingesting', () => {
    expect(hasActiveBatchJobs(undefined)).toBe(false)
    expect(
      hasActiveBatchJobs([
        { status: 'completed', provider: 'openai' },
        { status: 'failed', provider: 'openai' },
      ]),
    ).toBe(false)
    expect(
      hasActiveBatchJobs([{ status: 'pending_submission', provider: 'openai' }]),
    ).toBe(true)
  })
})