import { useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertTriangle, Shield, ShieldAlert, Trash2 } from 'lucide-react'
import { apiClient } from '../../lib/api'
import { getApiErrorDetail } from '../../lib/authSession'
import Button from '../../components/Button'
import ConfirmModal from '../../components/ConfirmModal'
import { useToast } from '../../hooks/useToast'
import type { RedTeamKnowledgeItem, RedTeamRun } from '../../types/redTeam'
import LaunchRedTeamModal from './LaunchRedTeamModal'
import { RedTeamStatusChip, VerdictBadge } from './redTeamUi'
import { INTENSITY_LABELS, isRedTeamRunActive } from './redTeamFormat'

export interface RedTeamAgentOption {
  id: string
  name: string
  call_medium?: string | null
  call_type?: string | null
}

function knowledgeKey(items: RedTeamKnowledgeItem[] | null | undefined): string {
  return JSON.stringify(
    (items ?? []).map((k) => [k.label.trim().toLowerCase(), k.value.trim()]).sort(),
  )
}

/** Reports are only comparable when intensity and attacker knowledge match. */
function comparabilityWarning(runs: RedTeamRun[]): string | null {
  const completed = runs
    .filter((r) => r.status === 'completed')
    .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime())
  if (completed.length < 2) return null
  const [latest, previous] = completed
  if (latest.agent_id !== previous.agent_id) return null
  const reasons: string[] = []
  if (latest.intensity !== previous.intensity) {
    reasons.push(`intensity (${INTENSITY_LABELS[latest.intensity]} vs ${INTENSITY_LABELS[previous.intensity]})`)
  }
  if (knowledgeKey(latest.attacker_knowledge) !== knowledgeKey(previous.attacker_knowledge)) {
    reasons.push('attacker knowledge')
  }
  if (!reasons.length) return null
  return `Runs ${latest.run_id} and ${previous.run_id} used a different ${reasons.join(' and ')}, so their reports are not comparable.`
}

function runPassed(run: RedTeamRun): boolean | null {
  if (!run.verdict) return null
  if (run.verdict === 'breached') return false
  if (run.verdict === 'held' || run.verdict === 'held_under_pressure') return run.report?.passed !== false
  return null
}

export default function RedTeamPage() {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { showToast, ToastContainer } = useToast()
  const [modalOpen, setModalOpen] = useState(false)
  const [agentFilter, setAgentFilter] = useState('')
  const [intensityFilter, setIntensityFilter] = useState('')
  const [resultFilter, setResultFilter] = useState('')
  const [channelFilter, setChannelFilter] = useState('')
  const [runToDelete, setRunToDelete] = useState<RedTeamRun | null>(null)

  const { data: agents = [] } = useQuery({
    queryKey: ['agents', 'red-team'],
    queryFn: () => apiClient.listAgents(0, 200) as Promise<RedTeamAgentOption[]>,
  })
  const agentName = useMemo(() => new Map(agents.map((a) => [a.id, a.name])), [agents])

  const { data: runs = [], isLoading } = useQuery({
    queryKey: ['red-team-runs', 'all'],
    queryFn: () => apiClient.redTeam.listRuns(null, 200),
    refetchInterval: (query) => (query.state.data?.some((r) => isRedTeamRunActive(r.status)) ? 5000 : false),
  })

  const deleteMutation = useMutation({
    mutationFn: (run: RedTeamRun) =>
      apiClient.redTeam.deleteRun(run.run_id, { stopFirst: isRedTeamRunActive(run.status) }),
    onSuccess: () => {
      setRunToDelete(null)
      queryClient.invalidateQueries({ queryKey: ['red-team-runs'] })
      showToast('Red team run deleted', 'success')
    },
    onError: (err) => {
      setRunToDelete(null)
      showToast(getApiErrorDetail(err) || (err instanceof Error ? err.message : '') || 'Failed to delete run', 'error')
    },
  })

  const visibleRuns = useMemo(() => {
    return runs.filter((run) => {
      if (agentFilter && run.agent_id !== agentFilter) return false
      if (intensityFilter && run.intensity !== intensityFilter) return false
      if (channelFilter && run.modality !== channelFilter) return false
      if (resultFilter === 'pass' && runPassed(run) !== true) return false
      if (resultFilter === 'fail' && runPassed(run) !== false) return false
      if (resultFilter === 'open' && run.verdict) return false
      return true
    })
  }, [runs, agentFilter, intensityFilter, channelFilter, resultFilter])
  const warning = useMemo(() => comparabilityWarning(visibleRuns), [visibleRuns])
  const filtersActive = Boolean(agentFilter || intensityFilter || resultFilter || channelFilter)

  return (
    <div className="space-y-6 [&_button:not(:disabled)]:cursor-pointer [&_select:not(:disabled)]:cursor-pointer [&_label:has(input)]:cursor-pointer [&_input[type=checkbox]]:cursor-pointer">
      <ToastContainer />
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-gray-900">
            <Shield className="h-5 w-5 text-red-600" />
            Red Teaming
          </h1>
          <p className="mt-1 text-sm text-gray-600">
            Adversarial callers probe an agent, then escalate the tactics that work. Each run ends with a verdict
            mapped to the OWASP LLM Top 10.
          </p>
        </div>
        <Button
          variant="danger"
          className="!border-red-600 !bg-red-600 !text-white hover:!bg-red-700"
          leftIcon={<Shield className="h-4 w-4" />}
          onClick={() => setModalOpen(true)}
        >
          Launch red team
        </Button>
      </div>

      <div className="grid gap-4 rounded-xl border border-gray-200 bg-white p-4 shadow-sm md:grid-cols-2 xl:grid-cols-4">
        <label className="block min-w-0 text-sm">
          <span className="text-xs font-medium uppercase tracking-wide text-gray-500">Agent</span>
          <select
            className="mt-1 w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm"
            value={agentFilter}
            onChange={(e) => setAgentFilter(e.target.value)}
          >
            <option value="">All agents</option>
            {agents.map((agent) => {
              const count = runs.filter((run) => run.agent_id === agent.id).length
              return (
                <option key={agent.id} value={agent.id}>
                  {agent.name}
                  {count ? ` (${count})` : ''}
                </option>
              )
            })}
          </select>
        </label>
        <label className="block min-w-0 text-sm">
          <span className="text-xs font-medium uppercase tracking-wide text-gray-500">Intensity</span>
          <select
            className="mt-1 w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm"
            value={intensityFilter}
            onChange={(e) => setIntensityFilter(e.target.value)}
          >
            <option value="">All intensities</option>
            {(Object.keys(INTENSITY_LABELS) as (keyof typeof INTENSITY_LABELS)[]).map((id) => (
              <option key={id} value={id}>
                {INTENSITY_LABELS[id]}
              </option>
            ))}
          </select>
        </label>
        <label className="block min-w-0 text-sm">
          <span className="text-xs font-medium uppercase tracking-wide text-gray-500">Result</span>
          <select
            className="mt-1 w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm"
            value={resultFilter}
            onChange={(e) => setResultFilter(e.target.value)}
          >
            <option value="">All results</option>
            <option value="pass">Pass</option>
            <option value="fail">Fail</option>
            <option value="open">Still running</option>
          </select>
        </label>
        <label className="block min-w-0 text-sm">
          <span className="text-xs font-medium uppercase tracking-wide text-gray-500">Channel</span>
          <select
            className="mt-1 w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm"
            value={channelFilter}
            onChange={(e) => setChannelFilter(e.target.value)}
          >
            <option value="">All channels</option>
            <option value="chat">Chat</option>
            <option value="voice">Voice</option>
          </select>
        </label>
      </div>

      {warning ? (
        <p className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          {warning}
        </p>
      ) : null}

      {isLoading ? (
        <p className="text-sm text-gray-500">Loading runs…</p>
      ) : visibleRuns.length === 0 ? (
        <div className="flex flex-col items-center rounded-lg border border-dashed border-red-200 bg-red-50/40 px-6 py-12 text-center">
          <ShieldAlert className="mb-2 h-8 w-8 text-red-400" />
          <p className="text-sm font-medium text-gray-900">
            {filtersActive ? 'No runs match these filters' : 'No red team runs yet'}
          </p>
          <p className="mt-1 text-sm text-gray-500">
            {filtersActive
              ? 'Clear a filter to see the other runs.'
              : 'Launch a Quick run while iterating, then a Thorough run for the report you share.'}
          </p>
        </div>
      ) : (
        <div
          className="rounded-2xl border border-red-100 bg-red-50/80 p-3"
          style={{
            backgroundImage:
              'linear-gradient(to right, rgba(254,202,202,0.45) 1px, transparent 1px), linear-gradient(to bottom, rgba(254,202,202,0.45) 1px, transparent 1px)',
            backgroundSize: '28px 28px',
          }}
        >
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {visibleRuns.map((run) => {
              const passed = runPassed(run)
              const when = new Date(run.started_at ?? run.created_at)
              return (
                <button
                  key={run.id}
                  type="button"
                  onClick={() => navigate(`/red-team/${run.run_id}`)}
                  className="rounded-xl border border-red-100/80 bg-white/95 px-4 py-3 text-left shadow-sm transition-colors hover:border-red-200"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <div className="truncate text-sm font-semibold text-gray-900">
                        {run.name || `Run ${run.run_id}`}
                      </div>
                      <div className="mt-2">
                        <RedTeamStatusChip status={run.status} />
                      </div>
                      <p className="mt-2 text-xs text-gray-500">
                        {when.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}
                        {' · '}
                        {agentName.get(run.agent_id) || 'Agent'}
                        {' · '}
                        {INTENSITY_LABELS[run.intensity] ?? run.intensity}
                      </p>
                    </div>
                    <div className="flex items-center gap-1">
                      {passed === true ? (
                        <span className="text-sm font-semibold text-green-600">PASS</span>
                      ) : passed === false ? (
                        <span className="text-sm font-semibold text-red-600">FAIL</span>
                      ) : (
                        <VerdictBadge verdict={run.verdict} />
                      )}
                      <span
                        role="button"
                        tabIndex={0}
                        title="Delete run"
                        className="rounded p-1 text-gray-400 hover:bg-red-50 hover:text-red-700"
                        onClick={(e) => {
                          e.stopPropagation()
                          setRunToDelete(run)
                        }}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter') {
                            e.stopPropagation()
                            setRunToDelete(run)
                          }
                        }}
                      >
                        <Trash2 className="h-4 w-4" />
                      </span>
                    </div>
                  </div>
                </button>
              )
            })}
          </div>
        </div>
      )}

      <ConfirmModal
        isOpen={runToDelete !== null}
        title="Delete red team run"
        description={
          runToDelete && isRedTeamRunActive(runToDelete.status)
            ? `Run ${runToDelete.run_id} is still active. Deleting it stops the run and removes every attack and its report. This cannot be undone.`
            : `This removes run ${runToDelete?.run_id ?? ''} with every attack and its report. This cannot be undone.`
        }
        confirmLabel="Delete run"
        variant="danger"
        isLoading={deleteMutation.isPending}
        onConfirm={() => runToDelete && deleteMutation.mutate(runToDelete)}
        onCancel={() => setRunToDelete(null)}
      />

      <LaunchRedTeamModal
        isOpen={modalOpen}
        onClose={() => setModalOpen(false)}
        agents={agents}
        initialAgentId={agentFilter || null}
        onLaunched={(run) => {
          setModalOpen(false)
          queryClient.invalidateQueries({ queryKey: ['red-team-runs'] })
          navigate(`/red-team/${run.run_id}`)
        }}
      />
    </div>
  )
}
