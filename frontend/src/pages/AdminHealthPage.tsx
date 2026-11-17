import { useTranslation } from 'react-i18next'

import { ErrorNote, PageHeader } from '@/components/states'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableRow } from '@/components/ui/table'
import { useHealth } from '@/hooks/queries'

const gb = (n: number) => `${(n / 1024 ** 3).toFixed(1)} GB`
const CHECKS = ['database', 'redis', 'worker', 'erp', 'provider'] as const

export default function AdminHealthPage() {
  const { t } = useTranslation()
  const { data, isLoading, error } = useHealth()
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title={t('health.title')} subtitle={t('health.subtitle')} />
      {isLoading && <Skeleton className="h-40 w-full rounded-xl" />}
      {error ? <ErrorNote message={(error as Error).message} /> : null}
      {data && (
        <div className="grid gap-6 lg:grid-cols-2">
          <section className="flex flex-col gap-2">
            <h2 className="text-sm font-semibold">{t('health.checks')}</h2>
            <div className="overflow-x-auto rounded-xl border">
              <Table>
                <TableBody>
                  {[...CHECKS, ...('pricing_reader' in data.checks ? ['pricing_reader'] : [])].map((c) => {
                    const ok = data.checks[c] === 'ok'
                    return (
                      <TableRow key={c}>
                        <TableCell className="font-medium">{t(`health.${c}`)}</TableCell>
                        <TableCell>
                          <span className="inline-flex items-center gap-2">
                            <span aria-hidden className={`size-2 rounded-full ${ok ? 'bg-emerald-600' : 'bg-destructive'}`} />
                            {ok ? t('health.ok') : t(`health.${['no heartbeat', 'not configured', 'login failed'].includes(data.checks[c]) ? data.checks[c] : 'down'}`)}
                          </span>
                        </TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
            </div>
          </section>
          <section className="flex flex-col gap-2">
            <h2 className="text-sm font-semibold">{t('health.numbers')}</h2>
            <div className="overflow-x-auto rounded-xl border">
              <Table>
                <TableBody>
                  <TableRow><TableCell>{t('health.queue')}</TableCell><TableCell>{data.queue_depth ?? '—'}</TableCell></TableRow>
                  <TableRow>
                    <TableCell>{t('health.heartbeat')}</TableCell>
                    <TableCell>{data.worker_heartbeat_age_s == null ? t('health.never') : t('health.secondsAgo', { n: Math.round(data.worker_heartbeat_age_s) })}</TableCell>
                  </TableRow>
                  <TableRow>
                    <TableCell>{t('health.errors')}</TableCell>
                    <TableCell>{t('health.errorsValue', { failed: data.provider_errors_last_hour.failed, calls: data.provider_errors_last_hour.calls })}</TableCell>
                  </TableRow>
                  <TableRow><TableCell>{t('health.memory')}</TableCell><TableCell dir="ltr" className="text-start">{data.memory ? `${gb(data.memory.available_bytes)} / ${gb(data.memory.total_bytes)}` : '—'}</TableCell></TableRow>
                  <TableRow><TableCell>{t('health.disk')}</TableCell><TableCell dir="ltr" className="text-start">{data.disk ? `${gb(data.disk.free_bytes)} / ${gb(data.disk.total_bytes)}` : '—'}</TableCell></TableRow>
                </TableBody>
              </Table>
            </div>
          </section>
        </div>
      )}
    </div>
  )
}
