import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader, X } from 'lucide-react'
import { apiClient } from '../../lib/api'
import { getApiErrorMessage } from '../../lib/apiErrors'
import Button from '../../components/Button'
import TraceEvaluationConfigForm from './TraceEvaluationConfigForm'
import { emptyEvalConfig, isEvalJudgeComplete, type TraceEvalConfig } from './traceEvalUi'

export default function LiveAutoEvalModal({
  open,
  onClose,
}: {
  open: boolean
  onClose: () => void
}) {
  const [enabled, setEnabled] = useState(false)
  const [modality, setModality] = useState<'all' | 'voice' | 'chat'>('all')
  const [sampling, setSampling] = useState(100)
  const [includeWebhook, setIncludeWebhook] = useState(true)
  const [config, setConfig] = useState<TraceEvalConfig>(emptyEvalConfig())
  const queryClient = useQueryClient()

  const query = useQuery({
    queryKey: ['observability-auto-evaluation'],
    queryFn: () => apiClient.getObservabilityAutoEvaluation(),
    enabled: open,
  })

  useEffect(() => {
    if (!query.data) return
    setEnabled(Boolean(query.data.enabled))
    setModality((query.data.modality_filter || 'all') as 'all' | 'voice' | 'chat')
    setSampling(Math.round(Number(query.data.sampling_rate || 1) * 100))
    setIncludeWebhook(query.data.include_webhook_calls !== false)
    setConfig({
      ...emptyEvalConfig(),
      enabled: Boolean(query.data.enabled),
      selected_metric_ids: query.data.selected_metric_ids || [],
      selected_metric_groups: query.data.selected_metric_groups,
      llm_provider: query.data.llm_provider,
      llm_model: query.data.llm_model,
      llm_credential_id: query.data.llm_credential_id,
      llm_config: query.data.llm_config,
      metric_llm_overrides: query.data.metric_llm_overrides,
      discover_new_metrics: Boolean(query.data.discover_new_metrics),
    })
  }, [query.data])

  const saveMutation = useMutation({
    mutationFn: () =>
      apiClient.updateObservabilityAutoEvaluation({
        enabled,
        modality_filter: modality,
        include_webhook_calls: includeWebhook,
        sampling_rate: Math.min(1, Math.max(0.01, sampling / 100)),
        ...config,
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['observability-auto-evaluation'] })
      onClose()
    },
  })

  if (!open || typeof document === 'undefined') return null
  return createPortal(
    <div className="fixed inset-0 z-[210] flex items-center justify-center bg-gray-500/75 p-4">
      <div className="flex max-h-[90vh] w-full max-w-5xl flex-col rounded-lg bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-gray-200 px-6 py-4">
          <div>
            <h3 className="text-lg font-semibold text-gray-900">Auto-evaluate live traces</h3>
            <p className="mt-0.5 text-xs text-gray-500">
              Closed voice and chat traces are scored automatically. Open traces wait until they close.
            </p>
          </div>
          <button type="button" onClick={onClose} className="text-gray-400 hover:text-gray-600" aria-label="Close">
            <X className="h-5 w-5" />
          </button>
        </div>
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-6">
          {query.isLoading ? (
            <div className="py-12 text-center text-sm text-gray-500">
              <Loader className="mx-auto mb-2 h-5 w-5 animate-spin text-primary-500" />
              Loading auto-evaluation settings…
            </div>
          ) : query.isError ? (
            <p className="text-sm text-red-600">
              {getApiErrorMessage(query.error, 'Could not load auto-evaluation settings.')}
            </p>
          ) : (
            <>
              <label className="flex items-center gap-2 text-sm font-medium text-gray-900">
                <input type="checkbox" checked={enabled} onChange={(event) => setEnabled(event.target.checked)} />
                Evaluate closed voice and chat traces automatically
              </label>
              <div className="flex flex-wrap gap-4 text-sm">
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
                  Sampling
                  <input
                    type="number"
                    min={1}
                    max={100}
                    className="w-20 rounded-md border border-gray-300 px-2 py-1"
                    value={sampling}
                    onChange={(event) => setSampling(Number(event.target.value) || 100)}
                  />
                  %
                </label>
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={includeWebhook}
                    onChange={(event) => setIncludeWebhook(event.target.checked)}
                  />
                  Include webhook calls
                </label>
              </div>
              <TraceEvaluationConfigForm
                value={config}
                onChange={setConfig}
                showName={false}
                showBatch={false}
                disabled={saveMutation.isPending || !enabled}
              />
              {saveMutation.isError && (
                <p className="text-sm text-red-600">
                  {getApiErrorMessage(saveMutation.error, 'Could not save auto-evaluation.')}
                </p>
              )}
            </>
          )}
        </div>
        <div className="flex justify-end gap-2 border-t border-gray-200 px-6 py-4">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            variant="primary"
            isLoading={saveMutation.isPending}
            disabled={
              query.isLoading ||
              (enabled && (!(config.selected_metric_ids || []).length || !isEvalJudgeComplete(config)))
            }
            onClick={() => saveMutation.mutate()}
          >
            Save
          </Button>
        </div>
      </div>
    </div>,
    document.body,
  )
}
