import { fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { ItemPrice } from '@/api/types'
import { PriceCell } from '@/components/pricing'
import { renderWith } from './helpers'

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
afterEach(() => vi.unstubAllGlobals())

const price: ItemPrice = { table: 'labor_items', item: 'LAB-1', item_label: 'Mason', uom: 'Day', lines: ['1'], basis: 'average', rate: null, doc_count: 0, flags: ['no recent price'], similar: null, manual: false }
const found = { status: 'completed', error: null, output: { answer: '1 reference prices found.', note: 'Check the page before you use one.', candidates: [{ price: 450, currency: 'EGP', uom: 'day', source_url: 'https://prices.example/mason', source_title: 'Prices', date: '2026-10-31', note: 'excl VAT' }] } }

describe('Internet price search', () => {
  it('starts only when the engineer asks, sends the item name and unit, and a chosen price becomes a typed rate flagged from the internet', async () => {
    const fetchMock = vi.fn().mockImplementation((_u: string, init?: RequestInit) => Promise.resolve(init?.method === 'POST' ? json({ id: 'r1' }, 202) : json(found)))
    vi.stubGlobal('fetch', fetchMock)
    const onChange = vi.fn()
    renderWith(<PriceCell price={price} readOnly={false} onChange={onChange} />)
    expect(fetchMock).not.toHaveBeenCalled() // never automatic
    fireEvent.click(screen.getByRole('button', { name: 'Search the internet' }))
    expect(await screen.findByText('Check the page before you use one.')).toBeInTheDocument()
    const post = fetchMock.mock.calls.find((c) => (c[1] as RequestInit | undefined)?.method === 'POST')!
    expect(String(post[0])).toContain('/agents/tender.price_search/runs')
    const form = (post[1] as RequestInit).body as FormData
    expect([...form.keys()].sort()).toEqual(['item', 'uom']) // nothing else leaves
    expect(form.get('item')).toBe('Mason')
    expect(screen.getByRole('link', { name: 'Prices' })).toHaveAttribute('href', 'https://prices.example/mason')
    fireEvent.click(screen.getByRole('button', { name: 'Use this price' }))
    await waitFor(() => expect(onChange).toHaveBeenCalledWith({ basis: 'manual', rate: 450, flags: ['no recent price', 'from the internet'] }))
  })
  it('is not offered on a read-only result', () => {
    renderWith(<PriceCell price={price} readOnly onChange={() => {}} />)
    expect(screen.queryByRole('button', { name: 'Search the internet' })).toBeNull()
  })
})
