import { readdirSync, readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { resolveEnterpriseGate } from './resolveEnterpriseGate'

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

  it('gates the voice playground route the same way as alerts', () => {
    const app = readSrc('App.tsx')
    const start = app.indexOf('path="voice-playground"')
    expect(start).toBeGreaterThan(-1)
    const block = app.slice(start, start + 280)
    expect(block).toContain('EnterpriseGate feature="voice_playground"')
    expect(block).not.toContain('VITE_IS_ENTERPRISE')
  })

  it('keeps the public blind-test form outside the authenticated gate', () => {
    const app = readSrc('App.tsx')
    expect(app).toContain('path="/blind-test/:token"')
    expect(app).toContain('<Route path="/blind-test/:token" element={<BlindTestForm />} />')
  })

  it('shows the alerts-style upgrade page for the public LLM gateway modal', () => {
    const modal = readSrc('_fallbacks/enterprise/llm_gateway/LlmGatewaySettingsModal.tsx')
    expect(modal).toContain('EnterpriseUpgrade')
    expect(modal).toContain('feature="llm_gateway"')
    expect(modal).not.toContain('LLM gateway is not included')
  })

  it('shows the alerts-style upgrade page for the public voice playground fallback', () => {
    const playground = readSrc('_fallbacks/enterprise/voice_playground/VoicePlayground.tsx')
    expect(playground).toContain('EnterpriseUpgrade')
    expect(playground).toContain('feature="voice_playground"')
    expect(playground).not.toContain('Voice playground is not included')
  })

  it('shows the alerts-style upgrade page for the public blind-test fallback', () => {
    const blindTest = readSrc('_fallbacks/enterprise/voice_playground/BlindTestForm.tsx')
    expect(blindTest).toContain('EnterpriseUpgrade')
    expect(blindTest).toContain('feature="voice_playground"')
    expect(blindTest).not.toContain('Blind tests are not included')
    expect(blindTest).not.toContain('fetchLicense')
    expect(blindTest).not.toContain('useLicenseStore')
  })

  it('keeps enterprise page filenames distinct on case-insensitive filesystems', () => {
    const stems = readdirSync(resolve(srcRoot, 'pages/enterprise'))
      .filter((name) => !name.endsWith('.test.ts'))
      .map((name) => name.replace(/\.[^.]+$/, '').toLowerCase())
    expect(new Set(stems).size).toBe(stems.length)
  })

  it('keeps upgrade titles available before the license catalog loads', () => {
    const upgrade = readSrc('pages/enterprise/EnterpriseUpgrade.tsx')
    expect(upgrade).toContain("voice_playground: 'Voice Playground'")
    expect(upgrade).toContain("call_imports: 'Call Imports'")
    expect(upgrade).toContain("llm_gateway: 'LLM Gateway'")
    expect(upgrade).toContain("alerts: 'Alerting'")
  })
})
