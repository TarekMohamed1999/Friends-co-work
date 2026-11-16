import { TriangleAlert } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { useHealth } from '@/hooks/queries'
import { useSession } from '@/session/SessionContext'

/** For administrators: the worker stopped, the ERP or the model provider is down, or model calls are failing. */
export function HealthBanner() {
  const { t } = useTranslation()
  const { me } = useSession()
  const { data } = useHealth(!!me?.is_admin)
  if (!me?.is_admin || !data || data.alerts.length === 0) return null
  return (
    <ul role="status" className="mb-6 flex flex-col gap-1 rounded-xl border border-destructive/40 bg-destructive/10 px-4 py-3 text-sm text-destructive">
      {data.alerts.map((a) => (
        <li key={a} className="flex items-start gap-2">
          <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
          {t(`health.alert.${a}`)}
        </li>
      ))}
    </ul>
  )
}
