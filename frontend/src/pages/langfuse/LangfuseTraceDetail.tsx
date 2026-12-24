import { useParams } from 'react-router-dom'
import LangfuseTraceDetailPanel from './LangfuseTraceDetailPanel'

export default function LangfuseTraceDetail() {
  const { traceId } = useParams()
  if (!traceId) return null
  return <LangfuseTraceDetailPanel traceId={traceId} variant="page" />
}
