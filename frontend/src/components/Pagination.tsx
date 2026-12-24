import { ChevronLeft, ChevronRight } from 'lucide-react'

interface PaginationProps {
  page: number
  pageCount: number
  total: number
  onChange: (page: number) => void
  noun?: string
}

export function Pagination({ page, pageCount, total, onChange, noun = 'items' }: PaginationProps) {
  if (pageCount <= 1) {
    return (
      <p className="px-1 pt-3 text-xs text-slate-500">
        {total} {noun}
      </p>
    )
  }

  return (
    <nav
      className="flex items-center justify-between gap-3 px-1 pt-3"
      aria-label={`${noun} pagination`}
    >
      <p className="text-xs text-slate-500">
        Page {page} of {pageCount} · {total} {noun}
      </p>
      <div className="flex items-center gap-2">
        <button
          type="button"
          className="btn-secondary px-2.5 py-1.5 text-xs"
          onClick={() => onChange(page - 1)}
          disabled={page <= 1}
          aria-label={`Previous page of ${noun}`}
        >
          <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
          Prev
        </button>
        <button
          type="button"
          className="btn-secondary px-2.5 py-1.5 text-xs"
          onClick={() => onChange(page + 1)}
          disabled={page >= pageCount}
          aria-label={`Next page of ${noun}`}
        >
          Next
          <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>
    </nav>
  )
}
