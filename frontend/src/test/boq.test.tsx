import { fireEvent, screen, within } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import type { BoqLine, BoqOutput } from '@/api/types'
import { BoqResult } from '@/components/boq'
import { renderWith } from './helpers'

const line = (n: number, over: Partial<BoqLine> = {}): BoqLine => ({
  boq_item_no: `1.${n}`, item_no: String(n), section: 'أولا', part: 'main', description: `بند ${n}`, parent_text: '', unit_text: 'م3', uom: 'Cubic Meter',
  quantity: n * 10, evidence: { source: 'sheet BOQ cell B' + n, cell: 'B' + n, quote: 'x' }, qty_cell: 'D' + n, problems: [], ...over,
})
const out = (over: Partial<BoqOutput> = {}): BoqOutput => ({
  sheet: 'BOQ', lines: [line(1), line(2, { boq_item_no: '2.1.ب', parent_text: 'خرسانة مسلحة مقاومة 300', description: 'ب لزوم الاعمدة', problems: ['No quantity.'] })],
  sections: [{ part: 'main', title: 'أولا', lines: 2 }], skipped: [{ row: 4, kind: 'note', text: 'ملحوظة' }],
  units: [{ text: 'م3', uom: 'Cubic Meter', how: 'matched', lines: 2 }, { text: 'مقطوعية', uom: 'Nos', how: 'asked', lines: 1 }],
  warnings: [{ type: 'price_columns', message: 'This file has price columns: column E. They were ignored.' }], ...over,
})

describe('BoqResult', () => {
  it('shows the warnings, units, lines with their cells, parent text for a sub-item and the skipped rows', () => {
    renderWith(<BoqResult output={out()} />)
    expect(screen.getByRole('status')).toHaveTextContent('price columns')
    expect(screen.getByText('Lines (2)')).toBeInTheDocument()
    expect(screen.getByText('خرسانة مسلحة مقاومة 300')).toBeInTheDocument() // the specification, from the parent row
    expect(screen.getByText('No quantity.')).toBeInTheDocument()
    const row = screen.getByText('1.1').closest('tr') as HTMLElement
    expect(within(row).getByText('Cubic Meter')).toBeInTheDocument()
    expect(within(row).getByText('B1')).toBeInTheDocument()
    expect(screen.getByText(/you chose it/)).toBeInTheDocument()
    expect(screen.getByText('Rows that are not lines (1)')).toBeInTheDocument()
  })
  it('shows the first 100 lines and the rest on request', () => {
    const many = Array.from({ length: 130 }, (_, i) => line(i + 1))
    renderWith(<BoqResult output={out({ lines: many, warnings: [], skipped: [], units: [] })} />)
    expect(screen.getAllByRole('row')).toHaveLength(101) // header + 100
    fireEvent.click(screen.getByRole('button', { name: 'Show all 130 lines' }))
    expect(screen.getAllByRole('row')).toHaveLength(131)
  })
  it('renders in Arabic', () => {
    renderWith(<BoqResult output={out()} />, { language: 'ar' })
    expect(screen.getByText('البنود (2)')).toBeInTheDocument()
    expect(screen.getByText('الكمية')).toBeInTheDocument()
  })
})
