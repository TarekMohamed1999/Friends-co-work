import { CircleAlert, CircleCheck, CircleMinus, CircleSlash } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import type { PackageOutput, PackageStep } from '@/api/types'
import { RunResult } from '@/components/run'
import { useRunStream } from '@/hooks/useRunStream'
import { cn } from '@/lib/utils'

const ICON = { done: CircleCheck, failed: CircleAlert, left_out: CircleMinus, skipped: CircleSlash }
const TONE = { done: 'text-success', failed: 'text-destructive', left_out: 'text-gold-text', skipped: 'text-muted-foreground' }

/** One step's own result, loaded from its child run, so every edit, approval, Push and Add all works on that run as on its own page. */
function StepResult({ step, onChanged }: { step: PackageStep; onChanged?: () => void }) {
  const run = useRunStream(step.run_id)
  return (
    <section aria-label={step.label} className="flex flex-col gap-3 rounded-2xl border bg-card p-4 sm:p-5">
      <h3 className="text-base font-semibold">{step.label}</h3>
      <RunResult run={run} onChanged={onChanged} />
    </section>
  )
}

/** The BOQ-to-Tender package (T6): the steps as a line, the counts, and each step's result below. The package itself holds no numbers of its own. */
export function PackageView({ output, onChanged }: { output: PackageOutput; onChanged?: () => void }) {
  const { t } = useTranslation()
  const c = output.counts
  return (
    <div className="flex flex-col gap-5">
      <ol aria-label={t('package.steps')} className="grid gap-3 sm:grid-cols-3">
        {output.steps.map((s) => {
          const Icon = ICON[s.status]
          return (
            <li key={s.agent} className="flex flex-col gap-1 rounded-xl border px-4 py-3">
              <span className={cn('flex items-center gap-2 text-sm font-semibold', TONE[s.status])}><Icon className="size-4" aria-hidden />{s.label}</span>
              <span className="text-xs text-muted-foreground">{t(`package.status.${s.status}`)}</span>
              {s.message && <span role={s.status === 'failed' ? 'alert' : undefined} className="text-xs" dir="auto">{s.message}</span>}
            </li>
          )
        })}
      </ol>
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {(['lines', 'matched', 'to_propose', 'priced', 'no_price'] as const).map((k) => (
          <div key={k} className="rounded-xl bg-muted/50 px-4 py-3">
            <dt className="text-xs text-muted-foreground">{t(`package.count.${k}`)}</dt>
            <dd className="text-xl font-semibold" dir="ltr">{c[k] ?? 0}</dd>
          </div>
        ))}
      </dl>
      {output.tender && <p className="text-sm text-muted-foreground">{t('package.tender', { tender: output.tender })}</p>}
      {output.steps.filter((s) => s.run_id && s.status === 'done').map((s) => <StepResult key={s.agent} step={s} onChanged={onChanged} />)}
      {output.steps.some((s) => s.status === 'failed') && <p className="text-sm text-muted-foreground">{t('package.rerun')}</p>}
    </div>
  )
}
