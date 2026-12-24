import { screen, within } from '@testing-library/react'
import { describe, expect, test } from 'vitest'
import { metricsFixture } from './fixtures'
import { renderRoute, stubFetch } from './testUtils'

function cardValue(label: string) {
  const container = screen.getByText(label).closest('.panel')
  if (!container) throw new Error(`Stat card for "${label}" not found`)
  return within(container as HTMLElement)
}

describe('dashboard page', () => {
  test('renders the stat cards and success rate from GET /metrics', async () => {
    stubFetch([
      {
        match: '/metrics',
        body: metricsFixture({
          total_investigations: 12,
          active_investigations: 3,
          validated_hypotheses: 7,
          inconclusive_investigations: 2,
          avg_duration_seconds: 275,
          success_rate: 0.75,
        }),
      },
    ])
    renderRoute('/')

    await screen.findByText('Total investigations')
    expect(cardValue('Total investigations').getByText('12')).toBeInTheDocument()
    expect(cardValue('Active').getByText('3')).toBeInTheDocument()
    expect(cardValue('Validated hypotheses').getByText('7')).toBeInTheDocument()
    expect(cardValue('Inconclusive').getByText('2')).toBeInTheDocument()
    expect(cardValue('Avg duration').getByText('4m 35s')).toBeInTheDocument()
    expect(screen.getByText('75%')).toBeInTheDocument()
  })

  test('shows an error banner with the API error code when metrics fail', async () => {
    stubFetch([
      {
        match: '/metrics',
        body: { error: { code: 'db_unavailable', message: 'Metrics store unavailable' } },
        status: 503,
      },
    ])
    renderRoute('/')

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Metrics store unavailable')
    expect(alert).toHaveTextContent('db_unavailable')
  })
})
