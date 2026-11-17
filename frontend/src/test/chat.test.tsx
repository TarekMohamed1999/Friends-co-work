import { fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { Bubble, ChatPanel } from '@/components/chat-panel'
import { renderWith } from './helpers'

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
afterEach(() => vi.unstubAllGlobals())

const conv = (over = {}) => ({ id: 'c1', title: 'x', messages: [
  { id: 'm1', role: 'user', content: 'price this BOQ' },
  { id: 'm1:reply', role: 'assistant', content: 'Started BOQ to Tender on your file.', status: 'completed', runs: [{ run_id: 'r9', agent: 'tender.boq_to_tender', name_en: 'BOQ to Tender', name_ar: 'من جدول الكميات إلى العطاء', status: 'queued' }] }], ...over })

describe('ChatPanel', () => {
  it('sends a message with a file and shows the reply with a card that opens the started run', async () => {
    const fetchMock = vi.fn().mockImplementation((_url: string, init?: RequestInit) => Promise.resolve(init?.method === 'POST' ? json({ conversation_id: 'c1', run_id: 'r1' }, 202) : json(conv())))
    vi.stubGlobal('fetch', fetchMock)
    renderWith(<ChatPanel dept="tender" enabled ready />)
    fireEvent.change(screen.getByLabelText('Your message'), { target: { value: 'price this BOQ' } })
    fireEvent.change(screen.getByLabelText('Attach a file'), { target: { files: [new File(['a'], 'boq.xlsx')] } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    await waitFor(() => expect(screen.getByText('Started BOQ to Tender on your file.')).toBeInTheDocument())
    const post = fetchMock.mock.calls.find((c) => c[1]?.method === 'POST')!
    expect(post[0]).toBe('/api/v1/departments/tender/chat')
    expect((post[1].body as FormData).get('message')).toBe('price this BOQ')
    expect(((post[1].body as FormData).get('file') as File).name).toBe('boq.xlsx')
    expect(screen.getByRole('link', { name: /Open BOQ to Tender/ })).toHaveAttribute('href', '/d/tender/a/tender.boq_to_tender?run=r9')
  })
  it('says so when no agent is ready for the user, or the chat is not switched on', () => {
    const { unmount } = renderWith(<ChatPanel dept="tender" enabled={false} ready />)
    expect(screen.getByText(/once an agent in this department is ready/)).toBeInTheDocument()
    unmount()
    renderWith(<ChatPanel dept="tender" enabled ready={false} />)
    expect(screen.getByText(/not switched on yet/)).toBeInTheDocument()
  })
  it('shows a plain message when the server refuses', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(json({ detail: { type: 'ChatNotReady', message: 'The chat is not switched on yet. Ask the administrator' } }, 409)))
    renderWith(<ChatPanel dept="tender" enabled ready />)
    fireEvent.change(screen.getByLabelText('Your message'), { target: { value: 'hi' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('not switched on')
  })
  it('renders in Arabic', () => {
    renderWith(<ChatPanel dept="tender" enabled ready />, { language: 'ar' })
    expect(screen.getByText('ابدأ محادثة')).toBeInTheDocument()
  })
})

describe('Bubble', () => {
  it('says so when the assistant finished with an empty reply, instead of showing nothing', () => {
    renderWith(<ul><Bubble dept="tender" m={{ id: 'm1:reply', role: 'assistant', content: '', status: 'completed', runs: [] }} /></ul>)
    expect(screen.getByText('No answer came back. Please ask again.')).toBeInTheDocument()
  })
})
