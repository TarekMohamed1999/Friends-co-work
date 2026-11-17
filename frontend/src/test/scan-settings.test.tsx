import { fireEvent, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ScanSettings } from '@/components/scan-settings'
import { renderWith } from './helpers'

const settings = { 'scan.reader': 'vision_model', 'scan.ocr_url': null, 'scan.ocr_model': null, 'scan.min_confidence': 0.8 }
const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
afterEach(() => vi.unstubAllGlobals())

describe('ScanSettings', () => {
  it('switches the reader to the OCR server and saves its address', async () => {
    const fetchMock = vi.fn().mockImplementation((_url: string, init?: RequestInit) => Promise.resolve(json(init?.method === 'PATCH' ? { saved: true, settings } : settings)))
    vi.stubGlobal('fetch', fetchMock)
    renderWith(<ScanSettings />)
    await waitFor(() => expect(screen.getByText('Scan reading')).toBeInTheDocument())
    expect(screen.queryByLabelText('OCR server address')).not.toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Reader'), { target: { value: 'ocr_service' } })
    await userEvent.type(screen.getByLabelText('OCR server address'), 'http://localhost:8080')
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    await waitFor(() => expect(fetchMock.mock.calls.some(([, init]) => init?.method === 'PATCH')).toBe(true))
    const patch = fetchMock.mock.calls.find(([, init]) => init?.method === 'PATCH')!
    expect(JSON.parse(patch[1].body as string)).toEqual({ values: { 'scan.reader': 'ocr_service', 'scan.ocr_url': 'http://localhost:8080', 'scan.ocr_model': null, 'scan.min_confidence': 0.8 } })
  })
})
