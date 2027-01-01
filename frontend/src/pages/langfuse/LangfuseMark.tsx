export default function LangfuseMark({
  className = 'h-4 w-4',
  withLabel = false,
  label = 'Langfuse',
}: {
  className?: string
  withLabel?: boolean
  label?: string
}) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <img src="/langfuse.svg" alt="" className={`${className} shrink-0 object-contain`} />
      {withLabel ? <span>{label}</span> : null}
    </span>
  )
}
