import { Brain } from 'lucide-react'
import { useParams } from 'react-router-dom'
import { useHypotheses } from '../api/queries'
import { PageHeader } from '../components/PageHeader'
import { Panel } from '../components/Panel'
import { Pagination } from '../components/Pagination'
import { EmptyState, ErrorState, LoadingState } from '../components/states'
import { HypothesisCard } from '../components/HypothesisCard'
import { useClientPagination } from '../lib/useClientPagination'

const PAGE_SIZE = 6

export function HypothesesPage() {
  const { id } = useParams()

  const hypotheses = useHypotheses(id)
  const all = [...(hypotheses.data?.items ?? [])].sort((a, b) => a.rank - b.rank)
  const pagination = useClientPagination(all, PAGE_SIZE)

  return (
    <div>
      <PageHeader
        title="Hypothesis explorer"
        description="Candidate root causes ranked by confidence, with the evidence for and against each one."
        backTo={`/investigations/${id ?? ''}`}
        backLabel="Investigation workspace"
      />

      <div className="space-y-5">
        {hypotheses.isLoading ? (
          <div className="panel">
            <LoadingState label="Loading hypotheses…" />
          </div>
        ) : hypotheses.isError ? (
          <ErrorState error={hypotheses.error} onRetry={() => void hypotheses.refetch()} />
        ) : all.length === 0 ? (
          <EmptyState
            icon={Brain}
            title="No hypotheses have been proposed yet"
            description="Once the agent correlates commits, logs and experiments, ranked hypotheses appear here with confidence labels."
          />
        ) : (
          <>
            <Panel
              title="Ranking"
              description={`${all.length} hypotheses · sorted by rank`}
              actions={
                <span className="chip border-violet-800 bg-violet-950/60 text-violet-300">
                  AI-generated
                </span>
              }
              bodyClassName="px-4 py-3"
            >
              <p className="text-[13px] text-slate-400">
                Confidence bars are labelled{' '}
                <span className="text-amber-300">heuristic estimate</span> until an experiment{' '}
                <span className="text-emerald-300">validates</span> the hypothesis. Evidence lists
                show what supports and what contradicts each claim.
              </p>
            </Panel>

            <div className="grid gap-52xl:grid-cols-2">
              {pagination.pageItems.map((hypothesis) => (
                <HypothesisCard key={hypothesis.id} hypothesis={hypothesis} />
              ))}
            </div>

            <Pagination
              page={pagination.page}
              pageCount={pagination.pageCount}
              total={pagination.total}
              onChange={pagination.setPage}
              noun="hypotheses"
            />
          </>
        )}
      </div>
    </div>
  )
}
