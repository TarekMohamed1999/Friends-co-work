import { TriangleAlert } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { useBudgets } from '@/hooks/queries'
import { useSession } from '@/session/SessionContext'

/** For administrators: every agent, department or user at the alert line or over its monthly budget. */
export function BudgetBanner() {
  const { t } = useTranslation()
  const { me } = useSession()
  const { data = [] } = useBudgets(!!me?.is_admin)
  const hot = data.filter((b) => b.state !== 'ok')
  if (!me?.is_admin || hot.length === 0) return null
  return (
    <ul role="status" className="mb-6 flex flex-col gap-1 rounded-xl border border-gold/40 bg-gold-soft px-4 py-3 text-sm text-gold-text">
      {hot.map((b) => (
        <li key={`${b.scope}-${b.id}`} className="flex items-start gap-2">
          <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
          {t(b.state === 'blocked' ? 'usage.budgetBlocked' : 'usage.budgetAlert', { name: b.name, scope: t(`usage.scope.${b.scope}`), pct: Math.round(b.pct) })}
        </li>
      ))}
    </ul>
  )
}
