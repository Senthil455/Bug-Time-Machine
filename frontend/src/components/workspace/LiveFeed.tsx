import { humanize } from '../../lib/format'
import type { FeedItem } from '../../lib/feed'

interface LiveFeedProps {
  items: FeedItem[]
}

/** Live SSE activity feed — `aria-live` so screen readers hear progress. */
export function LiveFeed({ items }: LiveFeedProps) {
  return (
    <div className="flex h-full flex-col">
      <div className="panel-header">
        <h2 className="text-sm font-semibold text-slate-200">Live activity</h2>
        <span className="chip border-sky-800 bg-sky-950/60 text-sky-300">
          <span
            className="h-1.5 w-1.5 animate-pulse-dot rounded-full bg-sky-400"
            aria-hidden="true"
          />
          SSE
        </span>
      </div>
      <div
        className="max-h-[460px] flex-1 overflow-y-auto px-4 py-3"
        aria-live="polite"
        aria-label="Live investigation activity"
      >
        {items.length === 0 ? (
          <p className="py-6 text-center text-xs text-slate-600">
            Waiting for live events… start the investigation to stream progress.
          </p>
        ) : (
          <ol className="space-y-3">
            {[...items].reverse().map((item) => (
              <li key={item.id} className="border-l-2 border-line pl-3">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="mono text-[11px] uppercase tracking-wide text-sky-500/90">
                    {humanize(item.stage)}
                  </span>
                  <span className="mono text-[10.5px] text-slate-600">{item.at}</span>
                </div>
                <p className="mt-0.5 text-[13px] leading-snug text-slate-300">{item.message}</p>
              </li>
            ))}
          </ol>
        )}
      </div>
    </div>
  )
}
