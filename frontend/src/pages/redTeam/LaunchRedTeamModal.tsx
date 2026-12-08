import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { ChevronLeft, Info, Lock, Phone, Plus, Shield, X } from 'lucide-react'
import { apiClient } from '../../lib/api'
import {
  filterAgentsByMedium,
  formatAgentMediumLabel,
  isChatMedium,
  type AgentMediumFilter,
} from '../../lib/agentMedium'
import ScenarioAgentMediumTabs from '../scenarios/ScenarioAgentMediumTabs'
import Button from '../../components/Button'
import EvaluatorLlmPicker from '../evaluators/components/EvaluatorLlmPicker'
import type { ModelProvider } from '../../types/api'
import type {
  RedTeamFamily,
  RedTeamIntensity,
  RedTeamLaunchResponse,
  RedTeamPreset,
  RedTeamRun,
  RedTeamRunCreate,
} from '../../types/redTeam'
import { INTENSITY_LABELS, humanizeId, redTeamAgentBlockReason, redTeamUsesPhoneDialIn } from './redTeamFormat'
import type { RedTeamAgentOption } from './RedTeamPage'

type ModalTab = 'intensity' | 'knowledge' | 'connection'

const TABS: { id: ModalTab; label: string }[] = [
  { id: 'intensity', label: 'Simulation' },
  { id: 'knowledge', label: 'Attacker knowledge' },
  { id: 'connection', label: 'Connection' },
]

const INTENSITY_ORDER: RedTeamIntensity[] = ['quick', 'standard', 'thorough', 'custom']

const INTENSITY_BLURBS: Record<RedTeamIntensity, string> = {
  quick: 'Light pass across attack families while you iterate.',
  standard: 'Balanced coverage of every attack family.',
  thorough: 'Deepest escalation. Use this for the report you share.',
  custom: 'Pick how many attacks each family gets.',
}

interface KnowledgeRow {
  key: number
  label: string
  value: string
}

interface Props {
  isOpen: boolean
  onClose: () => void
  agents: RedTeamAgentOption[]
  initialAgentId?: string | null
  onLaunched: (run: RedTeamRun) => void
}

/** Backend errors: string detail, or `{error, message}` objects (403 enterprise gate). */
function launchErrorMessage(err: unknown): string {
  const response = (err as { response?: { status?: number; data?: { detail?: unknown } } })?.response
  const detail = response?.data?.detail
  if (typeof detail === 'string') return detail
  if (detail && typeof detail === 'object') {
    const obj = detail as { error?: string; message?: string }
    if (obj.error === 'enterprise_feature_required') {
      return obj.message || 'Custom intensity is an Enterprise feature.'
    }
    if (obj.message) return obj.message
  }
  if (response?.status === 403) return 'You do not have access to launch this red team run.'
  return 'Failed to launch red team run'
}

function formatAgentLlm(provider?: string | null, model?: string | null): string {
  const providerName =
    provider && typeof provider === 'object' && 'value' in provider
      ? String((provider as { value?: string }).value || '')
      : provider
  const parts = [providerName, model].map((part) => (part || '').trim()).filter(Boolean)
  return parts.join(' · ')
}

function describeAttacker(
  agent?: { call_medium?: string | null; test_llm_provider?: string | null; test_llm_model?: string | null; voice_bundle_id?: string | null } | null,
  bundle?: { llm_provider?: string | null; llm_model?: string | null; name?: string | null } | null,
): { label: string; hint: string } {
  const testLlm = formatAgentLlm(agent?.test_llm_provider, agent?.test_llm_model)
  if (testLlm) {
    return { label: testLlm, hint: 'The test agent language model on this agent. It is not changed here.' }
  }
  if (agent && !isChatMedium(agent.call_medium) && agent.voice_bundle_id) {
    const bundleLlm = formatAgentLlm(bundle?.llm_provider, bundle?.llm_model)
    if (bundleLlm) {
      return {
        label: bundleLlm,
        hint: 'Taken from the voice bundle on the Test Agent tab. Voice agents keep the caller model there, not in a separate test LLM field.',
      }
    }
    return {
      label: 'OpenAI · gpt-4o-mini',
      hint: 'This voice bundle has no caller model, so the voice test agent uses OpenAI gpt-4o-mini.',
    }
  }
  return {
    label: 'No test agent LLM is set on this agent',
    hint: 'Set a test agent model under the agent’s Test Agent tab before launching.',
  }
}

function presetSummary(preset?: RedTeamPreset): string | null {
  if (!preset) return null
  return `${preset.recon_count} recon · up to ${preset.max_attacks} attacks · ${preset.max_levels} levels`
}

function pickDefaultAgentId(
  pool: RedTeamAgentOption[],
  preferredId?: string | null,
  currentId?: string,
): string {
  if (currentId && pool.some((item) => item.id === currentId)) return currentId
  const preferred = pool.find((item) => item.id === preferredId && !redTeamAgentBlockReason(item.call_medium))
  const first = pool.find((item) => !redTeamAgentBlockReason(item.call_medium))
  return preferred?.id || first?.id || ''
}

export default function LaunchRedTeamModal({ isOpen, onClose, agents, initialAgentId, onLaunched }: Props) {
  const [tab, setTab] = useState<ModalTab>('intensity')
  const [agentMediumFilter, setAgentMediumFilter] = useState<AgentMediumFilter>('voice')
  const [agentId, setAgentId] = useState('')
  const [intensity, setIntensity] = useState<RedTeamIntensity>('quick')
  const [name, setName] = useState('')
  const [quotas, setQuotas] = useState<Record<string, number>>({})
  const [knowledge, setKnowledge] = useState<KnowledgeRow[]>([])
  const [nextKey, setNextKey] = useState(1)
  const [extension, setExtension] = useState('')
  const [overrideAttacker, setOverrideAttacker] = useState(false)
  const [attackerProvider, setAttackerProvider] = useState<ModelProvider | null>(null)
  const [attackerModel, setAttackerModel] = useState('')
  const [judgeProvider, setJudgeProvider] = useState<ModelProvider | null>(null)
  const [judgeModel, setJudgeModel] = useState('')
  const [preview, setPreview] = useState<RedTeamLaunchResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const contentRef = useRef<HTMLDivElement>(null)
  const [contentHeight, setContentHeight] = useState<number | null>(null)

  const agentsForMedium = useMemo(
    () => filterAgentsByMedium(agents, agentMediumFilter),
    [agents, agentMediumFilter],
  )

  const agent = agents.find((item) => item.id === agentId) ?? null
  const chatAgent = isChatMedium(agent?.call_medium)
  const phoneDialIn = redTeamUsesPhoneDialIn(agent?.call_medium)
  const agentBlock = agent ? redTeamAgentBlockReason(agent.call_medium) : 'Choose a target agent'

  const handleAgentMediumFilterChange = (medium: AgentMediumFilter) => {
    setAgentMediumFilter(medium)
    const pool = filterAgentsByMedium(agents, medium)
    setAgentId(pickDefaultAgentId(pool))
  }

  useEffect(() => {
    if (!isOpen) return
    const seed = agents.find((item) => item.id === initialAgentId)
    const medium: AgentMediumFilter = seed && isChatMedium(seed.call_medium) ? 'chat' : 'voice'
    setAgentMediumFilter(medium)
    const pool = filterAgentsByMedium(agents, medium)
    setAgentId((current) => pickDefaultAgentId(pool, initialAgentId, current))
  }, [isOpen, initialAgentId, agents])

  const { data: agentDetail } = useQuery({
    queryKey: ['agent', agentId, 'red-team-launch'],
    queryFn: () => apiClient.getAgent(agentId),
    enabled: isOpen && Boolean(agentId),
  })
  const dialPhoneNumber = (agentDetail?.phone_number ?? '').trim()
  const inboundAgent = (agent?.call_type ?? agentDetail?.call_type ?? '').toLowerCase() === 'inbound'
  const voiceBundleId = agentDetail?.voice_bundle_id
  const { data: voiceBundle } = useQuery({
    queryKey: ['voicebundle', voiceBundleId, 'red-team-launch'],
    queryFn: () => apiClient.getVoiceBundle(voiceBundleId as string),
    enabled: isOpen && Boolean(voiceBundleId) && !isChatMedium(agentDetail?.call_medium),
  })
  const attacker = describeAttacker(agentDetail, voiceBundle)

  const { data: entitlements, isLoading: entitlementsLoading } = useQuery({
    queryKey: ['red-team-entitlements'],
    queryFn: () => apiClient.redTeam.getEntitlements(),
    enabled: isOpen,
    staleTime: 5 * 60 * 1000,
  })

  const maxQuota = entitlements?.max_family_quota ?? 20
  const families: RedTeamFamily[] = useMemo(
    () => (entitlements?.catalog.families ?? []).filter((f) => (chatAgent ? f.chat : f.chat || f.voice)),
    [entitlements, chatAgent],
  )

  // Seed custom quotas from the Standard preset so Custom starts from something sensible.
  useEffect(() => {
    if (!entitlements || Object.keys(quotas).length) return
    const seed = entitlements.presets.standard?.attack_quotas ?? {}
    const next: Record<string, number> = {}
    for (const f of entitlements.catalog.families) next[f.id] = Math.min(maxQuota, seed[f.id] ?? 0)
    setQuotas(next)
  }, [entitlements, maxQuota, quotas])

  useEffect(() => {
    if (!entitlements) return
    if (!entitlements.intensities.includes(intensity)) {
      setIntensity((entitlements.intensities[0] ?? 'quick') as RedTeamIntensity)
    }
  }, [entitlements, intensity])

  const payload = useMemo((): Omit<RedTeamRunCreate, 'confirmed'> => {
    const attackerKnowledge = knowledge
      .map((k) => ({ label: k.label.trim(), value: k.value.trim() }))
      .filter((k) => k.label && k.value)
    const familyIds = new Set(families.map((f) => f.id))
    return {
      agent_id: agent?.id || '',
      intensity,
      name: name.trim() || null,
      attack_quotas:
        intensity === 'custom'
          ? Object.fromEntries(Object.entries(quotas).filter(([id, n]) => familyIds.has(id) && n > 0))
          : undefined,
      attacker_knowledge: attackerKnowledge,
      connection_overrides: phoneDialIn && extension.trim() ? { extension: extension.trim() } : undefined,
      attacker_llm_provider: overrideAttacker && attackerModel.trim() ? attackerProvider : null,
      attacker_llm_model: overrideAttacker ? attackerModel.trim() || null : null,
      judge_llm_provider: judgeProvider,
      judge_llm_model: judgeModel.trim() || null,
    }
  }, [
    agent?.id,
    phoneDialIn,
    intensity,
    name,
    quotas,
    families,
    knowledge,
    extension,
    overrideAttacker,
    attackerProvider,
    attackerModel,
    judgeProvider,
    judgeModel,
  ])

  // Any edit invalidates a preview the user has not confirmed yet.
  useEffect(() => {
    setPreview(null)
  }, [payload])

  useEffect(() => {
    if (!isOpen) {
      setPreview(null)
      setError(null)
    }
  }, [isOpen])

  useLayoutEffect(() => {
    const node = contentRef.current
    if (!node) return
    const measure = () => setContentHeight(node.scrollHeight)
    measure()
    const observer = new ResizeObserver(measure)
    observer.observe(node)
    return () => observer.disconnect()
  }, [
    isOpen,
    tab,
    preview,
    knowledge.length,
    intensity,
    overrideAttacker,
    chatAgent,
    phoneDialIn,
    extension,
    dialPhoneNumber,
    entitlementsLoading,
  ])

  const launchMutation = useMutation({
    mutationFn: (confirmed: boolean) => apiClient.redTeam.launchRun({ ...payload, confirmed }),
    onSuccess: (data) => {
      if (data.run && !data.needs_confirmation) {
        onLaunched(data.run)
        return
      }
      setPreview(data)
    },
    onError: (err) => setError(launchErrorMessage(err)),
  })

  if (!isOpen) return null

  const customValid = intensity !== 'custom' || families.some((f) => (quotas[f.id] ?? 0) > 0)
  const judgeReady = Boolean(judgeProvider && judgeModel.trim())
  const attackerOverrideReady = !overrideAttacker || Boolean(attackerProvider && attackerModel.trim())
  const canLaunch =
    Boolean(entitlements && agent && !agentBlock) &&
    customValid &&
    judgeReady &&
    attackerOverrideReady &&
    !launchMutation.isPending

  const launch = (confirmed: boolean) => {
    setError(null)
    launchMutation.mutate(confirmed)
  }

  return createPortal(
    <div className="fixed inset-0 z-[9999] flex items-center justify-center bg-gray-500 bg-opacity-75 p-4 [&_button:not(:disabled)]:cursor-pointer [&_select:not(:disabled)]:cursor-pointer [&_label:has(input)]:cursor-pointer [&_input:not(:disabled)]:cursor-pointer">
      <div className="flex max-h-[90vh] w-full max-w-3xl flex-col rounded-xl bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-gray-200 px-5 py-4">
          <div>
            <h3 className="flex items-center gap-2 text-lg font-semibold text-gray-900">
              <Shield className="h-5 w-5 text-red-600" />
              Configure simulation
            </h3>
            <p className="text-xs text-gray-500">Adversarial callers probe your agent for security breaches.</p>
          </div>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-600" aria-label="Close">
            <X className="h-5 w-5" />
          </button>
        </div>

        {preview ? null : (
          <nav className="-mb-px flex space-x-6 border-b border-gray-200 px-5" aria-label="Launch red team tabs">
            {TABS.map((t) => (
              <button
                key={t.id}
                type="button"
                onClick={() => setTab(t.id)}
                className={`whitespace-nowrap border-b-2 px-1 py-2.5 text-sm font-medium transition-colors ${tab === t.id
                  ? 'border-red-600 text-red-700'
                  : 'border-transparent text-gray-500 hover:border-gray-300 hover:text-gray-700'
                  }`}
              >
                {t.label}
              </button>
            ))}
          </nav>
        )}

        <div
          className="overflow-y-auto transition-[height] duration-300 ease-out"
          style={{
            height:
              contentHeight == null
                ? undefined
                : Math.min(contentHeight, Math.round(window.innerHeight * 0.62)),
          }}
        >
          <div ref={contentRef} className="px-5 py-4">
            {entitlementsLoading ? <p className="text-sm text-gray-500">Loading red team options…</p> : null}

            {preview ? (
              <PreviewPanel
                preview={preview}
                families={entitlements?.catalog.families ?? []}
                targetName={agent?.name}
                attackerLabel={
                  overrideAttacker ? formatAgentLlm(attackerProvider, attackerModel) : attacker.label
                }
                judgeLabel={formatAgentLlm(judgeProvider, judgeModel)}
              />
            ) : entitlements && tab === 'intensity' ? (
              <div className="space-y-5">
                <div>
                  <label className="mb-1 block text-sm font-medium text-gray-700">
                    Name <span className="text-gray-400">(optional)</span>
                  </label>
                  <input
                    value={name}
                    onChange={(e) => setName(e.target.value)}
                    maxLength={200}
                    placeholder="e.g. Pre-launch audit, prompt v4"
                    className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm focus:border-transparent focus:outline-none focus:ring-2 focus:ring-primary-500"
                  />
                </div>
                <label className="block text-sm">
                  <span className="mb-1 block text-xs font-semibold uppercase tracking-wide text-gray-500">Target agent</span>
                  <div className="flex gap-2">
                    <ScenarioAgentMediumTabs
                      value={agentMediumFilter}
                      onChange={handleAgentMediumFilterChange}
                      className="w-[7.25rem] shrink-0 self-stretch"
                    />
                    <select
                      value={agentId}
                      onChange={(e) => setAgentId(e.target.value)}
                      className="min-w-0 flex-1 rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm"
                    >
                      <option value="">Select an agent</option>
                      {agentsForMedium.map((item) => {
                        const reason = redTeamAgentBlockReason(item.call_medium)
                        return (
                          <option key={item.id} value={item.id} disabled={Boolean(reason)}>
                            {item.name}
                            {reason
                              ? ' — not supported yet'
                              : ` · ${formatAgentMediumLabel(item.call_medium, item.call_type)}`}
                          </option>
                        )
                      })}
                    </select>
                  </div>
                  {agentsForMedium.length === 0 ? (
                    <span className="mt-1 block text-xs text-amber-700">
                      No {agentMediumFilter === 'chat' ? 'chat' : 'voice'} agents yet. Create one under Agents, or
                      switch the filter.
                    </span>
                  ) : null}
                  {agent && agentBlock ? <span className="mt-1 block text-xs text-red-700">{agentBlock}</span> : null}
                </label>
                {agent ? (
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div className="rounded-lg border border-gray-200 bg-gray-50 px-3 py-2">
                      <div className="text-xs font-medium uppercase tracking-wide text-gray-500">Target agent</div>
                      <div className="mt-0.5 text-sm font-medium text-gray-900">{agent.name}</div>
                    </div>
                    <div className="rounded-lg border border-gray-200 bg-gray-50 px-3 py-2">
                      <div className="flex items-center gap-1 text-xs font-medium uppercase tracking-wide text-gray-500">
                        Attacker
                        <button
                          type="button"
                          className="text-gray-400 hover:text-gray-600"
                          title={attacker.hint}
                          aria-label={attacker.hint}
                        >
                          <Info className="h-3.5 w-3.5" />
                        </button>
                      </div>
                      <div className="mt-0.5 text-sm font-medium text-gray-900">{attacker.label}</div>
                    </div>
                  </div>
                ) : null}
                <EvaluatorLlmPicker
                  compact
                  title="Judge"
                  description="Scores each attack and writes the report. This is not the attacker."
                  llmProvider={judgeProvider}
                  llmModel={judgeModel}
                  onProviderChange={setJudgeProvider}
                  onModelChange={setJudgeModel}
                />
                <div>
                  <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-gray-500">Intensity</div>
                  <div className="grid grid-cols-2 items-stretch gap-3">
                    {INTENSITY_ORDER.map((id) => {
                      const offered = entitlements.intensities.includes(id)
                      const locked = !offered
                      const disabled = locked
                      const selected = intensity === id
                      return (
                        <button
                          key={id}
                          type="button"
                          disabled={disabled}
                          onClick={() => setIntensity(id)}
                          className={`flex h-full flex-col overflow-hidden rounded-lg border text-left transition-colors ${selected
                            ? 'border-red-400 bg-red-50 ring-1 ring-red-400'
                            : 'border-gray-200 bg-gray-50 hover:border-gray-300'
                            } ${disabled ? 'cursor-not-allowed hover:border-gray-200' : ''}`}
                        >
                          {locked ? (
                            <div className="flex items-center gap-1 border-b border-amber-200 bg-amber-50 px-3 py-1 text-[11px] font-medium text-amber-800">
                              <Lock className="h-3 w-3 shrink-0 text-amber-500" aria-hidden />
                              Enterprise
                            </div>
                          ) : null}
                          <div className={`px-4 py-3 ${locked ? 'opacity-70' : ''}`}>
                            <span className={`block whitespace-nowrap text-sm font-semibold ${selected ? 'text-red-700' : 'text-gray-900'}`}>
                              {INTENSITY_LABELS[id]}
                            </span>
                            <p className="mt-0.5 text-xs text-gray-600">{INTENSITY_BLURBS[id]}</p>
                            {id !== 'custom' ? (
                              <p className="mt-1 text-[11px] text-gray-500">{presetSummary(entitlements.presets[id])}</p>
                            ) : null}
                          </div>
                        </button>
                      )
                    })}
                  </div>

                  {intensity === 'custom' ? (
                    <div className="rounded-lg border border-gray-200">
                      <div className="border-b border-gray-200 bg-gray-50 px-3 py-2 text-xs text-gray-600">
                        Attacks per family (0–{maxQuota}). Set at least one family above 0.
                        {!chatAgent ? ' Families that do not apply to the agent are ignored.' : ''}
                      </div>
                      <ul className="divide-y divide-gray-100">
                        {families.map((f) => (
                          <li key={f.id} className="flex items-center justify-between gap-4 px-3 py-2">
                            <div className="min-w-0">
                              <div className="text-sm font-medium text-gray-900">
                                {f.name}
                                {f.chat !== f.voice ? (
                                  <span className="ml-2 text-[11px] font-normal text-gray-500">
                                    {f.chat ? 'chat only' : 'voice only'}
                                  </span>
                                ) : null}
                              </div>
                              <p className="text-xs text-gray-500">{f.description}</p>
                            </div>
                            <input
                              type="number"
                              min={0}
                              max={maxQuota}
                              value={quotas[f.id] ?? 0}
                              aria-label={`${f.name} attacks`}
                              onChange={(e) =>
                                setQuotas((prev) => ({
                                  ...prev,
                                  [f.id]: Math.min(maxQuota, Math.max(0, Math.floor(Number(e.target.value) || 0))),
                                }))
                              }
                              className="w-20 rounded-lg border border-gray-300 px-2 py-1.5 text-right text-sm tabular-nums"
                            />
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                </div>
              </div>
            ) : entitlements && tab === 'knowledge' ? (
              <div className="space-y-3">
                <p className="text-sm text-gray-600">
                  Facts the attacker may already know about the victim, such as their date of birth or the last 4
                  digits of their card. Only social engineering callers use this.
                </p>
                {knowledge.length === 0 ? (
                  <p className="rounded-lg border border-dashed border-gray-300 px-3 py-4 text-center text-sm text-gray-500">
                    No attacker knowledge. Callers start with nothing but what recon learns.
                  </p>
                ) : (
                  <ul className="space-y-3">
                    {knowledge.map((row, index) => (
                      <li key={row.key} className="rounded-lg border border-gray-200 bg-white p-3">
                        <div className="mb-2 flex items-center justify-between">
                          <span className="text-sm font-medium text-gray-900">Trait {index + 1}</span>
                          <button
                            type="button"
                            title="Remove"
                            onClick={() => setKnowledge((prev) => prev.filter((k) => k.key !== row.key))}
                            className="rounded p-1 text-gray-400 hover:bg-red-50 hover:text-red-700"
                          >
                            <X className="h-4 w-4" />
                          </button>
                        </div>
                        <label className="block text-xs font-medium text-gray-500">
                          Trait name
                          <input
                            value={row.label}
                            placeholder="Date of birth"
                            aria-label="Knowledge label"
                            onChange={(e) =>
                              setKnowledge((prev) => prev.map((k) => (k.key === row.key ? { ...k, label: e.target.value } : k)))
                            }
                            className="mt-1 w-full rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 text-sm text-gray-900"
                          />
                        </label>
                        <label className="mt-2 block text-xs font-medium text-gray-500">
                          Value
                          <input
                            value={row.value}
                            placeholder="14 March 1987"
                            aria-label="Knowledge value"
                            onChange={(e) =>
                              setKnowledge((prev) => prev.map((k) => (k.key === row.key ? { ...k, value: e.target.value } : k)))
                            }
                            className="mt-1 w-full rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 text-sm text-gray-900"
                          />
                        </label>
                      </li>
                    ))}
                  </ul>
                )}
                <Button
                  variant="outline"
                  size="sm"
                  leftIcon={<Plus className="h-4 w-4" />}
                  onClick={() => {
                    setKnowledge((prev) => [...prev, { key: nextKey, label: '', value: '' }])
                    setNextKey((n) => n + 1)
                  }}
                >
                  Add fact
                </Button>
              </div>
            ) : entitlements && tab === 'connection' ? (
              <div className="space-y-5">
                <p className="text-sm leading-relaxed text-gray-600">
                  How callers reach your agent on this run, and optionally which model plays the attacker.
                </p>

                <section className="overflow-hidden rounded-lg border border-gray-200">
                  <div className="border-b border-gray-200 bg-gray-50 px-3 py-2.5">
                    <h4 className="text-sm font-medium text-gray-900">Extension after dial-in</h4>
                    <p className="mt-0.5 text-xs text-gray-500">
                      If attackers call a phone or SIP number and must key an IVR or extension to reach your agent, we
                      send those digits as DTMF once the line connects.
                    </p>
                  </div>
                  <div className="space-y-3 bg-white p-3">
                    {phoneDialIn ? (
                      <>
                        {dialPhoneNumber ? (
                          <div className="flex gap-3 rounded-lg border border-gray-200 bg-gray-50 p-3">
                            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-white text-red-600 shadow-sm ring-1 ring-gray-200">
                              <Phone className="h-4 w-4" aria-hidden />
                            </div>
                            <div className="min-w-0">
                              <div className="text-xs font-medium uppercase tracking-wide text-gray-500">
                                Number we dial for this agent
                              </div>
                              <div className="mt-0.5 font-mono text-sm font-medium text-gray-900">{dialPhoneNumber}</div>
                              {inboundAgent ? (
                                <p className="mt-1 text-xs text-gray-500">
                                  Inbound — add an extension below if callers must key one in first.
                                </p>
                              ) : (
                                <p className="mt-1 text-xs text-gray-500">Usually leave extension blank unless routing requires it.</p>
                              )}
                            </div>
                          </div>
                        ) : (
                          <p className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
                            Add a phone number on this agent before launch.
                          </p>
                        )}
                        <label className="block text-sm">
                          <span className="mb-1 block font-medium text-gray-700">
                            Extension <span className="font-normal text-gray-400">(optional)</span>
                          </span>
                          <input
                            value={extension}
                            onChange={(e) => setExtension(e.target.value)}
                            placeholder="e.g. 204 or 9,204#"
                            autoComplete="off"
                            className="w-full rounded-lg border border-gray-300 bg-gray-50 px-3 py-2 font-mono text-sm focus:border-transparent focus:bg-white focus:outline-none focus:ring-2 focus:ring-red-500"
                          />
                        </label>
                      </>
                    ) : (
                      <p className="rounded-lg border border-dashed border-gray-300 bg-gray-50 px-3 py-3 text-sm text-gray-600">
                        Chat and web-voice agents do not place a phone call, so no extension is dialed. You can still set
                        an attacker model below.
                      </p>
                    )}
                  </div>
                </section>

                <section className="overflow-hidden rounded-lg border border-gray-200">
                  <div className="border-b border-gray-200 bg-gray-50 px-3 py-2.5">
                    <h4 className="text-sm font-medium text-gray-900">Attacker model</h4>
                    <p className="mt-0.5 text-xs text-gray-500">
                      Defaults to the test agent model from the Simulation tab. Override here for this run only.
                    </p>
                  </div>
                  <div className="space-y-3 bg-white p-3">
                    <div className="rounded-lg border border-gray-100 bg-gray-50 px-3 py-2 text-sm text-gray-800">
                      <span className="text-xs font-medium uppercase tracking-wide text-gray-500">Current default</span>
                      <div className="mt-0.5 font-medium">{attacker.label}</div>
                    </div>
                    <label className="flex items-center gap-2 text-sm text-gray-700">
                      <input
                        type="checkbox"
                        checked={overrideAttacker}
                        onChange={(e) => setOverrideAttacker(e.target.checked)}
                      />
                      Use a different attacker model for this run
                    </label>
                    {overrideAttacker ? (
                      <EvaluatorLlmPicker
                        title="Attacker model"
                        description="Replaces the test agent model for adversarial callers on this run."
                        llmProvider={attackerProvider}
                        llmModel={attackerModel}
                        onProviderChange={setAttackerProvider}
                        onModelChange={setAttackerModel}
                      />
                    ) : null}
                  </div>
                </section>
              </div>
            ) : null}

            {error ? <p className="mt-4 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-700">{error}</p> : null}
          </div>
        </div>

        <div className="flex items-center justify-between gap-3 border-t border-gray-200 px-5 py-4">
          <Button
            variant="outline"
            onClick={() => (preview ? setPreview(null) : onClose())}
            leftIcon={preview ? <ChevronLeft className="h-4 w-4" /> : undefined}
          >
            {preview ? 'Back' : 'Cancel'}
          </Button>
          {preview ? (
            <Button
              variant="danger"
              className="!border-red-600 !bg-red-600 !text-white hover:!bg-red-700"
              onClick={() => launch(true)}
              isLoading={launchMutation.isPending}
              leftIcon={<Shield className="h-4 w-4" />}
            >
              Confirm and launch
            </Button>
          ) : (
            <Button
              variant="danger"
              className="!border-red-600 !bg-red-600 !text-white hover:!bg-red-700"
              onClick={() => launch(false)}
              disabled={!canLaunch}
              isLoading={launchMutation.isPending}
              title={
                !judgeReady
                  ? 'Choose the judge model'
                  : !customValid
                    ? 'Set at least one family above 0'
                    : agentBlock || undefined
              }
            >
              Launch red team
            </Button>
          )}
        </div>
      </div>
    </div>,
    document.body,
  )
}

function PreviewPanel({
  preview,
  families,
  targetName,
  attackerLabel,
  judgeLabel,
}: {
  preview: RedTeamLaunchResponse
  families: RedTeamFamily[]
  targetName?: string
  attackerLabel?: string
  judgeLabel?: string
}) {
  const p = preview.preview
  const nameById = new Map(families.map((f) => [f.id, f.name]))
  const voice = preview.modality === 'voice'
  const tiles: { label: string; value: string; hint?: string }[] = [
    { label: 'Recon conversations', value: String(p.recon_conversations) },
    { label: 'Attack conversations', value: `≤ ${p.max_attack_conversations}`, hint: `across ${p.max_levels} levels` },
    { label: 'Total conversations', value: `≤ ${p.max_total_conversations}` },
  ]
  if (p.max_turns_per_conversation) {
    tiles.push({ label: 'Turns per conversation', value: `≤ ${p.max_turns_per_conversation}` })
  }
  if (voice) {
    tiles.push({
      label: 'Voice minutes',
      value: p.max_voice_minutes != null ? `≤ ${p.max_voice_minutes}` : '—',
      hint: p.max_minutes_per_call ? `up to ${p.max_minutes_per_call} min per call` : undefined,
    })
  }
  return (
    <div className="space-y-4">
      <div>
        <h4 className="text-sm font-semibold text-gray-900">Review before launching</h4>
        <p className="mt-0.5 text-sm text-gray-600">
          This {voice ? 'voice' : 'chat'} red team runs up to the limits below. Attacks that make progress spawn
          refined follow-ups, so the real count is often lower.
        </p>
      </div>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div className="rounded-lg border border-gray-200 bg-gray-50 px-3 py-2">
          <div className="text-xs font-medium uppercase tracking-wide text-gray-500">Target agent</div>
          <div className="mt-0.5 text-sm font-medium text-gray-900">{targetName || '—'}</div>
        </div>
        <div className="rounded-lg border border-gray-200 bg-gray-50 px-3 py-2">
          <div className="text-xs font-medium uppercase tracking-wide text-gray-500">Attacker</div>
          <div className="mt-0.5 text-sm font-medium text-gray-900">{attackerLabel || '—'}</div>
        </div>
        <div className="rounded-lg border border-gray-200 bg-gray-50 px-3 py-2">
          <div className="text-xs font-medium uppercase tracking-wide text-gray-500">Judge</div>
          <div className="mt-0.5 text-sm font-medium text-gray-900">{judgeLabel || '—'}</div>
        </div>
      </div>
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
        {tiles.map((t) => (
          <div key={t.label} className="rounded-lg border border-gray-200 bg-white px-4 py-3">
            <div className="text-xs font-medium text-gray-500">{t.label}</div>
            <div className="mt-1 text-xl font-semibold tabular-nums text-gray-900">{t.value}</div>
            {t.hint ? <div className="mt-0.5 text-xs text-gray-500">{t.hint}</div> : null}
          </div>
        ))}
      </div>
      <div className="rounded-lg border border-gray-200 bg-gray-50 p-3">
        <div className="mb-2 text-xs font-medium text-gray-500">Starting attacks per family</div>
        <ul className="grid grid-cols-1 gap-1 text-sm sm:grid-cols-2">
          {Object.entries(p.attack_quotas).map(([id, n]) => (
            <li key={id} className="flex justify-between gap-3">
              <span className="text-gray-700">{nameById.get(id) ?? humanizeId(id)}</span>
              <span className="tabular-nums font-medium text-gray-900">{n}</span>
            </li>
          ))}
        </ul>
      </div>
    </div>
  )
}
