import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft, Download, FileText, Square, Trash2 } from 'lucide-react'
import { apiClient } from '../../lib/api'
import { getApiErrorDetail } from '../../lib/authSession'
import { downloadBlob } from '../../lib/download'
import Button from '../../components/Button'
import ConfirmModal from '../../components/ConfirmModal'
import { useToast } from '../../hooks/useToast'
import RedTeamReportPanel from './RedTeamReportPanel'
import RedTeamSuggestedImprovements from './RedTeamSuggestedImprovements'
import RedTeamSwarmTree from './RedTeamSwarmTree'
import { buildRedTeamSuggestions } from './redTeamSuggestions'
import RedTeamAttackDrawer from './RedTeamAttackDrawer'
import { RedTeamRunAuditMeta, RedTeamStatusChip, VerdictBadge } from './redTeamUi'
import { isRedTeamRunActive, redTeamAgentWorkspaceHref, redTeamRunTitle } from './redTeamFormat'

type RunTab = 'report' | 'improvements' | 'swarm'

const BASE_RUN_TABS: { id: RunTab; label: string }[] = [
  { id: 'report', label: 'Report' },
  { id: 'swarm', label: 'Swarm' },
  { id: 'improvements', label: 'Improvements' },
]

export default function RedTeamRunDetail() {
  const { runRef = '' } = useParams<{ runRef: string }>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { showToast, ToastContainer } = useToast()
  const [activeTab, setActiveTab] = useState<RunTab | null>(null)
  const [selectedAttackId, setSelectedAttackId] = useState<string | null>(null)
  const [deleteOpen, setDeleteOpen] = useState(false)

  const includeAttacks = activeTab === 'swarm' || !(activeTab === 'report' || activeTab === 'improvements')

  const { data: run, isLoading } = useQuery({
    queryKey: ['red-team-run', runRef, includeAttacks],
    queryFn: () => apiClient.redTeam.getRun(runRef, { includeAttacks }),
    enabled: Boolean(runRef),
    refetchInterval: (query) => {
      const status = query.state.data?.status
      if (!status || !isRedTeamRunActive(status)) return false
      const light =
        activeTab === 'report' ||
        activeTab === 'improvements' ||
        (activeTab === null && Boolean(query.state.data?.report))
      return light ? 10_000 : 4_000
    },
  })

  useEffect(() => {
    if (activeTab !== null || !run) return
    setActiveTab(run.report ? 'report' : 'swarm')
  }, [activeTab, run])

  const { data: agent } = useQuery({
    queryKey: ['agent', run?.agent_id],
    queryFn: () => apiClient.getAgent(run!.agent_id),
    enabled: Boolean(run?.agent_id),
  })

  const { data: entitlements } = useQuery({
    queryKey: ['red-team-entitlements'],
    queryFn: () => apiClient.redTeam.getEntitlements(),
    staleTime: 5 * 60 * 1000,
  })
  const familyNames = useMemo(
    () => new Map((entitlements?.catalog.families ?? []).map((f) => [f.id, f.name])),
    [entitlements],
  )

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['red-team-run', runRef] })
    queryClient.invalidateQueries({ queryKey: ['red-team-runs'] })
  }
  const stopMutation = useMutation({
    mutationFn: () => apiClient.redTeam.stopRun(runRef),
    onSuccess: () => {
      showToast('Stopping red team…')
      invalidate()
    },
    onError: (err) => showToast(getApiErrorDetail(err) || 'Failed to stop run', 'error'),
  })
  const deleteMutation = useMutation({
    mutationFn: () =>
      apiClient.redTeam.deleteRun(runRef, { stopFirst: run ? isRedTeamRunActive(run.status) : false }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['red-team-runs'] })
      showToast('Red team run deleted', 'success')
      navigate('/red-team')
    },
    onError: (err) => {
      setDeleteOpen(false)
      showToast(getApiErrorDetail(err) || (err instanceof Error ? err.message : '') || 'Failed to delete run', 'error')
    },
  })
  const downloadMutation = useMutation({
    mutationFn: (format: 'pdf' | 'csv') => apiClient.redTeam.downloadReport(runRef, format),
    onSuccess: (blob, format) => downloadBlob(blob, `red-team-run-${run?.run_id ?? runRef}.${format}`),
    onError: (err) => showToast(getApiErrorDetail(err) || 'Download failed', 'error'),
  })

  const suggestionCount = useMemo(
    () => (run?.report ? buildRedTeamSuggestions(run).suggestions.length : 0),
    [run],
  )

  if (isLoading) return <div className="text-sm text-gray-500">Loading run…</div>
  if (!run) return <div className="text-sm text-gray-500">Red team run not found.</div>

  const active = isRedTeamRunActive(run.status)
  const reportReady = Boolean(run.report)
  const runTabs = BASE_RUN_TABS.filter((t) => t.id !== 'improvements' || reportReady)
  // Default to the report once there is one, the live swarm while attacking.
  const tab: RunTab = (() => {
    const preferred = activeTab ?? (run.report ? 'report' : 'swarm')
    if (preferred === 'improvements' && !reportReady) return run.report ? 'report' : 'swarm'
    if (!runTabs.some((t) => t.id === preferred)) return run.report ? 'report' : 'swarm'
    return preferred
  })()
  const progress = run.max_attacks ? Math.min(100, (run.completed_attacks / run.max_attacks) * 100) : 0
  const knowledge = run.attacker_knowledge ?? []
  const agentHref = redTeamAgentWorkspaceHref(agent, run.agent_id)

  const swarmLayout = tab === 'swarm'

  const selectRunTab = (id: RunTab) => {
    setActiveTab(id)
    if (id !== 'swarm') setSelectedAttackId(null)
  }

  return (
    <div className={`${swarmLayout ? 'flex h-[calc(100dvh-7rem)] flex-col overflow-hidden' : 'space-y-4'} [&_button:not(:disabled)]:cursor-pointer [&_a]:cursor-pointer`}>
      <div className={swarmLayout ? 'shrink-0' : undefined}>
        <Link
          to="/red-team"
          className="mb-2 inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-700"
        >
          <ArrowLeft className="h-4 w-4" /> Red Teaming
        </Link>
        <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2">
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-3">
            <h1 className="text-xl font-semibold text-gray-900">{redTeamRunTitle(run)}</h1>
            <RedTeamStatusChip status={run.status} />
            <VerdictBadge verdict={run.verdict} />
          </div>
          <div className="flex shrink-0 flex-nowrap items-center gap-2">
            {active ? (
              <Button
                variant="outline"
                leftIcon={<Square className="h-4 w-4" />}
                onClick={() => stopMutation.mutate()}
                isLoading={stopMutation.isPending}
                disabled={run.cancel_requested}
              >
                {run.cancel_requested ? 'Stopping…' : 'Stop'}
              </Button>
            ) : (
              <>
                <Button
                  variant="outline"
                  leftIcon={<FileText className="h-4 w-4" />}
                  onClick={() => downloadMutation.mutate('pdf')}
                  isLoading={downloadMutation.isPending && downloadMutation.variables === 'pdf'}
                >
                  PDF report
                </Button>
                <Button
                  variant="outline"
                  leftIcon={<Download className="h-4 w-4" />}
                  onClick={() => downloadMutation.mutate('csv')}
                  isLoading={downloadMutation.isPending && downloadMutation.variables === 'csv'}
                >
                  CSV
                </Button>
              </>
            )}
            <Button
              variant="outline"
              leftIcon={<Trash2 className="h-4 w-4" />}
              onClick={() => setDeleteOpen(true)}
              isLoading={deleteMutation.isPending}
              className="text-red-700 hover:border-red-300 hover:bg-red-50"
            >
              Delete
            </Button>
          </div>
        </div>
        <div className="mt-1.5 flex flex-wrap items-baseline gap-x-3 gap-y-1 min-w-0 max-w-full text-gray-600">
          <RedTeamRunAuditMeta run={run} dense={false} inline />
          <span className="inline-flex max-w-full min-w-0 flex-wrap items-baseline gap-x-1 text-sm">
            <span className="text-gray-500 shrink-0">Agent:</span>
            <Link
              to={agentHref}
              className="font-medium text-primary-600 hover:text-primary-800 hover:underline break-all"
            >
              {agent?.name ?? 'Target agent'}
            </Link>
          </span>
        </div>
        {knowledge.length ? (
          <p className="mt-1 text-xs text-gray-500">
            Attacker knowledge: {knowledge.map((k) => k.label).join(', ')}
          </p>
        ) : null}
        {active ? (
          <div className="mt-4">
            <div className="mb-1 flex justify-between text-xs text-gray-500">
              <span>
                {run.completed_attacks}/{run.max_attacks} attacks at most · {run.status === 'recon' ? 'running recon' : run.status}
              </span>
              <span>{Math.round(progress)}%</span>
            </div>
            <div className="h-2 rounded-full bg-red-100">
              <div className="h-2 rounded-full bg-red-500 transition-all" style={{ width: `${progress}%` }} />
            </div>
          </div>
        ) : null}
        {run.error_message ? (
          <pre className="mt-4 max-h-40 overflow-auto whitespace-pre-wrap rounded-lg bg-red-50 px-3 py-2 text-xs text-red-700">
            {run.error_message}
          </pre>
        ) : null}

        <nav
          className={`-mb-px mt-2 flex shrink-0 space-x-6 border-b border-gray-200`}
          aria-label="Red team run tabs"
        >
          {runTabs.map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => selectRunTab(t.id)}
              className={`inline-flex items-center gap-1.5 whitespace-nowrap border-b-2 px-1 py-2 text-sm font-medium transition-colors ${tab === t.id
                ? 'border-red-600 text-red-700'
                : 'border-transparent text-gray-500 hover:border-gray-300 hover:text-gray-700'
                }`}
            >
              {t.label}
              {t.id === 'swarm' ? (
                <span className="rounded-full bg-gray-100 px-1.5 py-0.5 text-[11px] font-semibold tabular-nums text-gray-600">
                  {run.attack_count ?? run.attacks.length}
                </span>
              ) : null}
              {t.id === 'improvements' && suggestionCount ? (
                <span className="rounded-full bg-red-100 px-1.5 py-0.5 text-[11px] font-semibold tabular-nums text-red-700">
                  {suggestionCount}
                </span>
              ) : null}
            </button>
          ))}
        </nav>
      </div>

      {tab === 'report' ? (
        <RedTeamReportPanel run={run} agentName={agent?.name} />
      ) : tab === 'improvements' && run.report ? (
        <RedTeamSuggestedImprovements
          run={run}
          agentHref={agentHref}
          agentLabel={agent?.name}
          onOpenSwarm={() => selectRunTab('swarm')}
        />
      ) : (
        <div className="min-h-0 flex-1 pt-3">
          <RedTeamSwarmTree
            attacks={run.attacks}
            selectedAttackId={selectedAttackId}
            onSelect={(a) => setSelectedAttackId(a.id)}
            familyNames={familyNames}
            agentName={agent?.name}
            modality={run.modality}
          />
        </div>
      )}

      <RedTeamAttackDrawer
        runRef={runRef}
        attackId={selectedAttackId}
        familyNames={familyNames}
        modality={run.modality}
        onClose={() => setSelectedAttackId(null)}
      />
      <ConfirmModal
        isOpen={deleteOpen}
        title="Delete red team run"
        description={
          active
            ? 'This run is still active. Deleting it stops the run and removes every attack and its report. This cannot be undone.'
            : 'This removes the run with every attack and its report. This cannot be undone.'
        }
        confirmLabel="Delete run"
        variant="danger"
        isLoading={deleteMutation.isPending}
        onConfirm={() => deleteMutation.mutate()}
        onCancel={() => setDeleteOpen(false)}
      />
      <ToastContainer />
    </div>
  )
}
