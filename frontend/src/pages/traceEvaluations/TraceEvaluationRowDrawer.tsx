import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { X } from 'lucide-react'
import { apiClient } from '../../lib/api'
import StatusBadge from '../../components/shared/StatusBadge'
import LangfuseTranscriptTab from '../langfuse/LangfuseTranscriptTab'
import { formatDuration, formatWhen } from '../langfuse/langfuseUi'
import TraceEvaluationScores from './TraceEvaluationScores'

type PanelTab = 'transcript' | 'scores' | 'metadata'

function MetaField({ label, value }: { label: string; value: unknown }) {
  return (
    <div className="rounded-md border border-gray-100 bg-gray-50 px-3 py-2">
      <div className="text-[11px] font-medium uppercase tracking-wide text-gray-500">{label}</div>
      <div className="mt-1 break-words text-sm text-gray-900">{value ? String(value) : '—'}</div>
    </div>
  )
}

function importRowHref(row: Record<string, any>, jobId?: string | null): string | null {
  if (row.trace_source === 'langfuse' && (jobId || row.import_job_id)) {
    return `/observability/calls/langfuse/imports/${jobId || row.import_job_id}?trace=${row.trace_id}`
  }
  if (row.trace_source === 'otlp_trace' && row.trace_id) {
    return `/observability/calls?trace=${row.trace_id}`
  }
  if (row.trace_source === 'webhook_call' && row.external_ref) {
    return `/observability/calls?obs=${row.external_ref}`
  }
  return null
}

export default function TraceEvaluationRowDrawer({
  row,
  runId,
  jobId,
  onClose,
}: {
  row: Record<string, any>
  runId?: string | null
  jobId?: string | null
  onClose: () => void
}) {
  const [tab, setTab] = useState<PanelTab>('transcript')
  const detailQuery = useQuery({
    queryKey: ['trace-evaluation-row', runId, row.id],
    queryFn: () => apiClient.getTraceEvaluationRow(runId || '', row.id),
    enabled: Boolean(runId && row.id),
  })
  const detail = {
    ...(detailQuery.data || {}),
    ...row,
    transcript: detailQuery.data?.transcript || row.transcript || [],
    metadata: detailQuery.data?.metadata || row.metadata || {},
  }
  const transcript = (detail.transcript || []) as Array<{
    role: string
    text: string
    offset_ms?: number | null
    span_id?: string | null
    tool_name?: string | null
  }>
  const metadata = (detail.metadata || {}) as Record<string, unknown>
  const sourceHref = importRowHref(detail, jobId)

  useEffect(() => {
    setTab('transcript')
  }, [row.id])

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [onClose])

  return (
    <aside
      className="flex h-full min-h-0 w-full flex-col overflow-hidden rounded-lg border border-gray-200 bg-white shadow-sm lg:w-[32rem]"
      aria-label="Evaluation row details"
      role="complementary"
    >
      <div className="flex items-start justify-between gap-3 border-b border-gray-200 px-4 py-3">
        <div className="min-w-0">
          <p className="text-xs uppercase tracking-wider text-gray-500">Evaluation row</p>
          <h2 className="truncate text-base font-semibold text-gray-900" title={detail.name || detail.external_ref || detail.trace_id}>
            {detail.name || detail.external_ref || detail.trace_id}
          </h2>
          <div className="mt-1.5 flex flex-wrap items-center gap-2">
            {detail.status ? <StatusBadge status={detail.status} size="sm" /> : null}
            {detail.external_ref ? (
              <span className="truncate font-mono text-xs text-gray-500" title={detail.external_ref}>
                {detail.external_ref}
              </span>
            ) : null}
          </div>
          {sourceHref ? (
            <Link to={sourceHref} className="mt-2 inline-block text-xs font-medium text-primary-700 hover:text-primary-900">
              View imported trace
            </Link>
          ) : null}
        </div>
        <button
          type="button"
          aria-label="Close"
          className="rounded-md p-1.5 text-gray-400 hover:bg-gray-100 hover:text-gray-700"
          onClick={onClose}
        >
          <X className="h-5 w-5" />
        </button>
      </div>
      <div className="flex gap-4 border-b border-gray-200 px-4">
        {(
          [
            ['transcript', 'Transcript'],
            ['scores', 'Scores'],
            ['metadata', 'Metadata'],
          ] as Array<[PanelTab, string]>
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            className={`border-b-2 py-2 text-sm font-medium ${tab === id ? 'border-primary-500 text-primary-600' : 'border-transparent text-gray-500 hover:text-gray-700'
              }`}
            onClick={() => setTab(id)}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="min-h-0 flex-1 overflow-auto p-4">
        {detail.error_message ? (
          <div className="mb-4 rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-800">{detail.error_message}</div>
        ) : null}
        {tab === 'transcript' && (
          detailQuery.isLoading ? (
            <p className="text-sm text-gray-500">Loading transcript…</p>
          ) : (
            <LangfuseTranscriptTab turns={transcript} />
          )
        )}
        {tab === 'scores' && (
          <TraceEvaluationScores
            summary={{
              status: detail.status,
              metric_scores: detail.metric_scores,
              error_message: detail.error_message,
            }}
          />
        )}
        {tab === 'metadata' && (
          <div className="grid gap-3">
            <MetaField label="Trace ID" value={metadata.external_ref || metadata.trace_id || detail.trace_id} />
            <MetaField label="Environment" value={metadata.environment || detail.environment} />
            <MetaField label="Trace status" value={metadata.trace_status || detail.trace_status} />
            <MetaField label="Modality" value={metadata.modality || detail.modality} />
            <MetaField label="Started" value={formatWhen((metadata.started_at as string) || detail.trace_started_at)} />
            <MetaField label="Duration" value={formatDuration((metadata.duration_ms as number) || detail.duration_ms)} />
            <MetaField label="Observations" value={metadata.span_count ?? detail.span_count} />
            <MetaField label="Turns" value={metadata.turn_count ?? transcript.length} />
            {metadata.session_id ? <MetaField label="Session" value={metadata.session_id} /> : null}
            {metadata.user_id ? <MetaField label="User" value={metadata.user_id} /> : null}
            {metadata.transport ? <MetaField label="Transport" value={metadata.transport} /> : null}
          </div>
        )}
      </div>
    </aside>
  )
}
