import { useEffect, useMemo, useRef, useState } from 'react'
import { useParams } from 'react-router-dom'
import { Check, ChevronRight, History, X } from 'lucide-react'
import { useInvestigationEvents, useTimeline } from '../api/queries'
import type { SseProgress, TimelineEvent } from '../api/types'
import { PageHeader } from '../components/PageHeader'
import { Panel } from '../components/Panel'
import { JsonBlock } from '../components/JsonBlock'
import { ErrorState, LoadingState } from '../components/states'
import { EvidenceKindChip } from '../components/badges'
import { formatDateTime, humanize } from '../lib/format'
import { evidenceKindMeta } from '../lib/kinds'

/** Legend entries in the order they are displayed. */
const LEGEND: Array<{ kind: string }> = [
  { kind: 'verified_fact' },
  { kind: 'observed_event' },
  { kind: 'correlation' },
  { kind: 'hypothesis' },
  { kind: 'validated' },
]

function EventMarker({ kind, className = '' }: { kind: string; className?: string }) {
  const meta = evidenceKindMeta(kind)
  if (meta.icon === 'check') {
    return (
      <span
        className={`flex h-4 w-4 items-center justify-center rounded-full bg-emerald-500 text-emerald-950 ring-4 ring-canvas ${className}`}
        aria-hidden="true"
      >
        <Check className="h-2.5 w-2.5" strokeWidth={4} />
      </span>
    )
  }
  return (
    <span
      className={`h-3 w-3 rounded-full ring-4 ring-canvas ${meta.dotClass} ${className}`}
      aria-hidden="true"
    />
  )
}

function Legend() {
  return (
    <ul className="flex flex-wrap items-center gap-x-4 gap-y-2">
      {LEGEND.map(({ kind }) => {
        const meta = evidenceKindMeta(kind)
        return (
          <li key={kind} className="flex items-center gap-1.5">
            <EventMarker kind={kind} className="!ring-0" />
            <span className="text-[11.5px] text-slate-400">{meta.label}</span>
          </li>
        )
      })}
    </ul>
  )
}

interface DrawerProps {
  event: TimelineEvent
  onClose: () => void
}

function EventDrawer({ event, onClose }: DrawerProps) {
  const closeRef = useRef<HTMLButtonElement>(null)
  const meta = evidenceKindMeta(event.kind)

  useEffect(() => {
    closeRef.current?.focus()
    const onKeyDown = (keydownEvent: KeyboardEvent) => {
      if (keydownEvent.key === 'Escape') onClose()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [onClose])

  return (
    <>
      <div
        className="fixed inset-0 z-40 bg-black/55"
        onClick={onClose}
        aria-hidden="true"
      />
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={`Timeline event ${event.seq} detail`}
        className="fixed inset-y-0 right-0 z-50 flex w-full max-w-[460px] flex-col border-l border-line bg-panel shadow-2xl shadow-black/60"
      >
        <div className="flex items-center justify-between gap-3 border-b border-line px-5 py-4">
          <div>
            <p className="text-[11.5px] uppercase tracking-wider text-slate-600">Event detail</p>
            <p className="mono mt-0.5 text-sm text-slate-200">#{event.seq}</p>
          </div>
          <button
            ref={closeRef}
            type="button"
            className="rounded-md border border-line bg-raised p-2 text-slate-400 hover:text-slate-200"
            onClick={onClose}
            aria-label="Close event detail"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto px-5 py-5">
          <div className="flex flex-wrap items-center gap-2">
            <EvidenceKindChip kind={event.kind} />
            <span className="chip border-slate-700 bg-slate-900/70 text-slate-400">
              {humanize(event.stage)}
            </span>
          </div>

          <div>
            <h3 className="text-[11.5px] uppercase tracking-wider text-slate-600">Message</h3>
            <p className="mt-1.5 text-sm leading-relaxed text-slate-200">{event.message}</p>
          </div>

          <div>
            <h3 className="text-[11.5px] uppercase tracking-wider text-slate-600">Occurred at</h3>
            <p className="mono mt-1.5 text-sm text-slate-300">{formatDateTime(event.created_at)}</p>
          </div>

          <div>
            <h3 className="text-[11.5px] uppercase tracking-wider text-slate-600">Data</h3>
            <JsonBlock
              value={event.data ?? {}}
              label="Event data"
              className="mt-1.5"
              maxHeight="320px"
            />
          </div>

          <p className="mono text-[11.5px] text-slate-600">kind · {meta.label.toLowerCase()}</p>
        </div>
      </aside>
    </>
  )
}

export function TimelinePage() {
  const { id } = useParams()
  const timeline = useTimeline(id)
  const [liveEvents, setLiveEvents] = useState<TimelineEvent[]>([])
  const [selected, setSelected] = useState<TimelineEvent | null>(null)

  useInvestigationEvents(id, {
    onEvent: (payload, event) => {
      if (event === 'status') return
      const progress = payload as Partial<SseProgress> | null
      if (!progress || typeof progress !== 'object' || typeof progress.message !== 'string') return
      setLiveEvents((current) => [
        ...current,
        {
          seq: 1_000_000 + current.length,
          stage: progress.stage ?? 'progress',
          kind: progress.kind ?? 'observed_event',
          message: progress.message ?? '',
          data: progress.data,
          created_at: progress.created_at ?? new Date().toISOString(),
        },
      ])
    },
  })

  const events = useMemo(() => {
    const base = timeline.data?.items ?? []
    const baseKeys = new Set(base.map((event) => `${event.seq}:${event.message}`))
    const merged = [...base, ...liveEvents.filter((event) => !baseKeys.has(`${event.seq}:${event.message}`))]
    return merged.sort((a, b) => {
      const seqDiff = a.seq - b.seq
      if (seqDiff !== 0) return seqDiff
      return Date.parse(a.created_at) - Date.parse(b.created_at)
    })
  }, [timeline.data, liveEvents])

  return (
    <div>
      <PageHeader
        title="Time machine timeline"
        description="Every event of this investigation, in chronological order, colour-coded by evidence class."
        backTo={`/investigations/${id}`}
        backLabel="Investigation workspace"
      />

      <Panel
        title="Legend"
        description="Click any event to inspect its raw payload"
        actions={
          <span className="mono text-[11.5px] text-slate-600">{events.length} events</span>
        }
      >
        <Legend />
      </Panel>

      <div className="panel mt-5 px-4 py-4">
        {timeline.isLoading ? (
          <LoadingState label="Loading timeline…" />
        ) : timeline.isError ? (
          <ErrorState error={timeline.error} onRetry={() => void timeline.refetch()} />
        ) : events.length === 0 ? (
          <div className="flex flex-col items-center gap-3 px-4 py-14 text-center">
            <History className="h-7 w-7 text-slate-600" aria-hidden="true" />
            <p className="text-sm font-semibold text-slate-300">No events recorded yet</p>
            <p className="max-w-md text-sm text-slate-500">
              The timeline fills in as the forensic agent runs — start the investigation from its
              workspace to stream events live.
            </p>
          </div>
        ) : (
          <ol className="relative">
            {events.map((event, index) => {
              const meta = evidenceKindMeta(event.kind)
              const isLast = index === events.length - 1
              return (
                <li key={`${event.seq}-${index}`} className="relative">
                  {!isLast ? (
                    <span
                      className="absolute left-[11px] top-5 h-[calc(100%-10px)] w-px bg-line"
                      aria-hidden="true"
                    />
                  ) : null}
                  <button
                    type="button"
                    className="group flex w-full gap-4 rounded-md px-1 py-2.5 text-left transition-colors hover:bg-raised/60"
                    onClick={() => setSelected(event)}
                    aria-label={`Open detail for event ${event.seq}: ${event.message}`}
                  >
                    <span className="relative mt-1 flex h-3.5 w-3.5 shrink-0 items-center justify-center">
                      <EventMarker kind={event.kind} />
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex flex-wrap items-center gap-2">
                        <EvidenceKindChip kind={event.kind} />
                        <span className="mono text-[11.5px] text-slate-500">
                          {humanize(event.stage)}
                        </span>
                        <span className="mono ml-auto text-[11.5px] text-slate-600">
                          {formatDateTime(event.created_at)}
                        </span>
                      </span>
                      <span className="mt-1.5 block text-sm leading-snug text-slate-300">
                        {event.message}
                      </span>
                      <span className="sr-only">{meta.label}</span>
                    </span>
                    <ChevronRight
                      className="mt-1 h-4 w-4 shrink-0 text-slate-700 transition-colors group-hover:text-slate-400"
                      aria-hidden="true"
                    />
                  </button>
                </li>
              )
            })}
          </ol>
        )}
      </div>

      {selected ? <EventDrawer event={selected} onClose={() => setSelected(null)} /> : null}
    </div>
  )
}
