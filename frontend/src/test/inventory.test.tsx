import { fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { InventoryPanel } from '@/components/inventory-panel'
import { renderWith } from './helpers'

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
afterEach(() => vi.unstubAllGlobals())

const doc = (over = {}) => ({ id: 'd1', title: 'Supplier A, Nov 2026', doc_type: 'price_list', source: 'upload', status: 'ready', error: null, enabled: true, filename: 'prices.csv', chunk_count: 1, price_rows: 3, notes: '',
  uploader: 'Worker', created_at: null, supplier: 'Supplier A', currency: 'EGP', list_date: null, bad_rows: 2, ...over })
const list = (docs: unknown[], over = {}) => ({ documents: docs, counts: {}, types: ['price_list', 'project_breakdown', 'rate_analysis', 'specification', 'supplier_quotation', 'other'], enabled: true, ...over })

describe('InventoryPanel', () => {
  it('lists documents by type with their status, rows read and a warning for rows skipped; only the uploader can delete', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(json(list([doc(), doc({ id: 'd2', title: 'Colleague list', uploader: 'Colleague', status: 'failed', error: 'The PDF has no text layer (it is a scan)' })]))))
    renderWith(<InventoryPanel dept="tender" isAdmin={false} userName="Worker" />)
    expect(await screen.findByText('Supplier A, Nov 2026')).toBeInTheDocument()
    expect(screen.getByText('Price lists (2)')).toBeInTheDocument()
    expect(screen.getAllByText(/3 price rows/).length).toBe(2)
    expect(screen.getAllByText('2 rows could not be read and were skipped.').length).toBe(2)
    expect(screen.getByRole('alert')).toHaveTextContent('no text layer')
    expect(screen.getByRole('button', { name: 'Delete Supplier A, Nov 2026' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Delete Colleague list' })).toBeNull() // someone else's document
  })
  it('uploads a file with its type and title', async () => {
    const fetchMock = vi.fn().mockImplementation((_u: string, init?: RequestInit) => Promise.resolve(init?.method === 'POST' ? json({ id: 'd9', status: 'queued' }, 202) : json(list([]))))
    vi.stubGlobal('fetch', fetchMock)
    renderWith(<InventoryPanel dept="tender" isAdmin={false} userName="Worker" />)
    await screen.findByText('Nothing here yet')
    fireEvent.change(screen.getByLabelText('Type'), { target: { value: 'project_breakdown' } })
    fireEvent.change(screen.getByLabelText('Title (optional)'), { target: { value: 'Tower B' } })
    fireEvent.change(screen.getByLabelText('File (Excel, ODS, CSV or PDF)'), { target: { files: [new File(['a'], 'tower.xlsx')] } })
    fireEvent.click(screen.getByRole('button', { name: 'Upload' }))
    await waitFor(() => expect(fetchMock.mock.calls.some((c) => c[1]?.method === 'POST')).toBe(true))
    const post = fetchMock.mock.calls.find((c) => c[1]?.method === 'POST')!
    expect(post[0]).toBe('/api/v1/departments/tender/inventory')
    const form = post[1].body as FormData
    expect([form.get('doc_type'), form.get('title'), (form.get('file') as File).name]).toEqual(['project_breakdown', 'Tower B', 'tower.xlsx'])
  })
  it('says so when the Inventory is not switched on, and renders in Arabic', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(json(list([], { enabled: false }))))
    renderWith(<InventoryPanel dept="tender" isAdmin userName="x" />, { language: 'ar' })
    expect(await screen.findByText('المخزون غير مفعّل بعد. اطلب من المسؤول تفعيله.')).toBeInTheDocument()
  })
})
