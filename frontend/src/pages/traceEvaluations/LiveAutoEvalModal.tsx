import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Loader, X } from 'lucide-react'
import { apiClient } from '../../lib/api'
import { getApiErrorMessage } from '../../lib/apiErrors'
import Button from '../../components/Button'
import TraceEvaluationConfigForm from './TraceEvaluationConfigForm'
import { emptyEvalConfig, isTraceEvalReady, type TraceEvalConfig } from './traceEvalUi'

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
        ...config,
        enabled,
        modality_filter: modality,
        include_webhook_calls: includeWebhook,
        sampling_rate: Math.min(1, Math.max(0.01, sampling / 100)),
        inference_mode: 'sync',
      }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['observability-auto-evaluation'] })
      onClose()
    },
  })

  if (!open || typeof document === 'undefined') return null
  const canSave = !query.isLoading && (!enabled || isTraceEvalReady(config))

  return createPortal(
    <div className="fixed inset-0 z-[210] flex items-center justify-center bg-gray-500/75 p-4">
      <div className="flex h-[90vh] max-h-[90vh] w-full max-w-5xl flex-col rounded-lg bg-white shadow-xl">
        <div className="flex items-center justify-between border-b border-gray-200 px-6 py-4">
          <div>
            <h3 className="text-lg font-semibold text-gray-900">Auto-evaluate live traces</h3>
            <p className="mt-0.5 text-xs text-gray-500">
              Score closed production traces as they finish. Open traces wait until they close.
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
              <button
                type="button"
                onClick={() => setEnabled((current) => !current)}
                className={`flex w-full items-start justify-between gap-4 rounded-lg border px-4 py-3 text-left transition ${
                  enabled ? 'border-primary-500 bg-primary-50' : 'border-gray-200 bg-white hover:border-gray-300'
                }`}
              >
                <span>
                  <span className="block text-sm font-semibold text-gray-900">
                    {enabled ? 'Auto-evaluation is on' : 'Auto-evaluation is off'}
                  </span>
                  <span className="mt-1 block text-xs text-gray-600">
                    When this is on, each closed voice or chat trace is scored with the metrics and judge below.
                    Playground and still-open traces are left out.
                  </span>
                </span>
                <span
                  className={`mt-0.5 inline-flex h-6 w-11 shrink-0 items-center rounded-full p-0.5 transition ${
                    enabled ? 'bg-primary-600' : 'bg-gray-300'
                  }`}
                  aria-hidden
                >
                  <span
                    className={`h-5 w-5 rounded-full bg-white shadow transition ${enabled ? 'translate-x-5' : 'translate-x-0'}`}
                  />
                </span>
              </button>

              <div className="grid gap-3 rounded-lg border border-gray-200 bg-gray-50/80 p-4 sm:grid-cols-3">
                <label className="block text-sm">
                  <span className="font-medium text-gray-700">Modality</span>
                  <select
                    className="mt-1 w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm"
                    value={modality}
                    onChange={(event) => setModality(event.target.value as 'all' | 'voice' | 'chat')}
                  >
                    <option value="all">Voice and chat</option>
                    <option value="voice">Voice only</option>
                    <option value="chat">Chat only</option>
                  </select>
                </label>
                <label className="block text-sm">
                  <span className="font-medium text-gray-700">Sampling</span>
                  <div className="mt-1 flex items-center gap-2">
                    <input
                      type="number"
                      min={1}
                      max={100}
                      className="w-full rounded-md border border-gray-300 bg-white px-3 py-2 text-sm"
                      value={sampling}
                      onChange={(event) => setSampling(Number(event.target.value) || 100)}
                    />
                    <span className="text-sm text-gray-500">%</span>
                  </div>
                </label>
                <label className="flex items-end gap-2 pb-2 text-sm text-gray-700">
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
                compact
                disabled={saveMutation.isPending}
              />
              {enabled && !isTraceEvalReady(config) ? (
                <p className="text-sm text-amber-800">
                  Pick at least one metric and a judge model before turning auto-evaluation on.
                </p>
              ) : null}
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
            disabled={!canSave || saveMutation.isPending}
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
