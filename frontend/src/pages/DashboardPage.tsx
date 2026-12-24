import { Activity, BadgeCheck, CircleHelp, Layers, RefreshCw, Siren, Timer } from 'lucide-react'
import { Link } from 'react-router-dom'
import { Cell, Pie, PieChart, ResponsiveContainer } from 'recharts'
import { useMetrics } from '../api/queries'
import { PageHeader } from '../components/PageHeader'
import { Panel } from '../components/Panel'
import { StatCard } from '../components/StatCard'
import { InvestigationStatusBadge, SeverityBadge } from '../components/badges'
import { EmptyState, ErrorState, LoadingState } from '../components/states'
import { formatDate, formatDuration, humanize, shortId, toPercent } from '../lib/format'

function SuccessRateChart({ rate }: { rate: number }) {
  const percent = toPercent(rate)
  const data = [
    { name: 'Validated root cause', value: percent },
    { name: 'Unresolved', value: Math.round((100 - percent) * 10) / 10 },
  ]

  return (
    <div>
      <div className="relative h-44 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie
              data={data}
              dataKey="value"
              nameKey="name"
              innerRadius={54}
              outerRadius={80}
              paddingAngle={2}
              stroke="none"
              isAnimationActive={false}
            >
              <Cell fill="#10b981" />
              <Cell fill="#1f2937" />
            </Pie>
          </PieChart>
        </ResponsiveContainer>
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-2xl font-semibold tabular-nums text-slate-100">{percent}%</span>
          <span className="text-[11px] uppercase tracking-wide text-slate-500">success rate</span>
        </div>
      </div>
      <ul className="mt-3 space-y-1.5 text-xs">
        <li className="flex items-center gap-2 text-slate-400">
          <span className="h-2 w-2 rounded-full bg-emerald-500" aria-hidden="true" />
          Validated root cause
        </li>
        <li className="flex items-center gap-2 text-slate-400">
          <span className="h-2 w-2 rounded-full bg-slate-700" aria-hidden="true" />
          Unresolved
        </li>
      </ul>
    </div>
  )
}

export function DashboardPage() {
  const metrics = useMetrics()

  if (metrics.isLoading) {
    return (
      <div className="panel">
        <LoadingState label="Loading investigation metrics…" />
      </div>
    )
  }

  if (metrics.isError || !metrics.data) {
    return (
      <div className="space-y-4">
        <PageHeader title="Dashboard" description="System-wide investigation metrics" />
        <ErrorState error={metrics.error} onRetry={() => void metrics.refetch()} />
      </div>
    )
  }

  const data = metrics.data
  const incidents = data.recent_incidents ?? []
  const activity = data.recent_activity ?? []

  return (
    <div>
      <PageHeader
        title="Dashboard"
        description="System-wide view of failure investigations, hypotheses and outcomes."
        actions={
          <button
            type="button"
            className="btn-secondary"
            onClick={() => void metrics.refetch()}
            disabled={metrics.isFetching}
          >
            <RefreshCw
              className={`h-3.5 w-3.5 ${metrics.isFetching ? 'animate-spin' : ''}`}
              aria-hidden="true"
            />
            Refresh
          </button>
        }
      />

      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
        <StatCard
          label="Total investigations"
          value={String(data.total_investigations)}
          icon={Layers}
          tone="neutral"
        />
        <StatCard
          label="Active"
          value={String(data.active_investigations)}
          hint="currently running"
          icon={Activity}
          tone="sky"
        />
        <StatCard
          label="Validated hypotheses"
          value={String(data.validated_hypotheses)}
          hint="confirmed root causes"
          icon={BadgeCheck}
          tone="emerald"
        />
        <StatCard
          label="Inconclusive"
          value={String(data.inconclusive_investigations)}
          hint="needs more evidence"
          icon={CircleHelp}
          tone="amber"
        />
        <StatCard
          label="Avg duration"
          value={formatDuration(data.avg_duration_seconds)}
          hint="per investigation"
          icon={Timer}
          tone="violet"
        />
      </div>

      <div className="mt-5 grid gap-5 xl:grid-cols-3">
        <div className="space-y-5 xl:col-span-2">
          <Panel
            title="Recent incidents"
            description={`${incidents.length} most recent`}
            actions={
              <Link to="/new" className="btn-secondary px-2.5 py-1.5 text-xs">
                New incident
              </Link>
            }
          >
            {incidents.length === 0 ? (
              <EmptyState
                icon={Siren}
                title="No incidents recorded yet"
                description="Create the first incident to start a forensic investigation."
              />
            ) : (
              <ul className="divide-y divide-line">
                {incidents.map((incident) => (
                  <li key={incident.id} className="flex items-start gap-3 py-3 first:pt-0 last:pb-0">
                    <SeverityBadge severity={incident.severity} />
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-sm font-medium text-slate-200" title={incident.title}>
                        {incident.title}
                      </p>
                      <p className="mono mt-1 truncate text-slate-500" title={incident.repository_location}>
                        {incident.repository_location}
                      </p>
                    </div>
                    <span className="mono shrink-0 text-[11.5px] text-slate-600">
                      {formatDate(incident.created_at)}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>

          <Panel
            title="Recent investigation activity"
            description="Live stage transitions across investigations"
          >
            {activity.length === 0 ? (
              <EmptyState
                icon={Activity}
                title="No investigation activity yet"
                description="Activity appears here as investigations run."
              />
            ) : (
              <ul className="divide-y divide-line">
                {activity.map((item, index) => (
                  <li key={`${item.investigation_id}-${index}`}>
                    <Link
                      to={`/investigations/${item.investigation_id}`}
                      className="flex items-center gap-3 py-3 transition-colors hover:bg-raised/60 first:pt-0 last:pb-0"
                    >
                      <InvestigationStatusBadge status={item.status} />
                      <div className="min-w-0 flex-1">
                        <p className="truncate text-sm text-slate-300">{humanize(item.stage)}</p>
                        <p className="mono mt-0.5 text-[11.5px] text-slate-600">
                          {shortId(item.investigation_id)}
                        </p>
                      </div>
                      <span className="mono shrink-0 text-[11.5px] text-slate-600">
                        {formatDate(item.created_at)}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>

        <div className="space-y-5">
          <Panel title="Success rate" description="Investigations ending in a validated root cause">
            <SuccessRateChart rate={data.success_rate} />
          </Panel>

          <Panel title="Throughput" description="Totals from the metrics endpoint">
            <dl className="space-y-3 text-sm">
              <div className="flex items-center justify-between gap-3">
                <dt className="text-slate-400">Investigations</dt>
                <dd className="font-medium tabular-nums text-slate-200">
                  {data.total_investigations}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-slate-400">Active now</dt>
                <dd className="font-medium tabular-nums text-slate-200">
                  {data.active_investigations}
                </dd>
              </div>
              <div className="flex items-center justify-between gap-3">
                <dt className="text-slate-400">Average duration</dt>
                <dd className="font-medium tabular-nums text-slate-200">
                  {formatDuration(data.avg_duration_seconds)}
                </dd>
              </div>
            </dl>
          </Panel>
        </div>
      </div>
    </div>
  )
}
