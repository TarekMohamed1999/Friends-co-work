import { useTranslation } from 'react-i18next'

import type { Language } from '@/api/types'
import { cn } from '@/lib/utils'
import { useSession } from '@/session/SessionContext'

const OPTIONS: { value: Language; label: string }[] = [
  { value: 'en', label: 'English' },
  { value: 'ar', label: 'العربية' },
]

export function LanguageSwitch({ className }: { className?: string }) {
  const { i18n, t } = useTranslation()
  const { setLanguage } = useSession()
  return (
    <div role="group" aria-label={t('common.language')} className={cn('inline-flex gap-1 rounded-xl border bg-card p-1', className)}>
      {OPTIONS.map((o) => (
        <button
          key={o.value}
          type="button"
          lang={o.value}
          aria-pressed={i18n.language === o.value}
          onClick={() => void setLanguage(o.value)}
          className={cn(
            'min-h-9 rounded-lg px-3 text-sm transition-colors',
            i18n.language === o.value ? 'bg-primary font-medium text-primary-foreground' : 'text-muted-foreground hover:bg-muted',
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}
