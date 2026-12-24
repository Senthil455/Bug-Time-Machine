import { useRef, useState, type KeyboardEvent as ReactKeyboardEvent } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import { Brain, FlaskConical, FileText, GitBranch, History, Play, Square } from 'lucide-react'
import {
  queryKeys,
  useCancelInvestigation,
  useIncident,
  useInvestigationEvents,
  useInvestigation,
  useStartInvestigation,
} from '../api/queries'
import { errorCode, errorMessage } from '../api/client'
import type { SseStatus } from '../api/types'
import { InvestigationStatusBadge, SeverityBadge } from '../components/badges'
import { PageHeader } from '../components/PageHeader'
import { Panel } from '../components/Panel'
import { ErrorState, LoadingState } from '../components/states'
import { useToast } from '../components/toast/toastContext'
import { LiveFeed } from '../components/workspace/LiveFeed'
import { TimelinePreview } from '../components/workspace/TimelinePreview'
import { EvidenceList } from '../components/workspace/EvidenceList'
import { CommitsTable } from '../components/workspace/CommitsTable'
import { HypothesisRanking } from '../components/workspace/HypothesisRanking'
import { formatDateTime, formatDuration, humanize } from '../lib/format'
import { toFeedItem, type FeedItem } from '../lib/feed'
import { useQueryClient } from '@tanstack/react-query'

const TABS = [
  { key: 'timeline', label: 'Timeline', icon: History },
  { key: 'evidence', label: 'Evidence', icon: Brain },
  { key: 'commits', label: 'Commits', icon: GitBranch },
  { key: 'hypotheses', label: 'Hypotheses', icon: Brain },
] as const

type TabKey = (typeof TABS)[number]['key']

export function InvestigationWorkspacePage() {
  const { id } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const toast = useToast()

  const investigation = useInvestigation(id)
  const incident = useIncident(investigation.data?.incident_id)

  const [tab, setTab] = useState<TabKey>('timeline')
  const [feed, setFeed] = useState<FeedItem[]>([])
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([])

  const start = useStartInvestigation(id)
  const cancel = useCancelInvestigation(id)

  useInvestigationEvents(id, {
    onEvent: (payload, event) => {
      if (event === 'status') {
        const status = (payload as Partial<SseStatus>).status
        if (status && id) {
          void queryClient.invalidateQueries({ queryKey: queryKeys.investigation(id) })
          void queryClient.invalidateQueries({ queryKey: queryKeys.metrics })
          toast.push({ tone: 'info', message: `Investigation status: ${String(status)}` })
        }
        return
      }
      const item = toFeedItem(payload)
      if (item) {
        setFeed((current) => [...current, item].slice(-100))
      }
    },
  })

  function onTabKeyDown(event: ReactKeyboardEvent<HTMLButtonElement>, index: number) {
    let next = -1
    if (event.key === 'ArrowRight') next = (index + 1) % TABS.length
    else if (event.key === 'ArrowLeft') next = (index - 1 + TABS.length) % TABS.length
    else if (event.key === 'Home') next = 0
    else if (event.key === 'End') next = TABS.length - 1
    if (next >= 0) {
      event.preventDefault()
      setTab(TABS[next].key)
      tabRefs.current[next]?.focus()
    }
  }

  if (investigation.isLoading) {
    return (
      <div className="panel">
        <LoadingState label="Loading investigation…" />
      </div>
    )
  }

  if (investigation.isError || !investigation.data) {
    return (
      <div className="space-y-4">
        <PageHeader title="Investigation" backTo="/" backLabel="Dashboard" />
        <ErrorState
          error={investigation.error}
          onRetry={() => void investigation.refetch()}
          title="Could not load this investigation"
        />
      </div>
    )
  }

  const detail = investigation.data
  const incidentData = incident.data
  const canStart = detail.status === 'draft' || detail.status === 'failed' || detail.status === 'cancelled'
  const canCancel = detail.status === 'draft' || detail.status === 'running'

  async function onStart() {
    if (!id) return
    try {
      await start.mutateAsync()
      toast.push({ tone: 'success', message: 'Investigation started' })
    } catch (error) {
      toast.push({ tone: 'error', message: errorMessage(error), detail: errorCode(error) ?? undefined })
    }
  }

  async function onCancel() {
    if (!id) return
    try {
      await cancel.mutateAsync()
      toast.push({ tone: 'info', message: 'Investigation cancelled' })
    } catch (error) {
      toast.push({ tone: 'error', message: errorMessage(error), detail: errorCode(error) ?? undefined })
    }
  }

  return (
    <div>
      <PageHeader
        title={incidentData?.title ?? 'Investigation'}
        description={incidentData?.description}
        backTo="/"
        backLabel="Dashboard"
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              className="btn-primary"
              onClick={() => void onStart()}
              disabled={!canStart || start.isPending}
            >
              <Play className="h-4 w-4" aria-hidden="true" />
              Start investigation
            </button>
            <button
              type="button"
              className="btn-danger"
              onClick={() => void onCancel()}
              disabled={!canCancel || cancel.isPending}
            >
              <Square className="h-4 w-4" aria-hidden="true" />
              Cancel
            </button>
          </div>
        }
      />

      <div className="panel mb-5 px-4 py-4">
        <div className="flex flex-wrap items-center gap-3">
          <InvestigationStatusBadge status={detail.status} />
          {incidentData ? <SeverityBadge severity={incidentData.severity} /> : null}
          <span className="flex items-center gap-1.5 text-sm text-slate-400">
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                detail.status === 'running' ? 'animate-pulse-dot bg-sky-400' : 'bg-slate-600'
              }`}
              aria-hidden="true"
            />
            Stage: <span className="text-slate-200">{humanize(detail.current_stage)}</span>
          </span>
          <span className="mono ml-auto text-[11.5px] text-slate-600">{detail.id}</span>
        </div>

        <dl className="mt-4 grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2 xl:grid-cols-4">
          <div>
            <dt className="text-[11.5px] uppercase tracking-wider text-slate-600">Created</dt>
            <dd className="mono mt-1 text-slate-300">{formatDateTime(detail.created_at)}</dd>
          </div>
          <div>
            <dt className="text-[11.5px] uppercase tracking-wider text-slate-600">Started</dt>
            <dd className="mono mt-1 text-slate-300">{formatDateTime(detail.started_at)}</dd>
          </div>
          <div>
            <dt className="text-[11.5px] uppercase tracking-wider text-slate-600">Completed</dt>
            <dd className="mono mt-1 text-slate-300">{formatDateTime(detail.completed_at)}</dd>
          </div>
          <div>
            <dt className="text-[11.5px] uppercase tracking-wider text-slate-600">Duration</dt>
            <dd className="mono mt-1 text-slate-300">{formatDuration(detail.duration_seconds)}</dd>
          </div>
        </dl>

        {detail.error ? (
          <div
            role="alert"
            className="mt-4 rounded-md border border-red-900/70 bg-red-950/30 px-3 py-2.5 text-sm text-red-300"
          >
            {detail.error}
          </div>
        ) : null}
      </div>

      <div className="grid gap-5 xl:grid-cols-3">
        <div className="xl:col-span-2">
          <div
            role="tablist"
            aria-label="Investigation panels"
            className="flex gap-5 border-b border-line"
          >
            {TABS.map(({ key, label, icon: Icon }, index) => (
              <button
                key={key}
                ref={(element) => {
                  tabRefs.current[index] = element
                }}
                type="button"
                role="tab"
                id={`tab-${key}`}
                aria-selected={tab === key}
                aria-controls={`panel-${key}`}
                tabIndex={tab === key ? 0 : -1}
                className="tab-button flex items-center gap-1.5"
                onClick={() => setTab(key)}
                onKeyDown={(event) => onTabKeyDown(event, index)}
              >
                <Icon className="h-3.5 w-3.5" aria-hidden="true" />
                {label}
              </button>
            ))}
          </div>

          <div
            role="tabpanel"
            id={`panel-${tab}`}
            aria-labelledby={`tab-${tab}`}
            tabIndex={0}
            className="mt-4"
          >
            {tab === 'timeline' ? <TimelinePreview investigationId={id} /> : null}
            {tab === 'evidence' ? <EvidenceList investigationId={id} /> : null}
            {tab === 'commits' ? <CommitsTable investigationId={id} /> : null}
            {tab === 'hypotheses' ? <HypothesisRanking investigationId={id} limit={5} /> : null}
          </div>
        </div>

        <div className="space-y-5">
          <div className="panel overflow-hidden">
            <LiveFeed items={feed} />
          </div>

          <Panel
            title="Quick links"
            description="Jump to a dedicated view of this investigation"
            bodyClassName="px-4 py-3"
          >
            <div className="grid gap-2">
              {[
                { to: `/investigations/${id}/timeline`, label: 'Time machine timeline', icon: History },
                { to: `/investigations/${id}/hypotheses`, label: 'Hypothesis explorer', icon: Brain },
                { to: `/investigations/${id}/lab`, label: 'Reproduction lab', icon: FlaskConical },
                { to: `/investigations/${id}/report`, label: 'Investigation report', icon: FileText },
              ].map(({ to, label, icon: Icon }) => (
                <button
                  key={to}
                  type="button"
                  className="flex items-center justify-between gap-2 rounded-md border border-line bg-raised/50 px-3 py-2 text-left text-sm text-slate-300 transition-colors hover:border-slate-600 hover:text-slate-100"
                  onClick={() => navigate(to)}
                >
                  <span className="flex items-center gap-2">
                    <Icon className="h-3.5 w-3.5 text-slate-500" aria-hidden="true" />
                    {label}
                  </span>
                  <span aria-hidden="true" className="text-slate-600">
                    →
                  </span>
                </button>
              ))}
            </div>
          </Panel>
        </div>
      </div>
    </div>
  )
}
