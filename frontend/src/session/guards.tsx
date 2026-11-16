import type { ReactNode } from 'react'
import { Navigate, useLocation } from 'react-router-dom'

import { useSession } from './SessionContext'

function Splash() {
  return <div className="flex min-h-screen items-center justify-center text-muted-foreground" role="status">…</div>
}

/** Everything except /login needs a signed-in user. */
export function RequireAuth({ children }: { children: ReactNode }) {
  const { me, loading } = useSession()
  const location = useLocation()
  if (loading) return <Splash />
  if (!me) return <Navigate to="/login" state={{ from: location.pathname + location.search }} replace />
  return <>{children}</>
}

/** Admin pages: anyone else is sent home (the server answers 403 anyway). */
export function RequireAdmin({ children }: { children: ReactNode }) {
  const { me, loading } = useSession()
  if (loading) return <Splash />
  if (!me?.is_admin) return <Navigate to="/" replace />
  return <>{children}</>
}
