import { screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import type { RunProposal } from '@/api/types'
import { PushState, pushStates } from '@/components/templates'
import { renderWith } from './helpers'

const prop = (key: string, status: string, extra: Partial<RunProposal> = {}): RunProposal => ({ id: key + status, action: 'call_method', doctype: 'Work Item Template V2', status, preview: { title: 't', key } as never, ...extra })

describe('push state of a template', () => {
  it('keeps the newest proposal of each line and ignores replaced ones', () => {
    const s = pushStates([prop('3.2', 'superseded'), prop('3.2', 'failed', { erp_error: 'x' }), prop('3.3', 'executed')])
    expect(s['3.2'].status).toBe('failed')
    expect(s['3.3'].status).toBe('executed')
  })
  it('shows the ERP refusal on the template', () => {
    renderWith(<PushState p={prop('3.2', 'failed', { erp_error: "Item X is in Item Group 'A', not 'Labor'" })} />)
    expect(screen.getByRole('alert')).toHaveTextContent("Not created. The ERP said: Item X is in Item Group 'A', not 'Labor'")
  })
  it('shows the created template', () => {
    renderWith(<PushState p={prop('3.2', 'executed', { result_name: 'WI-1' })} />)
    expect(screen.getByRole('status')).toHaveTextContent('Created in the ERP: WI-1')
  })
})
