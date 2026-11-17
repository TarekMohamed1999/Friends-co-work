import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import { EmptyState, ErrorNote, PageHeader } from '@/components/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { type TaskSort, type UsageFilters, useUsage, useUsageTasks } from '@/hooks/queries'
import { pick } from '@/i18n'

const GROUPS = ['day', 'agent', 'department', 'user', 'model', 'parent'] as const
const day = (d: Date) => d.toISOString().slice(0, 10)
const usd = (n: number) => `$${n.toFixed(4)}`
const egp = (n: number) => n.toLocaleString(undefined, { maximumFractionDigits: 2 })
const PAGE = 50

/** 4200 -> "4.2s", 125000 -> "2m 5s", 3 725 000 -> "1h 2m" */
export function duration(ms: number | null | undefined): string {
  if (ms == null) return '-'
  const s = Math.round(ms / 1000)
  if (s < 10) return `${(ms / 1000).toFixed(1)}s`
  if (s < 60) return `${s}s`
  const m = Math.floor(s / 60)
  if (m < 60) return `${m}m ${s % 60}s`
  return `${Math.floor(m / 60)}h ${m % 60}m`
}

function UsageTable({ title, groupBy, from, to, filters, onPick, picked }: {
  title?: string; groupBy: string; from: string; to: string; filters: UsageFilters; onPick?: (key: string) => void; picked?: string
}) {
  const { t, i18n } = useTranslation()
  const { data, isLoading, error } = useUsage(groupBy, from, to, filters)
  const max = Math.max(...(data?.rows.map((r) => r.cost_usd) ?? [0]), 1e-9)
  return (
    <section className="flex flex-col gap-3">
      {title && <h2 className="text-lg font-semibold">{title}</h2>}
      {isLoading && <Skeleton className="h-32 w-full rounded-xl" />}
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
                <TableRow key={r.key} data-state={picked === r.key ? 'selected' : undefined}>
                  <TableCell className="text-start font-medium">
                    {onPick ? (
                      <button type="button" className="text-start underline-offset-2 hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none" onClick={() => onPick(r.key)}>
                        {r.name_en ? pick({ name_en: r.name_en, name_ar: r.name_ar }, 'name', i18n.language) : <span dir="ltr">{r.key}</span>}
                      </button>
                    ) : <span dir="ltr">{r.key}</span>}
                    {r.name_en && <div dir="ltr" className="text-xs font-normal text-muted-foreground">{r.key}</div>}
                  </TableCell>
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
    </section>
  )
}

function TaskTable({ from, to, filters }: { from: string; to: string; filters: UsageFilters }) {
  const { t, i18n } = useTranslation()
  const [sort, setSort] = useState<TaskSort>('cost')
  const [limit, setLimit] = useState(PAGE)
  const { data, isLoading, error } = useUsageTasks(from, to, sort, limit, filters)
  const field = 'h-11 rounded-md border border-input bg-background px-3 text-sm'
  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h2 className="text-lg font-semibold">{t('usage.byTask')}</h2>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="utsort">{t('usage.sortBy')}</Label>
          <select id="utsort" className={field} value={sort} onChange={(e) => { setSort(e.target.value as TaskSort); setLimit(PAGE) }}>
            <option value="cost">{t('usage.sortCost')}</option><option value="date">{t('usage.sortDate')}</option><option value="time">{t('usage.sortTime')}</option>
          </select>
        </div>
      </div>
      {isLoading && <Skeleton className="h-32 w-full rounded-xl" />}
      {error ? <ErrorNote message={(error as Error).message} /> : null}
      {data && data.rows.length === 0 && <EmptyState title={t('usage.none')} />}
      {data && data.rows.length > 0 && (
        <>
          <div className="overflow-x-auto rounded-xl border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{t('usage.task')}</TableHead><TableHead>{t('usage.user')}</TableHead><TableHead>{t('usage.models')}</TableHead><TableHead>{t('usage.when')}</TableHead>
                  <TableHead>{t('usage.time')}</TableHead><TableHead>{t('usage.calls')}</TableHead><TableHead>{t('usage.tokens')}</TableHead><TableHead>{t('usage.usd')}</TableHead><TableHead>{t('usage.egp')}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.rows.map((r) => (
                  <TableRow key={r.id}>
                    <TableCell className="max-w-xs text-start">
                      <Link to={`/d/${r.department}/a/${r.agent}?run=${r.id}`} aria-label={`${t('usage.openRun')}: ${r.summary || t('usage.noSummary')}`} className="font-medium underline-offset-2 hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
                        {r.summary || t('usage.noSummary')}
                      </Link>
                      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                        <span>{pick({ name_en: r.agent_name_en, name_ar: r.agent_name_ar }, 'name', i18n.language)}</span>
                        <Badge variant={r.status === 'failed' || r.status === 'blocked' ? 'destructive' : 'secondary'}>{t(`run.status.${r.status}`, { defaultValue: r.status })}</Badge>
                        {r.parent_run_id && <span>{t('usage.child')}</span>}
                      </div>
                    </TableCell>
                    <TableCell dir="ltr" className="text-start">{r.user}</TableCell>
                    <TableCell dir="ltr" className="text-start text-xs">{r.models.join(', ')}</TableCell>
                    <TableCell className="text-start text-xs">{r.started_at ? new Date(r.started_at).toLocaleString(i18n.language) : '-'}</TableCell>
                    <TableCell dir="ltr" className="text-start">{duration(r.duration_ms)}</TableCell>
                    <TableCell>{r.calls}</TableCell>
                    <TableCell dir="ltr" className="text-start">{r.input_tokens.toLocaleString()} / {r.output_tokens.toLocaleString()}</TableCell>
                    <TableCell dir="ltr" className="text-start">{usd(r.cost_usd)}</TableCell>
                    <TableCell dir="ltr" className="text-start">{egp(r.cost_egp)}</TableCell>
                  </TableRow>
                ))}
                <TableRow className="font-semibold">
                  <TableCell>{t('usage.total')} ({t('usage.tasks', { n: data.total.tasks })})</TableCell><TableCell /><TableCell /><TableCell />
                  <TableCell dir="ltr" className="text-start">{duration(data.total.duration_ms)}</TableCell><TableCell>{data.total.calls}</TableCell><TableCell />
                  <TableCell dir="ltr" className="text-start">{usd(data.total.cost_usd)}</TableCell><TableCell dir="ltr" className="text-start">{egp(data.total.cost_egp)}</TableCell>
                </TableRow>
              </TableBody>
            </Table>
          </div>
          {data.rows.length < data.total.tasks && <Button variant="outline" className="self-start" onClick={() => setLimit((n) => n + PAGE)}>{t('usage.more')}</Button>}
        </>
      )}
    </section>
  )
}

export default function AdminUsagePage() {
  const { t } = useTranslation()
  const [groupBy, setGroupBy] = useState<(typeof GROUPS)[number]>('day')
  const [to, setTo] = useState(day(new Date()))
  const [from, setFrom] = useState(day(new Date(Date.now() - 29 * 86_400_000)))
  const [filters, setFilters] = useState<UsageFilters>({})
  const toggle = (k: keyof UsageFilters) => (key: string) => setFilters((f) => ({ ...f, [k]: f[k] === key ? undefined : key }))
  const field = 'h-11 rounded-md border border-input bg-background px-3 text-sm'
  return (
    <div className="flex flex-col gap-8">
      <PageHeader title={t('usage.title')} subtitle={t('usage.subtitle')} />
      <div className="flex flex-wrap items-end gap-4">
        <div className="flex flex-col gap-1.5"><Label htmlFor="ufrom">{t('usage.from')}</Label><Input id="ufrom" type="date" value={from} max={to} onChange={(e) => setFrom(e.target.value)} className="h-11" /></div>
        <div className="flex flex-col gap-1.5"><Label htmlFor="uto">{t('usage.to')}</Label><Input id="uto" type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} className="h-11" /></div>
        {(filters.agent || filters.model) && (
          <div className="flex flex-wrap items-center gap-2 pb-2 text-sm">
            <span className="text-muted-foreground">{t('usage.filter')}</span>
            {filters.agent && <Badge variant="outline" dir="ltr">{filters.agent}</Badge>}
            {filters.model && <Badge variant="outline" dir="ltr">{filters.model}</Badge>}
            <Button variant="ghost" size="sm" onClick={() => setFilters({})}>{t('usage.clear')}</Button>
          </div>
        )}
      </div>
      <p className="-mt-4 text-sm text-muted-foreground">{t('usage.hint')}</p>

      <UsageTable title={t('usage.byAgent')} groupBy="agent" from={from} to={to} filters={{ model: filters.model }} onPick={toggle('agent')} picked={filters.agent} />
      <UsageTable title={t('usage.byModel')} groupBy="model" from={from} to={to} filters={{ agent: filters.agent }} onPick={toggle('model')} picked={filters.model} />
      <TaskTable from={from} to={to} filters={filters} />

      <section className="flex flex-col gap-3">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <h2 className="text-lg font-semibold">{t('usage.overview')}</h2>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="ugroup">{t('usage.groupBy')}</Label>
            <select id="ugroup" className={field} value={groupBy} onChange={(e) => setGroupBy(e.target.value as typeof groupBy)}>
              {GROUPS.map((g) => <option key={g} value={g}>{t(`usage.${g}`)}</option>)}
            </select>
          </div>
        </div>
        <UsageTable groupBy={groupBy} from={from} to={to} filters={filters} />
      </section>
    </div>
  )
}
