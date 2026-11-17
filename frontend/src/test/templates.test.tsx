import { fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { BreakdownLine, RunSnapshot, TitleLine, TitleOutput } from '@/api/types'
import { RunChat, VersionPicker } from '@/components/chat'
import { TitleResult } from '@/components/templates'
import { renderWith } from './helpers'

const line = (no: string, over: Partial<TitleLine> = {}): TitleLine => ({
  boq_item_no: no, source_text: `بند ${no}`, template_name: `عنوان ${no}`, description: 'وصف', uom: 'Cubic Meter', category: null, numbers: [], problems: [], hints: [],
  blocked: false, duplicates: [], decision: 'new', existing_template: null, approved: false, breakdown: [], ...over,
})
const bl = (over: Partial<BreakdownLine> = {}): BreakdownLine => ({ table: 'material_items', item: 'SAND-1', item_label: 'Sand', qty_per_unit: 1, source: 'model knowledge – check', ...over })
const out = (lines: TitleLine[]): TitleOutput => ({ answer: 'x', lines, warnings: [] })
const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
afterEach(() => vi.unstubAllGlobals())

describe('TitleResult', () => {
  it('a line with a failing check cannot be approved or pushed and shows why', () => {
    renderWith(<TitleResult runId="r1" readOnly={false} output={out([line('1'), line('2', { blocked: true, problems: ['numbers not in the BOQ text: 999'] })])} />)
    expect(screen.getByText('numbers not in the BOQ text: 999')).toBeInTheDocument()
    expect(screen.getByLabelText('Approve line 2')).toBeDisabled()
    const pushes = screen.getAllByRole('button', { name: 'Push' })
    expect(pushes[0]).toBeEnabled()
    expect(pushes[1]).toBeDisabled()
  })
  it('approve all without flags ticks only clean lines, and Push saves the changes first, then opens the confirmation', async () => {
    const plan = { create: [{ key: '1', title: 'عنوان 1', uom: 'Cubic Meter', category: null, lines: 2 }], blocked: [], done: [], skipped: [] }
    const fetchMock = vi.fn().mockImplementation((url: string) => Promise.resolve(url.endsWith('/push/preview') ? json(200, plan) : json(200, { version: 2 })))
    vi.stubGlobal('fetch', fetchMock)
    const saved = vi.fn()
    renderWith(<TitleResult runId="r1" readOnly={false} onSaved={saved} output={out([line('1'), line('2', { hints: ['words not in the BOQ text: x'] }), line('3', { decision: 'reuse', existing_template: 'T' })])} />)
    expect(screen.getByRole('button', { name: 'Push approved (0)' })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Approve all without flags' }))
    expect(screen.getByLabelText('Approve line 1')).toBeChecked()
    expect(screen.getByLabelText('Approve line 2')).not.toBeChecked() // it has a hint to read first
    expect(screen.getByRole('button', { name: /Push approved/ })).toBeEnabled() // no separate Save needed
    expect(screen.getByText('Your changes are saved when you push.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Push approved/ }))
    expect(await screen.findByText('Create these templates in the ERP?')).toBeInTheDocument()
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/runs/r1/output') // saved first
    expect(JSON.parse(fetchMock.mock.calls[0][1].body).output.lines[0].approved).toBe(true)
    expect(String(fetchMock.mock.calls[1][0])).toBe('/api/v1/runs/r1/push/preview') // then the server's own check
    expect(saved).toHaveBeenCalled()
  })
  it('an item that was created in the ERP shows it as a field and is locked', () => {
    const sent = { id: 'p1', action: 'create_work_item_template', doctype: 'Work Item Template V2', preview: { key: '1' } as never, status: 'executed', result_name: 'عنوان القالب الجديد', erp_error: null }
    renderWith(<TitleResult runId="r1" readOnly={false} output={out([line('1', { approved: true }), line('2')])} proposals={[sent]} />)
    expect(screen.getByText(/Sent to ERP as template/)).toHaveTextContent('عنوان القالب الجديد')
    expect(screen.getByLabelText('Approve line 1')).toBeDisabled()
    expect(screen.getAllByRole('button', { name: 'Push' })).toHaveLength(1) // only the item not sent yet can be pushed
  })
  it('Push opens a confirmation with exactly what will be created, and confirming sends confirmed:true', async () => {
    const plan = { create: [{ key: '1', title: 'عنوان 1', uom: 'Cubic Meter', category: null, lines: 2 }], blocked: [], done: [], skipped: [] }
    const fetchMock = vi.fn().mockImplementation((url: string) =>
      Promise.resolve(url.endsWith('/push/preview') ? json(200, plan) : json(200, { executed: [{ id: 'p1', result_doctype: 'X', result_name: 'عنوان 1' }], failed: null, remaining: 0, plan })))
    vi.stubGlobal('fetch', fetchMock)
    renderWith(<TitleResult runId="r1" readOnly={false} output={out([line('1', { approved: true })])} />)
    fireEvent.click(screen.getAllByRole('button', { name: 'Push' })[0])
    expect(await screen.findByText('Create these templates in the ERP?')).toBeInTheDocument()
    expect(await screen.findByText('2 breakdown lines at rate 0', { exact: false })).toBeInTheDocument()
    expect(fetchMock.mock.calls.every((c) => !String(c[0]).endsWith('/push'))).toBe(true) // nothing created yet
    fireEvent.click(screen.getByRole('button', { name: 'Create 1 templates' }))
    await waitFor(() => expect(screen.getByText('1 templates created in the ERP')).toBeInTheDocument())
    const call = fetchMock.mock.calls.find((c) => String(c[0]).endsWith('/push'))!
    expect(JSON.parse(call[1].body)).toEqual({ numbers: ['1'], approved: false, confirmed: true })
  })
  it('the confirmation cannot be confirmed while a template is blocked', async () => {
    const plan = { create: [], blocked: [{ key: '1', title: 'x', uom: null, category: null, lines: 1, reasons: ['breakdown line 1: no ERP item code (enter an existing item)'] }], done: [], skipped: [] }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(json(200, plan)))
    renderWith(<TitleResult runId="r1" readOnly={false} output={out([line('1', { approved: true })])} />)
    fireEvent.click(screen.getAllByRole('button', { name: 'Push' })[0])
    expect(await screen.findByText(/no ERP item code/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Create/ })).toBeDisabled()
  })
  it('the breakdown warnings go away as soon as the item is fixed, before saving', () => {
    const problem = 'breakdown line 1 (Paint): no ERP item code, enter an existing item'
    const l = line('1', { blocked: true, problems: [problem], breakdown: [{ table: 'material_items', item: null, item_label: 'Paint', qty_per_unit: 1, source: 'model knowledge – check', options: [{ item: 'PNT-1', item_label: 'Paint white' }] }] })
    renderWith(<TitleResult runId="r1" readOnly={false} output={out([l])} />)
    expect(screen.getByText(problem)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Use Paint white (PNT-1)' }))
    expect(screen.queryByText(problem)).toBeNull()
  })
  it('an older version is read only', () => {
    renderWith(<TitleResult runId="r1" readOnly output={out([line('1')])} />)
    expect(screen.queryByRole('button', { name: 'Push' })).toBeNull()
    expect(screen.getByLabelText('Approve line 1')).toBeDisabled()
  })
  it('renders in Arabic', () => {
    renderWith(<TitleResult runId="r1" readOnly={false} output={out([line('1')])} />, { language: 'ar' })
    expect(screen.getByText('المواد (والعدد الصغيرة)')).toBeInTheDocument()
  })
})

const run = (over: Partial<RunSnapshot> = {}): RunSnapshot => ({
  id: 'r1', status: 'completed', summary: '', output: null, error: null, cost_usd: 0, model_id: null, steps: [], plan: [], proposals: [], messages: [], version: 1,
  versions: [{ version: 1, reason: 'first' }], ...over,
})

describe('RunChat and VersionPicker', () => {
  it('sends a correction and shows the thread with the version it led to', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json(202, { id: 'r1', status: 'queued' }))
    vi.stubGlobal('fetch', fetchMock)
    const sent = vi.fn()
    renderWith(<RunChat run={run({ messages: [{ role: 'user', kind: 'correction', content: 'It is 14', output_version: 2, created_at: '' }] })} canCorrect onSent={sent} />)
    expect(screen.getByText('It is 14')).toBeInTheDocument()
    expect(screen.getByText('Led to version 2')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Send' })).toBeDisabled()
    fireEvent.change(screen.getByLabelText('What is wrong?'), { target: { value: ' fix it ' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(sent).toHaveBeenCalled())
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/runs/r1/messages')
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ content: 'fix it' })
  })
  it('has no input while the run is working or when corrections are not allowed', () => {
    const { unmount } = renderWith(<RunChat run={run({ status: 'running' })} canCorrect />)
    expect(screen.queryByLabelText('What is wrong?')).toBeNull()
    unmount()
    renderWith(<RunChat run={run()} canCorrect={false} />)
    expect(screen.queryByLabelText('What is wrong?')).toBeNull()
  })
  it('lets the user pick a version only when there are several', () => {
    const change = vi.fn()
    const { unmount } = renderWith(<VersionPicker versions={[{ version: 1, reason: 'first' }]} value={1} onChange={change} />)
    expect(screen.queryByRole('combobox')).toBeNull()
    unmount()
    renderWith(<VersionPicker versions={[{ version: 1, reason: 'first' }, { version: 2, reason: 'correction' }]} value={2} onChange={change} />)
    fireEvent.change(screen.getByRole('combobox'), { target: { value: '1' } })
    expect(change).toHaveBeenCalledWith(1)
  })
})

describe('ConsistencyNote', () => {
  const changed = (over = {}) => line('2', {
    breakdown: [bl({ item_label: 'Paint' }), bl({ item_label: 'Scaffolding', item: 'EQ-1', source: 'made consistent (from item 1)' })], breakdown_before: [bl({ item_label: 'Paint' })],
    consistency: { cluster: ['1', '2'], changes: [{ action: 'add_from', table: 'equipment_items', item_label: 'Scaffolding', from: null, to: 0.1, reason: 'the sibling item uses scaffolding' }], note: 'n' }, ...over })
  it('lists what was changed with its reason, and Undo restores the original breakdown', () => {
    renderWith(<TitleResult runId="r1" readOnly={false} output={out([changed()])} />)
    expect(screen.getByText('Made consistent with items 1: 1 changes')).toBeInTheDocument()
    expect(screen.getByText(/the sibling item uses scaffolding/)).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'Remove Scaffolding' })).toHaveLength(1)
    fireEvent.click(screen.getByRole('button', { name: 'Undo these changes' }))
    expect(screen.queryByText('Made consistent with items 1: 1 changes')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Remove Scaffolding' })).toBeNull() // the original breakdown is back
  })
  it('an item already sent to the ERP shows no Undo', () => {
    const sent = { id: 'p1', action: 'create_work_item_template', doctype: 'X', preview: { key: '2' } as never, status: 'executed', result_name: 'T-2', erp_error: null }
    renderWith(<TitleResult runId="r1" readOnly={false} output={out([changed()])} proposals={[sent]} />)
    expect(screen.queryByRole('button', { name: 'Undo these changes' })).toBeNull()
  })
})

describe('ReferencesNote', () => {
  it('names the Inventory documents a breakdown was based on', () => {
    renderWith(<TitleResult runId="r1" readOnly={false} output={out([line('1', { references: [{ id: 'd1', title: 'Tower B breakdown', doc_type: 'project_breakdown' }] })])} />)
    expect(screen.getByText('Based on:')).toBeInTheDocument()
    expect(screen.getByText('Tower B breakdown')).toBeInTheDocument()
  })
})
