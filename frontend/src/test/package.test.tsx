import { screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { PackageOutput } from '@/api/types'
import { PackageView } from '@/components/package'
import { renderWith } from './helpers'

const line = { boq_item_no: '1', description: 'حفر للأساسات', unit: 'م3', status: 'none', template: null, template_name: null, reason: null, candidates: [], ambiguous: false, problems: [], needs_template: true, quantity: 10, section: '', part: 'main', approved: false }
const tpl = { boq_item_no: '1', source_text: 'حفر للأساسات', template_name: 'حفر أساسات', description: '', uom: 'Cubic Meter', category: null, numbers: [], problems: [], hints: [], blocked: false, duplicates: [], decision: 'new', existing_template: null, approved: false,
  breakdown: [{ table: 'material_items', item: 'SAND-1', item_label: 'Sand', qty_per_unit: 2, source: 'similar template: X' }, { table: 'labor_items', item: 'LAB-1', item_label: 'Labour', qty_per_unit: 1, source: 'model knowledge' }] }
const t2out = { answer: 'matched', lines: [line], templates: [tpl], no_template: ['1'], material_gaps: [], warnings: [] }
const t5out = { answer: 'priced', note: 'n', base_currency: 'EGP', fx: {}, max_age_days: 60, warnings: [], written: false,
  items: [{ table: 'material_items', item: 'SAND-1', item_label: 'Sand', uom: 'Ton', lines: ['1'], basis: 'average', rate: 100, doc_count: 2, flags: [], similar: null, manual: false },
    { table: 'labor_items', item: 'LAB-1', item_label: 'Labour', uom: 'Hr', lines: ['1'], basis: 'average', rate: null, doc_count: 0, flags: ['no recent price'], similar: null, manual: false }] }

vi.mock('@/hooks/useRunStream', () => ({
  useRunStream: (id: string | null) => (id ? { id, status: 'completed', summary: '', output: id === 'p2' ? t2out : id === 'p3' ? t5out : { answer: `result of ${id}` }, error: null, cost_usd: 0, model_id: null, steps: [], plan: [], proposals: [] } : null),
}))

const pkg = (over: Partial<PackageOutput> = {}): PackageOutput => ({
  answer: 'x', tender: 'TND-1', counts: { lines: 12, matched: 9, to_propose: 3, priced: 20, no_price: 4 }, warnings: [],
  steps: [
    { agent: 'tender.boq_parser', label: 'Read the BOQ', run_id: 'p1', status: 'done', message: null },
    { agent: 'tender.breakdown_engineer', label: 'Match templates and prepare breakdowns', run_id: 'p2', status: 'done', message: null },
    { agent: 'tender.pricing', label: 'Price the items', run_id: 'p3', status: 'done', message: null },
  ], ...over,
})

describe('PackageView', () => {
  it('shows the steps, the counts, and the result of every finished step', () => {
    renderWith(<PackageView output={pkg()} />)
    expect(screen.getByText('Items with no price').nextSibling).toHaveTextContent('4')
    expect(screen.getByText('Tender: TND-1')).toBeInTheDocument()
    // one card per BOQ line: the description read, the proposed title, the breakdown by part with rates, and the cost per unit
    expect(screen.getAllByText('حفر للأساسات').length).toBeGreaterThan(0)
    expect(screen.getByLabelText('Template title for line 1')).toHaveValue('حفر أساسات')
    expect(screen.getByText('Materials (and small tools)')).toBeInTheDocument()
    expect(screen.getByText('100')).toBeInTheDocument()
    expect(screen.getByText('no recent price')).toBeInTheDocument()
    expect(screen.getByText(/Estimated cost per unit/)).toHaveTextContent('200')
    expect(screen.getAllByRole('listitem').filter((li) => li.textContent?.includes('Sand') && li.textContent?.includes('حفر للأساسات')).length).toBe(1) // no second, separate results list
    expect(screen.queryByText('result of p1')).toBeNull()
  })
  it('names the step that stopped the package and says what to do', () => {
    renderWith(<PackageView output={pkg({ steps: [{ agent: 'tender.boq_parser', label: 'Read the BOQ', run_id: 'p1', status: 'failed', message: 'The file has no readable table' }] })} />)
    expect(screen.getByRole('alert')).toHaveTextContent('The file has no readable table')
    expect(screen.getByText(/start the package again/)).toBeInTheDocument()
  })
  it('renders in Arabic', () => {
    renderWith(<PackageView output={pkg()} />, { language: 'ar' })
    expect(screen.getByText('بنود الكميات')).toBeInTheDocument()
  })
  it('shows the matching run while it is still working, with the step marked as running', () => {
    renderWith(<PackageView output={pkg({ steps: [
      { agent: 'tender.boq_parser', label: 'Read the BOQ', run_id: 'p1', status: 'done', message: null },
      { agent: 'tender.breakdown_engineer', label: 'Match templates and prepare breakdowns', run_id: 'p2', status: 'running', message: null }] })} />)
    expect(screen.getByText('Working…')).toBeInTheDocument()
    expect(screen.getByLabelText('Template title for line 1')).toBeInTheDocument() // the items done so far are already on the page
  })
})
