import { createRequire } from 'node:module'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

const require = createRequire(import.meta.url)

const connect = vi.fn()
const disconnect = vi.fn()
const startAudio = vi.fn()
const setMicrophoneEnabled = vi.fn()
const roomOn = vi.fn()

vi.mock('livekit-client', async () => {
  const actual = await vi.importActual<typeof import('livekit-client')>('livekit-client')

  class Room {
    name = 'atoms-test-room'
    localParticipant = { setMicrophoneEnabled }
    connect = connect
    disconnect = disconnect
    startAudio = startAudio
    on = roomOn
  }

  return { ...actual, Room }
})

function installBrowserMediaStubs() {
  const track = { stop: vi.fn() }
  const stream = { getTracks: () => [track] }

  vi.stubGlobal('navigator', {
    mediaDevices: {
      getUserMedia: vi.fn().mockResolvedValue(stream),
    },
    permissions: {
      query: vi.fn().mockResolvedValue({ state: 'granted' }),
    },
  })

  class FakeAudioContext {
    state = 'running'
    sampleRate = 48000
    resume = vi.fn().mockResolvedValue(undefined)
    close = vi.fn().mockResolvedValue(undefined)
    createAnalyser = vi.fn(() => ({ fftSize: 0, disconnect: vi.fn() }))
  }

  vi.stubGlobal('window', {
    AudioContext: FakeAudioContext,
    requestAnimationFrame: vi.fn(() => 1),
    cancelAnimationFrame: vi.fn(),
  })
  vi.stubGlobal('AudioContext', FakeAudioContext)
}

describe('atoms-client-sdk with the zod 4 override', () => {
  beforeEach(() => {
    connect.mockReset().mockResolvedValue(undefined)
    disconnect.mockReset()
    startAudio.mockReset().mockResolvedValue(undefined)
    setMicrophoneEnabled.mockReset().mockResolvedValue(undefined)
    roomOn.mockReset()
    installBrowserMediaStubs()
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.resetModules()
  })

  it('installs zod 4 for atoms-client-sdk', () => {
    const zodPackage = require('zod/package.json') as { version: string }
    expect(zodPackage.version.startsWith('4.')).toBe(true)
  })

  it('loads the real SDK and starts a webcall session', async () => {
    const { AtomsClient } = await import('atoms-client-sdk')
    const client = new AtomsClient()
    const started = vi.fn()
    client.on('session_started', started)

    await client.startSession({
      accessToken: 'test-token',
      host: 'wss://atoms.example.test',
      mode: 'webcall',
    })
    await client.startAudioPlayback()

    expect(connect).toHaveBeenCalledWith('wss://atoms.example.test', 'test-token')
    expect(setMicrophoneEnabled).toHaveBeenCalledWith(true)
    expect(startAudio).toHaveBeenCalled()
    expect(started).toHaveBeenCalledWith({ mode: 'webcall' })
    expect(client.isConnected).toBe(true)

    client.stopSession()
    expect(disconnect).toHaveBeenCalled()
  })
})
