import type { LangfuseSpan, LangfuseTraceDetail } from './langfuseUi'

function MetaField({ label, value }: { label: string; value: unknown }) {
  return (
    <div className="rounded-md border border-gray-100 bg-gray-50 px-3 py-2">
      <div className="text-[11px] font-medium uppercase tracking-wide text-gray-500">{label}</div>
      <div className="mt-1 break-words text-sm text-gray-900">{value ? String(value) : '—'}</div>
    </div>
  )
}

function rootSpan(spans: LangfuseSpan[] | undefined): LangfuseSpan | undefined {
  if (!spans?.length) return undefined
  const ids = new Set(spans.map((span) => span.span_id))
  return spans.find((span) => !span.parent_span_id || !ids.has(span.parent_span_id)) || spans[0]
}

export default function LangfuseMetadataTab({
  trace,
  selected,
  spans,
}: {
  trace: LangfuseTraceDetail
  selected?: LangfuseSpan | null
  spans?: LangfuseSpan[]
}) {
  const source = selected || rootSpan(spans || trace.spans)
  const attrs = source?.attributes || {}
  const tags = Array.isArray(trace.tags) && trace.tags.length
    ? trace.tags
    : Array.isArray(attrs['langfuse.tags'])
      ? (attrs['langfuse.tags'] as unknown[]).map(String)
      : []
  const metadata = attrs['langfuse.metadata']
  const leftover = Object.entries(attrs).filter(([key]) =>
    key.startsWith('langfuse.') &&
    ![
      'langfuse.session_id',
      'langfuse.user_id',
      'langfuse.environment',
      'langfuse.prompt_name',
      'langfuse.tags',
      'langfuse.metadata',
      'langfuse.observation_type',
      'langfuse.trace_id',
      'langfuse.observation_id',
      'langfuse.cost',
      'langfuse.total_cost',
    ].includes(key),
  )

  return (
    <div className="space-y-4">
      <div className="rounded-lg border border-gray-200 bg-white p-5 shadow">
        <h3 className="text-sm font-semibold text-gray-900">Session and metadata</h3>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <MetaField label="Trace ID" value={trace.external_trace_id || trace.id} />
          <MetaField label="Session" value={trace.session_id || attrs['langfuse.session_id']} />
          <MetaField label="User" value={trace.user_id || attrs['langfuse.user_id']} />
          <MetaField label="Environment" value={trace.environment || attrs['langfuse.environment']} />
          <MetaField label="Prompt" value={attrs['langfuse.prompt_name']} />
          <MetaField label="Import job" value={trace.import_job_id} />
        </div>
        {tags.length > 0 ? (
          <div className="mt-3 flex flex-wrap gap-2">
            {tags.map((tag) => (
              <span
                key={String(tag)}
                className="rounded-full border border-gray-200 bg-gray-50 px-2 py-0.5 text-xs text-gray-700"
              >
                {String(tag)}
              </span>
            ))}
          </div>
        ) : (
          <p className="mt-3 text-sm text-gray-500">No tags on this trace.</p>
        )}
      </div>

      {metadata && typeof metadata === 'object' ? (
        <div className="rounded-lg border border-gray-200 bg-white p-5 shadow">
          <h3 className="text-sm font-semibold text-gray-900">Observation metadata</h3>
          <pre className="mt-3 max-h-64 max-w-full min-w-0 overflow-auto whitespace-pre-wrap break-all rounded-md bg-gray-50 p-3 text-xs text-gray-800">
            {JSON.stringify(metadata, null, 2)}
          </pre>
        </div>
      ) : null}

      {leftover.length > 0 ? (
        <div className="rounded-lg border border-gray-200 bg-white p-5 shadow">
          <h3 className="text-sm font-semibold text-gray-900">Other Langfuse fields</h3>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            {leftover.map(([key, value]) => (
              <MetaField
                key={key}
                label={key.replace(/^langfuse\./, '')}
                value={typeof value === 'object' ? JSON.stringify(value) : value}
              />
            ))}
          </div>
        </div>
      ) : null}
    </div>
  )
}
