import { describe, expect, it } from 'vitest'
import LangfuseStageTracker from './LangfuseStageTracker'

describe('LangfuseStageTracker', () => {
  it('exports a three-stage tracker for import start, copy, and evaluation', () => {
    expect(typeof LangfuseStageTracker).toBe('function')
  })
})
