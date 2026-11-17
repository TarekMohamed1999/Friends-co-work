import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { BreakdownLine, ItemPrice, MatchLine, MatchOutput, PricingOutput, RunSnapshot, TitleLine } from '@/api/types'
import { BreakdownEditor } from '@/components/breakdown'
import { PricingResult, pricesCsv } from '@/components/pricing'
import { ReviewScreen } from '@/components/review'
import { renderWith } from './helpers'

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
afterEach(() => vi.unstubAllGlobals())

const ml = (no: string, over: Partial<MatchLine> = {}): MatchLine => ({
  boq_item_no: no, description: `بند ${no}`, unit: 'م3', status: 'match', template: `T-${no}`, template_name: `قالب ${no}`, reason: null, candidates: [
    { template: `T-${no}`, template_name: `قالب ${no}`, uom: 'Cubic Meter', score: 0.8, reasons: [] }, { template: 'T-X', template_name: 'قالب آخر', uom: 'Cubic Meter', score: 0.6, reasons: [] }],
  ambiguous: false, problems: [], needs_template: false, quantity: 10, section: 'أولا', part: 'main', approved: false, ...over,
})
const bl = (over: Partial<BreakdownLine> = {}): BreakdownLine => ({ table: 'material_items', item: 'SAND-1', item_label: 'Sand', qty_per_unit: 2, source: 'similar template: X', ...over })
const tl = (no: string, over: Partial<TitleLine> = {}): TitleLine => ({
  boq_item_no: no, source_text: `بند ${no}`, template_name: `عنوان ${no}`, description: 'وصف', uom: 'SQ-Meter', category: null, numbers: [], problems: [], hints: [], blocked: false, duplicates: [],
  decision: 'new', existing_template: null, approved: false, breakdown: [bl()], ...over,
})
const out = (over: Partial<MatchOutput> = {}): MatchOutput => ({ answer: 'x', lines: [ml('1'), ml('2', { status: 'suggested', reason: 'same work' }), ml('3', { template: null, template_name: null, status: 'none', needs_template: true })],
  templates: [tl('3')], no_template: ['3'], material_gaps: [], warnings: [], ...over })
const run = (over: Partial<RunSnapshot> = {}): RunSnapshot => ({ id: 'r1', status: 'completed', summary: '', output: null, error: null, cost_usd: 0, model_id: null, steps: [], plan: [], proposals: [], ...over })

describe('ReviewScreen', () => {
  it('shows the breakdown style the proposals were built with', () => {
    renderWith(<ReviewScreen run={run()} output={out({ style: 'subcontract' })} readOnly={false} />)
    expect(screen.getByText('Breakdown style: subcontract')).toBeInTheDocument()
  })
  it('shows matches and proposed templates, filters to what needs attention, and approves only the clean lines', () => {
    renderWith(<ReviewScreen run={run()} output={out()} readOnly={false} />)
    expect(screen.getByText('BOQ lines and their templates (3)')).toBeInTheDocument()
    expect(screen.getByText(/suggested by the agent: check · same work/)).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText('Needs attention only'))
    expect(screen.getByText('BOQ lines and their templates (2)')).toBeInTheDocument()
    fireEvent.click(screen.getByLabelText('Needs attention only'))
    fireEvent.click(screen.getByRole('button', { name: 'Approve all without flags' }))
    expect(screen.getByLabelText('Approve line 1', { selector: 'button' })).toHaveAttribute('data-state', 'checked')
  })
  it('lets the engineer change a match from the alternatives, saves everything as one version, and only then allows Add all', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(200, { version: 2 }))
    vi.stubGlobal('fetch', fetchMock)
    const saved = vi.fn()
    renderWith(<ReviewScreen run={run()} output={out()} readOnly={false} onSaved={saved} />)
    fireEvent.change(screen.getByLabelText('Change the template of line 1'), { target: { value: 'T-X' } })
    expect(screen.getByRole('button', { name: 'Add all to Tender' })).toBeDisabled() // unsaved edits
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    await waitFor(() => expect(saved).toHaveBeenCalled())
    const body = JSON.parse(fetchMock.mock.calls[0][1].body).output
    expect(body.lines[0]).toMatchObject({ template: 'T-X', status: 'chosen', needs_template: false, approved: false })
    expect(body.templates).toHaveLength(1)
  })
  it('Add all to Tender shows what is added and what is left out, and confirming sends confirmed:true', async () => {
    const plan = { tender: 'TND-1', modified: 'm', status: 'Draft', add: [{ key: '1', template: 'T-1', quantity: 10, description: 'd', group: null }], left_out: [{ key: '3', reason: 'no template yet: push its template first' }], groups: [] }
    const fetchMock = vi.fn().mockImplementation((url: string) => Promise.resolve(url.endsWith('/preview') ? json(200, plan) : json(200, { added: { added: ['1'], skipped: [], missing: {} }, left_out: plan.left_out, tender: 'TND-1' })))
    vi.stubGlobal('fetch', fetchMock)
    renderWith(<ReviewScreen run={run()} output={out({ lines: [ml('1', { approved: true }), ml('3', { template: null, needs_template: true, status: 'none' })] })} readOnly={false} />)
    fireEvent.click(screen.getByRole('button', { name: 'Add all to Tender' }))
    const dialog = await screen.findByRole('dialog')
    fireEvent.change(within(dialog).getByLabelText('Tender'), { target: { value: 'TND-1' } })
    fireEvent.click(within(dialog).getByRole('button', { name: 'Show what will be added' }))
    expect(await within(dialog).findByText(/no template yet/)).toBeInTheDocument()
    expect(fetchMock.mock.calls.every((c) => !String(c[0]).endsWith('/tender/add'))).toBe(true)
    fireEvent.click(within(dialog).getByRole('button', { name: 'Add 1 lines' }))
    await waitFor(() => expect(screen.getByText('1 lines added to TND-1')).toBeInTheDocument())
    const call = fetchMock.mock.calls.find((c) => String(c[0]).endsWith('/tender/add'))!
    expect(JSON.parse(call[1].body)).toEqual({ tender: 'TND-1', approved: true, confirmed: true })
  })
  it('shows the package state and the material gaps; a read-only version has no buttons', () => {
    renderWith(<ReviewScreen run={run({ package: { total: 3, executed: 2, pending: 0, failed: 1, superseded: 0 } })} output={out({ material_gaps: ['Plastic paint'] })} readOnly />)
    expect(screen.getByText(/Package: 2 of 3 steps done · 1 failed/)).toBeInTheDocument()
    expect(screen.getByText(/Plastic paint/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Add all to Tender' })).toBeNull()
  })
  it('renders in Arabic', () => {
    renderWith(<ReviewScreen run={run()} output={out()} readOnly={false} />, { language: 'ar' })
    expect(screen.getByText('بنود جدول الكميات وقوالبها (3)')).toBeInTheDocument()
  })
})

describe('BreakdownEditor', () => {
  it('shows the source of every line, flags a line with no item and accepts only an existing code', async () => {
    const fetchMock = vi.fn().mockImplementation((url: string) => Promise.resolve(url.includes('/erp/items/PAINT-1') ? json(200, { name: 'PAINT-1', item_name: 'Paint', item_group: 'Raw', stock_uom: 'Ltr' }) : json(404, { detail: { type: 'NotFound', message: 'No ERP item has this code' } })))
    vi.stubGlobal('fetch', fetchMock)
    const change = vi.fn()
    renderWith(<BreakdownEditor lines={[bl(), bl({ item: null, item_label: 'Plastic paint', source: 'model knowledge – check' })]} readOnly={false} onChange={change} />)
    expect(screen.getByText('similar template: X')).toBeInTheDocument()
    expect(screen.getByText('model knowledge – check')).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('no item found in the ERP')
    fireEvent.change(screen.getByLabelText('ERP item code'), { target: { value: 'NOPE' } })
    fireEvent.click(screen.getByRole('button', { name: 'Check code' }))
    expect(await screen.findByText(/No ERP item has this code/)).toBeInTheDocument()
    expect(change).not.toHaveBeenCalled()
    fireEvent.change(screen.getByLabelText('ERP item code'), { target: { value: 'PAINT-1' } })
    fireEvent.click(screen.getByRole('button', { name: 'Check code' }))
    await waitFor(() => expect(change).toHaveBeenCalled())
    expect(change.mock.calls[0][0][1]).toMatchObject({ item: 'PAINT-1', item_label: 'Paint' })
  })
  it('offers the nearest ERP items for a line with no match and takes one only when the engineer clicks it', () => {
    const change = vi.fn()
    const line = bl({ item: null, item_label: 'Plastic paint', options: [{ item: 'PNT-1', item_label: 'Paint white' }] })
    renderWith(<BreakdownEditor lines={[line]} readOnly={false} onChange={change} />)
    expect(change).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Use Paint white (PNT-1)' }))
    expect(change.mock.calls[0][0][0]).toMatchObject({ item: 'PNT-1', item_label: 'Paint white', match: 'close' })
  })
  it('shows the retrieved suggestion with its reason and takes it only when the engineer accepts', () => {
    const change = vi.fn()
    const line = bl({ item: null, item_label: 'Plastic paint', suggestion: { item: 'PNT-1', item_label: 'دهان بلاستيك', reason: 'نفس المادة' } })
    renderWith(<BreakdownEditor lines={[line]} readOnly={false} onChange={change} />)
    expect(screen.getByText('نفس المادة')).toBeInTheDocument()
    expect(change).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Accept this item' }))
    expect(change.mock.calls[0][0][0]).toMatchObject({ item: 'PNT-1', item_label: 'دهان بلاستيك', match: 'close', suggestion: null })
  })
  it('a suggestion on an older version cannot be accepted', () => {
    renderWith(<BreakdownEditor lines={[bl({ item: null, item_label: 'Paint', suggestion: { item: 'PNT-1', item_label: 'دهان', reason: 'r' } })]} readOnly onChange={vi.fn()} />)
    expect(screen.queryByRole('button', { name: 'Accept this item' })).toBeNull()
  })
  it('adds a line from the item picker as "added by you" and removes a line', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(json(200, [{ name: 'PUMP-1', item_name: 'Concrete pump', item_group: 'Equipment', stock_uom: 'Hr' }])))
    const change = vi.fn()
    renderWith(<BreakdownEditor lines={[bl()]} readOnly={false} onChange={change} />)
    fireEvent.click(screen.getByRole('button', { name: 'Add to Equipment' }))
    fireEvent.change(screen.getByLabelText('Pick an ERP item for Equipment'), { target: { value: 'pump' } })
    fireEvent.click(await screen.findByRole('button', { name: /Concrete pump/ }))
    expect(change).toHaveBeenLastCalledWith([bl(), { table: 'equipment_items', item: 'PUMP-1', item_label: 'Concrete pump', qty_per_unit: 1, source: 'added' }])
    fireEvent.click(screen.getByRole('button', { name: 'Remove Sand' }))
    expect(change).toHaveBeenLastCalledWith([])
  })
  it('is read only for an older version', () => {
    renderWith(<BreakdownEditor lines={[bl()]} readOnly onChange={vi.fn()} />)
    expect(screen.queryByRole('button', { name: 'Remove Sand' })).toBeNull()
    expect(screen.queryByRole('button', { name: /^Add to/ })).toBeNull()
  })
})

const price = (over: Partial<ItemPrice> = {}): ItemPrice => ({
  table: 'material_items', item: 'CEM-1', item_label: 'Cement', uom: 'Bag', lines: ['1'], basis: 'average', rate: 100, doc_count: 2, flags: ['currency converted'], similar: null, manual: false, ...over,
})
const pout = (items: ItemPrice[]): PricingOutput => ({ answer: 'x', items, base_currency: 'EGP', fx: { USD: 50 }, max_age_days: 60, warnings: [], written: false, note: 'No price is written to the ERP yet.' })

describe('PricingResult', () => {
  it('shows only the rate, its basis, the document count and flags: never a supplier, document, date or individual price (M-57)', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(200, { version: 2 }))
    vi.stubGlobal('fetch', fetchMock)
    const saved = vi.fn()
    renderWith(<PricingResult runId="r1" output={pout([price()])} readOnly={false} onSaved={saved} />)
    expect(screen.getByText('No price is written to the ERP yet.')).toBeInTheDocument()
    expect(screen.getByText('Based on 2 documents')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /documents/ })).toBeNull() // nothing to expand
    expect(screen.queryByText(/PINV|Acme|supplier/i)).toBeNull()
    fireEvent.change(screen.getByLabelText('Price basis for Cement'), { target: { value: 'lowest' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))
    await waitFor(() => expect(saved).toHaveBeenCalled())
    expect(JSON.parse(fetchMock.mock.calls[0][1].body).output.items[0].basis).toBe('lowest')
  })
  it('flags an item with no price and exports the prices as CSV without any document names', () => {
    renderWith(<PricingResult runId="r1" output={pout([price({ doc_count: 0, rate: null, flags: ['no history'] })])} readOnly={false} />)
    expect(screen.getByText('no history')).toBeInTheDocument()
    expect(pricesCsv([price()])).toBe('"item","name","unit","rate","basis","documents","flags"\n"CEM-1","Cement","Bag","100","average","2","currency converted"')
  })
})
