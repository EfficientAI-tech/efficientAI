import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Link, useNavigate } from 'react-router-dom'
import { ArrowRight, Calendar, CheckCircle2, Sparkles, X } from 'lucide-react'
import { apiClient } from '../../lib/api'
import { getApiErrorMessage } from '../../lib/apiErrors'
import Button from '../../components/Button'
import type { Integration } from '../../types/api'
import PlatformImportWindowPicker, {
  toDatetimeLocalValue,
} from './PlatformImportWindowPicker'
import { formatWhen } from './langfuseUi'
import TraceEvaluationConfigForm from '../traceEvaluations/TraceEvaluationConfigForm'
import { emptyEvalConfig, isTraceEvalReady, type TraceEvalConfig } from '../traceEvaluations/traceEvalUi'
import { batchInferenceBlockReason } from '../traceEvaluations/batchInferenceEligibility'
import LangfuseMark from './LangfuseMark'

type Step = 'setup' | 'evaluation' | 'review' | 'started'

type Discovery = {
  project?: { id?: string; name?: string }
  observations_api?: string
  observation_count?: number
  range_start?: string
  range_end?: string
  recommended_mode?: string
  eta_minutes?: number
  sample_observations?: unknown[]
}

const RANGE_PRESETS = [
  { id: '7d', label: 'Last 7 days', days: 7 },
  { id: '30d', label: 'Last 30 days', days: 30 },
  { id: '90d', label: 'Last 90 days', days: 90 },
] as const

function renderModal(content: ReactNode) {
  if (typeof document === 'undefined') return null
  return createPortal(content, document.body)
}

function parseLocalDatetime(value: string): Date {
  return new Date(value)
}

function formatRangeLabel(start: string, end: string): string {
  if (!start || !end) return ''
  const opts: Intl.DateTimeFormatOptions = { month: 'short', day: 'numeric', year: 'numeric' }
  const s = parseLocalDatetime(start)
  const e = parseLocalDatetime(end)
  const sLabel = Number.isNaN(s.getTime()) ? '—' : s.toLocaleDateString(undefined, opts)
  const eLabel = Number.isNaN(e.getTime()) ? '—' : e.toLocaleDateString(undefined, opts)
  return `${sLabel} → ${eLabel}`
}

function suggestedImportName(start: string, end: string): string {
  if (!start || !end) return 'Langfuse import'
  return `Langfuse · ${formatRangeLabel(start, end)}`
}

export default function LangfuseImportModal({
  open,
  onClose,
}: {
  open: boolean
  onClose: () => void
}) {
  const navigate = useNavigate()
  const [step, setStep] = useState<Step>('setup')
  const [integrationId, setIntegrationId] = useState('')
  const [importName, setImportName] = useState('')
  const [nameTouched, setNameTouched] = useState(false)
  const [dataset, setDataset] = useState('')
  const [provider, setProvider] = useState('langfuse')
  const [tagInput, setTagInput] = useState('')
  const [tags, setTags] = useState<string[]>([])
  const [windowStart, setWindowStart] = useState('')
  const [windowEnd, setWindowEnd] = useState('')
  const [preset, setPreset] = useState('30d')
  const [mode, setMode] = useState<'api' | 'blob'>('api')
  const [evalEnabled, setEvalEnabled] = useState(true)
  const [evalConfig, setEvalConfig] = useState<TraceEvalConfig>(emptyEvalConfig())
  const [blobPrefix, setBlobPrefix] = useState('')
  const [blobBucket, setBlobBucket] = useState('')
  const [blobRegion, setBlobRegion] = useState('')
  const [blobAccessKey, setBlobAccessKey] = useState('')
  const [blobSecretKey, setBlobSecretKey] = useState('')
  const [blobEndpoint, setBlobEndpoint] = useState('')
  const [discovery, setDiscovery] = useState<Discovery | null>(null)
  const [startedJobId, setStartedJobId] = useState<string | null>(null)

  const integrationsQuery = useQuery({
    queryKey: ['integrations'],
    queryFn: () => apiClient.listIntegrations(),
    enabled: open,
  })
  const credentials = useMemo(
    () => (integrationsQuery.data || []).filter((row: Integration) => row.platform === provider && row.is_active),
    [integrationsQuery.data, provider],
  )
  useEffect(() => {
    if (!open) return
    setStep('setup')
    setIntegrationId('')
    setImportName('')
    setNameTouched(false)
    setDataset('')
    setProvider('langfuse')
    setTagInput('')
    setTags([])
    setMode('api')
    setEvalEnabled(false)
    setEvalConfig({ ...emptyEvalConfig(), enabled: false })
    setBlobPrefix('')
    setBlobBucket('')
    setBlobRegion('')
    setBlobAccessKey('')
    setBlobSecretKey('')
    setBlobEndpoint('')
    setDiscovery(null)
    setStartedJobId(null)
    const end = new Date()
    const start = new Date(end)
    start.setDate(start.getDate() - 30)
    setWindowStart(toDatetimeLocalValue(start))
    setWindowEnd(toDatetimeLocalValue(end))
    setPreset('30d')
  }, [open])

  useEffect(() => {
    if (!open || nameTouched || !windowStart || !windowEnd) return
    setImportName(suggestedImportName(windowStart, windowEnd))
  }, [open, nameTouched, windowStart, windowEnd])

  const applyPreset = (presetId: string, days: number) => {
    const end = new Date()
    const start = new Date(end)
    start.setDate(start.getDate() - days)
    setPreset(presetId)
    setWindowStart(toDatetimeLocalValue(start))
    setWindowEnd(toDatetimeLocalValue(end))
  }

  const rangeStartIso = windowStart ? parseLocalDatetime(windowStart).toISOString() : undefined
  const rangeEndIso = windowEnd ? parseLocalDatetime(windowEnd).toISOString() : undefined

  const discoverMutation = useMutation({
    mutationFn: () =>
      apiClient.discoverLangfuse(integrationId, 'pro', {
        range_start: rangeStartIso,
        range_end: rangeEndIso,
      }),
    onSuccess: (data: Discovery) => {
      setDiscovery(data)
      setStep('evaluation')
    },
  })
  const importMutation = useMutation({
    mutationFn: () =>
      apiClient.startLangfuseImport({
        integration_id: integrationId,
        mode,
        include_io: true,
        range_start: rangeStartIso,
        range_end: rangeEndIso,
        blob_prefix: mode === 'blob' ? blobPrefix.trim() : undefined,
        blob:
          mode === 'blob'
            ? {
              prefix: blobPrefix.trim(),
              bucket: blobBucket.trim(),
              region: blobRegion.trim() || undefined,
              access_key: blobAccessKey.trim() || undefined,
              secret_key: blobSecretKey.trim() || undefined,
              endpoint_url: blobEndpoint.trim() || undefined,
            }
            : undefined,
        name: importName.trim(),
        dataset: dataset.trim() || 'Langfuse',
        provider,
        tags: tagInput.trim()
          ? [...tags, tagInput.trim()].filter((tag, index, all) => all.findIndex((item) => item.toLowerCase() === tag.toLowerCase()) === index)
          : tags,
        eval_config: evalEnabled
          ? { ...evalConfig, enabled: true, name: evalConfig.name || `${importName} evaluation` }
          : { enabled: false },
      }),
    onSuccess: (job: { id: string }) => {
      setStartedJobId(job.id)
      setStep('started')
    },
  })

  if (!open) return null

  const canConfigure =
    Boolean(provider) &&
    Boolean(integrationId) &&
    Boolean(windowStart) &&
    Boolean(windowEnd) &&
    windowEnd > windowStart &&
    importName.trim().length > 0 &&
    (mode !== 'blob' || (Boolean(blobPrefix.trim()) && Boolean(blobBucket.trim())))

  return renderModal(
    <div className="fixed inset-0 z-[200] flex items-start justify-center overflow-y-auto bg-black/50 p-4 py-6 sm:py-10">
      <div
        className={`relative my-auto flex flex-col overflow-hidden rounded-xl bg-white shadow-2xl ${step === 'evaluation' && evalEnabled ? 'h-[90vh] w-full max-w-5xl' : 'w-[min(92vw,48rem)]'
          }`}
        role="dialog"
        aria-labelledby="langfuse-import-title"
      >
        <div className="flex items-start justify-between border-b border-gray-100 px-6 py-4">
          <h2 id="langfuse-import-title" className="text-lg font-semibold text-gray-900">
            Import data
          </h2>
          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1.5 text-gray-400 hover:bg-gray-100 hover:text-gray-600"
            aria-label="Close"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex gap-2 border-b border-gray-100 bg-gray-50 px-6 py-3 text-xs font-medium">
          {(evalEnabled || step === 'evaluation'
            ? (['setup', 'evaluation', 'review', 'started'] as Step[])
            : (['setup', 'review', 'started'] as Step[])
          ).map((item, index, steps) => {
            const labels: Record<string, string> = {
              setup: 'Setup',
              evaluation: 'Evaluation',
              review: 'Review',
              started: 'Started',
            }
            const active = step === item
            const done = steps.indexOf(step) > index
            return (
              <div key={item} className="flex min-w-0 flex-1 items-center gap-2">
                <span
                  className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full ${done
                    ? 'bg-primary-600 text-white'
                    : active
                      ? 'bg-primary-100 text-primary-700 ring-2 ring-primary-500'
                      : 'border border-gray-200 bg-white text-gray-400'
                    }`}
                >
                  {done ? <CheckCircle2 className="h-3.5 w-3.5" /> : index + 1}
                </span>
                <span className={active || done ? 'text-gray-900' : 'text-gray-400'}>{labels[item]}</span>
                {index < steps.length - 1 && <ArrowRight className="ml-auto hidden h-3 w-3 text-gray-300 sm:block" />}
              </div>
            )
          })}
        </div>

        <div className="max-h-[calc(90vh-12.5rem)] space-y-5 overflow-y-auto px-6 py-5">
          {step === 'setup' && (
            <div className="space-y-4">
              <div>
                <span className="font-medium text-gray-700">Provider</span>
                <div className="mt-1.5 grid gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setProvider('langfuse')
                      setIntegrationId('')
                    }}
                    className={`flex w-full items-center gap-2 rounded-lg border px-3 py-2 text-left text-sm ${provider === 'langfuse'
                        ? 'border-primary-500 bg-primary-50 text-gray-900'
                        : 'border-gray-300 bg-white text-gray-700'
                      }`}
                  >
                    <LangfuseMark className="h-5 w-5" withLabel />
                  </button>
                </div>
              </div>
              <label className="block text-sm">
                <span className="font-medium text-gray-700">Name</span>
                <input
                  className="mt-1.5 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                  value={importName}
                  onChange={(e) => {
                    setNameTouched(true)
                    setImportName(e.target.value)
                  }}
                />
              </label>
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="block text-sm">
                  <span className="font-medium text-gray-700">Dataset</span>
                  <input
                    className="mt-1.5 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                    placeholder="Langfuse"
                    value={dataset}
                    onChange={(e) => setDataset(e.target.value)}
                  />
                </label>
                <label className="block text-sm">
                  <span className="font-medium text-gray-700">Tags</span>
                  <input
                    className="mt-1.5 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                    placeholder="Add a tag and press Enter"
                    value={tagInput}
                    onChange={(e) => setTagInput(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key !== 'Enter' && e.key !== ',') return
                      e.preventDefault()
                      const next = tagInput.trim().replace(/,$/, '')
                      if (!next) return
                      setTags((current) => (current.some((tag) => tag.toLowerCase() === next.toLowerCase()) ? current : [...current, next]))
                      setTagInput('')
                    }}
                  />
                  {tags.length > 0 ? (
                    <div className="mt-2 flex flex-wrap gap-1.5">
                      {tags.map((tag) => (
                        <button
                          key={tag}
                          type="button"
                          className="rounded-full bg-gray-100 px-2 py-0.5 text-xs font-medium text-gray-700 hover:bg-gray-200"
                          onClick={() => setTags((current) => current.filter((item) => item !== tag))}
                        >
                          {tag} ×
                        </button>
                      ))}
                    </div>
                  ) : null}
                </label>
              </div>

              {credentials.length === 0 ? (
                <div className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
                  No active Langfuse credentials.
                  <Link
                    to="/settings/integrations"
                    className="mt-2 block font-medium text-primary-600 hover:underline"
                    onClick={onClose}
                  >
                    Add integration in Settings →
                  </Link>
                </div>
              ) : (
                <div>
                  <label htmlFor="langfuse-import-credential" className="mb-1.5 block text-sm font-medium text-gray-700">
                    API credential
                  </label>
                  <select
                    id="langfuse-import-credential"
                    value={integrationId}
                    onChange={(e) => setIntegrationId(e.target.value)}
                    className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                  >
                    <option value="">Select credential</option>
                    {credentials.map((row: Integration) => (
                      <option key={row.id} value={row.id}>
                        {row.name || String(row.settings?.project_id || row.id)}
                        {row.is_default ? ' (default)' : ''}
                      </option>
                    ))}
                  </select>
                </div>
              )}

              <div>
                <div className="mb-3 flex items-center justify-between">
                  <label className="flex items-center gap-1.5 text-sm font-medium text-gray-700">
                    <Calendar className="h-4 w-4 text-gray-400" />
                    Trace time range
                  </label>
                </div>
                <PlatformImportWindowPicker
                  windowStart={windowStart}
                  windowEnd={windowEnd}
                  activePreset={preset}
                  presets={RANGE_PRESETS}
                  onPreset={applyPreset}
                  onRangeChange={(start, end) => {
                    setPreset('')
                    setWindowStart(start)
                    setWindowEnd(end)
                  }}
                  formatRangeLabel={formatRangeLabel}
                />
              </div>

              <div>
                <label htmlFor="langfuse-import-mode" className="mb-1.5 block text-sm font-medium text-gray-700">
                  Import method
                </label>
                <select
                  id="langfuse-import-mode"
                  value={mode}
                  onChange={(e) => setMode(e.target.value as 'api' | 'blob')}
                  className="w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                >
                  <option value="api">Observations API</option>
                  <option value="blob">Blob export</option>
                </select>
              </div>
              {mode === 'blob' && (
                <div className="space-y-3">
                  <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5 text-xs leading-relaxed text-amber-950">
                    Blob import copies files Langfuse already exported to your bucket. It does not call the
                    Observations API. Configure Langfuse blob export first. Use Observations API for a small range.
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <label className="block text-sm">
                      <span className="font-medium text-gray-700">Bucket</span>
                      <input
                        className="mt-1.5 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                        value={blobBucket}
                        onChange={(e) => setBlobBucket(e.target.value)}
                        placeholder="langfuse-exports"
                      />
                    </label>
                    <label className="block text-sm">
                      <span className="font-medium text-gray-700">Prefix</span>
                      <input
                        className="mt-1.5 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                        value={blobPrefix}
                        onChange={(e) => setBlobPrefix(e.target.value)}
                        placeholder="langfuse/"
                      />
                    </label>
                    <label className="block text-sm">
                      <span className="font-medium text-gray-700">Region</span>
                      <input
                        className="mt-1.5 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                        value={blobRegion}
                        onChange={(e) => setBlobRegion(e.target.value)}
                        placeholder="us-east-1"
                      />
                    </label>
                    <label className="block text-sm">
                      <span className="font-medium text-gray-700">Endpoint (optional)</span>
                      <input
                        className="mt-1.5 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                        value={blobEndpoint}
                        onChange={(e) => setBlobEndpoint(e.target.value)}
                        placeholder="https://s3.example.com"
                      />
                    </label>
                    <label className="block text-sm">
                      <span className="font-medium text-gray-700">Access key</span>
                      <input
                        className="mt-1.5 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                        value={blobAccessKey}
                        onChange={(e) => setBlobAccessKey(e.target.value)}
                        autoComplete="off"
                      />
                    </label>
                    <label className="block text-sm">
                      <span className="font-medium text-gray-700">Secret key</span>
                      <input
                        type="password"
                        className="mt-1.5 w-full rounded-lg border border-gray-300 px-3 py-2 text-sm"
                        value={blobSecretKey}
                        onChange={(e) => setBlobSecretKey(e.target.value)}
                        autoComplete="new-password"
                      />
                    </label>
                  </div>
                  <p className="text-xs text-gray-500">
                    We look for manifests at prefix/project-id/manifests/. Parquet, JSONL, JSON, and CSV are supported.
                  </p>
                </div>
              )}
              {discoverMutation.isError && (
                <p className="text-sm text-red-600">
                  {getApiErrorMessage(discoverMutation.error, 'Discovery failed. Check the credential and time range.')}
                </p>
              )}
            </div>
          )}

          {step === 'evaluation' && (
            <div className="space-y-4">
              <div>
                <p className="text-sm font-medium text-gray-900">Do you want to auto-evaluate these traces?</p>
                <p className="mt-1 text-sm text-gray-600">
                  Auto-evaluate starts a scoring run as soon as the import finishes. You can also run evaluation later.
                </p>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <button
                  type="button"
                  onClick={() => {
                    setEvalEnabled(true)
                    setEvalConfig((current) => ({ ...current, enabled: true }))
                  }}
                  className={`rounded-lg border px-4 py-3 text-left ${evalEnabled ? 'border-primary-500 bg-primary-50' : 'border-gray-200 hover:border-gray-300'
                    }`}
                >
                  <div className="text-sm font-semibold text-gray-900">Auto-evaluate</div>
                  <p className="mt-1 text-xs text-gray-600">Choose metrics and models, then score traces after import.</p>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setEvalEnabled(false)
                    setEvalConfig((current) => ({ ...current, enabled: false }))
                  }}
                  className={`rounded-lg border px-4 py-3 text-left ${!evalEnabled ? 'border-primary-500 bg-primary-50' : 'border-gray-200 hover:border-gray-300'
                    }`}
                >
                  <div className="text-sm font-semibold text-gray-900">Don&apos;t evaluate</div>
                  <p className="mt-1 text-xs text-gray-600">Import traces only. You can run evaluation later from the import.</p>
                </button>
              </div>
              {evalEnabled && (
                <TraceEvaluationConfigForm
                  value={evalConfig}
                  onChange={setEvalConfig}
                  suggestedName={`${importName} evaluation`}
                />
              )}
            </div>
          )}

          {step === 'review' && discovery && (
            <div className="overflow-hidden rounded-lg border border-gray-200">
              <div className="border-b border-gray-200 bg-gray-50 px-4 py-3">
                <div className="text-sm font-medium text-gray-900">Preview</div>
              </div>
              <div className="space-y-4 p-4">
                <div className="rounded-lg bg-primary-50 p-4 text-center">
                  <div className="text-3xl font-bold tabular-nums text-primary-700">
                    {(discovery.observation_count ?? 0).toLocaleString()}
                  </div>
                  <div className="mt-1 text-sm font-medium text-primary-900/90">
                    {mode === 'blob'
                      ? 'observations in Langfuse for this range'
                      : 'observations in this window'}
                  </div>
                </div>
                {mode === 'blob' && (
                  <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2.5 text-xs leading-relaxed text-amber-950">
                    This count is from Langfuse, not from the bucket. Blob import copies export files from
                    bucket <span className="font-medium">{blobBucket.trim()}</span> under prefix{' '}
                    <span className="font-medium">{blobPrefix.trim()}</span>. If no manifests are found, the import fails.
                  </div>
                )}
                <dl className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-gray-500">Name</dt>
                    <dd className="mt-1 text-sm font-medium text-gray-900">{importName}</dd>
                  </div>
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-gray-500">Dataset</dt>
                    <dd className="mt-1 text-sm font-medium text-gray-900">{dataset.trim() || 'Langfuse'}</dd>
                  </div>
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-gray-500">Provider</dt>
                    <dd className="mt-1 text-sm font-medium text-gray-900">
                      <LangfuseMark className="h-4 w-4" withLabel />
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-gray-500">Tags</dt>
                    <dd className="mt-1 text-sm font-medium text-gray-900">{tags.length ? tags.join(', ') : '—'}</dd>
                  </div>
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-gray-500">Project</dt>
                    <dd className="mt-1 text-sm font-medium text-gray-900">
                      {discovery.project?.name || discovery.project?.id}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-gray-500">Range</dt>
                    <dd className="mt-1 text-sm font-medium text-gray-900">
                      {formatWhen(rangeStartIso)} → {formatWhen(rangeEndIso)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-gray-500">Evaluation</dt>
                    <dd className="mt-1 text-sm font-medium text-gray-900">
                      {evalEnabled
                        ? `${(evalConfig.selected_metric_ids || []).length} metrics · ${evalConfig.llm_model || 'model required'}`
                        : 'Not enabled'}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-xs uppercase tracking-wide text-gray-500">Method</dt>
                    <dd className="mt-1 text-sm font-medium text-gray-900">
                      {mode === 'blob' ? 'Blob export' : 'Observations API'}
                    </dd>
                  </div>
                  {mode === 'blob' && (
                    <>
                      <div>
                        <dt className="text-xs uppercase tracking-wide text-gray-500">Bucket</dt>
                        <dd className="mt-1 text-sm font-medium text-gray-900">{blobBucket.trim()}</dd>
                      </div>
                      <div>
                        <dt className="text-xs uppercase tracking-wide text-gray-500">Prefix</dt>
                        <dd className="mt-1 text-sm font-medium text-gray-900">{blobPrefix.trim()}</dd>
                      </div>
                    </>
                  )}
                </dl>
                {importMutation.isError && (
                  <p className="text-sm text-red-600">
                    {getApiErrorMessage(importMutation.error, 'Could not start the import.')}
                  </p>
                )}
              </div>
            </div>
          )}

          {step === 'started' && startedJobId && (
            <div className="space-y-4 py-4 text-center">
              <div className="inline-flex h-14 w-14 items-center justify-center rounded-full bg-green-100">
                <Sparkles className="h-7 w-7 text-green-600" />
              </div>
              <h3 className="text-lg font-semibold text-gray-900">{importName.trim() || 'Import started'}</h3>
              <div className="flex flex-col justify-center gap-2 pt-2 sm:flex-row">
                <Button
                  variant="primary"
                  onClick={() => {
                    onClose()
                    navigate(`/observability/calls/langfuse/imports/${startedJobId}`)
                  }}
                >
                  View live progress
                </Button>
                <Button variant="secondary" onClick={onClose}>
                  Close
                </Button>
              </div>
            </div>
          )}
        </div>

        {step !== 'started' && (
          <div className="flex justify-between gap-3 border-t border-gray-100 bg-gray-50/80 px-6 py-4">
            <Button
              variant="ghost"
              onClick={() => {
                if (step === 'review') setStep(evalEnabled ? 'evaluation' : 'setup')
                else if (step === 'evaluation') setStep('setup')
                else onClose()
              }}
            >
              {step === 'setup' ? 'Cancel' : 'Back'}
            </Button>
            {step === 'evaluation' && (
              <Button
                variant="primary"
                disabled={
                  evalEnabled &&
                  !isTraceEvalReady(evalConfig, {
                    batchBlockReason: batchInferenceBlockReason({
                      runProvider: evalConfig.llm_provider,
                      runModel: evalConfig.llm_model,
                      runCredentialId: evalConfig.llm_credential_id,
                    }),
                  })
                }
                onClick={() => setStep('review')}
              >
                Continue
              </Button>
            )}
            {step === 'setup' && (
              <Button
                variant="primary"
                disabled={!canConfigure || discoverMutation.isPending}
                isLoading={discoverMutation.isPending}
                onClick={() => discoverMutation.mutate()}
              >
                Discover project
              </Button>
            )}
            {step === 'review' && (
              <Button
                variant="primary"
                disabled={
                  importMutation.isPending ||
                  (evalEnabled &&
                    !isTraceEvalReady(evalConfig, {
                      batchBlockReason: batchInferenceBlockReason({
                        runProvider: evalConfig.llm_provider,
                        runModel: evalConfig.llm_model,
                        runCredentialId: evalConfig.llm_credential_id,
                      }),
                    }))
                }
                isLoading={importMutation.isPending}
                onClick={() => importMutation.mutate()}
              >
                Start import
              </Button>
            )}
          </div>
        )}
      </div>
    </div>,
  )
}
