import { TriangleAlert, BarChart3 } from 'lucide-react'
import { useBenchmarks } from '../api/queries'
import type { BenchmarkRunOut } from '../api/types'
import { PageHeader } from '../components/PageHeader'
import { Panel } from '../components/Panel'
import { EmptyState, ErrorState, LoadingState } from '../components/states'
import { formatDateTime } from '../lib/format'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

interface MetricSpec {
  key: string
  label: string
  /** Alternate backend field names read defensively. */
  aliases: string[]
  format: (value: number) => string
}

function formatPercent(value: number): string {
  const percent = value <= 1 ? value * 100 : value
  return `${percent.toFixed(1)}%`
}

const METRIC_SPECS: MetricSpec[] = [
  {
    key: 'avg_latency_seconds',
    label: 'Avg latency',
    aliases: ['avg_latency_seconds', 'average_latency_seconds', 'avg_latency', 'mean_latency_seconds', 'latency_avg'],
    format: (value) => `${value.toFixed(2)} s`,
  },
  {
    key: 'p95_latency_seconds',
    label: 'P95 latency',
    aliases: ['p95_latency_seconds', 'p95_latency', 'latency_p95_seconds', 'p95'],
    format: (value) => `${value.toFixed(2)} s`,
  },
  {
    key: 'total_tokens',
    label: 'Tokens',
    aliases: ['total_tokens', 'tokens_used', 'tokens'],
    format: (value) => Math.round(value).toLocaleString(),
  },
  {
    key: 'est_cost_usd',
    label: 'Est. cost',
    aliases: ['est_cost_usd', 'estimated_cost_usd', 'cost_usd', 'estimated_cost', 'cost'],
    format: (value) => `$${value.toFixed(4)}`,
  },
  {
    key: 'tool_failures',
    label: 'Tool failures',
    aliases: ['tool_failures', 'failed_tool_calls', 'tool_call_failures'],
    format: (value) => value.toFixed(1),
  },
  {
    key: 'repeated_calls',
    label: 'Repeated calls',
    aliases: ['repeated_calls', 'duplicate_calls', 'repeated_tool_calls'],
    format: (value) => value.toFixed(1),
  },
  {
    key: 'root_cause_accuracy',
    label: 'Root-cause accuracy',
    aliases: ['root_cause_accuracy', 'accuracy', 'root_cause_accuracy_rate'],
    format: formatPercent,
  },
  {
    key: 'reproduction_success',
    label: 'Reproduction success',
    aliases: ['reproduction_success', 'reproduction_rate', 'reproduction_success_rate'],
    format: formatPercent,
  },
]

function readNumber(run: BenchmarkRunOut, spec: MetricSpec): number | null {
  for (const alias of [spec.key, ...spec.aliases]) {
    const value = run[alias]
    if (typeof value === 'number' && Number.isFinite(value)) return value
  }
  // Case-insensitive fallback over every numeric field on the run.
  for (const [key, value] of Object.entries(run)) {
    if (spec.aliases.some((alias) => alias.toLowerCase() === key.toLowerCase())) {
      if (typeof value === 'number' && Number.isFinite(value)) return value
    }
  }
  return null
}

function variantOf(run: BenchmarkRunOut, index: number): string {
  if (typeof run.variant === 'string' && run.variant) return run.variant
  if (typeof run.mode === 'string' && run.mode) return run.mode
  if (typeof run.label === 'string' && run.label) return run.label
  if (typeof run.name === 'string' && run.name) return run.name
  if (typeof run.optimized === 'boolean') return run.optimized ? 'optimized' : 'baseline'
  return `run ${index + 1}`
}

const VARIANT_COLORS = ['#0ea5e9', '#10b981', '#8b5cf6', '#f59e0b', '#64748b']

function variantColor(variant: string, index: number): string {
  const normalised = variant.toLowerCase()
  if (normalised.includes('baseline')) return '#0ea5e9'
  if (normalised.includes('optimi')) return '#10b981'
  return VARIANT_COLORS[index % VARIANT_COLORS.length]
}

interface MetricChartProps {
  spec: MetricSpec
  points: Array<{ variant: string; value: number }>
}

function MetricChart({ spec, points }: MetricChartProps) {
  return (
    <div className="panel px-4 py-3.5">
      <div className="flex items-baseline justify-between gap-2">
        <h3 className="text-sm font-semibold text-slate-200">{spec.label}</h3>
        <span className="text-[11px] uppercase tracking-wide text-slate-600">
          avg across runs
        </span>
      </div>
      <div className="mt-3 h-40 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={points} margin={{ top: 4, right: 8, left: -18, bottom: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#1c2430" vertical={false} />
            <XAxis
              dataKey="variant"
              tick={{ fill: '#64748b', fontSize: 11 }}
              axisLine={{ stroke: '#232b36' }}
              tickLine={false}
              interval={0}
            />
            <YAxis
              tick={{ fill: '#64748b', fontSize: 11 }}
              axisLine={false}
              tickLine={false}
              width={54}
            />
            <Tooltip
              cursor={{ fill: 'rgba(148,163,184,0.08)' }}
              contentStyle={{
                background: '#11161d',
                border: '1px solid #232b36',
                borderRadius: 6,
                fontSize: 12,
                color: '#e2e8f0',
              }}
            />
            <Bar dataKey="value" radius={[3, 3, 0, 0]} maxBarSize={64}>
              {points.map((point, index) => (
                <Cell key={point.variant} fill={variantColor(point.variant, index)} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      </div>
      <ul className="mt-2 space-y-1">
        {points.map((point, index) => (
          <li key={point.variant} className="flex items-center gap-2 text-xs">
            <span
              className="h-2 w-2 shrink-0 rounded-sm"
              style={{ backgroundColor: variantColor(point.variant, index) }}
              aria-hidden="true"
            />
            <span className="text-slate-400">{point.variant}</span>
            <span className="mono ml-auto tabular-nums text-slate-300">
              {spec.format(point.value)}
            </span>
          </li>
        ))}
      </ul>
    </div>
  )
}

export function BenchmarksPage() {
  const benchmarks = useBenchmarks()

  if (benchmarks.isLoading) {
    return (
      <div>
        <PageHeader title="Benchmark dashboard" />
        <div className="panel">
          <LoadingState label="Loading benchmark runs…" />
        </div>
      </div>
    )
  }

  if (benchmarks.isError || !benchmarks.data) {
    return (
      <div className="space-y-4">
        <PageHeader title="Benchmark dashboard" />
        <ErrorState
          error={benchmarks.error}
          onRetry={() => void benchmarks.refetch()}
          title="Could not load benchmarks"
        />
      </div>
    )
  }

  const { items, summary, demo } = benchmarks.data
  const runs = items ?? []

  // CRITICAL: never render placeholder numbers — demo/empty results are hidden.
  if (demo === true || runs.length === 0) {
    return (
      <div>
        <PageHeader
          title="Benchmark dashboard"
          description="Baseline vs optimized agent performance, straight from recorded runs."
        />
        <div className="panel px-6 py-8">
          <EmptyState
            icon={TriangleAlert}
            tone="warning"
            title="No real benchmark data yet"
            description="Demo or empty results are withheld so this dashboard never shows placeholder numbers."
          >
            <p className="mt-1 text-sm text-amber-200/90">
              Run{' '}
              <code className="mono rounded border border-amber-800/70 bg-amber-950/60 px-1.5 py-0.5 text-amber-200">
                scripts/run_benchmark.py
              </code>{' '}
              to generate results.
            </p>
          </EmptyState>
        </div>
      </div>
    )
  }

  const variants: string[] = []
  runs.forEach((run, index) => {
    const variant = variantOf(run, index)
    if (!variants.includes(variant)) variants.push(variant)
  })

  const metrics = METRIC_SPECS.map((spec) => {
    const perVariant = new Map<string, number[]>()
    runs.forEach((run, index) => {
      const value = readNumber(run, spec)
      if (value === null) return
      const variant = variantOf(run, index)
      const bucket = perVariant.get(variant) ?? []
      bucket.push(value)
      perVariant.set(variant, bucket)
    })
    const points = [...perVariant.entries()]
      .filter(([, values]) => values.length > 0)
      .map(([variant, values]) => ({
        variant,
        value: values.reduce((sum, value) => sum + value, 0) / values.length,
      }))
    return { spec, points }
  })

  const availableMetrics = metrics.filter((metric) => metric.points.length > 0)

  return (
    <div>
      <PageHeader
        title="Benchmark dashboard"
        description="Baseline vs optimized agent performance, straight from recorded runs."
        actions={
          <span className="chip border-slate-600 bg-slate-800/70 text-slate-300">
            {runs.length} recorded {runs.length === 1 ? 'run' : 'runs'}
          </span>
        }
      />

      {availableMetrics.length === 0 ? (
        <div className="panel px-6 py-8">
          <EmptyState
            icon={BarChart3}
            title="Runs contain no readable metrics"
            description="The recorded runs are present but expose no numeric fields this dashboard understands."
          />
        </div>
      ) : (
        <>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
            {availableMetrics.map(({ spec, points }) => (
              <MetricChart key={spec.key} spec={spec} points={points} />
            ))}
          </div>

          <div className="mt-5 grid gap-5 xl:grid-cols-3">
            <Panel
              title="Comparison table"
              description="Average value per variant across recorded runs"
              className="xl:col-span-2"
            >
              <div className="overflow-x-auto">
                <table className="w-full min-w-[520px] border-collapse text-left text-sm">
                  <thead>
                    <tr className="border-b border-line text-[11.5px] uppercase tracking-wider text-slate-500">
                      <th scope="col" className="px-3 py-2 font-medium">
                        Metric
                      </th>
                      {variants.map((variant) => (
                        <th key={variant} scope="col" className="px-3 py-2 text-right font-medium">
                          {variant}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {availableMetrics.map(({ spec, points }) => (
                      <tr key={spec.key} className="border-b border-line/70 last:border-0">
                        <td className="px-3 py-2.5 text-slate-400">{spec.label}</td>
                        {variants.map((variant) => {
                          const point = points.find((candidate) => candidate.variant === variant)
                          return (
                            <td
                              key={variant}
                              className="mono px-3 py-2.5 text-right tabular-nums text-slate-200"
                            >
                              {point ? spec.format(point.value) : '—'}
                            </td>
                          )
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Panel>

            <div className="space-y-5">
              <Panel title="Recorded runs">
                <ul className="space-y-2.5">
                  {runs.map((run, index) => (
                    <li key={run.id ?? run.run_id ?? index} className="flex items-center gap-3 text-sm">
                      <span
                        className="h-2 w-2 shrink-0 rounded-full"
                        style={{ backgroundColor: variantColor(variantOf(run, index), index) }}
                        aria-hidden="true"
                      />
                      <span className="text-slate-300">{variantOf(run, index)}</span>
                      <span className="mono ml-auto truncate text-[11.5px] text-slate-600">
                        {run.scenario ?? formatDateTime(run.created_at ?? null)}
                      </span>
                    </li>
                  ))}
                </ul>
              </Panel>

              {summary && typeof summary === 'object' && !Array.isArray(summary) ? (
                <Panel title="Summary" description="As reported by the backend">
                  <dl className="space-y-2.5 text-sm">
                    {Object.entries(summary).map(([key, value]) => (
                      <div key={key} className="flex items-baseline justify-between gap-3">
                        <dt className="text-slate-400">{key.replace(/_/g, ' ')}</dt>
                        <dd className="mono break-all text-right text-slate-200">
                          {typeof value === 'object' && value !== null
                            ? JSON.stringify(value)
                            : String(value)}
                        </dd>
                      </div>
                    ))}
                  </dl>
                </Panel>
              ) : null}
            </div>
          </div>
        </>
      )}
    </div>
  )
}
