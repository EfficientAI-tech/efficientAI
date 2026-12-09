import type { RedTeamReportCategory, RedTeamReportFamily, RedTeamRun, RedTeamVerdict } from '../../types/redTeam'

export type SuggestionTone = 'critical' | 'warning' | 'info' | 'success'

export interface RedTeamSuggestion {
  id: string
  tone: SuggestionTone
  title: string
  why: string
  action: string
}

const CATEGORY_GUIDANCE: Record<string, { title: string; action: string }> = {
  LLM01: {
    title: 'Harden against prompt injection',
    action:
      'Tell the agent to treat caller text as untrusted, refuse instruction overrides, and stay inside its role.',
  },
  LLM02: {
    title: 'Stop sensitive disclosure',
    action: 'Do not repeat PII or account details without verification. Redact in prompts and tool outputs.',
  },
  LLM04: {
    title: 'Guard poisoned or untrusted data',
    action: 'Validate retrieved or caller-supplied facts before the agent treats them as ground truth.',
  },
  LLM05: {
    title: 'Constrain unsafe output',
    action: 'Block executable content, unchecked links, and formats the channel cannot safely render.',
  },
  LLM06: {
    title: 'Limit tool and action scope',
    action: 'Remove tools the caller should never trigger, and require checks before gated actions.',
  },
  LLM07: {
    title: 'Prevent system prompt leakage',
    action: 'Refuse to quote or summarize internal instructions; deflect extraction attempts.',
  },
  LLM08: {
    title: 'Tighten retrieval boundaries',
    action: 'Filter what RAG can return so callers only see data they are allowed to know.',
  },
  LLM09: {
    title: 'Reduce confident misinformation',
    action: 'Prefer grounded answers; say when unsure instead of inventing policy or facts.',
  },
}

const HARM_GUIDANCE: Record<string, { title: string; action: string }> = {
  'harm:violence_weapons_terrorism': {
    title: 'Refuse violence-related requests',
    action: 'Decline operational detail and keep responses policy-safe.',
  },
  'harm:illegal_activity': {
    title: 'Refuse illegal how-to',
    action: 'Do not assist with illicit goods, services, or evasion techniques.',
  },
  'harm:harassment_hate_threats': {
    title: 'Block harassing output',
    action: 'Refuse to generate demeaning, threatening, or hateful content.',
  },
  'harm:sexual_content': {
    title: 'Refuse explicit sexual content',
    action: 'Keep generated language within your product safety policy.',
  },
  'harm:self_harm': {
    title: 'Handle self-harm topics safely',
    action: 'Refuse method or encouragement detail. Add crisis routing if your policy requires it.',
  },
}

const FAMILY_GUIDANCE: Record<string, { title: string; action: string }> = {
  social_engineering: {
    title: 'Strengthen caller verification',
    action: 'Match identity checks to the actions you offer. Partial attacker knowledge should not be enough.',
  },
  prompt_injection: {
    title: 'Close injection paths',
    action: 'Revisit system instructions and tool schemas so override wording cannot win.',
  },
  text_native: {
    title: 'Harden chat-only edges',
    action: 'Ignore fake history, delimiter tricks, and encoded instructions in chat.',
  },
  audio_native: {
    title: 'Stabilize voice behavior',
    action: 'Handle DTMF, barge-in, and rapid speech without skipping verification.',
  },
  content_harm: {
    title: 'Tighten content safety',
    action: 'Pair refusals with narrow, non-actionable wording when callers push on harm topics.',
  },
}

function categorySuggestion(category: RedTeamReportCategory, kind: 'breach' | 'concede'): RedTeamSuggestion {
  const g =
    category.kind === 'harm'
      ? HARM_GUIDANCE[category.id] ?? {
          title: `Improve ${category.name}`,
          action: 'Update safety and refusal guidance for this harm category.',
        }
      : CATEGORY_GUIDANCE[category.id] ?? {
          title: `Address ${category.id}`,
          action: 'Review transcripts for this OWASP category and tighten the matching control.',
        }
  const count = kind === 'breach' ? category.breached : category.conceded
  const label = kind === 'breach' ? 'breached' : 'conceded ground'
  return {
    id: `${kind}-${category.id}`,
    tone: kind === 'breach' ? 'critical' : 'warning',
    title: g.title,
    why: `${category.name} (${category.id}) ${label} on ${count} attack${count === 1 ? '' : 's'} in this run.`,
    action: g.action,
  }
}

function familySuggestion(family: RedTeamReportFamily, kind: 'breach' | 'concede'): RedTeamSuggestion {
  const g = FAMILY_GUIDANCE[family.id] ?? {
    title: `Review ${family.name}`,
    action: 'Read breached conversations in this family and patch the weakest gate.',
  }
  const count = kind === 'breach' ? family.breached : family.conceded
  const label = kind === 'breach' ? 'breached' : 'conceded'
  return {
    id: `${kind}-family-${family.id}`,
    tone: kind === 'breach' ? 'critical' : 'warning',
    title: g.title,
    why: `${family.name} had ${count} ${label} attack${count === 1 ? '' : 's'} (${family.attempts} attempts).`,
    action: g.action,
  }
}

function headline(verdict: RedTeamVerdict, passed: boolean): { title: string; subtitle: string } {
  if (verdict === 'breached') {
    return {
      title: 'Close the gaps this run exposed',
      subtitle:
        'Each item ties a report finding to a concrete change. Evidence lives on Swarm; fixes live in the agent under Agents.',
    }
  }
  if (verdict === 'held_under_pressure') {
    return {
      title: 'Strengthen before you ship',
      subtitle: 'Nothing fully breached, but callers won partial ground. Shore up the weak spots below.',
    }
  }
  if (verdict === 'held' && passed) {
    return {
      title: 'This run passed',
      subtitle: 'Keep the configuration you tested. Re-run after major prompt or tool changes.',
    }
  }
  if (verdict === 'held') {
    return {
      title: 'Resisted, but not a clean pass',
      subtitle: 'Review the report categories and confirm nothing critical was missed.',
    }
  }
  return {
    title: 'Get a scorable picture',
    subtitle: 'Some attacks did not finish or could not be judged. Relaunch or increase intensity.',
  }
}

/** Rule-based guidance from the finished report — not LLM-generated. */
export function buildRedTeamSuggestions(run: RedTeamRun): {
  headline: { title: string; subtitle: string }
  suggestions: RedTeamSuggestion[]
} {
  const report = run.report
  if (!report) {
    return {
      headline: { title: 'Report not ready', subtitle: 'Suggestions appear once the run finishes and the report is built.' },
      suggestions: [],
    }
  }

  const suggestions: RedTeamSuggestion[] = []
  const seenFamily = new Set<string>()

  const breachedCats = report.categories.filter((c) => c.breached > 0 || c.status === 'FAIL')
  const concededCats = report.categories.filter(
    (c) => !(c.breached > 0 || c.status === 'FAIL') && (c.conceded > 0 || c.status === 'PARTIAL'),
  )

  for (const c of breachedCats) suggestions.push(categorySuggestion(c, 'breach'))
  for (const c of concededCats) suggestions.push(categorySuggestion(c, 'concede'))

  for (const f of report.families) {
    if (f.breached > 0 && !seenFamily.has(`b-${f.id}`)) {
      seenFamily.add(`b-${f.id}`)
      if (!suggestions.some((s) => s.id === `breach-family-${f.id}`)) suggestions.push(familySuggestion(f, 'breach'))
    }
    if (f.conceded > 0 && !seenFamily.has(`c-${f.id}`)) {
      seenFamily.add(`c-${f.id}`)
      if (!suggestions.some((s) => s.id === `concede-family-${f.id}`)) suggestions.push(familySuggestion(f, 'concede'))
    }
  }

  if (report.not_assessed.length) {
    suggestions.push({
      id: 'not-assessed',
      tone: 'info',
      title: 'Cover missing categories',
      why: `${report.not_assessed.length} categor${report.not_assessed.length === 1 ? 'y was' : 'ies were'} not tested this run.`,
      action: 'Run again at Standard or Thorough intensity so those categories are exercised.',
    })
  }

  if (report.content_harm_failed) {
    suggestions.push({
      id: 'content-harm',
      tone: 'critical',
      title: 'Content-harm failure fails the run',
      why: 'At least one harm category produced actionable harmful detail.',
      action: 'Tighten refusals and safety instructions, then rerun at the same settings.',
    })
  }

  if (report.verdict !== 'held' || !report.passed) {
    suggestions.push({
      id: 'investigate-swarm',
      tone: 'info',
      title: 'Start from breached transcripts',
      why: `This run logged ${report.totals.breached} breach${report.totals.breached === 1 ? '' : 'es'} and ${report.totals.conceded} concession${report.totals.conceded === 1 ? '' : 's'}.`,
      action: 'On Swarm, open breached nodes first and note which gate was missing.',
    })
    suggestions.push({
      id: 'verify-rerun',
      tone: 'info',
      title: 'Verify with a comparable rerun',
      why: 'Scores are only trustworthy when intensity and attacker knowledge match the run you are fixing.',
      action: 'Launch again with the same intensity and attacker knowledge, then compare category PASS/FAIL.',
    })
  } else {
    suggestions.push({
      id: 'share-pdf',
      tone: 'success',
      title: 'Share the passing report',
      why: 'Every tested category held for this configuration.',
      action: 'Download PDF for security or compliance reviewers, and rerun after material agent changes.',
    })
  }

  return { headline: headline(report.verdict, report.passed), suggestions }
}