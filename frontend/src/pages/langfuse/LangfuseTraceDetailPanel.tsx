import { useEffect, useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import {
  Activity,
  ArrowLeft,
  DollarSign,
  Info,
  Layers,
  Loader,
  MessageSquare,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react'
import { apiClient } from '../../lib/api'
import { getApiErrorMessage } from '../../lib/apiErrors'
import Button from '../../components/Button'
import ConfirmModal from '../../components/ConfirmModal'
import StatusBadge from '../../components/shared/StatusBadge'
import { AuditMetaChip } from '../../components/callImports/AuditMetaChips'
import { useToast } from '../../hooks/useToast'
import LangfuseCostTab from './LangfuseCostTab'
import LangfuseGraphsTab from './LangfuseGraphsTab'
import LangfuseMetadataTab from './LangfuseMetadataTab'
import LangfuseSpansTab from './LangfuseSpansTab'
import LangfuseTranscriptTab from './LangfuseTranscriptTab'
import {
  formatDuration,
  formatLangfuseCost,
  formatWhen,
  resolveTraceCost,
  type LangfuseSpan,
  type LangfuseTraceDetail as TraceDetail,
} from './langfuseUi'
import TraceEvaluationScores from '../traceEvaluations/TraceEvaluationScores'
import TraceEvaluationConfigForm from '../traceEvaluations/TraceEvaluationConfigForm'
import { emptyEvalConfig, isEvalJudgeComplete, type TraceEvalConfig } from '../traceEvaluations/traceEvalUi'

type DetailTab = 'trace' | 'cost' | 'transcript' | 'evaluation' | 'spans' | 'metadata'

const TABS: Array<{ id: DetailTab; label: string; icon: typeof MessageSquare }> = [
  { id: 'trace', label: 'Trace', icon: Activity },
  { id: 'cost', label: 'Cost', icon: DollarSign },
  { id: 'transcript', label: 'Transcript', icon: MessageSquare },
  { id: 'evaluation', label: 'Evaluation', icon: Sparkles },
  { id: 'spans', label: 'Spans', icon: Layers },
  { id: 'metadata', label: 'Metadata', icon: Info },
]

export default function LangfuseTraceDetailPanel({
  traceId,
  onClose,
  variant = 'page',
  showEvaluation = true,
}: {
  traceId: string
  onClose?: () => void
  variant?: 'page' | 'drawer'
  showEvaluation?: boolean
}) {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { showToast, ToastContainer } = useToast()
  const [confirmDelete, setConfirmDelete] = useState(false)
  const [tab, setTab] = useState<DetailTab>('trace')
  const [evalOpen, setEvalOpen] = useState(false)
  const [evalConfig, setEvalConfig] = useState<TraceEvalConfig>({ ...emptyEvalConfig(), enabled: true })
  const evaluateMutation = useMutation({
    mutationFn: () =>
      apiClient.evaluateObservabilityTrace(traceId, {
        ...evalConfig,
        trace_source: 'langfuse',
      }),
    onSuccess: () => {
      setEvalOpen(false)
      void queryClient.invalidateQueries({ queryKey: ['langfuse-trace', traceId] })
    },
  })
  const [selectedSpan, setSelectedSpan] = useState<LangfuseSpan | null>(null)
  const query = useQuery({
    queryKey: ['langfuse-trace', traceId],
    queryFn: () => apiClient.getLangfuseTrace(traceId),
    enabled: Boolean(traceId),
    staleTime: 30_000,
  })

  const trace = query.data as TraceDetail | undefined
  const spans = trace?.spans || []
  const cost = useMemo(() => resolveTraceCost(trace), [trace])
  const transcript = trace?.transcript || []

  useEffect(() => {
    setTab('trace')
    setSelectedSpan(null)
  }, [traceId])

  const deleteMutation = useMutation({
    mutationFn: () => apiClient.deleteLangfuseTrace(traceId),
    onSuccess: () => {
      showToast('Trace deleted')
      void queryClient.invalidateQueries({ queryKey: ['langfuse-import-traces'] })
      void queryClient.invalidateQueries({ queryKey: ['langfuse-imports'] })
      if (onClose) {
        onClose()
        return
      }
      navigate(
        trace?.import_job_id
          ? `/observability/calls/langfuse/imports/${trace.import_job_id}`
          : '/observability/calls?view=langfuse',
      )
    },
    onError: (error) => {
      showToast(getApiErrorMessage(error, 'Failed to delete trace.'), 'error')
    },
  })

  const headerMeta = (
    <div className="mt-2 flex min-w-0 max-w-full flex-wrap items-baseline gap-x-3 gap-y-1 text-sm text-gray-600">
      {trace?.status && <StatusBadge status={trace.status} />}
      <AuditMetaChip label="Environment" value={trace?.environment} />
      <AuditMetaChip label="Duration" value={formatDuration(trace?.duration_ms)} />
      <AuditMetaChip label="Started" value={formatWhen(trace?.started_at)} />
      <AuditMetaChip label="Observations" value={String(trace?.span_count || spans.length || 0)} />
      <AuditMetaChip label="Models" value={trace?.models?.length ? trace.models.join(', ') : undefined} />
      <AuditMetaChip label="Cost" value={cost.total != null ? formatLangfuseCost(cost.total) : undefined} />
    </div>
  )

  const tabBar = (
    <div className="flex flex-nowrap gap-0.5 overflow-x-auto border-b border-gray-200 bg-white px-1 [-ms-overflow-style:none] [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
      {TABS.filter((item) => showEvaluation || item.id !== 'evaluation').map(({ id, label, icon: Icon }) => (
        <button
          key={id}
          type="button"
          onClick={() => setTab(id)}
          className={`inline-flex shrink-0 items-center gap-1.5 border-b-2 px-2.5 py-1.5 text-sm font-medium transition-colors ${tab === id
            ? 'border-primary-500 text-primary-800'
            : 'border-transparent text-gray-500 hover:border-gray-300 hover:text-gray-700'
            }`}
        >
          <Icon className="h-4 w-4" />
          {label}
        </button>
      ))}
    </div>
  )

  return (
    <div className={variant === 'drawer' ? 'flex h-full min-h-0 flex-col bg-gray-50' : 'space-y-6'}>
      <ToastContainer />
      <div
        className={
          variant === 'drawer'
            ? 'flex items-start justify-between gap-3 border-b border-gray-200 bg-white px-5 py-4'
            : 'flex items-center justify-between'
        }
      >
        {variant === 'page' ? (
          <Link
            to={
              trace?.import_job_id
                ? `/observability/calls/langfuse/imports/${trace.import_job_id}`
                : '/observability/calls?view=langfuse'
            }
            className="inline-flex items-center gap-1 text-sm text-primary-600 hover:text-primary-700"
          >
            <ArrowLeft className="h-4 w-4" />
            {trace?.import_job_id ? 'Back to import' : 'Back to Langfuse imports'}
          </Link>
        ) : (
          <div className="min-w-0">
            <h1 className="truncate text-lg font-semibold text-gray-900">
              {trace?.name || trace?.external_trace_id || 'Langfuse trace'}
            </h1>
            {headerMeta}
          </div>
        )}
        <div className="flex items-center gap-2">
          <Button
            variant="ghost"
            size="sm"
            leftIcon={<Trash2 className="h-4 w-4" />}
            onClick={() => setConfirmDelete(true)}
            className="text-red-600 hover:bg-red-50 hover:text-red-700"
          >
            Delete trace
          </Button>
          {variant === 'drawer' && onClose && (
            <button
              type="button"
              aria-label="Close"
              className="rounded-lg p-1.5 text-gray-400 hover:bg-gray-100 hover:text-gray-700"
              onClick={onClose}
            >
              <X className="h-5 w-5" />
            </button>
          )}
        </div>
      </div>

      {variant === 'page' && (
        <div className="rounded-lg bg-white p-6 shadow">
          <div className="min-w-0">
            <h1 className="truncate text-2xl font-bold text-gray-900">
              {trace?.name || trace?.external_trace_id || 'Langfuse trace'}
            </h1>
            {headerMeta}
          </div>
        </div>
      )}

      <div className={variant === 'drawer' ? 'shrink-0 bg-gray-50 px-5 pt-3' : ''}>{tabBar}</div>

      <div className={variant === 'drawer' ? 'min-h-0 flex-1 overflow-auto p-4' : ''}>
        {query.isLoading && (
          <div className="rounded-lg border border-gray-200 bg-white p-12 text-center text-sm text-gray-500 shadow">
            <Loader className="mx-auto mb-2 h-5 w-5 animate-spin text-primary-500" />
            Loading trace…
          </div>
        )}

        {!query.isLoading && !trace && (
          <div className="rounded-lg border border-gray-200 bg-white p-12 text-center text-sm text-gray-500 shadow">
            Trace not found.
          </div>
        )}

        {!query.isLoading && trace && tab === 'trace' && <LangfuseGraphsTab trace={trace} spans={spans} />}
        {!query.isLoading && trace && tab === 'cost' && (
          <LangfuseCostTab cost={cost} durationMs={trace.duration_ms} />
        )}
        {!query.isLoading && trace && tab === 'transcript' && (
          <LangfuseTranscriptTab turns={transcript} onOpenSpans={() => setTab('spans')} />
        )}
        {!query.isLoading && trace && tab === 'evaluation' && (
          <div className="space-y-4 rounded-lg border border-gray-200 bg-white p-4 shadow">
            <TraceEvaluationScores
              summary={(trace as { latest_evaluation?: any }).latest_evaluation}
              onReevaluate={() => setEvalOpen(true)}
            />
            {evalOpen && (
              <div className="rounded-lg border border-gray-200 p-4">
                <TraceEvaluationConfigForm value={evalConfig} onChange={setEvalConfig} showBatch={false} />
                <div className="mt-3 flex justify-end">
                  <Button
                    variant="primary"
                    disabled={
                      !(evalConfig.selected_metric_ids || []).length ||
                      !isEvalJudgeComplete(evalConfig) ||
                      evaluateMutation.isPending
                    }
                    isLoading={evaluateMutation.isPending}
                    onClick={() => evaluateMutation.mutate()}
                  >
                    Evaluate
                  </Button>
                </div>
              </div>
            )}
          </div>
        )}
        {!query.isLoading && trace && tab === 'spans' && (
          <LangfuseSpansTab traceId={traceId} spans={spans} onSelectedChange={setSelectedSpan} />
        )}
        {!query.isLoading && trace && tab === 'metadata' && (
          <LangfuseMetadataTab trace={trace} selected={selectedSpan} spans={spans} />
        )}
      </div>

      <ConfirmModal
        isOpen={confirmDelete}
        title="Delete imported trace?"
        description="This permanently removes the imported Langfuse trace and its observations from this workspace. The original Langfuse project is unchanged."
        confirmLabel="Delete"
        confirmPhrase="confirm"
        variant="danger"
        isLoading={deleteMutation.isPending}
        onCancel={() => {
          if (!deleteMutation.isPending) setConfirmDelete(false)
        }}
        onConfirm={() => deleteMutation.mutate()}
      />
    </div>
  )
}
