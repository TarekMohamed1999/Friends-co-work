import { useQuery, useQueryClient } from '@tanstack/react-query'
import { createContext, useCallback, useContext, useEffect, useMemo, type ReactNode } from 'react'

import { ApiError, api, onSessionExpired, setCsrf, V1 } from '@/api/client'
import type { Language, LoginResponse, Me } from '@/api/types'
import { applyLanguage } from '@/i18n'

interface SessionValue {
  me: Me | null
  loading: boolean
  login: (usr: string, pwd: string) => Promise<void>
  logout: () => Promise<void>
  setLanguage: (language: Language) => Promise<void>
}

const SessionContext = createContext<SessionValue | null>(null)
export const ME_KEY = ['me']

export function SessionProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()

  const { data: me = null, isLoading } = useQuery({
    queryKey: ME_KEY,
    queryFn: async () => {
      try {
        const data = await api.get<Me>(`${V1}/me`)
        if (data.csrf) setCsrf(data.csrf)
        return data
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null
        throw error
      }
    },
    staleTime: 5 * 60 * 1000,
    retry: false,
  })

  // A 401 anywhere means the session is gone: forget the user, the router sends them to sign in.
  useEffect(
    () =>
      onSessionExpired(() => {
        setCsrf('')
        queryClient.setQueryData(ME_KEY, null)
        queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== 'me' })
      }),
    [queryClient],
  )

  useEffect(() => {
    if (me?.language) applyLanguage(me.language)
  }, [me?.language])

  const login = useCallback(
    async (usr: string, pwd: string) => {
      const res = await api.post<LoginResponse>(`${V1}/auth/login`, { usr, pwd })
      setCsrf(res.csrf)
      queryClient.setQueryData(ME_KEY, { ...res.user, csrf: res.csrf })
    },
    [queryClient],
  )

  const logout = useCallback(async () => {
    try {
      await api.post(`${V1}/auth/logout`)
    } finally {
      setCsrf('')
      queryClient.clear()
      queryClient.setQueryData(ME_KEY, null)
    }
  }, [queryClient])

  const setLanguage = useCallback(
    async (language: Language) => {
      applyLanguage(language) // instant; saved for the user right after
      if (me) {
        await api.patch(`${V1}/me`, { language })
        queryClient.setQueryData(ME_KEY, { ...me, language })
      }
    },
    [me, queryClient],
  )

  const value = useMemo(() => ({ me, loading: isLoading, login, logout, setLanguage }), [me, isLoading, login, logout, setLanguage])
  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>
}

export function useSession(): SessionValue {
  const ctx = useContext(SessionContext)
  if (!ctx) throw new Error('useSession must be used inside SessionProvider')
  return ctx
}
