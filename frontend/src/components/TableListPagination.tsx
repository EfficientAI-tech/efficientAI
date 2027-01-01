import Button from './Button'

const DEFAULT_PAGE_SIZE_OPTIONS = [50, 100, 200]

export default function TableListPagination({
  page,
  pageCount,
  total,
  pageSize,
  onPrev,
  onNext,
  pageSizeOptions,
  onPageSizeChange,
}: {
  page: number
  pageCount: number
  total: number
  pageSize: number
  onPrev: () => void
  onNext: () => void
  pageSizeOptions?: readonly number[]
  onPageSizeChange?: (pageSize: number) => void
}) {
  const showPageSize = Boolean(onPageSizeChange)
  if (total === 0) return null
  if (!showPageSize && (pageCount <= 1 || total === 0)) return null

  const start = (page - 1) * pageSize + 1
  const end = Math.min(total, page * pageSize)
  const options = pageSizeOptions || DEFAULT_PAGE_SIZE_OPTIONS

  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-gray-200 px-4 py-4 text-sm">
      <p className="text-gray-500">
        Showing {start}–{end} of {total} · Page {page} of {pageCount}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        {showPageSize ? (
          <label className="flex items-center gap-2 text-gray-600">
            <span className="whitespace-nowrap">Rows per page</span>
            <select
              value={pageSize}
              onChange={(event) => onPageSizeChange?.(Number(event.target.value))}
              className="rounded-md border border-gray-300 px-2 py-1.5 text-sm"
              aria-label="Rows per page"
            >
              {options.map((size) => (
                <option key={size} value={size}>
                  {size}
                </option>
              ))}
            </select>
          </label>
        ) : null}
        <Button variant="outline" size="sm" disabled={page <= 1} onClick={onPrev}>
          Previous
        </Button>
        <Button variant="outline" size="sm" disabled={page >= pageCount} onClick={onNext}>
          Next
        </Button>
      </div>
    </div>
  )
}
