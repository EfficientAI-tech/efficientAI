import { describe, expect, it } from 'vitest'
import {
  evaluationBadgeLabel,
  formatMetricScoreValue,
  formatWindowRange,
  isClassificationSelectionComplete,
  isEvalJudgeComplete,
  isTraceEvalReady,
  isUnsupportedTraceMetric,
  suggestedCallsEvaluationName,
} from './traceEvalUi'

describe('trace evaluation UI helpers', () => {
  it('flags audio and dual-transcript metrics', () => {
    expect(isUnsupportedTraceMetric({ id: '1', name: 'MOS Score' })).toBe(true)
    expect(isUnsupportedTraceMetric({ id: '2', name: 'WER', scoring_method: 'user_wer' })).toBe(true)
    expect(isUnsupportedTraceMetric({ id: '3', name: 'Helpfulness' })).toBe(false)
  })

  it('renders evaluation badges from metric scores', () => {
    expect(evaluationBadgeLabel(null)).toBe('—')
    expect(evaluationBadgeLabel({ status: 'running' })).toBe('Evaluating')
    expect(
      evaluationBadgeLabel({
        status: 'completed',
        metric_scores: {
          a: { value: true, type: 'boolean' },
          b: { value: 0.82, type: 'rating' },
        },
      }),
    ).toBe('Pass · 0.82')
  })

  it('formats score values', () => {
    expect(formatMetricScoreValue({ value: false, type: 'boolean' })).toBe('Fail')
    expect(formatMetricScoreValue({ error: 'timeout' })).toBe('Error')
  })

  it('requires an explicit judge provider and model', () => {
    expect(isEvalJudgeComplete({ selected_metric_ids: [] })).toBe(false)
    expect(isEvalJudgeComplete({ selected_metric_ids: [], llm_model: 'gpt-4o' })).toBe(false)
    expect(isEvalJudgeComplete({ selected_metric_ids: [], llm_provider: 'openai' })).toBe(false)
    expect(
      isEvalJudgeComplete({ selected_metric_ids: [], llm_provider: 'openai', llm_model: 'gpt-5.6-luna' }),
    ).toBe(true)
  })

  it('requires a classification model when classification metrics are selected', () => {
    expect(isClassificationSelectionComplete({ selected_metric_ids: ['m1'] })).toBe(false)
    expect(
      isClassificationSelectionComplete({
        selected_metric_ids: ['m1'],
        classification_provider: 'openrouter',
        classification_model: 'typesafe/jev-1.13.0',
      }),
    ).toBe(true)
    expect(
      isTraceEvalReady(
        {
          selected_metric_ids: ['m1'],
          llm_provider: 'openai',
          llm_model: 'gpt-4o',
        },
        { requireClassification: true },
      ),
    ).toBe(false)
  })

  it('builds a calls evaluation name from the selected window', () => {
    expect(formatWindowRange('2026-10-03T20:37:00.000Z', '2027-01-01T20:37:00.000Z')).toContain('→')
    expect(suggestedCallsEvaluationName('2026-10-03T20:37:00.000Z', '2027-01-01T20:37:00.000Z')).toMatch(/^Calls · /)
  })
})
