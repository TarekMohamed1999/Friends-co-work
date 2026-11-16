import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { api, ApiError, onSessionExpired, setCsrf } from '@/api/client'

function mockFetch(status: number, body: unknown) {
  const fn = vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } }))
  vi.stubGlobal('fetch', fn)
  return fn
}

describe('api client', () => {
  beforeEach(() => setCsrf(''))
  afterEach(() => vi.unstubAllGlobals())

  it('sends the CSRF header on writes only, and never on reads', async () => {
    setCsrf('tok123')
    const fn = mockFetch(200, { ok: true })
    await api.get('/api/v1/me')
    await api.post('/api/v1/x', { a: 1 })
    await api.patch('/api/v1/x', {})
    await api.put('/api/v1/x', {})
    const headers = fn.mock.calls.map((c) => (c[1] as RequestInit).headers as Record<string, string>)
    expect(headers[0]['X-CW-CSRF']).toBeUndefined()
    expect(headers.slice(1).every((h) => h['X-CW-CSRF'] === 'tok123')).toBe(true)
    expect((fn.mock.calls[0][1] as RequestInit).credentials).toBe('same-origin')
  })

  it('maps the {detail:{type,message}} error shape', async () => {
    mockFetch(403, { detail: { type: 'PermissionError', message: 'Administrators only' } })
    await expect(api.get('/api/v1/admin/users')).rejects.toMatchObject({ type: 'PermissionError', status: 403, message: 'Administrators only' })
  })

  it('turns FastAPI validation lists into a plain message', async () => {
    mockFetch(422, { detail: [{ loc: ['body', 'x'], msg: 'field required' }] })
    const e = (await api.post('/api/v1/x').catch((x: unknown) => x)) as ApiError
    expect(e.type).toBe('ValidationError')
    expect(e.message).not.toContain('field required')
  })

  it('tells listeners about a 401 so the user is sent to sign in', async () => {
    const seen = vi.fn()
    const off = onSessionExpired(seen)
    mockFetch(401, { detail: { type: 'SessionExpired', message: 'Please sign in again' } })
    await expect(api.get('/api/v1/me')).rejects.toBeInstanceOf(ApiError)
    expect(seen).toHaveBeenCalledOnce()
    off()
  })

  it('reports an unreachable server as NetworkError', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('fail')))
    await expect(api.get('/api/v1/me')).rejects.toMatchObject({ type: 'NetworkError', status: 0 })
  })
})
