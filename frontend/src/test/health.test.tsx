import { screen, waitFor } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import AdminHealthPage from '@/pages/AdminHealthPage'
import { renderWith } from './helpers'

const snap = {
  checks: { database: 'ok', redis: 'ok', worker: 'no heartbeat', erp: 'down', provider: 'ok' }, alerts: ['worker_missing', 'erp_down'], queue_depth: 2,
  worker_heartbeat_age_s: null, provider_errors_last_hour: { calls: 10, failed: 3, rate: 0.3 }, memory: { total_bytes: 8 * 1024 ** 3, available_bytes: 4 * 1024 ** 3 }, disk: null,
}
afterEach(() => vi.unstubAllGlobals())

describe('AdminHealthPage', () => {
  it('shows each check, the numbers and handles a missing heartbeat or disk', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(snap), { status: 200, headers: { 'Content-Type': 'application/json' } })))
    renderWith(<AdminHealthPage />)
    await waitFor(() => expect(screen.getByText('Background worker')).toBeInTheDocument())
    expect(screen.getByText('No heartbeat')).toBeInTheDocument()
    expect(screen.getByText('Not reachable')).toBeInTheDocument()
    expect(screen.getByText('3 of 10')).toBeInTheDocument()
    expect(screen.getByText('never')).toBeInTheDocument()
  })
  it('renders in Arabic', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify(snap), { status: 200, headers: { 'Content-Type': 'application/json' } })))
    renderWith(<AdminHealthPage />, { language: 'ar' })
    await waitFor(() => expect(screen.getByText('المعالج الخلفي')).toBeInTheDocument())
  })
})
