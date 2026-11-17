import { useMutation, useQuery } from '@tanstack/react-query'
import { Download, Globe } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { api, V1 } from '@/api/client'
import type { ItemPrice, PricingOutput } from '@/api/types'
import { ErrorNote } from '@/components/states'
import { Warnings } from '@/components/templates'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { messageOf } from '@/lib/errors'

export interface WebCandidate { price: number; currency: string; uom: string | null; source_url: string; source_title: string | null; date: string | null; note: string | null }
interface WebRun { status: string; error?: { message?: string } | null; output: { answer: string; candidates: WebCandidate[]; note: string } | null }

/** Internet price search for one item (FR-PRC-02): started by the engineer, only the item name and unit are sent; a chosen price becomes a typed rate flagged "from the internet". */
export function WebSearch({ price, onUse }: { price: ItemPrice; onUse: (c: WebCandidate) => void }) {
  const { t } = useTranslation()
  const [runId, setRunId] = useState<string | null>(null)
  const [error, setError] = useState('')
  const start = useMutation({
    mutationFn: () => { const f = new FormData(); f.set('item', price.item_label); if (price.uom) f.set('uom', price.uom); return api.postForm<{ id: string }>(`${V1}/agents/tender.price_search/runs`, f) },
    onSuccess: (r) => { setError(''); setRunId(r.id) },
    onError: (e) => setError(messageOf(e, t)),
  })
  const run = useQuery({
    queryKey: ['web-search', runId], enabled: !!runId,
    queryFn: () => api.get<WebRun>(`${V1}/runs/${runId}`),
    refetchInterval: (q) => (['completed', 'failed', 'cancelled'].includes(q.state.data?.status ?? '') ? false : 2000),
  })
  const done = run.data?.status === 'completed' ? run.data.output : null
  return (
    <div className="flex flex-col gap-2 text-xs">
      <Button type="button" variant="outline" className="h-9 w-fit gap-2" disabled={start.isPending || (!!runId && !done && run.data?.status !== 'failed')} onClick={() => { setRunId(null); start.mutate() }}>
        <Globe className="size-4" aria-hidden />{t('pricing.web.search')}
      </Button>
      {error && <ErrorNote message={error} />}
      {run.data?.status === 'failed' && <ErrorNote message={run.data.error?.message ?? t('pricing.web.failed')} />}
      {runId && !done && run.data?.status !== 'failed' && <span role="status" className="text-muted-foreground">{t('pricing.web.searching')}</span>}
      {done && (
        <div className="flex flex-col gap-1 rounded-lg border p-2">
          <span className="text-muted-foreground">{done.note}</span>
          {done.candidates.length === 0 && <span>{done.answer}</span>}
          {done.candidates.map((c) => (
            <div key={c.source_url} className="flex flex-wrap items-center gap-2">
              <span dir="ltr" className="font-semibold">{c.price} {c.currency}{c.uom ? ` / ${c.uom}` : ''}</span>
              {c.date && <span className="text-muted-foreground">{c.date}</span>}
              <a href={c.source_url} target="_blank" rel="noopener noreferrer nofollow" className="underline">{c.source_title || new URL(c.source_url).hostname}</a>
              {c.note && <span className="text-muted-foreground">{c.note}</span>}
              <Button type="button" variant="outline" className="h-8" onClick={() => onUse(c)}>{t('pricing.web.use')}</Button>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export const BASES: ItemPrice['basis'][] = ['average', 'last', 'lowest', 'manual']

export function pricesCsv(items: ItemPrice[]): string {
  const q = (v: string | number | null) => `"${String(v ?? '').replace(/"/g, '""')}"`
  return [['item', 'name', 'unit', 'rate', 'basis', 'documents', 'flags'].map(q).join(','),
    ...items.map((i) => [i.item, i.item_label, i.uom, i.rate, i.basis, i.doc_count, i.flags.join('; ')].map(q).join(','))].join('\n')
}

/** One item's rate with its basis and flags: the same control in the price list and inside a work item's card. The documents behind the rate are never here. */
export function PriceCell({ price, readOnly, onChange }: { price: ItemPrice; readOnly: boolean; onChange: (patch: Partial<ItemPrice>) => void }) {
  const { t } = useTranslation()
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      {price.basis === 'manual' && !readOnly ? (
        <Input aria-label={t('pricing.manualRate', { item: price.item_label })} dir="ltr" type="number" min="0" step="any" className="h-9 w-28" value={price.rate ?? ''} onChange={(e) => onChange({ rate: e.target.value === '' ? null : Number(e.target.value) })} />
      ) : <span dir="ltr" className={price.rate === null ? 'text-gold-text' : 'font-semibold'}>{price.rate ?? t('package.noPrice')}</span>}
      <select aria-label={t('pricing.basisOf', { item: price.item_label })} className="h-9 rounded-lg border bg-background px-2 text-xs" disabled={readOnly} value={price.basis} onChange={(e) => onChange({ basis: e.target.value as ItemPrice['basis'] })}>
        {BASES.map((b) => <option key={b} value={b}>{t(`pricing.basisName.${b}`)}</option>)}
      </select>
      {price.flags.length > 0 && <span className="text-xs text-gold-text">{price.flags.join(' · ')}</span>}
      {!readOnly && <WebSearch price={price} onUse={(c) => onChange({ basis: 'manual', rate: c.price, flags: [...price.flags.filter((f) => f !== 'from the internet'), 'from the internet'] })} />}
    </div>
  )
}

/** T5's result: the rate of each item with the documents behind it. The engineer may switch a line to the last or the lowest price, or type a rate.
 * Nothing is written to the ERP: the method that writes Tender rates does not exist yet. */
export function PricingResult({ runId, output, readOnly, onSaved }: { runId: string; output: PricingOutput; readOnly: boolean; onSaved?: () => void }) {
  const { t } = useTranslation()
  const [edits, setEdits] = useState<Record<string, Partial<ItemPrice>>>({})
  const [error, setError] = useState('')
  const items = useMemo(() => output.items.map((i) => ({ ...i, ...edits[i.table + i.item] })), [output.items, edits])
  const set = (i: ItemPrice, patch: Partial<ItemPrice>) => setEdits((e) => ({ ...e, [i.table + i.item]: { ...e[i.table + i.item], ...patch } }))
  const save = useMutation({
    mutationFn: () => api.patch(`${V1}/runs/${runId}/output`, { output: { ...output, items } }),
    onSuccess: () => { setEdits({}); setError(''); onSaved?.() },
    onError: (e) => setError(messageOf(e, t)),
  })
  const dirty = Object.keys(edits).length > 0
  const download = () => {
    const url = URL.createObjectURL(new Blob(['﻿' + pricesCsv(items)], { type: 'text/csv;charset=utf-8' }))
    const a = document.createElement('a')
    a.href = url; a.download = 'prices.csv'; a.click()
    URL.revokeObjectURL(url)
  }
  return (
    <div className="flex flex-col gap-4">
      <Warnings items={output.warnings.map((m) => ({ type: 'w', message: m }))} />
      <p role="status" className="rounded-xl border border-gold/40 bg-gold-soft px-4 py-3 text-sm text-gold-text">{output.note}</p>
      <p className="text-xs text-muted-foreground">{t('pricing.rules', { days: output.max_age_days, currency: output.base_currency })}
        {Object.entries(output.fx).map(([c, r]) => ` · ${c} → ${output.base_currency}: ${r}`).join('')}</p>
      <div className="flex flex-wrap items-center gap-2">
        {!readOnly && <Button type="button" variant="outline" className="h-11" disabled={!dirty || save.isPending} onClick={() => save.mutate()}>{t('templates.save')}</Button>}
        <Button type="button" variant="outline" className="h-11 gap-2" onClick={download}><Download className="size-4" aria-hidden />{t('pricing.export')}</Button>
      </div>
      {error && <ErrorNote message={error} />}
      <div className="overflow-x-auto rounded-xl border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t('pricing.item')}</TableHead><TableHead>{t('boq.unit')}</TableHead><TableHead>{t('pricing.rate')}</TableHead><TableHead>{t('pricing.basis')}</TableHead><TableHead>{t('pricing.flags')}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {items.map((i) => {
              const key = i.table + i.item
              return (
                <TableRow key={key} className={i.rate === null ? 'bg-gold-soft/40' : undefined}>
                  <TableCell className="min-w-56 whitespace-normal">
                    <span dir="auto" className="font-medium">{i.item_label}</span> <span dir="ltr" className="text-xs text-muted-foreground">{i.item}</span>
                    {i.similar && <span className="block text-xs text-gold-text">{t('pricing.similar', { item: i.similar.item_label })}</span>}
                    <span className="block text-xs text-muted-foreground">{t('pricing.documents', { count: i.doc_count })}</span>
                  </TableCell>
                  <TableCell dir="ltr" className="text-start whitespace-nowrap">{i.uom ?? '—'}</TableCell>
                  <TableCell className="whitespace-nowrap">
                    {i.basis === 'manual' && !readOnly ? (
                      <Input aria-label={t('pricing.manualRate', { item: i.item_label })} dir="ltr" type="number" min="0" step="any" className="h-9 w-28" value={i.rate ?? ''} onChange={(e) => set(i, { rate: e.target.value === '' ? null : Number(e.target.value) })} />
                    ) : <span dir="ltr">{i.rate ?? '—'}</span>}
                  </TableCell>
                  <TableCell>
                    <select aria-label={t('pricing.basisOf', { item: i.item_label })} className="h-9 rounded-lg border bg-background px-2 text-sm" disabled={readOnly} value={i.basis} onChange={(e) => set(i, { basis: e.target.value as ItemPrice['basis'] })}>
                      {BASES.map((b) => <option key={b} value={b}>{t(`pricing.basisName.${b}`)}</option>)}
                    </select>
                  </TableCell>
                  <TableCell className="min-w-40 whitespace-normal text-xs text-gold-text">{i.flags.join(' · ')}</TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </div>
    </div>
  )
}
