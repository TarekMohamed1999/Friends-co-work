import { useMutation, useQuery } from '@tanstack/react-query'
import { CircleAlert, TriangleAlert, Upload } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { api, V1 } from '@/api/client'
import type { PushPlan, PushResult, TitleLine, TitleOutput } from '@/api/types'
import { ErrorNote } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { messageOf } from '@/lib/errors'

type Target = { numbers: string[]; approved: boolean }

/** T3's result: one proposed template per BOQ line. The engineer edits the title, ticks the lines to approve (a line with a failing check
 * cannot be ticked), and pushes. Push and Push approved open a confirmation listing exactly what will be created (M-36). */
export function TitleResult({ runId, output, readOnly, onSaved }: { runId: string; output: TitleOutput; readOnly: boolean; onSaved?: () => void }) {
  const { t } = useTranslation()
  const [edits, setEdits] = useState<Record<string, Partial<TitleLine>>>({})
  const [target, setTarget] = useState<Target | null>(null)
  const [error, setError] = useState('')
  const [result, setResult] = useState<PushResult | null>(null)
  const dirty = Object.keys(edits).length > 0
  const lines = useMemo(() => output.lines.map((l) => ({ ...l, ...edits[l.boq_item_no] })), [output.lines, edits])
  const free = lines.filter((l) => !l.blocked && l.decision === 'new')
  const approvedCount = lines.filter((l) => l.approved).length

  const edit = (no: string, patch: Partial<TitleLine>) => setEdits((e) => ({ ...e, [no]: { ...e[no], ...patch } }))
  const save = useMutation({
    mutationFn: () => api.patch(`${V1}/runs/${runId}/output`, { output: { ...output, lines } }),
    onSuccess: () => { setEdits({}); setError(''); onSaved?.() },
    onError: (e) => setError(messageOf(e, t)),
  })
  const selectAll = () => lines.forEach((l) => { if (!l.blocked && l.hints.length === 0 && l.decision === 'new' && !l.approved) edit(l.boq_item_no, { approved: true }) })

  return (
    <div className="flex flex-col gap-4">
      {output.warnings.length > 0 && (
        <ul role="status" className="flex flex-col gap-1.5 rounded-xl border border-gold/40 bg-gold-soft px-4 py-3 text-sm text-gold-text">
          {output.warnings.map((w, i) => <li key={i} className="flex items-start gap-2"><TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden /><span dir="auto">{w.message}</span></li>)}
        </ul>
      )}
      {!readOnly && (
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="outline" className="h-11" onClick={selectAll}>{t('templates.selectAll')}</Button>
          <Button type="button" variant="outline" className="h-11" disabled={!dirty || save.isPending} onClick={() => save.mutate()}>{t('templates.save')}</Button>
          <Button type="button" className="h-11 gap-2" disabled={dirty || approvedCount === 0} onClick={() => setTarget({ numbers: [], approved: true })}>
            <Upload className="size-4" aria-hidden />{t('templates.pushApproved', { count: approvedCount })}
          </Button>
          {dirty && <span className="text-xs text-muted-foreground">{t('templates.saveFirst')}</span>}
        </div>
      )}
      {error && <ErrorNote message={error} />}
      <div className="overflow-x-auto rounded-xl border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t('templates.approve')}</TableHead><TableHead>{t('boq.no')}</TableHead><TableHead>{t('templates.source')}</TableHead>
              <TableHead>{t('templates.title')}</TableHead><TableHead>{t('boq.unit')}</TableHead><TableHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {lines.map((l) => (
              <TableRow key={l.boq_item_no} className={l.blocked ? 'bg-destructive/5' : l.hints.length ? 'bg-gold-soft/40' : undefined}>
                <TableCell>
                  <Checkbox aria-label={t('templates.approveLine', { no: l.boq_item_no })} checked={l.approved} disabled={readOnly || l.blocked || l.decision === 'reuse'}
                    onCheckedChange={(c) => edit(l.boq_item_no, { approved: c === true })} />
                </TableCell>
                <TableCell dir="ltr" className="text-start font-medium whitespace-nowrap">{l.boq_item_no}</TableCell>
                <TableCell className="min-w-56 max-w-sm whitespace-normal text-xs text-muted-foreground"><span dir="auto" className="line-clamp-3" title={l.source_text}>{l.source_text}</span></TableCell>
                <TableCell className="min-w-72 max-w-xl whitespace-normal">
                  {l.decision === 'reuse' ? (
                    <span className="text-sm" dir="auto">{t('templates.reuse', { name: l.existing_template })}</span>
                  ) : (
                    <Input aria-label={t('templates.titleOf', { no: l.boq_item_no })} dir="auto" value={l.template_name} readOnly={readOnly} onChange={(e) => edit(l.boq_item_no, { template_name: e.target.value })} />
                  )}
                  {l.problems.map((p, i) => <span key={i} className="mt-1 flex items-start gap-1 text-xs text-destructive"><CircleAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden />{p}</span>)}
                  {l.hints.map((h, i) => <span key={i} className="mt-1 block text-xs text-gold-text">{h}</span>)}
                  {l.breakdown.length > 0 && <span className="mt-1 block text-xs text-muted-foreground">{t('templates.breakdown', { count: l.breakdown.length })}</span>}
                </TableCell>
                <TableCell dir="ltr" className="text-start whitespace-nowrap">{l.uom ?? '—'}</TableCell>
                <TableCell>
                  {!readOnly && l.decision === 'new' && (
                    <Button type="button" variant="outline" className="h-10" disabled={dirty || l.blocked} onClick={() => setTarget({ numbers: [l.boq_item_no], approved: false })}>{t('templates.push')}</Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      {free.length === 0 && lines.length > 0 && <p className="text-sm text-muted-foreground">{t('templates.noneReady')}</p>}
      {result && <PushOutcome result={result} />}
      {target && <PushDialog runId={runId} target={target} onClose={() => setTarget(null)} onDone={(r) => { setResult(r); setTarget(null); onSaved?.() }} />}
    </div>
  )
}

function PushOutcome({ result }: { result: PushResult }) {
  const { t } = useTranslation()
  return (
    <div role="status" className="flex flex-col gap-1 rounded-xl border px-4 py-3 text-sm">
      <p className="font-medium">{t('templates.created', { count: result.executed.length })}</p>
      {result.executed.map((e) => <p key={e.id} dir="ltr" className="text-muted-foreground">{e.result_name}</p>)}
      {result.plan.done.length > 0 && <p className="text-muted-foreground">{t('templates.alreadyDone', { count: result.plan.done.length })}</p>}
      {result.failed && <ErrorNote message={t('templates.stopped', { message: result.failed.message, count: result.remaining })} />}
    </div>
  )
}

/** The confirmation (M-36): exactly what will be created, then Confirm. Confirming is the approval. */
export function PushDialog({ runId, target, onClose, onDone }: { runId: string; target: Target; onClose: () => void; onDone: (r: PushResult) => void }) {
  const { t } = useTranslation()
  const [error, setError] = useState('')
  const body = { numbers: target.numbers, approved: target.approved }
  const plan = useQuery({ queryKey: ['push', runId, body], queryFn: () => api.post<PushPlan>(`${V1}/runs/${runId}/push/preview`, body), retry: false })
  const push = useMutation({
    mutationFn: () => api.post<PushResult>(`${V1}/runs/${runId}/push`, { ...body, confirmed: true }),
    onSuccess: onDone,
    onError: (e) => setError(messageOf(e, t)),
  })
  const p = plan.data
  const blocked = (p?.blocked.length ?? 0) > 0
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose() }}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t('templates.confirmTitle')}</DialogTitle>
          <DialogDescription>{t('templates.confirmText')}</DialogDescription>
        </DialogHeader>
        {plan.isLoading && <p className="text-sm text-muted-foreground">{t('common.wait')}</p>}
        {plan.error && <ErrorNote message={messageOf(plan.error, t)} />}
        {p && (
          <div className="flex max-h-80 flex-col gap-3 overflow-y-auto text-sm">
            {p.create.length > 0 && (
              <ul aria-label={t('templates.willCreate')} className="flex flex-col gap-1.5">
                {p.create.map((i) => (
                  <li key={i.key} className="rounded-lg border px-3 py-2"><span dir="auto" className="font-medium">{i.title}</span>
                    <span className="block text-xs text-muted-foreground" dir="ltr">{i.uom} · {i.lines > 0 ? t('templates.withLines', { count: i.lines }) : t('templates.nameOnly')}</span></li>
                ))}
              </ul>
            )}
            {p.blocked.length > 0 && (
              <ul aria-label={t('templates.blocked')} className="flex flex-col gap-1.5">
                {p.blocked.map((i) => <li key={i.key} className="rounded-lg border border-destructive/40 px-3 py-2 text-destructive"><span dir="auto">{i.key} · {i.title}</span>{i.reasons?.map((r, k) => <span key={k} className="block text-xs">{r}</span>)}</li>)}
              </ul>
            )}
            {p.done.length > 0 && <p className="text-muted-foreground">{t('templates.alreadyDone', { count: p.done.length })}</p>}
            {p.skipped.length > 0 && <p className="text-muted-foreground">{t('templates.skippedReuse', { count: p.skipped.length })}</p>}
          </div>
        )}
        {error && <ErrorNote message={error} />}
        <DialogFooter>
          <Button type="button" variant="outline" className="h-11" onClick={onClose}>{t('common.cancel')}</Button>
          <Button type="button" className="h-11" disabled={!p || blocked || p.create.length === 0 || push.isPending} onClick={() => push.mutate()}>{push.isPending ? t('common.wait') : t('templates.confirm', { count: p?.create.length ?? 0 })}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
