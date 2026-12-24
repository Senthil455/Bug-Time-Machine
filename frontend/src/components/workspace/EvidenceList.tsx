import { FileSearch } from 'lucide-react'
import { EvidenceKindChip } from '../badges'
import { EmptyState, ErrorState, LoadingState } from '../states'
import { Pagination } from '../Pagination'
import { useEvidence } from '../../api/queries'
import { formatDateTime, humanize } from '../../lib/format'
import { useClientPagination } from '../../lib/useClientPagination'

export function EvidenceList({ investigationId }: { investigationId: string | undefined }) {
  const evidence = useEvidence(investigationId)
  const items = evidence.data?.items ?? []
  const pagination = useClientPagination(items, 8)

  if (evidence.isLoading) return <LoadingState label="Loading evidence…" />
  if (evidence.isError) {
    return <ErrorState error={evidence.error} onRetry={() => void evidence.refetch()} />
  }

  if (items.length === 0) {
    return (
      <EmptyState
        icon={FileSearch}
        title="No evidence collected yet"
        description="Verified facts, observations and correlations surface here during the run."
      />
    )
  }

  return (
    <div>
      <ul className="space-y-3">
        {pagination.pageItems.map((item) => (
          <li key={item.id} className="rounded-lg border border-line bg-raised/50 px-4 py-3">
            <div className="flex flex-wrap items-center gap-2">
              <EvidenceKindChip kind={item.kind} />
              <span className="chip border-slate-700 bg-slate-900/70 text-slate-400">
                {item.source}
              </span>
              <span className="mono ml-auto text-[11.5px] text-slate-600">
                {formatDateTime(item.occurred_at ?? item.created_at)}
              </span>
            </div>
            <p className="mt-2 text-sm text-slate-200">{item.summary}</p>
            {item.excerpt ? (
              <pre className="log-block mt-2 max-h-32" aria-label="Evidence excerpt">
                {item.excerpt}
              </pre>
            ) : null}
            {Object.keys(item.origin ?? {}).length > 0 ? (
              <p className="mono mt-2 text-[11.5px] text-slate-600">
                origin · {humanize(Object.keys(item.origin).join(', '))}
              </p>
            ) : null}
          </li>
        ))}
      </ul>
      <Pagination
        page={pagination.page}
        pageCount={pagination.pageCount}
        total={pagination.total}
        onChange={pagination.setPage}
        noun="evidence items"
      />
    </div>
  )
}
