import { fireEvent, screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import type { RunQuestion } from '@/api/types'
import { AnsweredQuestions, QuestionCard } from '@/components/question'
import { renderWith } from './helpers'

const q: RunQuestion = {
  id: 'q1', seq: 1, question: 'Which unit does "م3" mean?', status: 'open', answer: null, expires_at: null, allow_free_text: true,
  options: [{ label: 'Cubic metre', value: 'm3' }, { label: 'Square metre', value: 'm2' }],
}
const reply = (status: number, body: unknown) => vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } }))
afterEach(() => vi.unstubAllGlobals())

describe('QuestionCard', () => {
  it('sends the chosen option', async () => {
    const fetchMock = reply(202, { id: 'r1', status: 'queued' })
    vi.stubGlobal('fetch', fetchMock)
    renderWith(<QuestionCard runId="r1" question={q} />)
    expect(screen.getByRole('button', { name: 'Send answer' })).toBeDisabled()
    fireEvent.click(screen.getByLabelText('Square metre'))
    fireEvent.click(screen.getByRole('button', { name: 'Send answer' }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalled())
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/runs/r1/answer')
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ option: 'm2' })
  })
  it('sends free text and clears the option; typing replaces a chosen option', async () => {
    const fetchMock = reply(202, { id: 'r1', status: 'queued' })
    vi.stubGlobal('fetch', fetchMock)
    renderWith(<QuestionCard runId="r1" question={q} />)
    fireEvent.click(screen.getByLabelText('Cubic metre'))
    fireEvent.change(screen.getByLabelText('Something else'), { target: { value: ' per piece ' } })
    expect(screen.getByLabelText('Cubic metre')).not.toBeChecked()
    fireEvent.click(screen.getByRole('button', { name: 'Send answer' }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalled())
    expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({ text: 'per piece' })
  })
  it('hides the text box when the question allows only the options', () => {
    renderWith(<QuestionCard runId="r1" question={{ ...q, allow_free_text: false }} />)
    expect(screen.queryByLabelText('Something else')).toBeNull()
  })
  it('shows the server message when the answer is refused', async () => {
    vi.stubGlobal('fetch', reply(409, { detail: { type: 'QuestionExpired', message: 'This question expired. Run the agent again' } }))
    renderWith(<QuestionCard runId="r1" question={q} />)
    fireEvent.click(screen.getByLabelText('Cubic metre'))
    fireEvent.click(screen.getByRole('button', { name: 'Send answer' }))
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('expired'))
  })
  it('renders in Arabic', () => {
    renderWith(<QuestionCard runId="r1" question={q} />, { language: 'ar' })
    expect(screen.getByText('الوكيل يحتاج إلى إجابتك')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'إرسال الإجابة' })).toBeInTheDocument()
  })
})

describe('AnsweredQuestions', () => {
  it('lists answered and expired questions, not open ones', () => {
    renderWith(<AnsweredQuestions questions={[{ ...q, status: 'answered', answer: 'Cubic metre (m3)' }, { ...q, id: 'q2', seq: 2, status: 'expired' }, { ...q, id: 'q3', seq: 3 }]} />)
    expect(screen.getByText('Cubic metre (m3)')).toBeInTheDocument()
    expect(screen.getByText('No answer was given in time')).toBeInTheDocument()
    expect(screen.getAllByRole('listitem')).toHaveLength(2)
  })
})
