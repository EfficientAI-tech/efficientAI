import {
  collectSessionAttributes,
  failureFlagList,
  formatMetadataValue,
  leftoverRootAttributes,
  pipelineModelRows,
  rootCallSpan,
  type CallTraceMetadata,
} from './callTraceMetadata'
import { FAILURE_FLAG_LABELS, formatCallDuration, type OtelSpanLike } from './traceUtils'

function MetaField({ label, value }: { label: string; value: unknown }) {
  return (
    <div className="rounded-md border border-gray-100 bg-gray-50 px-3 py-2">
      <div className="text-[11px] font-medium uppercase tracking-wide text-gray-500">{label}</div>
      <div className="mt-1 break-all text-sm text-gray-900">{formatMetadataValue(value)}</div>
    </div>
  )
}

function formatWhen(value?: string | null): string | null {
  if (!value) return null
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString()
}

export default function CallMetadataTab({
  trace,
  spans,
  agentName,
}: {
  trace: CallTraceMetadata
  spans: OtelSpanLike[]
  agentName?: string | null
}) {
  const root = rootCallSpan(spans)
  const sessionAttrs = collectSessionAttributes(spans)
  const leftover = leftoverRootAttributes(root)
  const models = pipelineModelRows(trace.pipeline_models)
  const flags = failureFlagList(trace.failure_flags)
  const otelTraceIds = (trace.otel_trace_ids ?? []).filter(Boolean)
  const duration = formatCallDuration(trace.started_at, trace.ended_at)

  return (
    <div className="space-y-4">
      <div className="rounded-lg border border-gray-200 bg-white p-5 shadow">
        <h3 className="text-sm font-semibold text-gray-900">Session and metadata</h3>
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <MetaField label="Trace ID" value={trace.id} />
          <MetaField label="Call ID" value={trace.call_short_id} />
          <MetaField label="Environment" value={trace.environment} />
          <MetaField label="Transport" value={trace.transport} />
          <MetaField label="Tier" value={trace.tier} />
          <MetaField label="Status" value={trace.status} />
          <MetaField label="Agent" value={agentName || trace.agent_id} />
          <MetaField label="Evaluator result" value={trace.evaluator_result_id} />
          <MetaField label="Persona" value={trace.persona_id} />
          <MetaField label="Scenario" value={trace.scenario_id} />
          <MetaField label="Evaluator" value={trace.evaluator_id} />
          <MetaField label="Provider" value={trace.provider_platform} />
          <MetaField label="Recording" value={trace.call_recording_id} />
          <MetaField label="Started" value={formatWhen(trace.started_at)} />
          <MetaField label="Ended" value={formatWhen(trace.ended_at)} />
          <MetaField label="Duration" value={duration} />
          <MetaField label="Turns" value={trace.turn_count} />
          <MetaField label="Spans" value={trace.span_count ?? (spans.length || null)} />
          <MetaField label="Span storage" value={trace.spans_storage} />
        </div>
        {flags.length > 0 ? (
          <div className="mt-3 flex flex-wrap gap-2">
            {flags.map((flag) => (
              <span
                key={flag}
                className="rounded-full border border-rose-200 bg-rose-50 px-2 py-0.5 text-xs text-rose-800"
              >
                {FAILURE_FLAG_LABELS[flag] ?? flag}
              </span>
            ))}
          </div>
        ) : null}
      </div>

      {models.length > 0 ? (
        <div className="rounded-lg border border-gray-200 bg-white p-5 shadow">
          <h3 className="text-sm font-semibold text-gray-900">Pipeline models</h3>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            {models.map((row) => (
              <MetaField
                key={row.stage}
                label={row.stage.toUpperCase()}
                value={[row.provider, row.model].filter(Boolean).join(' · ')}
              />
            ))}
          </div>
        </div>
      ) : null}

      {otelTraceIds.length > 0 ? (
        <div className="rounded-lg border border-gray-200 bg-white p-5 shadow">
          <h3 className="text-sm font-semibold text-gray-900">OTEL trace IDs</h3>
          <div className="mt-3 space-y-2">
            {otelTraceIds.map((id) => (
              <div key={id} className="break-all rounded-md border border-gray-100 bg-gray-50 px-3 py-2 font-mono text-xs text-gray-800">
                {id}
              </div>
            ))}
          </div>
        </div>
      ) : null}

      {sessionAttrs.length > 0 ? (
        <div className="rounded-lg border border-gray-200 bg-white p-5 shadow">
          <h3 className="text-sm font-semibold text-gray-900">Span session attributes</h3>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            {sessionAttrs.map(([key, value]) => (
              <MetaField key={key} label={key.replace(/^efficientai\./, '')} value={value} />
            ))}
          </div>
        </div>
      ) : null}

      {leftover.length > 0 ? (
        <div className="rounded-lg border border-gray-200 bg-white p-5 shadow">
          <h3 className="text-sm font-semibold text-gray-900">Conversation attributes</h3>
          <div className="mt-3 grid gap-3 sm:grid-cols-2">
            {leftover.map(([key, value]) => (
              <MetaField key={key} label={key} value={value} />
            ))}
          </div>
        </div>
      ) : null}
    </div>
  )
}
