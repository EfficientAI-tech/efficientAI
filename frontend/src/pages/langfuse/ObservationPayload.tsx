import { useMemo, useState } from 'react'
import { Check, Copy } from 'lucide-react'
import { transcriptBubbleClass, transcriptMetaClass } from '../../components/call-recordings/transcriptBubbleStyles'
import {
  extractChatMessages,
  parseMaybeJson,
  prettyValue,
} from './langfuseUi'

function CopyButton({ value }: { value: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <button
      type="button"
      className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-gray-500 hover:bg-gray-100 hover:text-gray-800"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(value)
          setCopied(true)
          window.setTimeout(() => setCopied(false), 1200)
        } catch {
          setCopied(false)
        }
      }}
    >
      {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
      {copied ? 'Copied' : 'Copy'}
    </button>
  )
}

function isUserRole(role: string): boolean {
  return ['user', 'human', 'caller', 'customer'].includes(role.trim().toLowerCase())
}

function MessageBubble({ role, content }: { role: string; content: string }) {
  const isUser = isUserRole(role)
  return (
    <div className={`flex ${isUser ? 'justify-end' : 'justify-start'}`}>
      <div className={transcriptBubbleClass(isUser)}>
        <div className={transcriptMetaClass(isUser)}>
          <span>{isUser ? 'User' : role}</span>
        </div>
        <p className="text-sm leading-relaxed whitespace-pre-wrap">{content}</p>
      </div>
    </div>
  )
}

function StructuredValue({ value }: { value: unknown }) {
  const parsed = parseMaybeJson(value)
  if (parsed == null || parsed === '') {
    return <p className="text-sm text-gray-400">No data</p>
  }
  if (typeof parsed === 'string' || typeof parsed === 'number' || typeof parsed === 'boolean') {
    return <p className="whitespace-pre-wrap text-sm text-gray-900">{String(parsed)}</p>
  }
  if (Array.isArray(parsed)) {
    if (parsed.every((item) => typeof item !== 'object' || item == null)) {
      return (
        <ul className="list-disc space-y-1 pl-5 text-sm text-gray-900">
          {parsed.map((item, index) => (
            <li key={index}>{String(item)}</li>
          ))}
        </ul>
      )
    }
    return (
      <div className="space-y-2">
        {parsed.map((item, index) => (
          <div key={index} className="rounded-lg border border-gray-100 bg-gray-50 p-3">
            <StructuredValue value={item} />
          </div>
        ))}
      </div>
    )
  }
  const record = parsed as Record<string, unknown>
  return (
    <dl className="space-y-2">
      {Object.entries(record).map(([key, entry]) => (
        <div key={key} className="grid gap-1 sm:grid-cols-[140px_1fr]">
          <dt className="text-xs font-medium uppercase tracking-wide text-gray-500">{key}</dt>
          <dd className="min-w-0 text-sm text-gray-900">
            {entry && typeof entry === 'object' ? (
              <StructuredValue value={entry} />
            ) : (
              <span className="whitespace-pre-wrap break-words">{entry == null ? '—' : String(entry)}</span>
            )}
          </dd>
        </div>
      ))}
    </dl>
  )
}

export default function ObservationPayload({
  title,
  value,
  truncated,
}: {
  title: string
  value: unknown
  truncated?: boolean
}) {
  const [showRaw, setShowRaw] = useState(false)
  const parsed = useMemo(() => parseMaybeJson(value), [value])
  const messages = useMemo(() => extractChatMessages(parsed), [parsed])
  const raw = prettyValue(parsed)

  const missing = value == null || value === ''

  return (
    <div className="rounded-lg border border-gray-200 bg-white p-4 shadow">
      <div className="flex items-center justify-between gap-3">
        <h3 className="text-sm font-semibold text-gray-900">{title}</h3>
        {!missing && (
          <div className="flex items-center gap-1">
            <button
              type="button"
              className="rounded-md px-2 py-1 text-xs text-gray-500 hover:bg-gray-100 hover:text-gray-800"
              onClick={() => setShowRaw((current) => !current)}
            >
              {showRaw ? 'Formatted' : 'Raw JSON'}
            </button>
            <CopyButton value={raw} />
          </div>
        )}
      </div>
      {truncated && (
        <p className="mt-2 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
          This payload was truncated during import.
        </p>
      )}
      <div className="mt-3 max-h-[28rem] min-w-0 overflow-auto">
        {missing ? (
          <p className="rounded-md border border-dashed border-gray-200 bg-gray-50 px-3 py-6 text-center text-sm text-gray-500">
            No {title.toLowerCase()} payload was stored for this observation.
          </p>
        ) : showRaw ? (
          <pre className="max-w-full min-w-0 overflow-auto whitespace-pre-wrap break-all rounded bg-gray-50 p-3 text-xs text-gray-800">{raw}</pre>
        ) : messages ? (
          <div className="space-y-2">
            {messages.map((message, index) => (
              <MessageBubble key={`${message.role}-${index}`} role={message.role} content={message.content} />
            ))}
          </div>
        ) : (
          <StructuredValue value={parsed} />
        )}
      </div>
    </div>
  )
}
