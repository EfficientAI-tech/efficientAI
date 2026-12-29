import { transcriptBubbleClass, transcriptMetaClass } from '../../components/call-recordings/transcriptBubbleStyles'
import type { LangfuseTranscriptTurn } from './langfuseUi'

function formatOffset(ms?: number | null): string | null {
  if (ms == null || Number.isNaN(ms)) return null
  const totalSec = ms / 1000
  const mins = Math.floor(totalSec / 60)
  const sec = totalSec % 60
  return `(+${String(mins).padStart(2, '0')}:${sec.toFixed(2).padStart(5, '0')})`
}

function ToolCallNote({ turn }: { turn: LangfuseTranscriptTurn }) {
  return (
    <div className="flex justify-start">
      <div className="inline-flex max-w-[85%] items-center gap-2 rounded-lg border border-primary-200 bg-white px-3 py-1.5 text-xs text-gray-700">
        <span className="font-mono font-medium text-gray-900">{turn.tool_name || 'tool'}</span>
        {turn.text && turn.text !== turn.tool_name ? (
          <span className="truncate text-gray-500">{turn.text}</span>
        ) : null}
      </div>
    </div>
  )
}

export default function LangfuseTranscriptTab({
  turns,
  onOpenSpans,
}: {
  turns: LangfuseTranscriptTurn[]
  onOpenSpans?: () => void
}) {
  if (!turns.length) {
    return (
      <div className="rounded-xl border border-gray-200 bg-white px-4 py-16 text-center">
        <p className="text-sm text-gray-500">No transcript reconstructed for this trace.</p>
        <p className="mt-2 text-xs text-gray-400">
          Input and output may have been omitted during import, or the observations are not chat-shaped.
        </p>
        {onOpenSpans ? (
          <button
            type="button"
            onClick={onOpenSpans}
            className="mt-4 text-sm font-medium text-primary-600 hover:text-primary-800"
          >
            Open Spans for raw Input / Output
          </button>
        ) : null}
      </div>
    )
  }

  return (
    <div className="rounded-xl border border-gray-200 bg-white p-4">
      <div className="mx-auto max-w-2xl space-y-4">
        {turns.map((turn, index) => {
          if (turn.role === 'tool') {
            return <ToolCallNote key={`${turn.span_id || 'tool'}-${index}`} turn={turn} />
          }
          const isUser = turn.role === 'user'
          const offset = formatOffset(turn.offset_ms)
          return (
            <div key={`${turn.span_id || turn.role}-${index}`} className={isUser ? 'flex justify-end' : 'flex justify-start'}>
              <div className={transcriptBubbleClass(isUser)}>
                <div className={transcriptMetaClass(isUser)}>
                  <span>{isUser ? 'User' : 'Agent'}</span>
                  {offset ? (
                    <span className="text-[10px] font-normal normal-case tracking-normal tabular-nums opacity-90">
                      {offset}
                    </span>
                  ) : null}
                </div>
                <p className="text-sm leading-relaxed whitespace-pre-wrap">{turn.text}</p>
              </div>
            </div>
          )
        })}
      </div>
    </div>
  )
}
