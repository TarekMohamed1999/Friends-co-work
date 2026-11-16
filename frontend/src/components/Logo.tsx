import { useTranslation } from 'react-i18next'

import { cn } from '@/lib/utils'

/** The real Friends logo image (from the ERP's branding file), in the size each place needs. */
export function Logo({ size = 'sidebar', className }: { size?: 'sidebar' | 'login'; className?: string }) {
  const { t } = useTranslation()
  const src = size === 'login' ? '/brand/friends-logo-640.png' : '/brand/friends-logo-320.png'
  return <img src={src} alt={t('app.company')} className={cn(size === 'login' ? 'h-24 w-auto' : 'h-auto w-36', className)} />
}

/** Roof-and-window mark for tight places (phone header). */
export function LogoMark({ className }: { className?: string }) {
  const { t } = useTranslation()
  return <img src="/brand/friends-mark-256.png" alt={t('app.company')} className={cn('size-9', className)} />
}
