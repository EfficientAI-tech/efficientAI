import { describe, expect, it } from 'vitest'
import {
  buildCallSpanTree,
  callSpanBarStyle,
  callSpanTimeBounds,
  flattenCallSpanTree,
  flattenCallSpanTreeVisible,
} from './callSpanTree'
import type { OtelSpanLike } from './traceUtils'

const conversation: OtelSpanLike = {
  span_id: 'conv',
  name: 'conversation',
  start_time_unix_nano: '1000',
  end_time_unix_nano: '9000',
}

const turn: OtelSpanLike = {
  span_id: 'turn-1',
  parent_span_id: 'conv',
  name: 'turn',
  start_time_unix_nano: '2000',
  end_time_unix_nano: '8000',
}

const stt: OtelSpanLike = {
  span_id: 'stt-1',
  parent_span_id: 'turn-1',
  name: 'stt',
  start_time_unix_nano: '2100',
  end_time_unix_nano: '3000',
}

const llm: OtelSpanLike = {
  span_id: 'llm-1',
  parent_span_id: 'turn-1',
  name: 'llm',
  start_time_unix_nano: '3100',
  end_time_unix_nano: '5000',
}

describe('buildCallSpanTree', () => {
  it('nests children under parent_span_id and keeps conversation as the root', () => {
    const tree = buildCallSpanTree([llm, conversation, stt, turn])
    expect(tree).toHaveLength(1)
    expect(tree[0].span_id).toBe('conv')
    expect(tree[0].children.map((child) => child.span_id)).toEqual(['turn-1'])
    expect(tree[0].children[0].children.map((child) => child.span_id)).toEqual(['stt-1', 'llm-1'])
    expect(flattenCallSpanTree(tree).map((row) => [row.span_id, row.depth])).toEqual([
      ['conv', 0],
      ['turn-1', 1],
      ['stt-1', 2],
      ['llm-1', 2],
    ])
  })

  it('treats missing parents as roots', () => {
    const orphan: OtelSpanLike = {
      span_id: 'orphan',
      parent_span_id: 'missing',
      name: 'tts',
      start_time_unix_nano: '4000',
    }
    const tree = buildCallSpanTree([orphan, conversation])
    expect(tree.map((node) => node.span_id)).toEqual(['conv', 'orphan'])
  })
})

describe('flattenCallSpanTreeVisible', () => {
  it('hides descendants of collapsed nodes', () => {
    const tree = buildCallSpanTree([conversation, turn, stt, llm])
    const visible = flattenCallSpanTreeVisible(tree, new Set(['turn-1']))
    expect(visible.map((row) => row.span_id)).toEqual(['conv', 'turn-1'])
  })
})

describe('callSpanTimeBounds', () => {
  it('uses bigint nanosecond timestamps for duration bars', () => {
    const bounds = callSpanTimeBounds([conversation, turn, stt, llm])
    expect(bounds).toEqual({ start: 1000n, end: 9000n })
    expect(callSpanBarStyle(stt, bounds)).toEqual({ left: 13.75, width: 11.25 })
  })
})
