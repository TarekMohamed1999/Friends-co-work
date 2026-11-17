import { screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { RunsList } from '@/pages/DepartmentPage'
import { renderWith } from './helpers'

const reply = (body: unknown) => vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } }))

afterEach(() => vi.unstubAllGlobals())

describe('Department Runs tab', () => {
  it('lists the department runs, each opening its agent page on that run', async () => {
    const fetchMock = reply([{ id: 'r1', agent: 'tender.boq_parser', agent_name_en: 'BOQ parser', agent_name_ar: 'قارئ', status: 'completed', summary: 'Read 6 lines', created_at: '2026-11-17T10:00:00Z', cost_usd: 0 }])
    vi.stubGlobal('fetch', fetchMock)
    renderWith(<RunsList dept="tender" />)
    await waitFor(() => expect(screen.getByText('BOQ parser')).toBeInTheDocument())
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/runs?department=tender')
    expect(screen.getByText('Done')).toBeInTheDocument()
    expect(screen.getByText('Read 6 lines')).toBeInTheDocument()
    expect(screen.getByRole('link')).toHaveAttribute('href', '/d/tender/a/tender.boq_parser?run=r1')
  })
  it('says so when there are no runs', async () => {
    vi.stubGlobal('fetch', reply([]))
    renderWith(<RunsList dept="tender" />)
    await waitFor(() => expect(screen.getByText('No runs yet')).toBeInTheDocument())
  })
})
