import { fireEvent, screen } from '@testing-library/react'
import { describe, expect, test } from 'vitest'
import { experimentFixture, investigationFixture } from './fixtures'
import { renderRoute, stubFetch } from './testUtils'

describe('reproduction lab page', () => {
  test('lists recorded experiments and requires explicit confirmation to launch', async () => {
    stubFetch([
      {
        match: '/investigations/inv-1',
        body: { ...investigationFixture, experiments: [experimentFixture] },
      },
    ])
    renderRoute('/investigations/inv-1/lab')

    // Existing experiment is rendered with status, exit code and output.
    const card = await screen.findByLabelText(/experiment exp-1/i)
    expect(card).toHaveTextContent('Succeeded')
    expect(card).toHaveTextContent('Reproduces')
    expect(card).toHaveTextContent('FAILED tests/checkout/test_retry.py::test_payload')
    expect(screen.getByText('python -m pytest -q tests/checkout')).toBeInTheDocument()

    // Launch form: required fields filled, but submission stays blocked
    // until the confirmation checkbox is ticked (API requires confirm: true).
    fireEvent.change(screen.getByLabelText(/^revision a/i), { target: { value: 'a1b2c3d' } })
    fireEvent.change(screen.getByLabelText(/^test command/i), {
      target: { value: 'python -m pytest -q' },
    })
    fireEvent.change(screen.getByLabelText(/authorised by/i), {
      target: { value: 'analyst-name' },
    })

    const submit = screen.getByRole('button', { name: /launch experiment/i })
    expect(submit).toBeDisabled()

    fireEvent.click(screen.getByLabelText(/i understand this executes/i))
    expect(submit).toBeEnabled()
  })
})
