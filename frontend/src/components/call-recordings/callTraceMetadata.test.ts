import { describe, expect, it } from 'vitest'
import {
  collectSessionAttributes,
  failureFlagList,
  leftoverRootAttributes,
  pipelineModelRows,
  rootCallSpan,
} from './callTraceMetadata'
import type { OtelSpanLike } from './traceUtils'

const conversation: OtelSpanLike = {
  span_id: 'conv',
  name: 'conversation',
  attributes: {
    'efficientai.call_short_id': '482931',
    'efficientai.environment': 'pre_prod',
    'efficientai.channel': 'voice',
    'session.note': 'kept',
  },
}

const stt: OtelSpanLike = {
  span_id: 'stt-1',
  parent_span_id: 'conv',
  name: 'stt',
  attributes: {
    'efficientai.agent_id': 'agent-1',
    'gen_ai.request.model': 'whisper-large-v3',
  },
}

describe('rootCallSpan', () => {
  it('prefers the conversation span', () => {
    expect(rootCallSpan([stt, conversation])?.span_id).toBe('conv')
  })
})

describe('collectSessionAttributes', () => {
  it('gathers efficientai session keys from any span', () => {
    expect(collectSessionAttributes([conversation, stt])).toEqual([
      ['efficientai.call_short_id', '482931'],
      ['efficientai.environment', 'pre_prod'],
      ['efficientai.agent_id', 'agent-1'],
      ['efficientai.channel', 'voice'],
    ])
  })
})

describe('leftoverRootAttributes', () => {
  it('keeps non-session conversation attributes', () => {
    expect(leftoverRootAttributes(conversation)).toEqual([['session.note', 'kept']])
  })
})

describe('pipelineModelRows', () => {
  it('drops empty pipeline model entries', () => {
    expect(
      pipelineModelRows({
        stt: { model: 'whisper-large-v3', provider: 'deepgram' },
        tts: { model: null, provider: null },
      }),
    ).toEqual([{ stage: 'stt', model: 'whisper-large-v3', provider: 'deepgram' }])
  })
})

describe('failureFlagList', () => {
  it('accepts list or object flags', () => {
    expect(failureFlagList(['high_latency'])).toEqual(['high_latency'])
    expect(failureFlagList({ no_turns: true, high_latency: false })).toEqual(['no_turns'])
  })
})
