import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { X } from 'lucide-react'
import { apiClient } from '../../lib/api'
import { getApiErrorMessage } from '../../lib/apiErrors'
import Button from '../../components/Button'
import { toDatetimeLocalValue } from '../langfuse/PlatformImportWindowPicker'
import TraceEvaluationConfigForm from './TraceEvaluationConfigForm'
import TraceEvalWindowPicker from './TraceEvalWindowPicker'
import { emptyEvalConfig, isTraceEvalReady, suggestedCallsEvaluationName, type TraceEvalConfig } from './traceEvalUi'
import { batchInferenceBlockReason } from './batchInferenceEligibility'

export default function RunTraceEvaluationModal({
  open,
  onClose,
  onStarted,
  mode,
  langfuseImportJobId,
  includeIo = true,
}: {
  open: boolean
  onClose: () => void
  onStarted?: (run: { id: string }) => void
  mode: 'langfuse_import' | 'observability_window'
  langfuseImportJobId?: string
  includeIo?: boolean
}) {
  const [config, setConfig] = useState<TraceEvalConfig>(emptyEvalConfig())
  const [windowStart, setWindowStart] = useState('')
  const [windowEnd, setWindowEnd] = useState('')
  const [windowPreset, setWindowPreset] = useState('7d')
  const [modality, setModality] = useState<'all' | 'voice' | 'chat'>('all')
  const [includeWebhook, setIncludeWebhook] = useState(true)
  const [nameTouched, setNameTouched] = useState(false)

  useEffect(() => {
    if (!open) return
    const end = new Date()
    const start = new Date(end)
    start.setDate(start.getDate() - 7)
    const nextStart = toDatetimeLocalValue(start)
    const nextEnd = toDatetimeLocalValue(end)
    setWindowStart(nextStart)
    setWindowEnd(nextEnd)
    setWindowPreset('7d')
    setModality('all')
    setIncludeWebhook(true)
    setNameTouched(false)
    setConfig({
      ...emptyEvalConfig(),
      enabled: true,
      name:
        mode === 'langfuse_import'
          ? 'Langfuse evaluation'
          : suggestedCallsEvaluationName(nextStart, nextEnd),
    })
  }, [open, mode])

  useEffect(() => {
    if (!open || mode !== 'observability_window' || nameTouched || !windowStart || !windowEnd) return
    setConfig((current) => ({
      ...current,
      name: suggestedCallsEvaluationName(windowStart, windowEnd),
    }))
  }, [open, mode, nameTouched, windowStart, windowEnd])

  const previewQuery = useQuery({
    queryKey: ['trace-eval-preview', windowStart, windowEnd, modality, includeWebhook],
    queryFn: () =>
      apiClient.previewTraceEvaluationWindow({
        window_start: windowStart ? new Date(windowStart).toISOString() : undefined,
        window_end: windowEnd ? new Date(windowEnd).toISOString() : undefined,
        modality,
        include_webhook_calls: includeWebhook,
      }),
    enabled: open && mode === 'observability_window' && Boolean(windowStart && windowEnd),
  })

  const startMutation = useMutation({
    mutationFn: () =>
      apiClient.createTraceEvaluationRun({
        source_type: mode,
        langfuse_import_job_id: langfuseImportJobId,
        window_start: mode === 'observability_window' && windowStart ? new Date(windowStart).toISOString() : undefined,
        window_end: mode === 'observability_window' && windowEnd ? new Date(windowEnd).toISOString() : undefined,
        modality,
        include_webhook_calls: includeWebhook,
        ...config,
        enabled: true,
      }),
    onSuccess: (run: { id: string }) => {
      onStarted?.(run)
      onClose()
    },
  })

  if (!open || typeof document === 'undefined') return null
  const blocked = mode === 'langfuse_import' && !includeIo
  const canStart =
    !blocked &&
    isTraceEvalReady(config, {
      batchBlockReason: batchInferenceBlockReason({
        runProvider: config.llm_provider,
        runModel: config.llm_model,
        runCredentialId: config.llm_credential_id,
      }),
    })

  return createPortal(
    <div className="fixed inset-0 z-[210] flex items-center justify-center bg-gray-500/75 p-4">
      <div className="flex h-[90vh] max-h-[90vh] w-full max-w-5xl flex-col rounded-lg bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-gray-200 px-6 py-4">
          <h3 className="text-lg font-semibold text-gray-900">Run Evaluation</h3>
          <button
            type="button"
            onClick={() => {
              if (startMutation.isPending) return
              onClose()
            }}
            className="text-gray-400 hover:text-gray-600"
            aria-label="Close"
          >
            <X className="h-5 w-5" />
          </button>
        </div>
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-6">
          <div className="flex items-start justify-between gap-3">
            <p className="text-sm text-gray-600">
              {mode === 'langfuse_import'
                ? 'Scores each closed imported trace. Pick metrics on the left and the judge model on the right.'
                : 'Scores closed voice and chat traces in the selected window. Open traces are skipped until they close.'}
            </p>
            <Link
              to="/metrics-management"
              className="whitespace-nowrap text-xs font-medium text-primary-700 hover:text-primary-900"
            >
              Manage metrics →
            </Link>
          </div>
          {blocked && (
            <p className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">
              Input and output bodies are required for trace evaluation. Re-import with those bodies enabled.
            </p>
          )}
          {mode === 'observability_window' && (
            <div className="space-y-3 rounded-lg border border-gray-200 bg-gray-50/80 p-4">
              <TraceEvalWindowPicker
                windowStart={windowStart}
                windowEnd={windowEnd}
                activePreset={windowPreset}
                onPreset={(presetId, days) => {
                  const end = new Date()
                  const start = new Date(end)
                  start.setDate(start.getDate() - days)
                  setWindowPreset(presetId)
                  setWindowStart(toDatetimeLocalValue(start))
                  setWindowEnd(toDatetimeLocalValue(end))
                }}
                onRangeChange={(start, end) => {
                  setWindowPreset('')
                  setWindowStart(start)
                  setWindowEnd(end)
                }}
              />
              <div className="flex flex-wrap items-center gap-3 text-sm">
                <label className="flex items-center gap-2">
                  Modality
                  <select
                    className="rounded-md border border-gray-300 px-2 py-1"
                    value={modality}
                    onChange={(event) => setModality(event.target.value as 'all' | 'voice' | 'chat')}
                  >
                    <option value="all">All</option>
                    <option value="voice">Voice</option>
                    <option value="chat">Chat</option>
                  </select>
                </label>
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={includeWebhook}
                    onChange={(event) => setIncludeWebhook(event.target.checked)}
                  />
                  Include webhook calls
                </label>
                <span className="rounded-full bg-primary-50 px-2 py-1 text-xs font-medium text-primary-700">
                  {previewQuery.data?.total ?? '—'} traces in window
                </span>
              </div>
            </div>
          )}
          <TraceEvaluationConfigForm
            value={config}
            onChange={setConfig}
            disabled={startMutation.isPending || blocked}
            rowCount={mode === 'observability_window' ? previewQuery.data?.total : undefined}
            suggestedName={
              mode === 'observability_window'
                ? suggestedCallsEvaluationName(windowStart, windowEnd)
                : undefined
            }
            onNameEdited={() => setNameTouched(true)}
          />
          {startMutation.isError && (
            <p className="text-sm text-red-600">{getApiErrorMessage(startMutation.error, 'Could not start evaluation.')}</p>
          )}
        </div>
        <div className="flex justify-end gap-2 border-t border-gray-200 px-6 py-4">
          <Button variant="ghost" onClick={onClose} disabled={startMutation.isPending}>
            Cancel
          </Button>
          <Button
            variant="primary"
            disabled={!canStart || startMutation.isPending}
            isLoading={startMutation.isPending}
            onClick={() => startMutation.mutate()}
          >
            Start evaluation
          </Button>
        </div>
      </div>
    </div>,
    document.body,
  )
}
