import { fireEvent, screen } from '@testing-library/react'
import { describe, expect, test } from 'vitest'
import { incidentFixture, investigationFixture, metricsFixture } from './fixtures'
import { renderRoute, stubFetch } from './testUtils'

function fillValidForm() {
  fireEvent.change(screen.getByLabelText(/^incident title/i), {
    target: { value: 'Checkout 500s on retry' },
  })
  fireEvent.change(screen.getByLabelText(/^description/i), {
    target: { value: 'Customers see HTTP 500 when a payment is retried.' },
  })
  fireEvent.change(screen.getByLabelText(/^severity/i), { target: { value: 'sev1' } })
  fireEvent.change(screen.getByLabelText(/^repository location/i), {
    target: { value: '/srv/repos/checkout-service' },
  })
}

describe('new investigation page', () => {
  test('shows inline validation errors for required fields and posts nothing', () => {
    const fetchMock = stubFetch([])
    renderRoute('/new')

    fireEvent.click(screen.getByRole('button', { name: /create investigation/i }))

    expect(screen.getByText('Incident title is required')).toBeInTheDocument()
    expect(screen.getByText('Description is required')).toBeInTheDocument()
    expect(screen.getByText('Select a severity')).toBeInTheDocument()
    expect(screen.getByText('Repository location is required')).toBeInTheDocument()

    const postCalls = fetchMock.mock.calls.filter(
      (call) => (call[1] as RequestInit | undefined)?.method === 'POST',
    )
    expect(postCalls).toHaveLength(0)
  })

  test('creates the incident and navigates to the investigation workspace', async () => {
    const fetchMock = stubFetch([
      { match: '/investigations/inv-1/timeline', body: { items: [] } },
      { match: '/investigations/inv-1/hypotheses', body: { items: [] } },
      { match: '/investigations/inv-1/evidence', body: { items: [] } },
      { match: '/investigations/inv-1/commits', body: { items: [] } },
      { match: '/investigations/inv-1', body: investigationFixture },
      { match: '/investigations', body: investigationFixture, status: 201 },
      { match: '/incidents', body: incidentFixture, status: 201 },
      { match: '/metrics', body: metricsFixture() },
    ])
    const { router } = renderRoute('/new')

    fillValidForm()
    fireEvent.click(screen.getByRole('button', { name: /create investigation/i }))

    expect(await screen.findByRole('heading', { name: incidentFixture.title })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/investigations/inv-1')

    const createInvestigationCall = fetchMock.mock.calls.find(
      (call) =>
        String(call[0]).includes('/investigations') &&
        (call[1] as RequestInit | undefined)?.method === 'POST',
    )
    expect(createInvestigationCall).toBeDefined()
    expect(String((createInvestigationCall?.[1] as RequestInit).body)).toContain('inc-1')
  })
})
