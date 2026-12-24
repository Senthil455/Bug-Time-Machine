import { Link } from 'react-router-dom'
import { ArrowRight, History } from 'lucide-react'
import { EvidenceKindChip } from '../badges'
import { EmptyState, ErrorState, LoadingState } from '../states'
import { useTimeline } from '../../api/queries'
import { formatDateTime, humanize } from '../../lib/format'

/** Last few timeline events — full page lives at `/investigations/:id/timeline`. */
export function TimelinePreview({ investigationId }: { investigationId: string | undefined }) {
  const timeline = useTimeline(investigationId)

  if (timeline.isLoading) return <LoadingState label="Loading timeline…" />
  if (timeline.isError) {
    return <ErrorState error={timeline.error} onRetry={() => void timeline.refetch()} />
  }

  const items = [...(timeline.data?.items ?? [])].slice(-8).reverse()

  if (items.length === 0) {
    return (
      <EmptyState
        icon={History}
        title="No timeline events yet"
        description="Chronological events appear here once the investigation starts."
      />
    )
  }

  return (
    <div>
      <ol className="space-y-3">
        {items.map((event, index) => (
          <li key={`${event.seq}-${index}`} className="flex gap-3">
            <div className="flex w-6 shrink-0 flex-col items-center pt-1">
              <span className="h-2 w-2 rounded-full bg-slate-600" aria-hidden="true" />
              {index < items.length - 1 ? (
                <span className="mt-1 w-px flex-1 bg-line" aria-hidden="true" />
              ) : null}
            </div>
            <div className="min-w-0 flex-1 pb-1">
              <div className="flex flex-wrap items-center gap-2">
                <EvidenceKindChip kind={event.kind} />
                <span className="mono text-[11.5px] text-slate-500">{humanize(event.stage)}</span>
                <span className="mono text-[11.5px] text-slate-600">
                  {formatDateTime(event.created_at)}
                </span>
              </div>
              <p className="mt-1 text-sm text-slate-300">{event.message}</p>
            </div>
          </li>
        ))}
      </ol>
      <Link
        to={`/investigations/${investigationId}/timeline`}
        className="mt-4 inline-flex items-center gap-1.5 text-[13px] font-medium text-sky-400 transition-colors hover:text-sky-300"
      >
        Open full time machine timeline
        <ArrowRight className="h-3.5 w-3.5" aria-hidden="true" />
      </Link>
    </div>
  )
}
