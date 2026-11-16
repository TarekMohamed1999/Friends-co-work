import type { LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'

import { cn } from '@/lib/utils'

export function EmptyState({ icon: Icon, title, text, children, className }: { icon?: LucideIcon; title: string; text?: string; children?: ReactNode; className?: string }) {
  return (
    <div className={cn('flex flex-col items-center gap-2 rounded-2xl border border-dashed border-input bg-card px-6 py-14 text-center', className)}>
      {Icon && (
        <span className="mb-1 flex size-12 items-center justify-center rounded-full bg-gold-soft text-gold-text">
          <Icon className="size-6" aria-hidden />
        </span>
      )}
      <h2 className="text-lg font-semibold">{title}</h2>
      {text && <p className="max-w-md text-sm leading-relaxed text-muted-foreground">{text}</p>}
      {children}
    </div>
  )
}

export function PageHeader({ title, subtitle, actions, back }: { title: ReactNode; subtitle?: string; actions?: ReactNode; back?: ReactNode }) {
  return (
    <div className="flex flex-col gap-3">
      {back}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-col gap-1">
          <h1 className="text-2xl font-semibold sm:text-[28px]">{title}</h1>
          {subtitle && <p className="text-sm text-muted-foreground">{subtitle}</p>}
        </div>
        {actions}
      </div>
    </div>
  )
}

export function ErrorNote({ message }: { message: string }) {
  return (
    <p role="alert" className="rounded-xl border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm text-destructive">
      {message}
    </p>
  )
}

/** First letter of a name; skips the Arabic article "ال" so names like العطاءات and التعاقدات do not all get the same letter. */
export function badgeLetter(name: string): string {
  const n = name.trim().replace(/^ال(?=.)/, '')
  return n.charAt(0).toUpperCase()
}

export function LetterBadge({ name, className }: { name: string; className?: string }) {
  return (
    <span aria-hidden className={cn('flex size-6 shrink-0 items-center justify-center rounded-md bg-muted text-xs font-semibold text-primary', className)}>
      {badgeLetter(name)}
    </span>
  )
}
