import { render, screen, within } from '@testing-library/react'
import { describe, expect, test } from 'vitest'
import { HypothesisCard } from '../components/HypothesisCard'
import { hypothesisFixture } from './fixtures'

describe('hypothesis card', () => {
  test('renders a heuristic hypothesis with evidence and suspected location', () => {
    render(<HypothesisCard hypothesis={hypothesisFixture} />)

    expect(
      screen.getByText('Null pointer in the checkout retry handler introduced by commit a1b2c3d.'),
    ).toBeInTheDocument()
    expect(screen.getByText(/under investigation/i)).toBeInTheDocument()

    const progress = screen.getByRole('progressbar')
    expect(progress).toHaveAttribute('aria-valuenow', '72')
    expect(progress).toHaveAttribute('aria-label', expect.stringContaining('Heuristic estimate'))

    expect(screen.getByText('Heuristic estimate')).toBeInTheDocument()
    expect(screen.getByText(/supporting evidence/i)).toBeInTheDocument()
    expect(screen.getByText(/contradicting evidence/i)).toBeInTheDocument()
    expect(screen.getByText('Log line 42 shows a null payload before the crash')).toBeInTheDocument()
    expect(screen.getByText('The failure predates the suspected commit')).toBeInTheDocument()

    expect(screen.getByText('a1b2c3d')).toBeInTheDocument()
    expect(screen.getByText('src/checkout/retry.ts')).toBeInTheDocument()
    expect(screen.getByText('scheduleRetry()')).toBeInTheDocument()
    expect(screen.getByText('Revert a1b2c3d and run the checkout test suite')).toBeInTheDocument()
  })

  test('labels a validated hypothesis and shows its experiment result', () => {
    render(
      <HypothesisCard
        hypothesis={{
          ...hypothesisFixture,
          id: 'hyp-2',
          hypothesis_id: 'H2',
          confidence: 1,
          confidence_basis: 'validated',
          status: 'Validated',
          experiment_result: 'reproduces at a1b2c3d, passes at 9f3a1c2',
          supporting_evidence: [],
          contradicting_evidence: [],
        }}
      />,
    )

    const progress = screen.getByRole('progressbar')
    expect(progress).toHaveAttribute('aria-valuenow', '100')
    expect(progress).toHaveAttribute(
      'aria-label',
      expect.stringContaining('Confidence 100% — Validated'),
    )

    // Both the status chip and the confidence label read "Validated".
    expect(screen.getAllByText('Validated').length).toBeGreaterThanOrEqual(2)
    expect(screen.getAllByText(/none recorded/i)).toHaveLength(2)
    expect(screen.getByText('reproduces at a1b2c3d, passes at 9f3a1c2')).toBeInTheDocument()

    const card = screen.getByLabelText(/hypothesis H2/i)
    expect(within(card).getByText('H2')).toBeInTheDocument()
  })
})
