import { describe, expect, it } from 'vitest'
import { evaluationBadgeLabel, formatMetricScoreValue, isEvalJudgeComplete, isUnsupportedTraceMetric } from './traceEvalUi'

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
})
