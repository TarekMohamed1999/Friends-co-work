import { fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import AdminUsagePage, { duration } from '@/pages/AdminUsagePage'
import { renderWith } from './helpers'

const json = (body: unknown) => new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } })
const row = (key: string, extra = {}) => ({ key, calls: 2, input_tokens: 100, output_tokens: 20, cost_usd: 0.5, cost_egp: 25, ...extra })
const total = { calls: 2, cost_usd: 0.5, cost_egp: 25 }

function mockApi() {
  const fetchMock = vi.fn(async (url: string) => {
    if (url.includes('/usage/tasks')) {
      return json({ rows: [{ id: 'r1', summary: 'Read 6 lines', status: 'completed', started_at: '2026-11-17T10:00:00Z', parent_run_id: null, agent: 'tender.boq_parser', agent_name_en: 'BOQ parser', agent_name_ar: 'قارئ', department: 'tender', user: 'a@x', calls: 2, input_tokens: 100, output_tokens: 20, cost_usd: 0.5, cost_egp: 25, models: ['m1'], duration_ms: 125000 }], limit: 50, offset: 0, total: { tasks: 1, ...total, duration_ms: 125000 } })
    }
    const by = new URL(url, 'http://x').searchParams.get('group_by')
    return json({ group_by: by, from: '', to: '', rows: by === 'agent' ? [row('tender.boq_parser', { name_en: 'BOQ parser', name_ar: 'قارئ' })] : [row('m1')], total })
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => vi.unstubAllGlobals())

describe('Usage page', () => {
  it('formats time spent', () => {
    expect([duration(4200), duration(45000), duration(125000), duration(3725000), duration(null)]).toEqual(['4.2s', '45s', '2m 5s', '1h 2m', '-'])
  })
  it('shows per agent, per model and per task with time spent, and an agent click filters the others', async () => {
    const fetchMock = mockApi()
    renderWith(<AdminUsagePage />)
    await waitFor(() => expect(screen.getByText('Read 6 lines')).toBeInTheDocument())
    expect(screen.getAllByText('2m 5s', { selector: 'td' })).toHaveLength(2) // the run and the total
    expect(screen.getByRole('link', { name: /Read 6 lines/ })).toHaveAttribute('href', '/d/tender/a/tender.boq_parser?run=r1')
    fireEvent.click(screen.getByRole('button', { name: 'BOQ parser' }))
    await waitFor(() => expect(fetchMock.mock.calls.some(([u]) => String(u).includes('/usage/tasks') && String(u).includes('agent=tender.boq_parser'))).toBe(true))
    expect(fetchMock.mock.calls.some(([u]) => String(u).includes('group_by=model') && String(u).includes('agent=tender.boq_parser'))).toBe(true)
  })
})
