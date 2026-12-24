import { fireEvent, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import { describe, expect, test } from 'vitest'
import { reportFixture } from './fixtures'
import { renderRoute, stubFetch } from './testUtils'

describe('investigation report page', () => {
  test('renders the report in structured sections', async () => {
    stubFetch([{ match: '/investigations/inv-1/report', body: reportFixture }])
    renderRoute('/investigations/inv-1/report')

    expect(
      await screen.findByRole('heading', { name: 'Executive summary' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Incident' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Next steps' })).toBeInTheDocument()

    expect(
      screen.getByText(/A null pointer in the retry handler caused checkout failures/),
    ).toBeInTheDocument()
    expect(screen.getByText('Add a null guard in scheduleRetry')).toBeInTheDocument()
    expect(screen.getByText(/of 13 sections/)).toBeInTheDocument()
  })

  test('exports the report as a JSON blob download', async () => {
    const createObjectURL = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:report')
    const revokeObjectURL = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => undefined)
    const clickSpy = vi
      .spyOn(HTMLAnchorElement.prototype, 'click')
      .mockImplementation(() => undefined)

    stubFetch([{ match: '/investigations/inv-1/report', body: reportFixture }])
    renderRoute('/investigations/inv-1/report')

    const exportButton = await screen.findByRole('button', { name: /export json/i })
    await waitFor(() => expect(exportButton).toBeEnabled())

    fireEvent.click(exportButton)

    await waitFor(() => expect(createObjectURL).toHaveBeenCalledTimes(1))
    expect(clickSpy).toHaveBeenCalledTimes(1)

    const blob = createObjectURL.mock.calls[0][0] as Blob
    expect(blob).toBeInstanceOf(Blob)
    expect(blob.type).toContain('application/json')

    expect(
      await screen.findByText(/report exported as json/i, undefined, { timeout: 3000 }),
    ).toBeInTheDocument()
    expect(revokeObjectURL).toHaveBeenCalled()
  })
})
