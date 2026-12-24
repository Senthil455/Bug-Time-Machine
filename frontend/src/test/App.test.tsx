import { fireEvent, screen } from '@testing-library/react'
import { describe, expect, test } from 'vitest'
import { metricsFixture } from './fixtures'
import { renderRoute, stubFetch } from './testUtils'

describe('application shell', () => {
  test('renders the sidebar with the logo and primary navigation links', () => {
    stubFetch([{ match: '/metrics', body: metricsFixture() }])
    renderRoute('/')

    expect(screen.getByText('BUG TIME MACHINE')).toBeInTheDocument()
    expect(screen.getByRole('navigation', { name: 'Primary navigation' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Dashboard' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'New investigation' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Benchmarks' })).toBeInTheDocument()
  })

  test('navigates from the sidebar to the new investigation form', async () => {
    stubFetch([{ match: '/metrics', body: metricsFixture() }])
    const { router } = renderRoute('/')

    fireEvent.click(screen.getByRole('link', { name: 'New investigation' }))

    expect(await screen.findByRole('heading', { name: 'New investigation' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/new')
  })
})
