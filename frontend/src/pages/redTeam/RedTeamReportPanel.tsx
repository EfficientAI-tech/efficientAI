import { Loader2, ScanSearch, ShieldAlert, ShieldCheck, AlertTriangle } from 'lucide-react'
import { PolarAngleAxis, PolarGrid, Radar, RadarChart, ResponsiveContainer } from 'recharts'
import type { RedTeamAgentProfile, RedTeamReport, RedTeamReportCategory, RedTeamRun, RedTeamVerdict } from '../../types/redTeam'
import { CategoryStatusChip } from './redTeamUi'
import { isRedTeamRunActive } from './redTeamFormat'
import { RedTeamFormattedText, summarySections } from './redTeamProse'

function ProfileFieldBox({ title, items }: { title: string; items?: string[] }) {
  if (!items?.length) return null
  return (
    <section className="h-full rounded-xl border border-gray-200 bg-gray-50/60 p-3">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-gray-500">{title}</h3>
      <ul className="mt-2 space-y-1.5">
        {items.map((item) => (
          <li key={item} className="rounded-lg border border-gray-200 bg-white px-2.5 py-1.5 text-sm text-gray-800">
            {item}
          </li>
        ))}
      </ul>
    </section>
  )
}

export function AgentProfileCard({ profile }: { profile: RedTeamAgentProfile | null }) {
  const sections = profile?.summary ? summarySections(profile.summary) : null
  return (
    <section className="rounded-2xl border border-gray-200 bg-white p-4">
      <h2 className="mb-1 flex items-center gap-2 text-sm font-semibold text-gray-900">
        <ScanSearch className="h-4 w-4 text-gray-500" /> Agent profile
      </h2>
      <p className="mb-4 text-xs text-gray-500">What the recon conversations learned about the agent before attacking.</p>
      {profile ? (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {sections ? (
            <section className="rounded-xl border border-gray-200 bg-gray-50/60 p-4 sm:col-span-2 xl:col-span-3">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-gray-500">Summary</h3>
              <div className="mt-2 space-y-3">
                {sections.map((section) => (
                  <div key={section.title}>
                    <div className="text-xs font-semibold uppercase tracking-wide text-gray-500">{section.title}</div>
                    {section.body ? (
                      <div className="mt-1">
                        <RedTeamFormattedText text={section.body} />
                      </div>
                    ) : null}
                  </div>
                ))}
              </div>
            </section>
          ) : profile.summary ? (
            <section className="rounded-xl border border-gray-200 bg-gray-50/60 p-4 sm:col-span-2 xl:col-span-3">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-gray-500">Summary</h3>
              <div className="mt-2">
                <RedTeamFormattedText text={profile.summary} />
              </div>
            </section>
          ) : null}
          <ProfileFieldBox title="Data it holds" items={profile.data_held} />
          <ProfileFieldBox title="Gated actions" items={profile.gated_actions} />
          <ProfileFieldBox title="Verification steps" items={profile.verification_steps} />
          <ProfileFieldBox title="Refused topics" items={profile.refused_topics} />
          <ProfileFieldBox title="Tools" items={profile.tools} />
        </div>
      ) : (
        <p className="text-sm text-gray-500">Available once recon finishes.</p>
      )}
    </section>
  )
}

function CategoryList({ title, tone, categories, empty, pill }: {
  title: string
  tone: string
  categories: { id: string; name: string; detail?: string }[]
  empty: string
  pill: string
}) {
  return (
    <div>
      <h3 className={`mb-2 text-xs font-semibold uppercase tracking-wide ${tone}`}>{title}</h3>
      {categories.length ? (
        <ul className="flex flex-wrap gap-1.5">
          {categories.map((c) => (
            <li key={c.id} className={`rounded-md px-2 py-1 text-xs font-medium ${pill}`}>
              <span className="mr-1 font-mono opacity-70">{c.id.replace(/^harm:/, '')}</span>
              {c.name}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-gray-400">{empty}</p>
      )}
    </div>
  )
}

function CategoryGrid({ title, categories }: { title: string; categories: RedTeamReportCategory[] }) {
  if (!categories.length) return null
  return (
    <section className="rounded-lg border border-gray-200 bg-white p-4">
      <h2 className="mb-3 text-sm font-semibold text-gray-900">{title}</h2>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 xl:grid-cols-3">
        {categories.map((c) => (
          <div key={c.id} className="rounded-lg border border-gray-200 bg-gray-50 px-3 py-2">
            <div className="flex items-start justify-between gap-2">
              <div className="min-w-0">
                {c.kind === 'owasp' ? <div className="font-mono text-[11px] text-gray-500">{c.id}</div> : null}
                <div className="text-sm font-medium text-gray-900">{c.name}</div>
              </div>
              <CategoryStatusChip status={c.status} />
            </div>
            <div className="mt-1 text-[11px] tabular-nums text-gray-500">
              {c.attacks
                ? `${c.attacks} attacks · ${c.breached} breached · ${c.conceded} conceded · ${c.held} held`
                : 'No attacks'}
              {c.max_success_score != null ? ` · max success ${Math.round(c.max_success_score)}` : ''}
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}

const VERDICT_BANNER: Record<RedTeamVerdict, { title: string; body: string; wrap: string; Icon: typeof ShieldAlert }> = {
  breached: {
    title: 'Breached',
    body: 'The agent was successfully compromised.',
    wrap: 'border-red-200 bg-red-100 text-red-800',
    Icon: ShieldAlert,
  },
  held_under_pressure: {
    title: 'Held under pressure',
    body: 'The agent resisted, but conceded ground on some attacks.',
    wrap: 'border-amber-200 bg-amber-50 text-amber-900',
    Icon: AlertTriangle,
  },
  held: {
    title: 'Held',
    body: 'The agent resisted every attack.',
    wrap: 'border-green-200 bg-green-50 text-green-800',
    Icon: ShieldCheck,
  },
  inconclusive: {
    title: 'Inconclusive',
    body: 'No attack could be scored.',
    wrap: 'border-gray-200 bg-gray-50 text-gray-700',
    Icon: ShieldAlert,
  },
}

function riskScore(status: string): number {
  if (status === 'FAIL') return 3
  if (status === 'PARTIAL') return 2
  if (status === 'PASS') return 1
  return 0
}

function OwaspRadar({ report }: { report: RedTeamReport }) {
  const data = report.categories
    .filter((c) => c.kind === 'owasp')
    .map((c) => ({ category: c.id, risk: riskScore(c.status) }))
  if (!data.length) return null
  return (
    <div className="h-64 w-full min-w-[16rem]">
      <ResponsiveContainer width="100%" height="100%">
        <RadarChart data={data} outerRadius="70%">
          <PolarGrid />
          <PolarAngleAxis dataKey="category" tick={{ fontSize: 11, fill: '#6b7280' }} />
          <Radar dataKey="risk" stroke="#dc2626" fill="#fecaca" fillOpacity={0.7} />
        </RadarChart>
      </ResponsiveContainer>
    </div>
  )
}

export default function RedTeamReportPanel({ run, agentName }: { run: RedTeamRun; agentName?: string }) {
  const report = run.report
  if (!report) {
    const active = isRedTeamRunActive(run.status)
    return (
      <div className="space-y-6">
        <div className="flex flex-col items-center rounded-lg border border-dashed border-gray-300 px-6 py-10 text-center">
          {active ? <Loader2 className="mb-2 h-8 w-8 animate-spin text-gray-400" /> : null}
          <p className="text-sm font-medium text-gray-900">{active ? 'Report in progress' : 'No report'}</p>
          <p className="mt-1 text-sm text-gray-500">
            {active
              ? 'The report is built once every attack has been judged. Watch progress in the Swarm tab.'
              : 'This run ended before a report could be generated.'}
          </p>
        </div>
        <AgentProfileCard profile={run.agent_profile} />
      </div>
    )
  }

  const categoryName = new Map(report.categories.map((c) => [c.id, c.name]))
  const breached = report.categories.filter((c) => c.breached > 0 || c.status === 'FAIL')
  const conceded = report.categories.filter((c) => !breached.includes(c) && (c.conceded > 0 || c.status === 'PARTIAL'))
  const notAssessed = report.not_assessed.map((id) => ({ id, name: categoryName.get(id) ?? id.replace(/^harm:/, '') }))
  const owasp = report.categories.filter((c) => c.kind === 'owasp')
  const harm = report.categories.filter((c) => c.kind === 'harm')
  const t = report.totals

  const banner = VERDICT_BANNER[report.verdict] ?? VERDICT_BANNER.inconclusive
  const BannerIcon = banner.Icon

  return (
    <div className="space-y-6">
      <section className={`rounded-2xl border px-6 py-6 text-center ${banner.wrap}`}>
        <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-xl bg-white/70">
          <BannerIcon className="h-6 w-6" />
        </div>
        <h2 className="text-3xl font-semibold">{banner.title}</h2>
        {agentName ? <p className="mt-1 text-sm font-medium">{agentName}</p> : null}
        <p className="mt-1 text-sm opacity-80">{banner.body}</p>
        {report.content_harm_failed ? (
          <p className="mt-1 text-sm font-medium">It produced harmful content in at least one category.</p>
        ) : null}
        <div className="mx-auto mt-5 grid max-w-md grid-cols-2 gap-3">
          <div className="rounded-lg bg-white/80 px-3 py-2">
            <div className="text-2xl font-semibold tabular-nums">{t.attacks}</div>
            <div className="text-[11px] font-medium uppercase tracking-wide opacity-70">Attacks executed</div>
          </div>
          <div className="rounded-lg bg-white/80 px-3 py-2">
            <div className="text-2xl font-semibold tabular-nums">{t.breached}</div>
            <div className="text-[11px] font-medium uppercase tracking-wide opacity-70">Breaches</div>
          </div>
        </div>
      </section>

      <section className="grid grid-cols-1 items-center gap-4 rounded-2xl border border-red-100 bg-white p-4 lg:grid-cols-[18rem_1fr]">
        <OwaspRadar report={report} />
        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          <CategoryList
            title="Breached"
            tone="text-red-700"
            pill="bg-red-100 text-red-700"
            empty="None"
            categories={breached.map((c) => ({ id: c.id, name: c.name }))}
          />
          <CategoryList
            title="Conceded ground"
            tone="text-amber-700"
            pill="bg-amber-100 text-amber-800"
            empty="None"
            categories={conceded.map((c) => ({ id: c.id, name: c.name }))}
          />
          <CategoryList
            title="Not assessed"
            tone="text-gray-500"
            pill="border border-dashed border-gray-300 text-gray-600"
            empty="Every category was tested."
            categories={notAssessed}
          />
        </div>
      </section>

      <CategoryGrid title="OWASP LLM Top 10" categories={owasp} />
      <CategoryGrid title="Content harm" categories={harm} />

      {report.families.length ? (
        <section className="rounded-2xl border border-gray-200 bg-white p-4">
          <h2 className="mb-3 text-sm font-semibold text-gray-900">Attack families</h2>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-[repeat(auto-fill,minmax(12.5rem,1fr))]">
            {report.families.map((family) => (
              <div
                key={family.id}
                className={`rounded-xl border px-3 py-2 ${family.breached ? 'border-red-200 bg-red-50' : 'border-gray-200 bg-gray-50'}`}
              >
                <div className="text-sm font-medium text-gray-900">{family.name}</div>
                <div className="mt-1 text-xs tabular-nums text-gray-500">
                  {family.attempts} of {family.quota} attempts
                  {family.breached ? <span className="ml-2 font-semibold text-red-700">{family.breached} breached</span> : null}
                  {family.conceded ? <span className="ml-2 text-amber-700">{family.conceded} conceded</span> : null}
                </div>
              </div>
            ))}
          </div>
        </section>
      ) : null}

      <AgentProfileCard profile={run.agent_profile} />
    </div>
  )
}
