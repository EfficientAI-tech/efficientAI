import type { ReactNode } from 'react'

/**
 * Keep the evaluation row panel in view and scroll only the table,
 * matching the call-import row detail split.
 */
export default function TraceEvaluationSplitLayout({
  panelOpen,
  list,
  panel,
}: {
  panelOpen: boolean
  list: ReactNode
  panel: ReactNode | null
}) {
  if (!panelOpen || !panel) {
    return <>{list}</>
  }

  return (
    <div className="flex h-[calc(100vh-4rem)] min-h-[52rem] flex-col gap-4 lg:flex-row lg:items-stretch">
      <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">{list}</div>
      <div className="flex h-full min-h-[52rem] w-full shrink-0 flex-col lg:min-h-0 lg:w-[32rem]">{panel}</div>
    </div>
  )
}
