import { useQuery } from '@tanstack/react-query'
import { Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { api, ApiError, V1 } from '@/api/client'
import type { BreakdownLine, ErpItem, ItemPrice } from '@/api/types'
import { Button } from '@/components/ui/button'
import { PriceCell } from '@/components/pricing'
import { Input } from '@/components/ui/input'

export const PARTS: BreakdownLine['table'][] = ['material_items', 'labor_items', 'subcontract_items', 'equipment_items']

/** Search existing ERP Items by code or name; the engineer picks one (M-35). Nothing is created. */
export function ItemPicker({ onPick, label, table }: { onPick: (item: ErpItem) => void; label: string; table?: BreakdownLine['table'] }) {
  const { t } = useTranslation()
  const [text, setText] = useState('')
  const q = text.trim()
  const found = useQuery({ queryKey: ['erp-items', q, table], queryFn: () => api.get<ErpItem[]>(`${V1}/erp/items?search=${encodeURIComponent(q)}${table ? `&table=${table}` : ''}`), enabled: q.length >= 2, retry: false })
  return (
    <div className="flex flex-col gap-1">
      <Input aria-label={label} dir="auto" value={text} placeholder={t('breakdown.searchItem')} onChange={(e) => setText(e.target.value)} />
      {q.length >= 2 && (
        <ul aria-label={t('breakdown.itemResults')} className="max-h-40 overflow-y-auto rounded-lg border bg-background text-sm">
          {found.isLoading && <li className="px-3 py-2 text-muted-foreground">{t('common.wait')}</li>}
          {found.data?.length === 0 && <li className="px-3 py-2 text-muted-foreground">{t('breakdown.noItems')}</li>}
          {found.data?.map((i) => (
            <li key={i.name}>
              <button type="button" className="flex min-h-10 w-full flex-col items-start px-3 py-1.5 text-start hover:bg-muted" onClick={() => { onPick(i); setText('') }}>
                <span dir="auto">{i.item_name ?? i.name}</span><span dir="ltr" className="text-xs text-muted-foreground">{i.name} · {i.stock_uom ?? '—'}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/** The field for a flagged line: it accepts only the code of an item that exists in the ERP (M-39). */
function ItemCodeField({ onFound, table }: { onFound: (item: ErpItem) => void; table: BreakdownLine['table'] }) {
  const { t } = useTranslation()
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function check() {
    if (!code.trim()) return
    setBusy(true)
    try {
      onFound(await api.get<ErpItem>(`${V1}/erp/items/${encodeURIComponent(code.trim())}?table=${table}`))
      setError('')
    } catch (e) {
      setError(e instanceof ApiError && e.status === 404 ? t('breakdown.noSuchItem') : e instanceof ApiError && e.status === 422 ? e.message : t('common.loadError'))
    } finally {
      setBusy(false)
    }
  }
  return (
    <div className="flex flex-col gap-1">
      <div className="flex gap-2">
        <Input aria-label={t('breakdown.itemCode')} dir="ltr" value={code} onChange={(e) => setCode(e.target.value)} />
        <Button type="button" variant="outline" className="h-10" disabled={busy || !code.trim()} onClick={check}>{t('breakdown.checkCode')}</Button>
      </div>
      {error && <span role="alert" className="text-xs text-destructive">{error}</span>}
    </div>
  )
}

/** One work item's breakdown, in four sections: materials, labour, subcontract, equipment. Each section lists its lines (with where each came from) and has its own "add" (M-35). */
export function BreakdownEditor({ lines, readOnly, onChange, prices, onPrice }: { lines: BreakdownLine[]; readOnly: boolean; onChange: (lines: BreakdownLine[]) => void; prices?: ItemPrice[]; onPrice?: (p: ItemPrice, patch: Partial<ItemPrice>) => void }) {
  const { t } = useTranslation()
  const [adding, setAdding] = useState<BreakdownLine['table'] | null>(null)
  const set = (i: number, patch: Partial<BreakdownLine>) => onChange(lines.map((l, k) => (k === i ? { ...l, ...patch } : l)))
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {PARTS.map((p) => {
        const rows = lines.map((l, i) => ({ l, i })).filter(({ l }) => l.table === p)
        if (readOnly && rows.length === 0) return null
        return (
          <section key={p} aria-label={t(`breakdown.part.${p}`)} className="flex flex-col gap-2 rounded-xl border bg-muted/30 p-3">
            <h4 className="flex items-center justify-between text-xs font-semibold tracking-wide text-muted-foreground uppercase">
              {t(`breakdown.part.${p}`)}<span className="rounded-full bg-background px-2 py-0.5 font-medium normal-case">{rows.length}</span>
            </h4>
            {rows.length === 0 && <p className="text-xs text-muted-foreground">{t('breakdown.emptyPart')}</p>}
            <ul className="flex flex-col gap-2">
              {rows.map(({ l, i }) => (
                <li key={i} className="flex flex-wrap items-start gap-2 rounded-lg border bg-background p-2 text-sm">
                  <div className="min-w-40 flex-1">
                    {l.item ? (
                      <p><span dir="auto" className="font-medium">{l.item_label}</span> <span dir="ltr" className="text-xs text-muted-foreground">{l.item}</span></p>
                    ) : (
                      <div className="flex flex-col gap-1">
                        <p role="alert" className="text-xs text-destructive"><span dir="auto">{l.item_label}</span> · {t('breakdown.noItemFound')}</p>
                        {l.suggestion && (
                          <div role="status" className="flex flex-col gap-1 rounded-lg border border-gold/50 bg-gold-soft/50 p-2 text-xs">
                            <span className="font-semibold">{t('breakdown.suggested')}: <span dir="auto">{l.suggestion.item_label}</span> <span dir="ltr" className="font-normal text-muted-foreground">{l.suggestion.item}</span></span>
                            {l.suggestion.reason && <span dir="auto" className="text-muted-foreground">{l.suggestion.reason}</span>}
                            {!readOnly && <Button type="button" variant="outline" className="h-9 w-fit" onClick={() => set(i, { item: l.suggestion!.item, item_label: l.suggestion!.item_label, match: 'close', options: [], suggestion: null })}>{t('breakdown.accept')}</Button>}
                          </div>
                        )}
                        {!readOnly && (l.options ?? []).map((o) => (
                          <button key={o.item} type="button" className="min-h-9 w-fit rounded-lg border px-2 text-start text-xs hover:bg-muted" onClick={() => set(i, { item: o.item, item_label: o.item_label, match: 'close', options: [] })}>
                            {t('breakdown.useItem', { name: o.item_label, code: o.item })}
                          </button>
                        ))}
                        {!readOnly && <ItemCodeField table={p} onFound={(it) => set(i, { item: it.name, item_label: it.item_name ?? it.name })} />}
                      </div>
                    )}
                    <p className="text-xs text-muted-foreground">{l.source === 'added' ? t('breakdown.addedByYou') : l.source}{l.match === 'close' ? ` · ${t('breakdown.closeMatch')}` : ''}</p>
                    {l.basis && <p className="text-xs text-muted-foreground">{l.unit ? t('breakdown.basis', { unit: l.unit }) : t('breakdown.basisNoUnit')}: {l.basis}</p>}
                    {(() => { const pr = prices?.find((x) => x.table === l.table && x.item === l.item); return pr && onPrice ? <div className="mt-1"><PriceCell price={pr} readOnly={readOnly} onChange={(patch) => onPrice(pr, patch)} /></div> : null })()}
                  </div>
                  <label className="flex items-center gap-1 text-xs text-muted-foreground">
                    {t('breakdown.qty')}
                    <Input aria-label={t('breakdown.qtyOf', { item: l.item_label })} dir="ltr" type="number" min="0" step="any" className="h-9 w-24" readOnly={readOnly} value={l.qty_per_unit}
                      onChange={(e) => set(i, { qty_per_unit: Number(e.target.value) })} />
                  </label>
                  {!readOnly && <Button type="button" variant="ghost" aria-label={t('breakdown.remove', { item: l.item_label })} className="size-9 p-0" onClick={() => onChange(lines.filter((_, k) => k !== i))}><Trash2 className="size-4" aria-hidden /></Button>}
                </li>
              ))}
            </ul>
            {!readOnly && (adding === p ? (
              <ItemPicker table={p} label={t('breakdown.pickItemIn', { part: t(`breakdown.part.${p}`) })}
                onPick={(it) => { onChange([...lines, { table: p, item: it.name, item_label: it.item_name ?? it.name, qty_per_unit: 1, source: 'added' }]); setAdding(null) }} />
            ) : (
              <Button type="button" variant="ghost" className="h-9 w-fit gap-1.5 px-2 text-xs" onClick={() => setAdding(p)}><Plus className="size-3.5" aria-hidden />{t('breakdown.addTo', { part: t(`breakdown.part.${p}`) })}</Button>
            ))}
          </section>
        )
      })}
    </div>
  )
}
