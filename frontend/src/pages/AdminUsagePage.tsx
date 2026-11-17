import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { EmptyState, ErrorNote, PageHeader } from '@/components/states'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useUsage } from '@/hooks/queries'

const GROUPS = ['day', 'agent', 'department', 'user', 'model', 'parent'] as const
const day = (d: Date) => d.toISOString().slice(0, 10)
const usd = (n: number) => `$${n.toFixed(4)}`
const egp = (n: number) => n.toLocaleString(undefined, { maximumFractionDigits: 2 })

export default function AdminUsagePage() {
  const { t } = useTranslation()
  const [groupBy, setGroupBy] = useState<(typeof GROUPS)[number]>('day')
  const [to, setTo] = useState(day(new Date()))
  const [from, setFrom] = useState(day(new Date(Date.now() - 29 * 86_400_000)))
  const { data, isLoading, error } = useUsage(groupBy, from, to)
  const max = Math.max(...(data?.rows.map((r) => r.cost_usd) ?? [0]), 1e-9)
  const field = 'h-11 rounded-md border border-input bg-background px-3 text-sm'
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title={t('usage.title')} subtitle={t('usage.subtitle')} />
      <div className="flex flex-wrap items-end gap-4">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="ugroup">{t('usage.groupBy')}</Label>
          <select id="ugroup" className={field} value={groupBy} onChange={(e) => setGroupBy(e.target.value as typeof groupBy)}>
            {GROUPS.map((g) => <option key={g} value={g}>{t(`usage.${g}`)}</option>)}
          </select>
        </div>
        <div className="flex flex-col gap-1.5"><Label htmlFor="ufrom">{t('usage.from')}</Label><Input id="ufrom" type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} className="h-11" /></div>
        <div className="flex flex-col gap-1.5"><Label htmlFor="uto">{t('usage.to')}</Label><Input id="uto" type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} className="h-11" /></div>
      </div>
      {isLoading && <Skeleton className="h-40 w-full rounded-xl" />}
      {error ? <ErrorNote message={(error as Error).message} /> : null}
      {data && data.rows.length === 0 && <EmptyState title={t('usage.none')} />}
      {data && data.rows.length > 0 && (
        <div className="overflow-x-auto rounded-xl border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t(`usage.${groupBy}`)}</TableHead><TableHead>{t('usage.calls')}</TableHead><TableHead>{t('usage.tokens')}</TableHead>
                <TableHead>{t('usage.usd')}</TableHead><TableHead>{t('usage.egp')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.rows.map((r) => (
                <TableRow key={r.key}>
                  <TableCell dir="ltr" className="text-start font-medium">{r.key}</TableCell>
                  <TableCell>{r.calls}</TableCell>
                  <TableCell dir="ltr" className="text-start">{r.input_tokens.toLocaleString()} / {r.output_tokens.toLocaleString()}</TableCell>
                  <TableCell>
                    <div className="flex items-center gap-2"><span dir="ltr">{usd(r.cost_usd)}</span><span aria-hidden className="h-1.5 rounded-full bg-gold" style={{ width: `${Math.max(2, (r.cost_usd / max) * 80)}px` }} /></div>
                  </TableCell>
                  <TableCell dir="ltr" className="text-start">{egp(r.cost_egp)}</TableCell>
                </TableRow>
              ))}
              <TableRow className="font-semibold">
                <TableCell>{t('usage.total')}</TableCell><TableCell>{data.total.calls}</TableCell><TableCell />
                <TableCell dir="ltr" className="text-start">{usd(data.total.cost_usd)}</TableCell><TableCell dir="ltr" className="text-start">{egp(data.total.cost_egp)}</TableCell>
              </TableRow>
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  )
}
