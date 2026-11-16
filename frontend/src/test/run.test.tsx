import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import type { RunSnapshot } from '@/api/types'
import { RunResult } from '@/components/run'
import { renderWith } from './helpers'

const base: RunSnapshot = {
  id: 'r1', status: 'awaiting_approval', summary: '', error: null, cost_usd: 0.001, model_id: 'm', steps: [], plan: [], proposals: [],
  output: {
    answer: 'Concrete is 120 m3.',
    facts: [
      { label: 'Concrete', value: '120 m3', confidence: 0.95, evidence: { source: 'boq.csv', page: null, cell: 'B2', quote: '120' }, evidence_verified: true },
      { label: 'Steel', value: '40', confidence: 0.5, evidence: { source: 'boq.csv', page: 2, cell: null, quote: '40 t' }, evidence_verified: false },
      { label: 'Scan', value: 'x', confidence: 0.7, evidence: { source: 'scan.pdf', page: 1, cell: null, quote: 'x' }, evidence_verified: null },
    ],
    not_found: ['Project Tower'],
  },
}

describe('RunResult', () => {
  it('shows the empty state before any run', () => {
    renderWith(<RunResult run={null} />)
    expect(screen.getByText('No result yet')).toBeInTheDocument()
  })
  it('shows each value with its source and whether the quote was verified', () => {
    renderWith(<RunResult run={base} />)
    expect(screen.getByText('Concrete is 120 m3.')).toBeInTheDocument()
    expect(screen.getByText('Quote found in the file')).toBeInTheDocument()
    expect(screen.getByText('Quote not found in the file: check it')).toBeInTheDocument()
    expect(screen.getByText('Cannot be checked automatically')).toBeInTheDocument()
    expect(screen.getByText('boq.csv · B2')).toBeInTheDocument()
    expect(screen.getByText('Project Tower')).toBeInTheDocument()
  })
  it('lists proposed ERP drafts as waiting for approval', () => {
    const run = { ...base, proposals: [{ id: 'p1', action: 'insert_draft', doctype: 'ToDo', status: 'pending', preview: { title: 'ToDo', fields: [{ label: 'Description', value: 'Order concrete' }] } }] }
    renderWith(<RunResult run={run} />)
    expect(screen.getByText('Order concrete')).toBeInTheDocument()
    expect(screen.getByText('Waiting for approval')).toBeInTheDocument()
  })
  it('shows a plain error message when the run failed', () => {
    renderWith(<RunResult run={{ ...base, status: 'failed', output: null, error: { type: 'provider', message: 'The model provider could not be reached' } }} />)
    expect(screen.getByRole('alert')).toHaveTextContent('could not be reached')
  })
  it('renders in Arabic', () => {
    renderWith(<RunResult run={base} />, { language: 'ar' })
    expect(screen.getByText('القيم ومصدر كل منها')).toBeInTheDocument()
  })
})
