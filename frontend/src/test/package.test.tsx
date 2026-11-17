import { screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'

import type { PackageOutput } from '@/api/types'
import { PackageView } from '@/components/package'
import { renderWith } from './helpers'

vi.mock('@/hooks/useRunStream', () => ({
  useRunStream: (id: string | null) => (id ? { id, status: 'completed', summary: '', output: { answer: `result of ${id}` }, error: null, cost_usd: 0, model_id: null, steps: [], plan: [], proposals: [] } : null),
}))

const pkg = (over: Partial<PackageOutput> = {}): PackageOutput => ({
  answer: 'x', tender: 'TND-1', counts: { lines: 12, matched: 9, to_propose: 3, priced: 20, no_price: 4 }, warnings: [],
  steps: [
    { agent: 'tender.boq_parser', label: 'Read the BOQ', run_id: 'p1', status: 'done', message: null },
    { agent: 'tender.breakdown_engineer', label: 'Match templates and prepare breakdowns', run_id: 'p2', status: 'done', message: null },
    { agent: 'tender.pricing', label: 'Price the items', run_id: null, status: 'left_out', message: 'You are not allowed to run the agent tender.pricing' },
  ], ...over,
})

describe('PackageView', () => {
  it('shows the steps, the counts, and the result of every finished step', () => {
    renderWith(<PackageView output={pkg()} />)
    expect(screen.getByText('Left out: you cannot run this agent')).toBeInTheDocument()
    expect(screen.getByText('Items with no price').nextSibling).toHaveTextContent('4')
    expect(screen.getByText('Tender: TND-1')).toBeInTheDocument()
    expect(screen.getByText('result of p1')).toBeInTheDocument()
    expect(screen.getByText('result of p2')).toBeInTheDocument()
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
})
