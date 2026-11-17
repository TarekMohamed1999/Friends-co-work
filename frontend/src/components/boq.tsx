import { TriangleAlert } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import type { BoqOutput } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'

const FIRST = 100

/** The BOQ parser's result: warnings first, then every line with its unit and quantity and the cell it came from. The review screen
 * (match, breakdown, approval per line) is built on this table later in Sprint 2. */
export function BoqResult({ output }: { output: BoqOutput }) {
  const { t } = useTranslation()
  const [all, setAll] = useState(false)
  const lines = all ? output.lines : output.lines.slice(0, FIRST)
  return (
    <div className="flex flex-col gap-5">
      {output.warnings.length > 0 && (
        <ul role="status" className="flex flex-col gap-1.5 rounded-xl border border-gold/40 bg-gold-soft px-4 py-3 text-sm text-gold-text">
          {output.warnings.map((w, i) => (
            <li key={i} className="flex items-start gap-2"><TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden /><span dir="auto">{w.message}</span></li>
          ))}
        </ul>
      )}
      {output.units.length > 0 && (
        <div className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">{t('boq.units')}</h3>
          <ul className="flex flex-wrap gap-2 text-sm">
            {output.units.map((u) => (
              <li key={u.text} className="rounded-full border px-3 py-1">
                <span dir="auto">{u.text}</span> → <span dir="ltr" className="font-medium">{u.uom ?? t('boq.noUnit')}</span>
                <span className="text-muted-foreground"> · {t('boq.unitLines', { count: u.lines })}{u.how === 'asked' ? ` · ${t('boq.asked')}` : ''}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="flex flex-col gap-2">
        <h3 className="text-sm font-semibold">{t('boq.lines', { count: output.lines.length })}</h3>
        <div className="overflow-x-auto rounded-xl border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('boq.no')}</TableHead><TableHead>{t('boq.description')}</TableHead><TableHead>{t('boq.unit')}</TableHead>
                <TableHead>{t('boq.qty')}</TableHead><TableHead>{t('boq.source')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {lines.map((l) => (
                <TableRow key={l.boq_item_no} className={l.problems.length || l.needs_check ? 'bg-gold-soft/40' : undefined}>
                  <TableCell dir="ltr" className="text-start font-medium whitespace-nowrap">{l.boq_item_no}</TableCell>
                  <TableCell className="min-w-64 max-w-xl whitespace-normal">
                    {l.parent_text && <span dir="auto" className="mb-1 line-clamp-2 block text-xs text-muted-foreground" title={l.parent_text}>{l.parent_text}</span>}
                    <span dir="auto">{l.description}</span>
                    {l.problems.map((p, i) => <span key={i} className="mt-1 block text-xs text-gold-text">{p}</span>)}
                  </TableCell>
                  <TableCell dir="ltr" className="text-start whitespace-nowrap">{l.uom ?? l.unit_text ?? '—'}</TableCell>
                  <TableCell dir="ltr" className="text-start whitespace-nowrap">
                    {l.quantity ?? '—'}
                    {l.needs_check && <span className="mt-1 block text-xs font-semibold text-gold-text">{t('boq.checkQty')}</span>}
                  </TableCell>
                  <TableCell dir="ltr" className="text-start text-xs text-muted-foreground whitespace-nowrap" title={l.evidence.source}>{l.evidence.cell}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
        {!all && output.lines.length > FIRST && (
          <Button type="button" variant="outline" className="h-11 w-fit" onClick={() => setAll(true)}>{t('boq.showAll', { count: output.lines.length })}</Button>
        )}
      </div>
      {output.skipped.length > 0 && (
        <details className="text-sm">
          <summary className="min-h-11 cursor-pointer font-semibold">{t('boq.skipped', { count: output.skipped.length })}</summary>
          <ul className="mt-2 flex flex-col gap-1 text-muted-foreground">
            {output.skipped.map((s) => <li key={s.row} dir="auto">{t('boq.row', { n: s.row })} · {t(`boq.kind.${s.kind}`, { defaultValue: s.kind })} · {s.text}</li>)}
          </ul>
        </details>
      )}
    </div>
  )
}
