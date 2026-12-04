import { Link } from 'react-router-dom'
import { ArrowRight } from 'lucide-react'
import type { RedTeamRun } from '../../types/redTeam'
import { buildRedTeamSuggestions, type RedTeamSuggestion, type SuggestionTone } from './redTeamSuggestions'

const TONE_STYLES: Record<SuggestionTone, { border: string }> = {
  critical: { border: 'border-red-300' },
  warning: { border: 'border-amber-300' },
  info: { border: 'border-gray-200' },
  success: { border: 'border-green-300' },
}

function SuggestionCard({ item }: { item: RedTeamSuggestion }) {
  const style = TONE_STYLES[item.tone]
  return (
    <article className={`rounded-xl border-l-4 bg-white px-4 py-3 shadow-sm ${style.border}`}>
      <h3 className="text-sm font-semibold text-gray-900">{item.title}</h3>
      <p className="mt-1.5 text-sm text-gray-600">
        <span className="font-medium text-gray-700">Why: </span>
        {item.why}
      </p>
      <p className="mt-1 text-sm text-gray-700">
        <span className="font-medium text-gray-900">Do: </span>
        {item.action}
      </p>
    </article>
  )
}

interface Props {
  run: RedTeamRun
  agentHref: string
  agentLabel?: string | null
  onOpenSwarm: () => void
}

export default function RedTeamSuggestedImprovements({ run, agentHref, agentLabel, onOpenSwarm }: Props) {
  const { headline, suggestions } = buildRedTeamSuggestions(run)
  const critical = suggestions.filter((s) => s.tone === 'critical')
  const other = suggestions.filter((s) => s.tone !== 'critical')

  const agentButtonLabel = agentLabel ? `Open ${agentLabel}` : 'Open target agent'

  return (
    <div className="space-y-6">
      <section className="overflow-hidden rounded-2xl border border-red-100 bg-gradient-to-br from-red-50/90 via-white to-white">
        <div className="flex flex-wrap items-start justify-between gap-4 px-5 py-4">
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-wide text-red-700">Suggested improvements</p>
            <h2 className="mt-1 text-lg font-semibold text-gray-900">{headline.title}</h2>
            <p className="mt-1 max-w-2xl text-sm text-gray-600">{headline.subtitle}</p>
          </div>
          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={onOpenSwarm}
              className="inline-flex items-center gap-1.5 rounded-lg border border-gray-200 bg-white px-3 py-1.5 text-sm font-medium text-gray-700 shadow-sm hover:border-red-200 hover:text-red-800"
            >
              Swarm <ArrowRight className="h-3.5 w-3.5" />
            </button>
            <Link
              to={agentHref}
              className="inline-flex items-center gap-1.5 rounded-lg border border-gray-200 bg-white px-3 py-1.5 text-sm font-medium text-gray-700 shadow-sm hover:border-red-200 hover:text-red-800"
            >
              {agentButtonLabel} <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </div>
      </section>

      {critical.length ? (
        <section className="space-y-3">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-red-700">Priority fixes</h3>
          {critical.map((item) => (
            <SuggestionCard key={item.id} item={item} />
          ))}
        </section>
      ) : null}

      {other.length ? (
        <section className="space-y-3">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-gray-500">
            {critical.length ? 'Also consider' : 'Recommendations'}
          </h3>
          {other.map((item) => (
            <SuggestionCard key={item.id} item={item} />
          ))}
        </section>
      ) : null}
    </div>
  )
}