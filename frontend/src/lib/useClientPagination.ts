import { useEffect, useState } from 'react'

export interface ClientPagination<T> {
  /** Items for the current (clamped) page. */
  pageItems: T[]
  page: number
  pageCount: number
  total: number
  setPage: (page: number) => void
  next: () => void
  previous: () => void
  canNext: boolean
  canPrevious: boolean
}

/**
 * Client-side pagination for array payloads (metrics lists, `{items}` responses).
 */
export function useClientPagination<T>(items: T[], pageSize: number): ClientPagination<T> {
  const [page, setPage] = useState(1)
  const total = items.length
  const pageCount = Math.max(1, Math.ceil(total / pageSize))
  const safePage = Math.min(page, pageCount)

  useEffect(() => {
    if (page > pageCount) setPage(pageCount)
  }, [page, pageCount])

  const start = (safePage - 1) * pageSize
  const pageItems = items.slice(start, start + pageSize)

  return {
    pageItems,
    page: safePage,
    pageCount,
    total,
    setPage,
    next: () => setPage((current) => Math.min(current + 1, pageCount)),
    previous: () => setPage((current) => Math.max(current - 1, 1)),
    canNext: safePage < pageCount,
    canPrevious: safePage > 1,
  }
}
