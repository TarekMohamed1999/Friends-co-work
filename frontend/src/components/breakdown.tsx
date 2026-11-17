import { useQuery } from '@tanstack/react-query'
import { Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { api, ApiError, V1 } from '@/api/client'
import type { BreakdownLine, ErpItem } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'

export const PARTS: BreakdownLine['table'][] = ['material_items', 'labor_items', 'subcontract_items', 'equipment_items']

/** Search existing ERP Items by code or name; the engineer picks one (M-35). Nothing is created. */
export function ItemPicker({ onPick, label }: { onPick: (item: ErpItem) => void; label: string }) {
  const { t } = useTranslation()
  const [text, setText] = useState('')
  const q = text.trim()
  const found = useQuery({ queryKey: ['erp-items', q], queryFn: () => api.get<ErpItem[]>(`${V1}/erp/items?search=${encodeURIComponent(q)}`), enabled: q.length >= 2, retry: false })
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
function ItemCodeField({ onFound }: { onFound: (item: ErpItem) => void }) {
  const { t } = useTranslation()
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  async function check() {
    if (!code.trim()) return
    setBusy(true)
    try {
      onFound(await api.get<ErpItem>(`${V1}/erp/items/${encodeURIComponent(code.trim())}`))
      setError('')
    } catch (e) {
      setError(e instanceof ApiError && e.status === 404 ? t('breakdown.noSuchItem') : t('common.loadError'))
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

/** Add, edit and remove the lines of a proposed template's breakdown, in the four parts (M-35). Every line shows where it came from. */
export function BreakdownEditor({ lines, readOnly, onChange }: { lines: BreakdownLine[]; readOnly: boolean; onChange: (lines: BreakdownLine[]) => void }) {
  const { t } = useTranslation()
  const [part, setPart] = useState<BreakdownLine['table']>('material_items')
  const set = (i: number, patch: Partial<BreakdownLine>) => onChange(lines.map((l, k) => (k === i ? { ...l, ...patch } : l)))
  return (
    <div className="flex flex-col gap-3 rounded-lg bg-muted/40 p-3">
      {PARTS.map((p) => {
        const rows = lines.map((l, i) => ({ l, i })).filter(({ l }) => l.table === p)
        if (rows.length === 0) return null
        return (
          <div key={p} className="flex flex-col gap-1.5">
            <h4 className="text-xs font-semibold text-muted-foreground uppercase">{t(`breakdown.part.${p}`)}</h4>
            <ul className="flex flex-col gap-2">
              {rows.map(({ l, i }) => (
                <li key={i} className="flex flex-wrap items-start gap-2 rounded-lg border bg-background p-2 text-sm">
                  <div className="min-w-48 flex-1">
                    {l.item ? (
                      <p><span dir="auto" className="font-medium">{l.item_label}</span> <span dir="ltr" className="text-xs text-muted-foreground">{l.item}</span></p>
                    ) : (
                      <div className="flex flex-col gap-1">
                        <p role="alert" className="text-xs text-destructive"><span dir="auto">{l.item_label}</span> · {t('breakdown.noItemFound')}</p>
                        {!readOnly && (l.options ?? []).map((o) => (
                          <button key={o.item} type="button" className="min-h-9 w-fit rounded-lg border px-2 text-start text-xs hover:bg-muted" onClick={() => set(i, { item: o.item, item_label: o.item_label, match: 'close', options: [] })}>
                            {t('breakdown.useItem', { name: o.item_label, code: o.item })}
                          </button>
                        ))}
                        {!readOnly && <ItemCodeField onFound={(it) => set(i, { item: it.name, item_label: it.item_name ?? it.name })} />}
                      </div>
                    )}
                    <p className="text-xs text-muted-foreground">{l.source === 'added' ? t('breakdown.addedByYou') : l.source}{l.match === 'close' ? ` · ${t('breakdown.closeMatch')}` : ''}</p>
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
          </div>
        )
      })}
      {lines.length === 0 && <p className="text-xs text-muted-foreground">{t('breakdown.empty')}</p>}
      {!readOnly && (
        <div className="flex flex-col gap-2 border-t pt-2">
          <div className="flex items-center gap-2 text-xs font-semibold"><Plus className="size-3.5" aria-hidden />{t('breakdown.add')}</div>
          <select aria-label={t('breakdown.partOfNew')} className="h-10 w-fit rounded-lg border bg-background px-2 text-sm" value={part} onChange={(e) => setPart(e.target.value as BreakdownLine['table'])}>
            {PARTS.map((p) => <option key={p} value={p}>{t(`breakdown.part.${p}`)}</option>)}
          </select>
          <ItemPicker label={t('breakdown.pickItem')} onPick={(it) => onChange([...lines, { table: part, item: it.name, item_label: it.item_name ?? it.name, qty_per_unit: 1, source: 'added' }])} />
        </div>
      )}
    </div>
  )
}
