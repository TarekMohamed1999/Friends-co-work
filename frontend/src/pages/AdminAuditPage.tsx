import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { EmptyState, ErrorNote, PageHeader } from '@/components/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useAuditCalls, useAuditEvents, useAuditRuns, useQuality } from '@/hooks/queries'

const when = (iso: string, lang: string) => new Date(iso).toLocaleString(lang)
const pct = (n: number | null) => (n == null ? '–' : `${Math.round(n * 100)}%`)
const field = 'h-11 rounded-md border border-input bg-background px-3 text-sm'

/** Exactly what was sent to the model and what came back, for one run. Empty after the retention period. */
function AiCallViewer({ runId, onClose }: { runId: string | null; onClose: () => void }) {
  const { t } = useTranslation()
  const { data, isLoading, error } = useAuditCalls(runId)
  return (
    <Dialog open={!!runId} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-3xl">
        <DialogHeader>
          <DialogTitle>{t('audit.callsTitle')}</DialogTitle>
          <DialogDescription>{t('audit.callsHelp')}</DialogDescription>
        </DialogHeader>
        {isLoading && <Skeleton className="h-24 w-full" />}
        {error ? <ErrorNote message={(error as Error).message} /> : null}
        {data?.length === 0 && <p className="text-sm text-muted-foreground">{t('audit.noCalls')}</p>}
        <div className="flex flex-col gap-4">
          {data?.map((c) => (
            <section key={c.seq} className="flex flex-col gap-2 rounded-xl border p-3">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
                <span className="font-semibold">#{c.seq}</span>
                <span dir="ltr">{c.model_id}</span>
                <span dir="ltr">${c.cost_usd.toFixed(4)}</span>
                <span dir="ltr">{c.input_tokens} / {c.output_tokens}</span>
                {c.latency_ms != null && <span dir="ltr">{c.latency_ms} ms</span>}
                <Badge variant={c.zdr_enforced ? 'secondary' : 'destructive'}>{c.zdr_enforced ? t('audit.zdrOn') : t('audit.zdrOff')}</Badge>
              </div>
              {c.purged ? (
                <p className="text-sm text-muted-foreground">{t('audit.purged')}</p>
              ) : (
                <>
                  <h4 className="text-xs font-semibold text-muted-foreground uppercase">{t('audit.sent')}</h4>
                  <pre dir="ltr" className="max-h-64 overflow-auto rounded-lg bg-muted/50 p-3 text-xs whitespace-pre-wrap">{JSON.stringify(c.request, null, 2)}</pre>
                  <h4 className="text-xs font-semibold text-muted-foreground uppercase">{t('audit.received')}</h4>
                  <pre dir="ltr" className="max-h-64 overflow-auto rounded-lg bg-muted/50 p-3 text-xs whitespace-pre-wrap">{JSON.stringify(c.response, null, 2)}</pre>
                </>
              )}
            </section>
          ))}
        </div>
      </DialogContent>
    </Dialog>
  )
}

function RunsTab() {
  const { t, i18n } = useTranslation()
  const [agent, setAgent] = useState('')
  const [status, setStatus] = useState('')
  const [viewing, setViewing] = useState<string | null>(null)
  const { data, isLoading, error } = useAuditRuns(agent.trim(), status)
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap gap-3">
        <Input value={agent} onChange={(e) => setAgent(e.target.value)} placeholder={t('audit.agentFilter')} aria-label={t('audit.agentFilter')} dir="ltr" className="h-11 max-w-xs" />
        <select aria-label={t('audit.statusFilter')} className={field} value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">{t('audit.anyStatus')}</option>
          {['completed', 'awaiting_approval', 'failed', 'blocked', 'cancelled', 'running'].map((s) => <option key={s} value={s}>{t(`run.status.${s}`)}</option>)}
        </select>
      </div>
      {isLoading && <Skeleton className="h-32 w-full" />}
      {error ? <ErrorNote message={(error as Error).message} /> : null}
      {data?.length === 0 && <EmptyState title={t('audit.noRuns')} />}
      {data && data.length > 0 && (
        <div className="overflow-x-auto rounded-xl border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('audit.when')}</TableHead><TableHead>{t('usage.agent')}</TableHead><TableHead>{t('usage.user')}</TableHead><TableHead>{t('audit.status')}</TableHead>
                <TableHead>{t('usage.model')}</TableHead><TableHead>{t('usage.usd')}</TableHead><TableHead>{t('audit.zdr')}</TableHead><TableHead>{t('audit.feedback')}</TableHead><TableHead />
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.map((r) => (
                <TableRow key={r.id}>
                  <TableCell>{when(r.created_at, i18n.language)}</TableCell>
                  <TableCell dir="ltr" className="text-start">{r.agent}</TableCell>
                  <TableCell dir="ltr" className="text-start">{r.user}</TableCell>
                  <TableCell><Badge variant={r.status === 'failed' || r.status === 'blocked' ? 'destructive' : 'secondary'}>{t(`run.status.${r.status}`, { defaultValue: r.status })}</Badge></TableCell>
                  <TableCell dir="ltr" className="text-start">{r.model_id ?? '–'}</TableCell>
                  <TableCell dir="ltr" className="text-start">${r.cost_usd.toFixed(4)}</TableCell>
                  <TableCell>{r.zdr_enforced == null ? '–' : r.zdr_enforced ? t('audit.zdrOn') : t('audit.zdrOff')}</TableCell>
                  <TableCell>{r.feedback.map((v) => t(`audit.verdict.${v}`)).join(', ') || '–'}</TableCell>
                  <TableCell><Button variant="outline" size="sm" onClick={() => setViewing(r.id)} className="min-h-9">{t('audit.viewCalls')}</Button></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
      <AiCallViewer runId={viewing} onClose={() => setViewing(null)} />
    </div>
  )
}

function EventsTab() {
  const { t, i18n } = useTranslation()
  const [event, setEvent] = useState('')
  const { data, isLoading, error } = useAuditEvents(event.trim())
  return (
    <div className="flex flex-col gap-4">
      <Input value={event} onChange={(e) => setEvent(e.target.value)} placeholder={t('audit.eventFilter')} aria-label={t('audit.eventFilter')} dir="ltr" className="h-11 max-w-xs" />
      {isLoading && <Skeleton className="h-32 w-full" />}
      {error ? <ErrorNote message={(error as Error).message} /> : null}
      {data?.length === 0 && <EmptyState title={t('audit.noEvents')} />}
      {data && data.length > 0 && (
        <div className="overflow-x-auto rounded-xl border">
          <Table>
            <TableHeader><TableRow><TableHead>{t('audit.when')}</TableHead><TableHead>{t('audit.event')}</TableHead><TableHead>{t('audit.actor')}</TableHead><TableHead>{t('audit.object')}</TableHead><TableHead>{t('audit.details')}</TableHead></TableRow></TableHeader>
            <TableBody>
              {data.map((e) => (
                <TableRow key={e.id}>
                  <TableCell>{when(e.at, i18n.language)}</TableCell>
                  <TableCell dir="ltr" className="text-start font-medium">{e.event}</TableCell>
                  <TableCell dir="ltr" className="text-start">{e.actor ?? '–'}</TableCell>
                  <TableCell dir="ltr" className="text-start">{e.object_type ? `${e.object_type} ${e.object_id ?? ''}` : '–'}</TableCell>
                  <TableCell dir="ltr" className="max-w-xs truncate text-start text-xs text-muted-foreground">{e.after ? JSON.stringify(e.after) : ''}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  )
}

function QualityTab() {
  const { t } = useTranslation()
  const { data, isLoading, error } = useQuality()
  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted-foreground">{t('audit.qualityHelp')}</p>
      {isLoading && <Skeleton className="h-32 w-full" />}
      {error ? <ErrorNote message={(error as Error).message} /> : null}
      {data?.rows.length === 0 && <EmptyState title={t('audit.noQuality')} />}
      {data && data.rows.length > 0 && (
        <div className="overflow-x-auto rounded-xl border">
          <Table>
            <TableHeader><TableRow><TableHead>{t('usage.agent')}</TableHead><TableHead>{t('usage.model')}</TableHead><TableHead>{t('audit.runs')}</TableHead><TableHead>{t('audit.flagRate')}</TableHead><TableHead>{t('audit.rejectionRate')}</TableHead></TableRow></TableHeader>
            <TableBody>
              {data.rows.map((r) => (
                <TableRow key={`${r.agent}-${r.model_id}`}>
                  <TableCell dir="ltr" className="text-start font-medium">{r.agent}</TableCell>
                  <TableCell dir="ltr" className="text-start">{r.model_id ?? '–'}</TableCell>
                  <TableCell>{r.runs}</TableCell>
                  <TableCell>{pct(r.flag_rate)} ({r.flagged})</TableCell>
                  <TableCell>{pct(r.rejection_rate)} ({r.rejected}/{r.proposals_decided})</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  )
}

export default function AdminAuditPage() {
  const { t } = useTranslation()
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title={t('audit.title')} subtitle={t('audit.subtitle')} />
      <Tabs defaultValue="runs">
        <TabsList className="h-auto w-full justify-start gap-1 overflow-x-auto rounded-none border-b bg-transparent p-0">
          {['runs', 'events', 'quality'].map((k) => (
            <TabsTrigger key={k} value={k} className="min-h-11 flex-none rounded-none border-b-2 border-transparent px-4 data-[state=active]:border-gold data-[state=active]:bg-transparent data-[state=active]:font-semibold data-[state=active]:shadow-none">{t(`audit.tab.${k}`)}</TabsTrigger>
          ))}
        </TabsList>
        <TabsContent value="runs" className="pt-6"><RunsTab /></TabsContent>
        <TabsContent value="events" className="pt-6"><EventsTab /></TabsContent>
        <TabsContent value="quality" className="pt-6"><QualityTab /></TabsContent>
      </Tabs>
    </div>
  )
}
