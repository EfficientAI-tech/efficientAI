import { describe, expect, it } from 'vitest'
import { aggregateTraceCost, extractChatMessages, resolveTraceCost, type LangfuseSpan, type LangfuseTraceDetail } from './langfuseUi'

const parent: LangfuseSpan = {
  span_id: 'root',
  name: 'trace',
  kind: 'SPAN',
  attributes: {
    'langfuse.observation_type': 'SPAN',
    'langfuse.cost': { total: 0.05 },
  },
}

const child: LangfuseSpan = {
  span_id: 'gen-1',
  parent_span_id: 'root',
  name: 'chat',
  kind: 'GENERATION',
  attributes: {
    'langfuse.observation_type': 'GENERATION',
    'gen_ai.request.model': 'gpt-4o',
    'gen_ai.usage': { input: 11, output: 7 },
    'langfuse.cost': { total: 0.002 },
  },
}

describe('aggregateTraceCost', () => {
  it('skips a parent cost when a descendant already has cost', () => {
    const cost = aggregateTraceCost([parent, child])
    expect(cost.total).toBe(0.002)
    expect(cost.observations?.map((row) => row.span_id)).toEqual(['gen-1'])
    expect(cost.by_model?.['gpt-4o']).toBe(0.002)
  })
})

describe('resolveTraceCost', () => {
  it('prefers server cost when present', () => {
    const trace: LangfuseTraceDetail = {
      id: 'trace-1',
      cost: { total: 0.01, by_model: { 'gpt-4o': 0.01 } },
      spans: [parent, child],
    }
    expect(resolveTraceCost(trace).total).toBe(0.01)
  })
})

describe('extractChatMessages', () => {
  it('treats a single role/content object as one chat message', () => {
    expect(extractChatMessages({ role: 'assistant', content: 'Hello' })).toEqual([
      { role: 'assistant', content: 'Hello' },
    ])
  })
})
