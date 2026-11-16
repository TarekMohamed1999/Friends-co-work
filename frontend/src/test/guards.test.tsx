import { screen } from '@testing-library/react'
import { Route, Routes } from 'react-router-dom'
import { describe, expect, it, vi } from 'vitest'

import type { Me } from '@/api/types'
import { RequireAdmin, RequireAuth } from '@/session/guards'
import { renderWith } from './helpers'

const state: { me: Me | null; loading: boolean } = { me: null, loading: false }
vi.mock('@/session/SessionContext', () => ({ useSession: () => state }))

const user: Me = { id: '1', erp_user: 'a@b.c', full_name: 'A B', language: 'en', is_admin: false, has_access: true }

function app() {
  return (
    <Routes>
      <Route path="/login" element={<p>login page</p>} />
      <Route path="/" element={<p>home</p>} />
      <Route path="/private" element={<RequireAuth><p>private</p></RequireAuth>} />
      <Route path="/admin" element={<RequireAdmin><p>admin area</p></RequireAdmin>} />
    </Routes>
  )
}

describe('route guards', () => {
  it('sends signed-out visitors to the sign-in page', () => {
    Object.assign(state, { me: null, loading: false })
    renderWith(app(), { route: '/private' })
    expect(screen.getByText('login page')).toBeInTheDocument()
  })
  it('lets a signed-in user through', () => {
    Object.assign(state, { me: user, loading: false })
    renderWith(app(), { route: '/private' })
    expect(screen.getByText('private')).toBeInTheDocument()
  })
  it('waits while the session is loading instead of redirecting', () => {
    Object.assign(state, { me: null, loading: true })
    renderWith(app(), { route: '/private' })
    expect(screen.queryByText('login page')).not.toBeInTheDocument()
  })
  it('keeps non-admins out of admin pages', () => {
    Object.assign(state, { me: user, loading: false })
    renderWith(app(), { route: '/admin' })
    expect(screen.getByText('home')).toBeInTheDocument()
    Object.assign(state, { me: { ...user, is_admin: true }, loading: false })
    renderWith(app(), { route: '/admin' })
    expect(screen.getByText('admin area')).toBeInTheDocument()
  })
})
