import { screen } from '@testing-library/react'
import { describe, expect, test } from 'vitest'
import { renderRoute, stubFetch } from './testUtils'

const REAL_RUNS = [
  {
    id: 'run-1',
    variant: 'baseline',
    scenario: 'checkout-failure',
    avg_latency_seconds: 4.5,
    p95_latency_seconds: 9.8,
    total_tokens: 12000,
    est_cost_usd: 0.12,
    tool_failures: 3,
    repeated_calls: 5,
    root_cause_accuracy: 0.6,
    reproduction_success: 0.5,
  },
  {
    id: 'run-2',
    variant: 'optimized',
    scenario: 'checkout-failure',
    avg_latency_seconds: 1.5,
    p95_latency_seconds: 3.2,
    total_tokens: 5000,
    est_cost_usd: 0.05,
    tool_failures: 1,
    repeated_calls: 1,
    root_cause_accuracy: 0.9,
    reproduction_success: 0.9,
  },
]

describe('benchmark dashboard', () => {
  test('shows the empty state instead of numbers when demo data is returned', async () => {
    stubFetch([{ match: '/benchmarks', body: { items: [], summary: {}, demo: true } }])
    renderRoute('/benchmarks')

    expect(await screen.findByText('No real benchmark data yet')).toBeInTheDocument()
    expect(screen.getByText('scripts/run_benchmark.py')).toBeInTheDocument()

    // No placeholder numbers are ever rendered.
    expect(screen.queryByRole('columnheader')).not.toBeInTheDocument()
    expect(screen.queryByText('baseline')).not.toBeInTheDocument()
    expect(screen.queryByText('4.50 s')).not.toBeInTheDocument()
  })

  test('renders grouped baseline vs optimized charts from real runs', async () => {
    stubFetch([
      { match: '/benchmarks', body: { items: REAL_RUNS, summary: { runs: 2 }, demo: false } },
    ])
    renderRoute('/benchmarks')

    expect(await screen.findByRole('columnheader', { name: 'baseline' })).toBeInTheDocument()
    expect(screen.getByRole('columnheader', { name: 'optimized' })).toBeInTheDocument()

    expect(screen.getAllByText('4.50 s').length).toBeGreaterThan(0)
    expect(screen.getAllByText('1.50 s').length).toBeGreaterThan(0)
    expect(screen.getAllByText('60.0%').length).toBeGreaterThan(0)
    expect(screen.getAllByText('90.0%').length).toBeGreaterThan(0)

    expect(screen.getByText('2 recorded runs')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Comparison table' })).toBeInTheDocument()
  })
})
