import { CircleAlert, Upload } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import type { ItemPrice, MatchLine, RunProposal, TitleLine } from '@/api/types'
import { BreakdownEditor, PARTS } from '@/components/breakdown'
import { PriceCell } from '@/components/pricing'
import { ConsistencyNote, PushState, ReferencesNote, SentField } from '@/components/templates'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'

/** The items of a matched template, with their rates: the breakdown lives in the ERP template, so only the priced items are listed, by part. */
function PriceList({ prices, readOnly, onPrice }: { prices: ItemPrice[]; readOnly: boolean; onPrice: (p: ItemPrice, patch: Partial<ItemPrice>) => void }) {
  const { t } = useTranslation()
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {PARTS.map((part) => {
        const rows = prices.filter((p) => p.table === part)
        if (rows.length === 0) return null
        return (
          <section key={part} aria-label={t(`breakdown.part.${part}`)} className="flex flex-col gap-2 rounded-xl border bg-muted/30 p-3">
            <h4 className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">{t(`breakdown.part.${part}`)}</h4>
            <ul className="flex flex-col gap-2">
              {rows.map((p) => (
                <li key={p.table + p.item} className="flex flex-col gap-1 rounded-lg border bg-background p-2 text-sm">
                  <p><span dir="auto" className="font-medium">{p.item_label}</span> <span dir="ltr" className="text-xs text-muted-foreground">{p.uom ?? ''}</span></p>
                  <PriceCell price={p} readOnly={readOnly} onChange={(patch) => onPrice(p, patch)} />
                </li>
              ))}
            </ul>
          </section>
        )
      })}
    </div>
  )
}

/** The cost of one unit of the work item: quantity x rate over the priced breakdown lines of a proposed template. */
export function unitCost(tpl: TitleLine | undefined, prices: ItemPrice[]): { total: number; missing: number } | null {
  if (!tpl || tpl.decision !== 'new' || tpl.breakdown.length === 0) return null
  let total = 0, missing = 0
  for (const b of tpl.breakdown) {
    const p = prices.find((x) => x.table === b.table && x.item === b.item)
    if (p?.rate == null) missing += 1
    else total += b.qty_per_unit * p.rate
  }
  return { total, missing }
}

/** One BOQ line as one card: what the BOQ says, the template (matched, or proposed with its title), and the breakdown by part with each item's rate. */
export function LineCard({ line, tpl, prices, readOnly, locked, dirtyTpl, push, onMatch, onChoose, onTpl, onPush, onPrice }: {
  line: MatchLine; tpl?: TitleLine; prices: ItemPrice[]; readOnly: boolean; locked: boolean; dirtyTpl: boolean; push?: RunProposal
  onMatch: (patch: Partial<MatchLine>) => void; onChoose: (template: string) => void; onTpl: (patch: Partial<TitleLine>) => void
  onPush: () => void; onPrice: (p: ItemPrice, patch: Partial<ItemPrice>) => void
}) {
  const { t } = useTranslation()
  const proposed = line.needs_template && tpl !== undefined
  const sent = push?.status === 'executed' // created in the ERP: the item shows it and is locked
  const lock = readOnly || sent
  const attention = line.status === 'check' || line.status === 'suggested' || line.status === 'none' || line.problems.length > 0 || !!tpl?.hints.length
  const cost = unitCost(tpl, prices)
  return (
    <li className={cn('flex flex-col gap-3 rounded-2xl border p-4', sent ? 'border-success/40 bg-success-soft/30' : tpl?.blocked ? 'border-destructive/40 bg-destructive/5' : attention ? 'bg-gold-soft/40' : 'bg-card')}>
      <div className="flex flex-wrap items-start gap-3">
        {proposed ? (
          <Checkbox className="mt-1" aria-label={t('templates.approveLine', { no: line.boq_item_no })} checked={tpl.approved} disabled={lock || tpl.blocked || dirtyTpl || tpl.decision === 'reuse'} onCheckedChange={(c) => onTpl({ approved: c === true })} />
        ) : (
          <Checkbox className="mt-1" aria-label={t('templates.approveLine', { no: line.boq_item_no })} checked={line.approved} disabled={readOnly || line.needs_template} onCheckedChange={(c) => onMatch({ approved: c === true })} />
        )}
        <span dir="ltr" className="rounded-md bg-muted px-2 py-0.5 text-sm font-semibold">{line.boq_item_no}</span>
        <p dir="auto" className="min-w-60 flex-1 text-sm leading-relaxed" title={line.description}>{line.description}</p>
        <span dir="ltr" className="text-sm whitespace-nowrap text-muted-foreground">{line.quantity ?? '—'} {line.unit ?? ''}</span>
      </div>

      <div className="flex flex-col gap-1.5 rounded-xl bg-background/70 px-3 py-2">
        {proposed && tpl.decision === 'new' ? (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-muted-foreground">{t('review.proposedTitle')}</span>
            <Input aria-label={t('templates.titleOf', { no: line.boq_item_no })} dir="auto" className="min-w-60 flex-1 font-medium" value={tpl.template_name} readOnly={lock} onChange={(e) => onTpl({ template_name: e.target.value, approved: false })} />
            {!lock && <Button type="button" variant="outline" className="h-10 gap-1.5" disabled={locked || tpl.blocked || dirtyTpl} onClick={onPush}><Upload className="size-4" aria-hidden />{t('templates.push')}</Button>}
          </div>
        ) : proposed ? (
          <p className="text-sm font-medium" dir="auto">{t('templates.reuse', { name: tpl.existing_template })}</p>
        ) : (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-muted-foreground">{t('review.template')}</span>
            <span className="text-sm font-medium" dir="auto">{line.template_name ?? '—'}</span>
            <span className="text-xs text-muted-foreground">{t(`review.status.${line.status}`)}{line.reason ? ` · ${line.reason}` : ''}</span>
            {!readOnly && line.candidates.length > 0 && (
              <select aria-label={t('review.change', { no: line.boq_item_no })} className="h-9 max-w-full rounded-lg border bg-background px-2 text-xs" value={line.template ?? ''} onChange={(e) => onChoose(e.target.value)}>
                <option value="">{t('review.noTemplate')}</option>
                {line.candidates.map((c) => <option key={c.template} value={c.template}>{c.template_name} ({Math.round(c.score * 100)}%)</option>)}
              </select>
            )}
          </div>
        )}
        {push && <PushState p={push} />}
        {sent && <SentField name={push!.result_name ?? ''} />}
        {line.problems.map((p, i) => <span key={i} className="block text-xs text-gold-text">{p}</span>)}
        {tpl?.problems.map((p, i) => <span key={i} className="flex items-start gap-1 text-xs text-destructive"><CircleAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden />{p}</span>)}
        {tpl && <ReferencesNote tpl={tpl} />}
        {tpl && !sent && <ConsistencyNote tpl={tpl} readOnly={readOnly} onUndo={() => onTpl({ breakdown: tpl.breakdown_before ?? tpl.breakdown, breakdown_before: null, consistency: null, approved: false })} />}
        {tpl?.hints.map((h, i) => <span key={i} className="block text-xs text-gold-text">{h}</span>)}
        {dirtyTpl && <span className="block text-xs text-muted-foreground">{t('templates.saveToCheck')}</span>}
      </div>

      {proposed && tpl.decision === 'new' ? (
        <BreakdownEditor lines={tpl.breakdown} readOnly={lock} onChange={(b) => onTpl({ breakdown: b, approved: false })} prices={prices} onPrice={onPrice} />
      ) : prices.length > 0 ? (
        <PriceList prices={prices} readOnly={readOnly} onPrice={onPrice} />
      ) : null}
      {cost && (
        <p className="text-sm font-semibold" dir="auto">{t('package.unitCost')}: <span dir="ltr">{cost.total.toLocaleString(undefined, { maximumFractionDigits: 2 })}</span>
          {cost.missing > 0 && <span className="ms-2 text-xs font-normal text-gold-text">{t('package.unitCostMissing', { count: cost.missing })}</span>}</p>
      )}
    </li>
  )
}
