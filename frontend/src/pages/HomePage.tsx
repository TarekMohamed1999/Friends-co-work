import { Inbox, LockKeyhole, Sparkles } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import { EmptyState, LetterBadge, PageHeader } from '@/components/states'
import { Button } from '@/components/ui/button'
import { useDepartments } from '@/hooks/queries'
import { pick } from '@/i18n'
import { useSession } from '@/session/SessionContext'

function greetingKey(): string {
  const h = new Date().getHours()
  return h < 12 ? 'home.morning' : h < 18 ? 'home.afternoon' : 'home.evening'
}

export default function HomePage() {
  const { t, i18n } = useTranslation()
  const { me, logout } = useSession()
  const { data: departments = [], isLoading } = useDepartments()
  if (!me) return null

  // Signed in with the ERP but not granted anything yet
  if (!me.has_access) {
    return (
      <div className="mx-auto max-w-xl pt-6">
        <EmptyState icon={LockKeyhole} title={t('home.noAccessTitle')} text={t('home.noAccessText')}>
          <p className="mt-2 text-sm text-muted-foreground" dir="ltr">{me.erp_user}</p>
          <Button variant="outline" className="mt-4 min-h-11" onClick={() => void logout()}>{t('auth.signOut')}</Button>
        </EmptyState>
      </div>
    )
  }

  const first = me.full_name.split(/\s+/)[0]
  return (
    <div className="flex flex-col gap-8">
      <PageHeader title={t(greetingKey(), { name: first })} subtitle={t('home.intro')} />
      <section className="flex flex-col gap-3">
        <h2 className="text-base font-semibold">{t('home.yourDepartments')}</h2>
        {isLoading ? (
          <p className="text-sm text-muted-foreground">{t('common.wait')}</p>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {departments.map((d) => {
              const name = pick(d, 'name', i18n.language)
              return (
                <Link key={d.slug} to={`/d/${d.slug}`} className="group flex items-center gap-4 rounded-2xl border bg-card p-5 shadow-xs transition-shadow hover:shadow-md focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                  <LetterBadge name={name} className="size-11 rounded-xl bg-accent text-lg" />
                  <span className="text-base font-semibold">{name}</span>
                </Link>
              )
            })}
          </div>
        )}
      </section>
      <div className="grid gap-4 md:grid-cols-2">
        <section className="flex flex-col gap-2 rounded-2xl border bg-card p-5">
          <h2 className="flex items-center gap-2 text-base font-semibold"><Inbox className="size-4" aria-hidden />{t('home.approvalsTitle')}</h2>
          <p className="text-sm leading-relaxed text-muted-foreground">{t('home.approvalsEmpty')}</p>
        </section>
        <section className="flex flex-col gap-2 rounded-2xl border bg-card p-5">
          <h2 className="flex items-center gap-2 text-base font-semibold"><Sparkles className="size-4" aria-hidden />{t('home.recentTitle')}</h2>
          <p className="text-sm leading-relaxed text-muted-foreground">{t('home.recentEmpty')}</p>
        </section>
      </div>
    </div>
  )
}
