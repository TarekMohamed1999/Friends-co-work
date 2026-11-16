import { fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { RunProposal } from '@/api/types'
import { ProposalCard } from '@/components/proposals'
import { renderWith } from './helpers'

const p: RunProposal = { id: 'p1', action: 'insert_draft', doctype: 'ToDo', status: 'pending', preview: { title: 'ToDo', fields: [{ label: 'Description', value: 'Order concrete' }] } }
const reply = (status: number, body: unknown) => vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }))

afterEach(() => vi.unstubAllGlobals())

describe('ProposalCard', () => {
  it('approves and shows the ERP draft that was created', async () => {
    const fetchMock = reply(200, { ...p, status: 'executed', result_name: 'TD-1', erp_link: 'http://erp/app/todo/TD-1' })
    vi.stubGlobal('fetch', fetchMock)
    renderWith(<ul><ProposalCard p={p} /></ul>)
    fireEvent.click(screen.getByRole('button', { name: 'Approve and create' }))
    await waitFor(() => expect(screen.getByText('TD-1')).toBeInTheDocument())
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/proposals/p1/approve')
    expect(screen.getByRole('link', { name: /Open in the ERP/ })).toHaveAttribute('href', 'http://erp/app/todo/TD-1')
    expect(screen.queryByRole('button', { name: 'Approve and create' })).toBeNull()
  })
  it('rejects with a note', async () => {
    const fetchMock = reply(200, { ...p, status: 'rejected' })
    vi.stubGlobal('fetch', fetchMock)
    renderWith(<ul><ProposalCard p={p} /></ul>)
    fireEvent.click(screen.getByRole('button', { name: 'Reject' }))
    fireEvent.change(screen.getByPlaceholderText('Why? (optional)'), { target: { value: 'wrong project' } })
    fireEvent.click(screen.getByRole('button', { name: 'Confirm reject' }))
    await waitFor(() => expect(screen.getByText('Rejected')).toBeInTheDocument())
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ note: 'wrong project' })
  })
  it('shows the error when the ERP refuses', async () => {
    vi.stubGlobal('fetch', reply(422, { detail: { type: 'ValidationError', message: 'ERP said no' } }))
    renderWith(<ul><ProposalCard p={p} /></ul>)
    fireEvent.click(screen.getByRole('button', { name: 'Approve and create' }))
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('ERP said no'))
  })
  it('has no buttons for a handled proposal, and renders in Arabic', () => {
    renderWith(<ul><ProposalCard p={{ ...p, status: 'rejected' }} /></ul>, { language: 'ar' })
    expect(screen.queryByRole('button')).toBeNull()
  })
})

describe('RunFeedback', () => {
  it('sends the verdict and the note, then says thank you', async () => {
    const { RunFeedback } = await import('@/components/RunFeedback')
    const fetchMock = reply(201, { id: 'f1', verdict: 'incorrect' })
    vi.stubGlobal('fetch', fetchMock)
    renderWith(<RunFeedback runId="r1" />)
    fireEvent.click(screen.getByRole('button', { name: 'Wrong' }))
    fireEvent.change(screen.getByPlaceholderText('What was wrong? (optional)'), { target: { value: 'wrong qty' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(screen.getByText(/Your feedback was saved/)).toBeInTheDocument())
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/runs/r1/feedback')
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ verdict: 'incorrect', note: 'wrong qty' })
  })
})
