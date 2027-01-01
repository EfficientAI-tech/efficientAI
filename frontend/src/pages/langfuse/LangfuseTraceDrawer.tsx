import { useEffect } from 'react'
import { createPortal } from 'react-dom'
import { AnimatePresence, motion } from 'framer-motion'
import { useBodyScrollLock } from '../../hooks/useBodyScrollLock'
import LangfuseTraceDetailPanel from './LangfuseTraceDetailPanel'

export default function LangfuseTraceDrawer({
  open,
  traceId,
  onClose,
  showEvaluation = true,
}: {
  open: boolean
  traceId: string | null
  onClose: () => void
  showEvaluation?: boolean
}) {
  useBodyScrollLock(open && Boolean(traceId))

  useEffect(() => {
    if (!open) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, onClose])

  if (typeof document === 'undefined') return null

  return createPortal(
    <AnimatePresence>
      {open && traceId && (
        <>
          <motion.button
            type="button"
            aria-label="Close trace detail"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.2 }}
            className="fixed inset-0 z-[100] bg-gray-900/45 backdrop-blur-[1px] overscroll-none touch-none"
            onClick={onClose}
          />
          <motion.aside
            role="dialog"
            aria-modal="true"
            aria-label="Langfuse trace detail"
            initial={{ x: '100%' }}
            animate={{ x: 0 }}
            exit={{ x: '100%' }}
            transition={{ type: 'spring', damping: 32, stiffness: 320 }}
            className="fixed top-0 right-0 bottom-0 z-[101] flex h-[100dvh] w-full flex-col overflow-hidden overscroll-contain border-l border-gray-200 bg-white shadow-2xl md:w-[60vw]"
          >
            <LangfuseTraceDetailPanel
              traceId={traceId}
              onClose={onClose}
              variant="drawer"
              showEvaluation={showEvaluation}
            />
          </motion.aside>
        </>
      )}
    </AnimatePresence>,
    document.body,
  )
}
