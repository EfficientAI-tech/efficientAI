import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useSearchParams } from 'react-router-dom'
import { BarChart3, Blocks, Loader, PhoneCall, RefreshCw, Trash2 } from 'lucide-react'
import { apiClient } from '../../lib/api'
import Button from '../../components/Button'
import ConfirmModal from '../../components/ConfirmModal'
import TableListPagination from '../../components/TableListPagination'
import TraceDetailDrawer from '../../components/call-recordings/TraceDetailDrawer'
import { CallAgentLink } from '../observability/CallAgentLink'
import type { ObservabilityCallAgent } from '../../types/api'
import { CallSourceBadge, EventBadge, PlatformBadge } from '../observability/observabilityCallUi'
import { TraceListPlatformCell } from '../observability/TraceListPlatformCell'
import { useWorkspaceStore } from '../../store/workspaceStore'
import { itemsOf } from '../../lib/safeData'
import InfoTooltip from '../../components/shared/InfoTooltip'
import LangfuseCallsPanel from '../langfuse/LangfuseCallsPanel'
import LangfuseMark from '../langfuse/LangfuseMark'
import LiveAutoEvalModal from '../traceEvaluations/LiveAutoEvalModal'
import RunTraceEvaluationModal from '../traceEvaluations/RunTraceEvaluationModal'
import TraceEvaluationRunsTable from '../traceEvaluations/TraceEvaluationRunsTable'
import TraceSourceInsightsDashboard from '../traceEvaluations/TraceSourceInsightsDashboard'
import { type TraceEvaluationSummary } from '../traceEvaluations/traceEvalUi'

type CallsView = 'calls' | 'langfuse'
type CallsSection = 'rows' | 'evaluations' | 'insights'
type StatusFilter = 'all' | 'open' | 'closed'
type EventFilter = 'all' | 'call_ended' | 'call_started' | 'other'
type ModalityFilter = 'all' | 'voice' | 'chat'

const PAGE_SIZE = 15
const THIRD_PARTY_PROVIDERS = [{ id: 'langfuse', label: 'Langfuse' }] as const

type CallsHubRow = {
  kind: 'obs' | 'trace'
  sort_at?: string | null
  trace_evaluation_summary?: TraceEvaluationSummary | null
  obs?: {
    id: string
    call_short_id: string
    call_event?: string | null
    provider_platform?: string | null
    created_at?: string | null
    agent?: ObservabilityCallAgent | null
  }
  trace?: SyntheticTraceRow
}

type SyntheticTraceRow = {
  id: string
  call_short_id?: string
  transport?: string
  session_modality?: 'voice' | 'chat' | null
  status: string
  turn_count: number
  span_count?: number
  derive_pending?: boolean
  started_at: string
}

const callsHubQueryKey = (
  workspaceId: string | null,
  page: number,
  status: StatusFilter,
  event: EventFilter,
  search: string,
  modality: ModalityFilter,
) => ['calls-hub', workspaceId, page, status, event, search, modality] as const

function formatWhen(iso: string): string {
  return new Date(iso).toLocaleString()
}

function formatRelative(iso: string): string {
  const date = new Date(iso)
  const diffMs = Date.now() - date.getTime()
  const mins = Math.floor(diffMs / 60000)
  const hours = Math.floor(diffMs / 3600000)
  const days = Math.floor(diffMs / 86400000)
  if (mins < 1) return 'Just now'
  if (mins < 60) return `${mins}m ago`
  if (hours < 24) return `${hours}h ago`
  if (days < 7) return `${days}d ago`
  return date.toLocaleDateString()
}

function StatusLabel({ status }: { status: string }) {
  const open = status === 'open'
  const label = status === 'finalized' ? 'closed' : status
  return (
    <span className={`text-sm capitalize ${open ? 'text-amber-700 font-medium' : 'text-gray-600'}`}>
      {open && <span className="inline-block w-1.5 h-1.5 rounded-full bg-amber-500 mr-1.5 align-middle" />}
      {label}
    </span>
  )
}

export default function TestInsights() {
  const queryClient = useQueryClient()
  const activeWorkspaceId = useWorkspaceStore((s) => s.activeWorkspaceId)
  const [searchParams, setSearchParams] = useSearchParams()
  const resultFromUrl = searchParams.get('result')
  const traceFromUrl = searchParams.get('trace')
  const obsFromUrl = searchParams.get('obs')
  const viewParam = searchParams.get('view')
  const view: CallsView = viewParam === 'langfuse' ? 'langfuse' : 'calls'
  const sectionParam = searchParams.get('section')
  const callsSection: CallsSection =
    viewParam === 'evaluations' || sectionParam === 'evaluations'
      ? 'evaluations'
      : sectionParam === 'insights'
        ? 'insights'
        : 'rows'
  const [selectedTraceId, setSelectedTraceId] = useState<string | null>(traceFromUrl)
  const [selectedObsCallId, setSelectedObsCallId] = useState<string | null>(obsFromUrl)
  const [selectedEvaluatorResultId, setSelectedEvaluatorResultId] = useState<string | null>(resultFromUrl)
  const [deleteObsCallId, setDeleteObsCallId] = useState<string | null>(null)
  const [deleteTraceId, setDeleteTraceId] = useState<string | null>(null)
  const [callsPage, setCallsPage] = useState(1)
  const [statusFilter, setStatusFilter] = useState<StatusFilter>('all')
  const [eventFilter, setEventFilter] = useState<EventFilter>('all')
  const [modalityFilter, setModalityFilter] = useState<ModalityFilter>('all')
  const [searchQuery, setSearchQuery] = useState('')
  const [langfuseImportOpen, setLangfuseImportOpen] = useState(false)
  const [autoEvalOpen, setAutoEvalOpen] = useState(false)
  const autoEvalQuery = useQuery({
    queryKey: ['observability-auto-evaluation'],
    queryFn: () => apiClient.getObservabilityAutoEvaluation(),
    enabled: Boolean(activeWorkspaceId),
  })
  const [windowEvalOpen, setWindowEvalOpen] = useState(false)
  const prevWorkspaceRef = useRef<string | null>(null)

  const apiStatus = statusFilter === 'all' ? undefined : statusFilter
  const hubSkip = (callsPage - 1) * PAGE_SIZE

  const {
    data: hubData,
    isLoading: loadingHub,
    isFetching: fetchingHub,
    isError: listError,
    error: listErrorDetail,
    refetch: refetchHub,
  } = useQuery({
    queryKey: callsHubQueryKey(
      activeWorkspaceId,
      callsPage,
      statusFilter,
      eventFilter,
      searchQuery.trim(),
      modalityFilter,
    ),
    queryFn: () =>
      apiClient.listCallsHub({
        skip: hubSkip,
        limit: PAGE_SIZE,
        status: apiStatus,
        search: searchQuery.trim() || undefined,
        event: eventFilter,
        modality: modalityFilter,
      }),
    enabled: Boolean(activeWorkspaceId),
    retry: false,
    staleTime: 0,
    refetchOnMount: 'always',
    refetchOnWindowFocus: false,
    refetchInterval: (query) => {
      const live = query.state.data?.summary?.obs_live ?? 0
      return live > 0 ? 3000 : false
    },
  })

  const deleteObsMutation = useMutation({
    mutationFn: (callShortId: string) => apiClient.deleteObservabilityCall(callShortId),
    onSuccess: (_data, callShortId) => {
      setDeleteObsCallId(null)
      setSelectedObsCallId((current) => (current === callShortId ? null : current))
      const next = new URLSearchParams(searchParams)
      if (next.get('obs') === callShortId) {
        next.delete('obs')
        setSearchParams(next, { replace: true })
      }
      void queryClient.invalidateQueries({ queryKey: ['calls-hub'] })
    },
  })

  const deleteTraceMutation = useMutation({
    mutationFn: (traceId: string) => apiClient.deleteSyntheticCallTrace(traceId),
    onSuccess: (_data, traceId) => {
      setDeleteTraceId(null)
      setSelectedTraceId((current) => (current === traceId ? null : current))
      const next = new URLSearchParams(searchParams)
      if (next.get('trace') === traceId) {
        next.delete('trace')
        setSearchParams(next, { replace: true })
      }
      void queryClient.invalidateQueries({ queryKey: ['calls-hub'] })
    },
  })

  const hubItems = itemsOf<CallsHubRow>(hubData)
  const hubSummary = hubData?.summary
  const hubTotal = hubData?.total ?? 0
  const hubPage = hubData?.page ?? callsPage
  const hubPageCount = hubData?.page_count ?? 1

  const hasWorkspaceCalls = (hubSummary?.total ?? 0) > 0

  const setView = (nextView: CallsView) => {
    const next = new URLSearchParams(searchParams)
    if (nextView === 'langfuse') next.set('view', 'langfuse')
    else next.delete('view')
    next.delete('section')
    setSearchParams(next, { replace: true })
  }

  const setCallsSection = (section: CallsSection) => {
    const next = new URLSearchParams(searchParams)
    next.delete('view')
    if (section === 'rows') next.delete('section')
    else next.set('section', section)
    setSearchParams(next, { replace: true })
  }

  const listErrorMessage =
    listError && listErrorDetail instanceof Error
      ? listErrorDetail.message
      : listError
        ? 'Could not load traces'
        : null

  const openTrace = (traceId: string) => {
    setSelectedTraceId(traceId)
    setSelectedObsCallId(null)
    setSelectedEvaluatorResultId(null)
    const next = new URLSearchParams(searchParams)
    next.set('trace', traceId)
    next.delete('result')
    next.delete('obs')
    setSearchParams(next, { replace: true })
  }

  const openObsCall = (callShortId: string) => {
    setSelectedObsCallId(callShortId)
    setSelectedTraceId(null)
    setSelectedEvaluatorResultId(null)
    const next = new URLSearchParams(searchParams)
    next.set('obs', callShortId)
    next.delete('trace')
    next.delete('result')
    setSearchParams(next, { replace: true })
  }

  const closeTrace = () => {
    setSelectedTraceId(null)
    const next = new URLSearchParams(searchParams)
    next.delete('trace')
    setSearchParams(next, { replace: true })
  }

  const closeObsCall = () => {
    setSelectedObsCallId(null)
    const next = new URLSearchParams(searchParams)
    next.delete('obs')
    setSearchParams(next, { replace: true })
  }

  const closeEvaluatorResult = () => {
    setSelectedEvaluatorResultId(null)
    const next = new URLSearchParams(searchParams)
    next.delete('result')
    setSearchParams(next, { replace: true })
  }

  const handleRefresh = () => {
    void refetchHub()
    void queryClient.invalidateQueries({ queryKey: ['calls-hub'] })
  }

  useEffect(() => {
    if (prevWorkspaceRef.current !== null && prevWorkspaceRef.current !== activeWorkspaceId) {
      setCallsPage(1)
      setSelectedTraceId(null)
      setSelectedObsCallId(null)
      setSelectedEvaluatorResultId(null)
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev)
          next.delete('trace')
          next.delete('result')
          next.delete('obs')
          return next
        },
        { replace: true },
      )
    }
    prevWorkspaceRef.current = activeWorkspaceId
  }, [activeWorkspaceId, setSearchParams])

  useEffect(() => {
    if (traceFromUrl) {
      setSelectedTraceId(traceFromUrl)
      setSelectedObsCallId(null)
      setSelectedEvaluatorResultId(null)
      return
    }
    if (obsFromUrl) {
      setSelectedObsCallId(obsFromUrl)
      setSelectedTraceId(null)
      setSelectedEvaluatorResultId(null)
      return
    }
    if (resultFromUrl) {
      setSelectedEvaluatorResultId(resultFromUrl)
      setSelectedTraceId(null)
      setSelectedObsCallId(null)
    }
  }, [resultFromUrl, traceFromUrl, obsFromUrl])

  useEffect(() => {
    setCallsPage(1)
  }, [statusFilter, eventFilter, modalityFilter, searchQuery, activeWorkspaceId])

  const isListLoading = loadingHub && hubItems.length === 0
  const isListRefreshing = fetchingHub && hubItems.length > 0

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-3xl font-bold text-gray-900">Calls</h1>
          <p className="mt-2 text-sm text-gray-600 max-w-2xl">
            {view === 'langfuse'
              ? 'Import historical traces from third-party platforms, then open an import for rows, evaluations, and insights.'
              : 'Production phone and WebRTC pipeline traces for this workspace. Open a row for transcript and metadata.'}
          </p>
        </div>
        <div className="flex gap-3">
          {view === 'langfuse' && (
            <Button
              variant="primary"
              onClick={() => setLangfuseImportOpen(true)}
            >
              Import data
            </Button>
          )}
          {view === 'calls' && (
            <>
              <Button variant="outline" onClick={() => setAutoEvalOpen(true)}>
                <span
                  className={`mr-2 inline-block h-2 w-2 rounded-full ${autoEvalQuery.data?.enabled ? 'bg-green-500' : 'bg-gray-300'}`}
                />
                Auto-Evaluate Live
              </Button>
              <Button variant="primary" onClick={() => setWindowEvalOpen(true)}>
                Evaluate Traces
              </Button>
              <Button
                variant="outline"
                onClick={handleRefresh}
                disabled={fetchingHub}
              >
                <RefreshCw className={`mr-2 h-4 w-4 ${fetchingHub ? 'animate-spin' : ''}`} />
                Refresh
              </Button>
            </>
          )}
        </div>
      </div>

      {!activeWorkspaceId && (
        <div className="bg-amber-50 border border-amber-200 rounded-lg px-6 py-8 text-center text-sm text-amber-900">
          Select a workspace to view calls.
        </div>
      )}

      {activeWorkspaceId && (
        <div className="space-y-1">
          <div className="overflow-visible rounded-lg border border-gray-200 bg-white px-6 shadow">
            <nav className="-mb-px flex gap-6" aria-label="Calls sources">
              <button
                type="button"
                onClick={() => setView('calls')}
                className={`inline-flex items-center gap-2 whitespace-nowrap border-b-2 px-1 py-2 text-sm font-medium transition ${view === 'calls'
                  ? 'border-primary-500 text-primary-600'
                  : 'border-transparent text-gray-500 hover:border-gray-300 hover:text-gray-700'
                  }`}
                aria-current={view === 'calls' ? 'page' : undefined}
              >
                <PhoneCall className="h-4 w-4" />
                Calls
              </button>
              <InfoTooltip
                title="Third-party imports"
                placement="bottom"
                align="start"
                widthClassName="w-72"
                trigger={
                  <button
                    type="button"
                    onClick={() => setView('langfuse')}
                    className={`inline-flex items-center gap-2 whitespace-nowrap border-b-2 px-1 py-2 text-sm font-medium transition ${view === 'langfuse'
                      ? 'border-primary-500 text-primary-600'
                      : 'border-transparent text-gray-500 hover:border-gray-300 hover:text-gray-700'
                      }`}
                    aria-current={view === 'langfuse' ? 'page' : undefined}
                  >
                    <Blocks className="h-4 w-4" />
                    3P imports
                  </button>
                }
              >
                Import historical traces from external platforms, then review rows, evaluations, and insights.
              </InfoTooltip>
            </nav>
          </div>

          {view === 'langfuse' && (
            <div className="overflow-hidden rounded-lg border border-gray-200 bg-white shadow">
              <div className="border-b border-gray-200 px-6">
                <nav className="-mb-px flex gap-6" aria-label="Third-party import providers">
                  {THIRD_PARTY_PROVIDERS.map((provider) => (
                    <button
                      key={provider.id}
                      type="button"
                      className="inline-flex items-center gap-2 whitespace-nowrap border-b-2 border-primary-500 px-1 py-2 text-sm font-medium text-primary-600"
                      aria-current="page"
                    >
                      {provider.id === 'langfuse' ? (
                        <LangfuseMark className="h-4 w-4" withLabel label={provider.label} />
                      ) : (
                        provider.label
                      )}
                    </button>
                  ))}
                </nav>
              </div>
              <LangfuseCallsPanel
                importOpen={langfuseImportOpen}
                onImportOpenChange={setLangfuseImportOpen}
              />
            </div>
          )}

          {view === 'calls' && (
            <>
              <div className="overflow-visible rounded-lg border border-gray-200 bg-white px-6 shadow">
                <nav className="-mb-px flex gap-6" aria-label="Live trace sections">
                  <button
                    type="button"
                    onClick={() => setCallsSection('rows')}
                    className={`whitespace-nowrap border-b-2 px-1 py-2 text-sm font-medium transition ${callsSection === 'rows'
                      ? 'border-primary-500 text-primary-600'
                      : 'border-transparent text-gray-500 hover:border-gray-300 hover:text-gray-700'
                      }`}
                  >
                    Rows
                    <span className="ml-2 inline-flex items-center justify-center rounded-full bg-gray-100 px-2 py-0.5 text-xs font-medium text-gray-700">
                      {hubTotal}
                    </span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setCallsSection('evaluations')}
                    className={`whitespace-nowrap border-b-2 px-1 py-2 text-sm font-medium transition ${callsSection === 'evaluations'
                      ? 'border-primary-500 text-primary-600'
                      : 'border-transparent text-gray-500 hover:border-gray-300 hover:text-gray-700'
                      }`}
                  >
                    Evaluations
                  </button>
                  <button
                    type="button"
                    onClick={() => setCallsSection('insights')}
                    className={`whitespace-nowrap border-b-2 px-1 py-2 text-sm font-medium transition ${callsSection === 'insights'
                      ? 'border-primary-500 text-primary-600'
                      : 'border-transparent text-gray-500 hover:border-gray-300 hover:text-gray-700'
                      }`}
                  >
                    <BarChart3 className="mr-1 -mt-0.5 inline h-3.5 w-3.5" />
                    Insights
                  </button>
                </nav>
              </div>
              <div className="overflow-hidden rounded-lg border border-gray-200 bg-white shadow">
                {callsSection === 'evaluations' && <ObservabilityEvaluationsPanel />}
                {callsSection === 'insights' && <ObservabilityInsightsPanel />}
                {callsSection === 'rows' && (
                  <div>
                    <div className="flex flex-col gap-4 border-b border-gray-200 px-6 py-4 lg:flex-row lg:items-center lg:justify-between">
                      <div className="flex flex-wrap items-center gap-4">
                        <div className="flex items-center gap-2">
                          <label htmlFor="calls-status-filter" className="text-sm text-gray-600">
                            Status
                          </label>
                          <select
                            id="calls-status-filter"
                            value={statusFilter}
                            onChange={(e) => {
                              setStatusFilter(e.target.value as StatusFilter)
                              setCallsPage(1)
                            }}
                            className="rounded-md border border-gray-300 px-3 py-1.5 text-sm focus:border-primary-500 focus:ring-2 focus:ring-primary-500"
                          >
                            <option value="all">Any status</option>
                            <option value="open">Open</option>
                            <option value="closed">Closed</option>
                          </select>
                        </div>
                        <div className="flex items-center gap-2">
                          <label htmlFor="calls-type-filter" className="text-sm text-gray-600">
                            Type
                          </label>
                          <select
                            id="calls-type-filter"
                            value={modalityFilter}
                            onChange={(e) => {
                              setModalityFilter(e.target.value as ModalityFilter)
                              setCallsPage(1)
                            }}
                            className="rounded-md border border-gray-300 px-3 py-1.5 text-sm focus:border-primary-500 focus:ring-2 focus:ring-primary-500"
                          >
                            <option value="all">All types</option>
                            <option value="voice">Voice</option>
                            <option value="chat">Chat</option>
                          </select>
                        </div>
                        <div className="flex items-center gap-2">
                          <label htmlFor="calls-event-filter" className="text-sm text-gray-600">
                            Event
                          </label>
                          <select
                            id="calls-event-filter"
                            value={eventFilter}
                            onChange={(e) => setEventFilter(e.target.value as EventFilter)}
                            className="rounded-md border border-gray-300 px-3 py-1.5 text-sm focus:border-primary-500 focus:ring-2 focus:ring-primary-500"
                          >
                            <option value="all">All events</option>
                            <option value="call_ended">Ended</option>
                            <option value="call_started">Started</option>
                            <option value="other">Other</option>
                          </select>
                        </div>
                      </div>
                      <div className="flex items-center gap-3">
                        <input
                          type="search"
                          placeholder="Search call ID…"
                          value={searchQuery}
                          onChange={(e) => setSearchQuery(e.target.value)}
                          className="w-40 rounded-lg border border-gray-300 px-3 py-1.5 text-sm focus:border-primary-500 focus:ring-primary-500 sm:w-48"
                        />
                      </div>
                    </div>

                    {isListLoading && (
                      <div className="p-12 text-center">
                        <Loader className="w-6 h-6 text-primary-500 animate-spin mx-auto mb-3" />
                        <p className="text-sm text-gray-500">Loading calls…</p>
                      </div>
                    )}

                    {isListRefreshing && !isListLoading && (
                      <div className="flex items-center justify-center gap-2 border-b border-gray-100 bg-gray-50/80 px-4 py-2 text-xs text-gray-500">
                        <Loader className="h-3.5 w-3.5 animate-spin text-primary-500" />
                        Refreshing calls…
                      </div>
                    )}

                    {listErrorMessage && (
                      <div className="border-b border-red-100 bg-red-50 p-4 text-sm text-red-800">
                        Could not load calls: {listErrorMessage}
                      </div>
                    )}

                    {!isListLoading && !hasWorkspaceCalls && !listError && (
                      <div className="p-12 text-center text-sm text-gray-600">
                        <p className="mb-1 font-medium text-gray-900">No calls yet</p>
                        <p>Connect a voice agent with pipeline tracing or a production webhook to see calls here.</p>
                      </div>
                    )}

                    {!isListLoading && hubItems.length > 0 && (
                      <div className="overflow-x-auto">
                        <table className="min-w-full divide-y divide-gray-200">
                          <thead className="bg-gray-50">
                            <tr>
                              <th className="px-6 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                                Call ID
                              </th>
                              <th className="px-6 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                                Source
                              </th>
                              <th className="px-6 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                                Status
                              </th>
                              <th className="px-6 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                                Platform
                              </th>
                              <th className="px-6 py-3 text-left text-xs font-medium uppercase tracking-wider text-gray-500">
                                Summary
                              </th>
                              <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                                Started
                              </th>
                              <th className="px-6 py-3 text-right text-xs font-medium text-gray-500 uppercase tracking-wider">
                                Actions
                              </th>
                            </tr>
                          </thead>
                          <tbody className="bg-white divide-y divide-gray-200">
                            {hubItems.map((row) => {
                              if (row.kind === 'obs' && row.obs) {
                                const call = row.obs
                                return (
                                  <tr
                                    key={`obs-${call.id}`}
                                    className={`transition-colors cursor-pointer ${selectedObsCallId === call.call_short_id
                                      ? 'bg-primary-50/60 hover:bg-primary-50/80'
                                      : 'hover:bg-gray-50'
                                      }`}
                                    onClick={() => openObsCall(call.call_short_id)}
                                  >
                                    <td className="px-6 py-4 whitespace-nowrap">
                                      <span className="font-mono font-semibold text-primary-600">
                                        #{call.call_short_id}
                                      </span>
                                    </td>
                                    <td className="px-6 py-4 whitespace-nowrap">
                                      <CallSourceBadge source="telephony" />
                                    </td>
                                    <td className="px-6 py-4 whitespace-nowrap">
                                      <EventBadge event={call.call_event ?? undefined} />
                                    </td>
                                    <td className="px-6 py-4 whitespace-nowrap">
                                      <PlatformBadge platform={call.provider_platform ?? undefined} />
                                    </td>
                                    <td className="px-6 py-4 whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                                      <CallAgentLink agent={call.agent} />
                                    </td>
                                    <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                                      <span title={call.created_at ? formatWhen(call.created_at) : undefined}>
                                        {call.created_at ? formatRelative(call.created_at) : '—'}
                                      </span>
                                    </td>
                                    <td
                                      className="px-6 py-4 whitespace-nowrap text-right"
                                      onClick={(e) => e.stopPropagation()}
                                    >
                                      <div className="flex items-center justify-end gap-1">
                                        <button
                                          type="button"
                                          onClick={() => setDeleteObsCallId(call.call_short_id)}
                                          className="rounded-lg p-1.5 text-gray-400 hover:bg-rose-50 hover:text-rose-600"
                                          aria-label="Delete call"
                                        >
                                          <Trash2 className="h-4 w-4" />
                                        </button>
                                      </div>
                                    </td>
                                  </tr>
                                )
                              }

                              const trace = row.trace as SyntheticTraceRow | undefined
                              if (!trace?.id) return null
                              return (
                                <tr
                                  key={`trace-${trace.id}`}
                                  className={`transition-colors cursor-pointer ${selectedTraceId === trace.id
                                    ? 'bg-primary-50/60 hover:bg-primary-50/80'
                                    : 'hover:bg-gray-50'
                                    }`}
                                  onClick={() => openTrace(trace.id)}
                                >
                                  <td className="px-6 py-4 whitespace-nowrap">
                                    <span className="font-mono font-semibold text-primary-600">
                                      #{trace.call_short_id || trace.id.slice(0, 8)}
                                    </span>
                                  </td>
                                  <td className="px-6 py-4 whitespace-nowrap">
                                    <CallSourceBadge source="otlp" />
                                  </td>
                                  <td className="px-6 py-4 whitespace-nowrap">
                                    <StatusLabel status={trace.status} />
                                  </td>
                                  <td className="px-6 py-4 whitespace-nowrap">
                                    <TraceListPlatformCell
                                      sessionModality={trace.session_modality}
                                      transport={trace.transport}
                                    />
                                  </td>
                                  <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-700 tabular-nums">
                                    {trace.status === 'open' &&
                                      trace.turn_count < 1 &&
                                      (trace.derive_pending || (trace.span_count ?? 0) > 0)
                                      ? 'Processing spans…'
                                      : `${trace.turn_count} turns`}
                                  </td>
                                  <td className="px-6 py-4 whitespace-nowrap text-sm text-gray-500">
                                    <span title={formatWhen(trace.started_at)}>
                                      {formatRelative(trace.started_at)}
                                    </span>
                                  </td>
                                  <td
                                    className="px-6 py-4 whitespace-nowrap text-right"
                                    onClick={(e) => e.stopPropagation()}
                                  >
                                    <div className="flex items-center justify-end gap-1">
                                      <button
                                        type="button"
                                        onClick={() => setDeleteTraceId(trace.id)}
                                        className="rounded-lg p-1.5 text-gray-400 hover:bg-rose-50 hover:text-rose-600"
                                        aria-label="Delete call trace"
                                      >
                                        <Trash2 className="h-4 w-4" />
                                      </button>
                                    </div>
                                  </td>
                                </tr>
                              )
                            })}
                          </tbody>
                        </table>
                      </div>
                    )}

                    {hubTotal > 0 && (
                      <TableListPagination
                        page={hubPage}
                        pageCount={hubPageCount}
                        total={hubTotal}
                        pageSize={PAGE_SIZE}
                        onPrev={() => setCallsPage((p) => Math.max(1, p - 1))}
                        onNext={() => setCallsPage((p) => Math.min(hubPageCount, p + 1))}
                      />
                    )}

                    {!isListLoading && hasWorkspaceCalls && hubTotal === 0 && (
                      <div className="p-12 text-center text-sm text-gray-500">
                        No rows match your filters.{' '}
                        <button
                          type="button"
                          onClick={() => {
                            setSearchQuery('')
                            setStatusFilter('all')
                            setEventFilter('all')
                            setModalityFilter('all')
                          }}
                          className="text-primary-600 font-medium"
                        >
                          Clear filters
                        </button>
                      </div>
                    )}
                  </div>
                )}

                <ConfirmModal
                  title="Delete call"
                  description="Permanently removes this webhook call record from observability."
                  isOpen={Boolean(deleteObsCallId)}
                  isLoading={deleteObsMutation.isPending}
                  onCancel={() => setDeleteObsCallId(null)}
                  onConfirm={() => deleteObsCallId && deleteObsMutation.mutate(deleteObsCallId)}
                />

                <ConfirmModal
                  title="Delete call trace"
                  description="Permanently removes this pipeline trace and its timing data from observability."
                  isOpen={Boolean(deleteTraceId)}
                  isLoading={deleteTraceMutation.isPending}
                  onCancel={() => setDeleteTraceId(null)}
                  onConfirm={() => deleteTraceId && deleteTraceMutation.mutate(deleteTraceId)}
                />
              </div>
            </>
          )}
        </div>
      )}

      <LiveAutoEvalModal open={autoEvalOpen} onClose={() => setAutoEvalOpen(false)} />
      <RunTraceEvaluationModal
        open={windowEvalOpen}
        onClose={() => setWindowEvalOpen(false)}
        mode="observability_window"
        onStarted={() => {
          void queryClient.invalidateQueries({ queryKey: ['observability-trace-evaluations'] })
          setCallsSection('evaluations')
        }}
      />

      <TraceDetailDrawer
        traceId={selectedTraceId}
        observabilityCallShortId={selectedObsCallId}
        evaluatorResultId={selectedEvaluatorResultId}
        open={Boolean(selectedTraceId || selectedObsCallId || selectedEvaluatorResultId)}
        hideEvaluation
        onClose={() => {
          if (selectedTraceId) closeTrace()
          if (selectedObsCallId) closeObsCall()
          if (selectedEvaluatorResultId) closeEvaluatorResult()
        }}
      />
    </div>
  )
}

function ObservabilityEvaluationsPanel() {
  const queryClient = useQueryClient()
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(50)
  const query = useQuery({
    queryKey: ['observability-trace-evaluations', page, pageSize],
    queryFn: () =>
      apiClient.listTraceEvaluationRuns({
        source_type: 'observability',
        skip: (page - 1) * pageSize,
        limit: pageSize,
      }),
    refetchInterval: 5000,
  })
  const total = query.data?.total || 0
  const pageCount = Math.max(1, Math.ceil(total / pageSize))
  const cancelMutation = useMutation({
    mutationFn: (runId: string) => apiClient.cancelTraceEvaluationRun(runId),
    onSuccess: () => void queryClient.invalidateQueries({ queryKey: ['observability-trace-evaluations'] }),
  })
  return (
    <div>
      <div className="border-b border-gray-200 px-6 py-4">
        <h2 className="text-lg font-semibold text-gray-900">Evaluations</h2>
        <p className="mt-0.5 text-xs text-gray-500">
          Click a run to view progress, selected metrics, and scores. Use Evaluate Traces to start a new run.
        </p>
      </div>
      <TraceEvaluationRunsTable
        runs={query.data?.items || []}
        detailPath={(run) => `/observability/calls/evaluations/${run.id}`}
        onCancel={(runId) => cancelMutation.mutate(runId)}
        cancellingRunId={cancelMutation.isPending ? cancelMutation.variables : null}
      />
      <TableListPagination
        page={page}
        pageCount={pageCount}
        total={total}
        pageSize={pageSize}
        pageSizeOptions={[50, 100, 200]}
        onPageSizeChange={(next) => {
          setPageSize(next)
          setPage(1)
        }}
        onPrev={() => setPage((current) => Math.max(1, current - 1))}
        onNext={() => setPage((current) => Math.min(pageCount, current + 1))}
      />
    </div>
  )
}

function ObservabilityInsightsPanel() {
  const query = useQuery({
    queryKey: ['observability-trace-insights'],
    queryFn: () => apiClient.getTraceEvaluationSourceInsights({ source_type: 'observability' }),
  })
  return (
    <TraceSourceInsightsDashboard
      loading={query.isLoading}
      data={query.data}
      description="Cross-run signals for live calls. Trend lines show each metric across every evaluation."
    />
  )
}
