import { CircleAlert, CircleCheck, CircleMinus, CircleSlash, Loader2 } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { isMatchOutput, isPricingOutput, type MatchOutput, type PackageOutput, type PricingOutput } from '@/api/types'
import { ReviewScreen } from '@/components/review'
import { RunResult } from '@/components/run'
import { useRunStream } from '@/hooks/useRunStream'
import { cn } from '@/lib/utils'

const ICON = { running: Loader2, done: CircleCheck, failed: CircleAlert, left_out: CircleMinus, skipped: CircleSlash }
const TONE = { running: 'text-gold-text', done: 'text-success', failed: 'text-destructive', left_out: 'text-gold-text', skipped: 'text-muted-foreground' }
const T2 = 'tender.breakdown_engineer'
const T5 = 'tender.pricing'

/** The BOQ-to-Tender package (T6): the steps as a line, the counts, and ONE list of cards, a card per BOQ line holding what the BOQ says, its template
 * and its breakdown with the rates (the matching run and the pricing run are merged on screen; each edit is saved to the run it belongs to). */
export function PackageView({ output, onChanged }: { output: PackageOutput; onChanged?: () => void }) {
  const { t } = useTranslation()
  const [nonce, setNonce] = useState(0)
  const c = output.counts
  const stepId = (agent: string) => output.steps.find((s) => s.agent === agent && (s.status === 'done' || s.status === 'running'))?.run_id ?? null
  const t2 = useRunStream(stepId(T2), nonce)
  const t5 = useRunStream(stepId(T5), nonce)
  const saved = () => { setNonce((n) => n + 1); onChanged?.() }
  const matchOut = t2?.output && isMatchOutput(t2.output) ? (t2.output as MatchOutput) : null
  const priceOut = t5?.output && isPricingOutput(t5.output) ? (t5.output as PricingOutput) : null
  const frozen = (r: { status: string } | null) => !r || r.status === 'queued' || r.status === 'running' || r.status === 'awaiting_input' // an unfinished run shows what is done so far, read only
  return (
    <div className="flex flex-col gap-5">
      <ol aria-label={t('package.steps')} className="grid gap-3 sm:grid-cols-3">
        {output.steps.map((s) => {
          const Icon = ICON[s.status]
          return (
            <li key={s.agent} className="flex flex-col gap-1 rounded-xl border px-4 py-3">
              <span className={cn('flex items-center gap-2 text-sm font-semibold', TONE[s.status])}><Icon className={cn('size-4', s.status === 'running' && 'animate-spin')} aria-hidden />{s.label}</span>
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
      {t2 && matchOut ? (
        <ReviewScreen run={t2} output={matchOut} readOnly={frozen(t2)} onSaved={saved} pricing={t5 && priceOut ? { runId: t5.id, output: priceOut, readOnly: frozen(t5) } : undefined} />
      ) : t2 ? <RunResult run={t2} onChanged={saved} /> : null}
      {output.steps.some((s) => s.status === 'failed') && <p className="text-sm text-muted-foreground">{t('package.rerun')}</p>}
    </div>
  )
}
