import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { Navigate, useLocation, useNavigate } from 'react-router-dom'

import { ApiError } from '@/api/client'
import { LanguageSwitch } from '@/components/LanguageSwitch'
import { Logo } from '@/components/Logo'
import { ErrorNote } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useSession } from '@/session/SessionContext'

export default function LoginPage() {
  const { t } = useTranslation()
  const { me, login } = useSession()
  const navigate = useNavigate()
  const location = useLocation()
  const [usr, setUsr] = useState('')
  const [pwd, setPwd] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const from = (location.state as { from?: string } | null)?.from ?? '/'

  if (me) return <Navigate to={from} replace />

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError('')
    try {
      await login(usr.trim(), pwd)
      navigate(from, { replace: true })
    } catch (err) {
      const type = err instanceof ApiError ? err.type : ''
      setError(
        type === 'RateLimited' ? t('auth.errRate')
        : type === 'AccountDisabled' ? t('auth.errDisabled')
        : type === 'ErpUnreachable' || type === 'NetworkError' ? t('auth.errUnreachable')
        : t('auth.errWrong'),
      )
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex min-h-screen flex-col px-4 py-6 sm:px-10">
      <div className="flex justify-end"><LanguageSwitch /></div>
      <div className="flex flex-1 items-center justify-center py-8">
        <form onSubmit={submit} className="flex w-full max-w-md flex-col gap-6 rounded-2xl border bg-card p-8 shadow-[0_1px_2px_rgba(15,27,45,0.04),0_12px_32px_rgba(15,27,45,0.06)]">
          <div className="flex flex-col items-center gap-3 text-center">
            <Logo size="login" />
            <div>
              <h1 className="text-2xl font-semibold">{t('auth.welcome')}</h1>
              <p className="mt-1 text-sm leading-relaxed text-muted-foreground">{t('auth.intro')}</p>
            </div>
          </div>
          {error && <ErrorNote message={error} />}
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="usr">{t('auth.username')}</Label>
            <Input id="usr" autoComplete="username" required value={usr} onChange={(e) => setUsr(e.target.value)} className="h-11" dir="ltr" />
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="pwd">{t('auth.password')}</Label>
            <Input id="pwd" type="password" autoComplete="current-password" required value={pwd} onChange={(e) => setPwd(e.target.value)} className="h-11" dir="ltr" />
          </div>
          <Button type="submit" disabled={busy || !usr || !pwd} className="h-12 text-base">{busy ? t('common.wait') : t('auth.signIn')}</Button>
          <p className="text-center text-xs leading-relaxed text-muted-foreground">{t('auth.privacy')}</p>
        </form>
      </div>
    </div>
  )
}
