import { fireEvent, screen } from '@testing-library/react'
import { Route, Routes } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import type { AgentCard } from '@/api/types'
import { checkFile, FileDrop, PlanList, RunProgress } from '@/components/agent'
import { AccessChip, AgentCardView } from '@/pages/DepartmentPage'
import { renderWith } from './helpers'

const card: AgentCard = { slug: 'tender.boq_parser', name_en: 'BOQ parser', name_ar: 'محلل جداول الكميات', description_en: 'Reads a BOQ.', description_ar: 'يقرأ جدول كميات.', can_run: true, can_approve: false }

describe('agent cards', () => {
  it('a runnable card links to the agent page', () => {
    renderWith(<AgentCardView deptSlug="tender" card={card} />)
    const link = screen.getByRole('link', { name: /BOQ parser/ })
    expect(link).toHaveAttribute('href', '/d/tender/a/tender.boq_parser')
  })
  it('a card without access is not a link and says so', () => {
    renderWith(<AgentCardView deptSlug="tender" card={{ ...card, can_run: false }} />)
    expect(screen.queryByRole('link')).not.toBeInTheDocument()
    expect(screen.getByText('No access')).toBeInTheDocument()
  })
  it('shows the Arabic name and chip in Arabic', () => {
    renderWith(<AgentCardView deptSlug="tender" card={{ ...card, can_approve: true }} />, { language: 'ar' })
    expect(screen.getByText('محلل جداول الكميات')).toBeInTheDocument()
    expect(screen.getByText('يمكنك التشغيل والموافقة')).toBeInTheDocument()
  })
  it('access chip distinguishes run+approve, run only and none', () => {
    const { unmount } = renderWith(<AccessChip card={{ can_run: true, can_approve: true }} />)
    expect(screen.getByText('You can run and approve')).toBeInTheDocument()
    unmount()
    renderWith(<AccessChip card={{ can_run: true, can_approve: false }} />)
    expect(screen.getByText('You can run')).toBeInTheDocument()
  })
  it('lives under the department route (smoke)', () => {
    renderWith(<Routes><Route path="/d/:dept" element={<AgentCardView deptSlug="x" card={card} />} /></Routes>, { route: '/d/x' })
    expect(screen.getByText('BOQ parser')).toBeInTheDocument()
  })
})

describe('run progress and to-do list', () => {
  it('shows an empty hint before any run', () => {
    renderWith(<RunProgress steps={[]} />)
    expect(screen.getByText(/steps of a run appear here/i)).toBeInTheDocument()
  })
  it('lists the named steps with their state for screen readers', () => {
    renderWith(<RunProgress steps={[{ kind: 'file_read', label: 'File read', state: 'done' }, { kind: 'model_call', label: 'Asking the model', state: 'running' }]} />)
    expect(screen.getByText('File read')).toBeInTheDocument()
    expect(screen.getByText('done')).toBeInTheDocument()
    expect(screen.getByText('in progress')).toBeInTheDocument()
  })
  it('counts finished items, treating skipped as finished', () => {
    renderWith(<PlanList items={[{ title: 'Read file', state: 'done' }, { title: 'Skip sums', state: 'skipped' }, { title: 'Match item', state: 'doing' }, { title: 'Draft', state: 'todo', note: 'needs 3 first' }]} />)
    expect(screen.getByText('2 of 4 done')).toBeInTheDocument()
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '2')
    expect(screen.getByText('needs 3 first')).toBeInTheDocument()
  })
  it('explains the empty to-do list', () => {
    renderWith(<PlanList items={[]} />)
    expect(screen.getByText(/works through a list of tasks/i)).toBeInTheDocument()
  })
})

describe('file drop', () => {
  const types = ['pdf', 'jpeg', 'png', 'xlsx']
  it('checks type and size', () => {
    expect(checkFile({ name: 'a.PDF', size: 1000 }, types, 25)).toBeNull()
    expect(checkFile({ name: 'photo.JPG', size: 1000 }, types, 25)).toBeNull()
    expect(checkFile({ name: 'run.exe', size: 1000 }, types, 25)).toBe('type')
    expect(checkFile({ name: 'big.pdf', size: 26 * 1024 * 1024 }, types, 25)).toBe('size')
  })
  it('rejects a bad file with a message and accepts a good one', () => {
    const onChange = vi.fn()
    renderWith(<FileDrop types={types} maxMb={25} maxPages={40} file={null} onChange={onChange} />)
    const input = screen.getByTestId('file-input')
    fireEvent.change(input, { target: { files: [new File(['x'], 'virus.exe')] } })
    expect(screen.getByRole('alert')).toHaveTextContent('not supported')
    expect(onChange).toHaveBeenLastCalledWith(null)
    fireEvent.change(input, { target: { files: [new File(['x'], 'boq.xlsx')] } })
    expect(onChange.mock.calls.at(-1)?.[0]).toBeInstanceOf(File)
  })
})

import { badgeLetter } from '@/components/states'
describe('letter badge', () => {
  it('skips the Arabic article so department badges differ', () => {
    expect(badgeLetter('العطاءات')).toBe('ع')
    expect(badgeLetter('التعاقدات')).toBe('ت')
    expect(badgeLetter('Tender')).toBe('T')
    expect(badgeLetter('ال')).toBe('ا')
  })
})
