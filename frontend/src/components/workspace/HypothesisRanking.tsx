import { ArrowRight, Brain } from 'lucide-react'
import { Link } from 'react-router-dom'
import { ConfidenceBar } from '../ConfidenceBar'
import { HypothesisStatusChip } from '../badges'
import { EmptyState, ErrorState, LoadingState } from '../states'
import { useHypotheses } from '../../api/queries'
import { useClientPagination } from '../../lib/useClientPagination'
import { Pagination } from '../Pagination'

interface HypothesisRankingProps {
  investigationId: string | undefined
  /** Cap the number of rows for compact previews. */
  limit?: number
}

/** Ranked hypothesis list — compact preview on the workspace, paginated full list. */
export function HypothesisRanking({ investigationId, limit }: HypothesisRankingProps) {
  const hypotheses = useHypotheses(investigationId)
  const all = [...(hypotheses.data?.items ?? [])].sort((a, b) => a.rank - b.rank)
  const isPreview = limit !== undefined
  const paginated = useClientPagination(all, limit ?? 10)
  const items = isPreview ? all.slice(0, limit) : paginated.pageItems

  if (hypotheses.isLoading) return <LoadingState label="Loading hypotheses…" />
  if (hypotheses.isError) {
    return <ErrorState error={hypotheses.error} onRetry={() => void hypotheses.refetch()} />
  }

  if (all.length === 0) {
    return (
      <EmptyState
        icon={Brain}
        title="No hypotheses yet"
        description="The agent ranks candidate root causes as evidence accumulates."
      />
    )
  }

  return (
    <div>
      <ol className="space-y-3">
        {items.map((hypothesis) => (
          <li key={hypothesis.id} className="rounded-lg border border-line bg-raised/50 px-4 py-3">
            <div className="flex flex-wrap items-center gap-2.5">
              <span className="mono flex h-6 min-w-6 items-center justify-center rounded border border-line bg-canvas px-1.5 text-[11.5px] text-slate-400">
                #{hypothesis.rank}
              </span>
              <span className="mono text-[12px] text-slate-500">{hypothesis.hypothesis_id}</span>
              <HypothesisStatusChip status={hypothesis.status} />
              <div className="ml-auto w-36">
                <ConfidenceBar value={hypothesis.confidence} basis={hypothesis.confidence_basis} showLabel={false} />
              </div>
            </div>
            <p className="mt-2.5 text-sm leading-snug text-slate-200">{hypothesis.description}</p>
            {(hypothesis.suspected_commit || hypothesis.suspected_file) && (
              <p className="mono mt-2 truncate text-[11.5px] text-slate-500" title={hypothesis.suspected_file ?? ''}>
                {hypothesis.suspected_commit ? `commit ${hypothesis.suspected_commit}` : null}
                {hypothesis.suspected_commit && hypothesis.suspected_file ? ' · ' : null}
                {hypothesis.suspected_file ?? null}
                {hypothesis.suspected_function ? ` → ${hypothesis.suspected_function}()` : null}
              </p>
            )}
          </li>
        ))}
      </ol>

      {!isPreview ? (
        <Pagination
          page={paginated.page}
          pageCount={paginated.pageCount}
          total={paginated.total}
          onChange={paginated.setPage}
          noun="hypotheses"
        />
      ) : all.length > (limit ?? 0) ? (
        <Link
          to={`/investigations/${investigationId}/hypotheses`}
          className="mt-4 inline-flex items-center gap-1.5 text-[13px] font-medium text-sky-400 transition-colors hover:text-sky-300"
        >
          Open hypothesis explorer ({all.length})
          <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
        </Link>
      ) : null}
    </div>
  )
}
