import { readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { resolveEnterpriseGate } from './enterpriseGate'

const srcRoot = resolve(dirname(fileURLToPath(import.meta.url)), '../..')

function readSrc(relativePath: string): string {
  return readFileSync(resolve(srcRoot, relativePath), 'utf8')
}

describe('resolveEnterpriseGate', () => {
  it('shows a loader until license info is available', () => {
    expect(resolveEnterpriseGate(false, false)).toBe('loading')
    expect(resolveEnterpriseGate(false, true)).toBe('loading')
  })

  it('shows the alerts-style upgrade page when the feature is locked', () => {
    expect(resolveEnterpriseGate(true, false)).toBe('upgrade')
  })

  it('renders the feature when the license enables it', () => {
    expect(resolveEnterpriseGate(true, true)).toBe('allow')
  })
})

describe('public license-needed screens', () => {
  it('gates every import route the same way as alerts', () => {
    const app = readSrc('App.tsx')
    const importPaths = [
      'path="call-imports"',
      'path="chat-imports"',
      'path="call-imports/tags"',
      'path="call-imports/schemas"',
      'path="call-imports/:id"',
      'path="call-imports/:id/evaluations/:evalId"',
    ]

    for (const path of importPaths) {
      const start = app.indexOf(path)
      expect(start).toBeGreaterThan(-1)
      const block = app.slice(start, start + 420)
      expect(block).toContain('EnterpriseGate feature="call_imports"')
      expect(block).not.toContain('VITE_IS_ENTERPRISE')
    }

    expect(app).toContain('EnterpriseGate feature="alerts"')
  })

  it('shows the alerts-style upgrade page for the public LLM gateway modal', () => {
    const modal = readSrc('_fallbacks/enterprise/llm_gateway/LlmGatewaySettingsModal.tsx')
    expect(modal).toContain('EnterpriseUpgrade')
    expect(modal).toContain('feature="llm_gateway"')
    expect(modal).not.toContain('LLM gateway is not included')
  })
})
