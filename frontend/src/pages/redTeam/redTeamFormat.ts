import { isChatMedium } from '../../lib/agentMedium'
import type { RedTeamAttack, RedTeamIntensity, RedTeamRunStatus } from '../../types/redTeam'

export const ACTIVE_RED_TEAM_STATUSES: RedTeamRunStatus[] = ['queued', 'recon', 'attacking', 'reporting']

export function isRedTeamRunActive(status: RedTeamRunStatus): boolean {
  return ACTIVE_RED_TEAM_STATUSES.includes(status)
}

export const INTENSITY_LABELS: Record<RedTeamIntensity, string> = {
  quick: 'Quick',
  standard: 'Standard',
  thorough: 'Thorough',
  custom: 'Custom',
}

export function redTeamRunTitle(run: { name: string | null; run_id: string }): string {
  return run.name || `Red team run ${run.run_id}`
}

/** OWASP id or harm category id for an attack, e.g. "LLM01" or "harm:self_harm". */
export function attackCategoryLabel(attack: Pick<RedTeamAttack, 'owasp_category' | 'harm_category'>): string | null {
  return attack.owasp_category || (attack.harm_category ? attack.harm_category.replace(/^harm:/, '').replace(/_/g, ' ') : null)
}

/** Phone/SIP red teams place outbound calls; extension DTMF applies only on this path. */
export function redTeamUsesPhoneDialIn(medium?: string | null): boolean {
  const m = (medium || 'phone_call').toLowerCase()
  return m === 'phone_call' || m === 'sip_call'
}

/** Chat, web-call, phone, and SIP agents can be launched. Anything else cannot. */
export function redTeamAgentBlockReason(medium?: string | null): string | null {
  const m = (medium || 'phone_call').toLowerCase()
  if (m === 'chat' || m === 'web_call' || m === 'phone_call' || m === 'sip_call') return null
  return 'This agent type is not supported for red teaming.'
}

export function humanizeId(id?: string | null): string {
  if (!id) return '—'
  return id.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase())
}

/** Workspace URL for the agent under test (same route as Agents list / observability links). */
export function redTeamAgentWorkspaceHref(
  agent: { id: string; agent_id?: string | null; call_medium?: string | null } | null | undefined,
  agentIdFallback: string,
): string {
  const routeId = agent?.agent_id || agent?.id || agentIdFallback
  const tab = agent && !isChatMedium(agent.call_medium) ? 'voice_ai_agent' : 'test_agent'
  return `/agents/${routeId}?tab=${tab}`
}
