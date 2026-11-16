import { useTranslation } from 'react-i18next'

import { LanguageSwitch } from '@/components/LanguageSwitch'
import { PageHeader } from '@/components/states'
import { Button } from '@/components/ui/button'
import { useSession } from '@/session/SessionContext'

export default function ProfilePage() {
  const { t } = useTranslation()
  const { me, logout } = useSession()
  if (!me) return null
  return (
    <div className="flex max-w-xl flex-col gap-6">
      <PageHeader title={t('nav.profile')} />
      <section className="flex flex-col gap-4 rounded-2xl border bg-card p-6">
        <div><p className="text-xs text-muted-foreground">{t('profile.name')}</p><p className="font-semibold">{me.full_name}</p></div>
        <div><p className="text-xs text-muted-foreground">{t('profile.erpUser')}</p><p className="font-semibold" dir="ltr">{me.erp_user}</p></div>
        <div className="flex flex-col gap-2"><p className="text-xs text-muted-foreground">{t('common.language')}</p><LanguageSwitch className="w-fit" /></div>
      </section>
      <Button variant="outline" className="min-h-11 w-fit" onClick={() => void logout()}>{t('auth.signOut')}</Button>
    </div>
  )
}
