import ReactMarkdown from 'react-markdown'

/** Recon and judge text sometimes uses `## Section` headings like agent profile summaries. */
export function summarySections(summary: string): { title: string; body: string }[] | null {
  if (!summary.includes('##')) return null
  const chunks = summary
    .split(/##\s+/)
    .map((part) => part.trim())
    .filter(Boolean)
  const sections = chunks
    .map((chunk) => {
      const newline = chunk.indexOf('\n')
      if (newline === -1) {
        return { title: chunk.replace(/[:#]+$/g, '').trim(), body: '' }
      }
      return {
        title: chunk.slice(0, newline).replace(/[:#]+$/g, '').trim(),
        body: chunk.slice(newline + 1).trim(),
      }
    })
    .filter((section) => section.title)
  return sections.length ? sections : null
}

function stripCodeFences(text: string): string {
  const trimmed = text.trim()
  const full = trimmed.match(/^```[\w]*\n?([\s\S]*?)```\s*$/)
  if (full) return full[1].trim()
  const open = trimmed.match(/^```[\w]*\n?([\s\S]*)$/)
  if (open) return open[1].trim()
  return trimmed
}

export const RED_TEAM_PROSE =
  'prose prose-sm max-w-none prose-headings:font-semibold prose-headings:text-gray-900 prose-p:my-1.5 prose-p:leading-relaxed prose-p:text-gray-700 prose-strong:text-gray-900 prose-code:text-gray-800 prose-code:bg-gray-100 prose-code:px-1 prose-code:py-0.5 prose-code:rounded prose-pre:bg-gray-900 prose-pre:text-gray-100 prose-ul:my-2 prose-ol:my-2 prose-li:text-gray-700'

export function RedTeamFormattedText({ text }: { text: string }) {
  const source = stripCodeFences(text)
  const sections = summarySections(source)
  if (sections) {
    return (
      <div className="space-y-3">
        {sections.map((section) => (
          <div key={section.title}>
            <div className="text-xs font-semibold uppercase tracking-wide text-gray-500">{section.title}</div>
            {section.body ? (
              <div className={`mt-1 ${RED_TEAM_PROSE}`}>
                <ReactMarkdown>{section.body}</ReactMarkdown>
              </div>
            ) : null}
          </div>
        ))}
      </div>
    )
  }
  return (
    <div className={RED_TEAM_PROSE}>
      <ReactMarkdown>{source}</ReactMarkdown>
    </div>
  )
}