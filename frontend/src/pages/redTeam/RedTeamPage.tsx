import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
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

const RUNS_PAGE_SIZE = 20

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
  const [page, setPage] = useState(0)

  const { data: agents = [] } = useQuery({
    queryKey: ['agents', 'red-team'],
    queryFn: () => apiClient.listAgents(0, 200) as Promise<RedTeamAgentOption[]>,
  })
  const agentName = useMemo(() => new Map(agents.map((a) => [a.id, a.name])), [agents])

  const listParams = useMemo(
    () => ({
      agentId: agentFilter || null,
      intensity: intensityFilter || undefined,
      modality: channelFilter || undefined,
      result: (resultFilter || undefined) as 'pass' | 'fail' | 'open' | undefined,
      offset: page * RUNS_PAGE_SIZE,
      limit: RUNS_PAGE_SIZE,
    }),
    [agentFilter, intensityFilter, channelFilter, resultFilter, page],
  )

  const { data: listData, isLoading, isFetching } = useQuery({
    queryKey: ['red-team-runs', listParams],
    queryFn: () => apiClient.redTeam.listRuns(listParams),
    placeholderData: keepPreviousData,
    refetchInterval: (query) =>
      query.state.data?.items.some((r) => isRedTeamRunActive(r.status)) ? 5000 : false,
  })

  const pageRuns = listData?.items ?? []
  const totalRuns = listData?.total ?? 0

  const { data: compareList } = useQuery({
    queryKey: ['red-team-runs', 'comparability', agentFilter],
    queryFn: () => apiClient.redTeam.listRuns({ agentId: agentFilter, limit: 10, offset: 0 }),
    enabled: Boolean(agentFilter),
    staleTime: 30_000,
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

  const warning = useMemo(() => {
    const pool = agentFilter ? (compareList?.items ?? []) : pageRuns
    return comparabilityWarning(pool)
  }, [agentFilter, compareList?.items, pageRuns])
  const filtersActive = Boolean(agentFilter || intensityFilter || resultFilter || channelFilter)

  useEffect(() => {
    setPage(0)
  }, [agentFilter, intensityFilter, resultFilter, channelFilter])

  const totalPages = Math.max(1, Math.ceil(totalRuns / RUNS_PAGE_SIZE))

  useEffect(() => {
    if (isFetching || !listData) return
    if (page > 0 && page >= totalPages) {
      setPage(Math.max(0, totalPages - 1))
    }
  }, [page, totalPages, isFetching, listData])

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

      <div className="overflow-hidden rounded-2xl border border-red-100 bg-red-50/80 shadow-sm">
        <div className="border-b border-red-100 bg-white/95 px-4 py-4">
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            <label className="block min-w-0 text-sm">
              <span className="text-xs font-medium uppercase tracking-wide text-gray-500">Agent</span>
              <select
                className="mt-1 w-full rounded-lg border border-red-100 bg-white px-3 py-2 text-sm focus:border-red-200 focus:outline-none focus:ring-1 focus:ring-red-200"
                value={agentFilter}
                onChange={(e) => setAgentFilter(e.target.value)}
              >
                <option value="">All agents</option>
                {agents.map((agent) => (
                  <option key={agent.id} value={agent.id}>
                    {agent.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="block min-w-0 text-sm">
              <span className="text-xs font-medium uppercase tracking-wide text-gray-500">Intensity</span>
              <select
                className="mt-1 w-full rounded-lg border border-red-100 bg-white px-3 py-2 text-sm focus:border-red-200 focus:outline-none focus:ring-1 focus:ring-red-200"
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
                className="mt-1 w-full rounded-lg border border-red-100 bg-white px-3 py-2 text-sm focus:border-red-200 focus:outline-none focus:ring-1 focus:ring-red-200"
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
                className="mt-1 w-full rounded-lg border border-red-100 bg-white px-3 py-2 text-sm focus:border-red-200 focus:outline-none focus:ring-1 focus:ring-red-200"
                value={channelFilter}
                onChange={(e) => setChannelFilter(e.target.value)}
              >
                <option value="">All channels</option>
                <option value="chat">Chat</option>
                <option value="voice">Voice</option>
              </select>
            </label>
          </div>
        </div>

        {warning ? (
          <p className="flex items-start gap-2 border-b border-amber-200/80 bg-amber-50 px-4 py-2 text-xs text-amber-800">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            {warning}
          </p>
        ) : null}

        <div
          className="p-3"
          style={{
            backgroundImage:
              'linear-gradient(to right, rgba(254,202,202,0.45) 1px, transparent 1px), linear-gradient(to bottom, rgba(254,202,202,0.45) 1px, transparent 1px)',
            backgroundSize: '28px 28px',
          }}
        >
          {isLoading && !listData ? (
            <p className="px-2 py-8 text-center text-sm text-gray-500">Loading runs…</p>
          ) : totalRuns === 0 ? (
            <div className="flex flex-col items-center px-6 py-12 text-center">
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
            <>
              <div
                className={`grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3 ${isFetching ? 'opacity-60' : ''}`}
                aria-busy={isFetching}
              >
                {pageRuns.map((run) => {
                  const passed = runPassed(run)
                  const when = new Date(run.started_at ?? run.created_at)
                  const agent = agentName.get(run.agent_id) || 'Agent'
                  return (
                    <button
                      key={run.id}
                      type="button"
                      onClick={() => navigate(`/red-team/${run.run_id}`)}
                      className="rounded-lg border border-red-100/80 bg-white/95 px-3 py-2.5 text-left shadow-sm transition-colors hover:border-red-200"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="min-w-0 truncate text-sm font-semibold text-gray-900">
                          {run.name || `Run ${run.run_id}`}
                        </span>
                        <span
                          role="button"
                          tabIndex={0}
                          title="Delete run"
                          className="shrink-0 rounded p-1 text-gray-400 hover:bg-red-50 hover:text-red-700"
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
                          <Trash2 className="h-3.5 w-3.5" />
                        </span>
                      </div>
                      <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                        <RedTeamStatusChip status={run.status} />
                        {passed === true ? (
                          <span className="text-xs font-semibold text-green-600">PASS</span>
                        ) : passed === false ? (
                          <span className="text-xs font-semibold text-red-600">FAIL</span>
                        ) : (
                          <VerdictBadge verdict={run.verdict} />
                        )}
                      </div>
                      <p className="mt-1 truncate text-xs text-gray-500" title={`${agent} · ${INTENSITY_LABELS[run.intensity] ?? run.intensity}`}>
                        {when.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })}
                        {' · '}
                        {agent}
                        {' · '}
                        {INTENSITY_LABELS[run.intensity] ?? run.intensity}
                      </p>
                    </button>
                  )
                })}
              </div>
              {totalRuns > RUNS_PAGE_SIZE ? (
                <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-red-100/80 pt-3 text-sm text-gray-600">
                  <span>
                    Page {page + 1} of {totalPages} · {totalRuns} run{totalRuns === 1 ? '' : 's'}
                  </span>
                  <div className="flex gap-2">
                    <Button variant="outline" size="sm" disabled={page === 0} onClick={() => setPage((p) => p - 1)}>
                      Previous
                    </Button>
                    <Button
                      variant="outline"
                      size="sm"
                      disabled={page + 1 >= totalPages}
                      onClick={() => setPage((p) => p + 1)}
                    >
                      Next
                    </Button>
                  </div>
                </div>
              ) : null}
            </>
          )}
        </div>
      </div>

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
