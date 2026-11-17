import { useMutation, useQuery } from '@tanstack/react-query'
import { ChevronDown, ChevronUp, CircleAlert, TriangleAlert, Upload } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { api, V1 } from '@/api/client'
import type { PushPlan, PushResult, TitleLine, TitleOutput } from '@/api/types'
import { BreakdownEditor } from '@/components/breakdown'
import { ErrorNote } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { messageOf } from '@/lib/errors'

export type Target = { numbers: string[]; approved: boolean }
const CONTENT: (keyof TitleLine)[] = ['template_name', 'breakdown', 'uom', 'description']

/** Edits of proposed templates, kept until saved. A line whose content changed cannot be approved or pushed until the server has checked it again. */
export function useTitleEdits(lines: TitleLine[]) {
  const [edits, setEdits] = useState<Record<string, Partial<TitleLine>>>({})
  const merged = useMemo(() => lines.map((l) => ({ ...l, ...edits[l.boq_item_no] })), [lines, edits])
  const edit = (no: string, patch: Partial<TitleLine>) => setEdits((e) => ({ ...e, [no]: { ...e[no], ...patch } }))
  const changedContent = (no: string) => CONTENT.some((k) => edits[no] && k in (edits[no] as object))
  return { edits, merged, edit, dirty: Object.keys(edits).length > 0, changedContent, clear: () => setEdits({}) }
}

/** The proposed templates: editable title and breakdown, per-line approval, Push per line (M-33, M-35, M-52). */
export function TitleTable({ lines, readOnly, locked, changedContent, onEdit, onPush, onApproveClean }: {
  lines: TitleLine[]; readOnly: boolean; locked: boolean; changedContent: (no: string) => boolean
  onEdit: (no: string, patch: Partial<TitleLine>) => void; onPush: (t: Target) => void; onApproveClean?: () => void
}) {
  const { t } = useTranslation()
  const [open, setOpen] = useState<Record<string, boolean>>({})
  const approvedCount = lines.filter((l) => l.approved).length
  return (
    <div className="flex flex-col gap-3">
      {!readOnly && (
        <div className="flex flex-wrap items-center gap-2">
          {onApproveClean && <Button type="button" variant="outline" className="h-11" onClick={onApproveClean}>{t('templates.selectAll')}</Button>}
          <Button type="button" className="h-11 gap-2" disabled={locked || approvedCount === 0} onClick={() => onPush({ numbers: [], approved: true })}>
            <Upload className="size-4" aria-hidden />{t('templates.pushApproved', { count: approvedCount })}
          </Button>
        </div>
      )}
      <div className="overflow-x-auto rounded-xl border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{t('templates.approve')}</TableHead><TableHead>{t('boq.no')}</TableHead><TableHead>{t('templates.source')}</TableHead>
              <TableHead>{t('templates.title')}</TableHead><TableHead>{t('boq.unit')}</TableHead><TableHead />
            </TableRow>
          </TableHeader>
          <TableBody>
            {lines.map((l) => {
              const dirtyLine = changedContent(l.boq_item_no)
              return (
                <TableRow key={l.boq_item_no} className={l.blocked ? 'bg-destructive/5' : l.hints.length ? 'bg-gold-soft/40' : undefined}>
                  <TableCell>
                    <Checkbox aria-label={t('templates.approveLine', { no: l.boq_item_no })} checked={l.approved} disabled={readOnly || l.blocked || dirtyLine || l.decision === 'reuse'}
                      onCheckedChange={(c) => onEdit(l.boq_item_no, { approved: c === true })} />
                  </TableCell>
                  <TableCell dir="ltr" className="text-start font-medium whitespace-nowrap">{l.boq_item_no}</TableCell>
                  <TableCell className="min-w-56 max-w-sm whitespace-normal text-xs text-muted-foreground"><span dir="auto" className="line-clamp-3" title={l.source_text}>{l.source_text}</span></TableCell>
                  <TableCell className="min-w-72 max-w-xl whitespace-normal">
                    {l.decision === 'reuse' ? (
                      <span className="text-sm" dir="auto">{t('templates.reuse', { name: l.existing_template })}</span>
                    ) : (
                      <Input aria-label={t('templates.titleOf', { no: l.boq_item_no })} dir="auto" value={l.template_name} readOnly={readOnly} onChange={(e) => onEdit(l.boq_item_no, { template_name: e.target.value, approved: false })} />
                    )}
                    {l.problems.map((p, i) => <span key={i} className="mt-1 flex items-start gap-1 text-xs text-destructive"><CircleAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden />{p}</span>)}
                    {l.hints.map((h, i) => <span key={i} className="mt-1 block text-xs text-gold-text">{h}</span>)}
                    {dirtyLine && <span className="mt-1 block text-xs text-muted-foreground">{t('templates.saveToCheck')}</span>}
                    {l.decision === 'new' && (l.breakdown.length > 0 || !readOnly) && (
                      <>
                        <button type="button" aria-expanded={!!open[l.boq_item_no]} className="mt-1 inline-flex min-h-8 items-center gap-1 text-xs font-medium text-primary"
                          onClick={() => setOpen((o) => ({ ...o, [l.boq_item_no]: !o[l.boq_item_no] }))}>
                          {open[l.boq_item_no] ? <ChevronUp className="size-3.5" aria-hidden /> : <ChevronDown className="size-3.5" aria-hidden />}{t('templates.breakdown', { count: l.breakdown.length })}
                        </button>
                        {open[l.boq_item_no] && <div className="mt-1"><BreakdownEditor lines={l.breakdown} readOnly={readOnly} onChange={(b) => onEdit(l.boq_item_no, { breakdown: b, approved: false })} /></div>}
                      </>
                    )}
                  </TableCell>
                  <TableCell dir="ltr" className="text-start whitespace-nowrap">{l.uom ?? '—'}</TableCell>
                  <TableCell>
                    {!readOnly && l.decision === 'new' && (
                      <Button type="button" variant="outline" className="h-10" disabled={locked || l.blocked || dirtyLine} onClick={() => onPush({ numbers: [l.boq_item_no], approved: false })}>{t('templates.push')}</Button>
                    )}
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </div>
    </div>
  )
}

/** T3's own result: the table plus its own Save and the Push dialogs. */
export function TitleResult({ runId, output, readOnly, onSaved }: { runId: string; output: TitleOutput; readOnly: boolean; onSaved?: () => void }) {
  const { t } = useTranslation()
  const { merged, edit, dirty, changedContent, clear } = useTitleEdits(output.lines)
  const [target, setTarget] = useState<Target | null>(null)
  const [error, setError] = useState('')
  const [result, setResult] = useState<PushResult | null>(null)
  const save = useMutation({
    mutationFn: () => api.patch(`${V1}/runs/${runId}/output`, { output: { ...output, lines: merged } }),
    onSuccess: () => { clear(); setError(''); onSaved?.() },
    onError: (e) => setError(messageOf(e, t)),
  })
  const approveClean = () => merged.forEach((l) => { if (!l.blocked && l.hints.length === 0 && l.decision === 'new' && !l.approved) edit(l.boq_item_no, { approved: true }) })
  return (
    <div className="flex flex-col gap-4">
      <Warnings items={output.warnings} />
      {!readOnly && (
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="outline" className="h-11" disabled={!dirty || save.isPending} onClick={() => save.mutate()}>{t('templates.save')}</Button>
          {dirty && <span className="text-xs text-muted-foreground">{t('templates.saveFirst')}</span>}
        </div>
      )}
      {error && <ErrorNote message={error} />}
      <TitleTable lines={merged} readOnly={readOnly} locked={dirty} changedContent={changedContent} onEdit={edit} onPush={setTarget} onApproveClean={approveClean} />
      {merged.length > 0 && merged.every((l) => l.blocked || l.decision === 'reuse') && <p className="text-sm text-muted-foreground">{t('templates.noneReady')}</p>}
      {result && <PushOutcome result={result} />}
      {target && <PushDialog runId={runId} target={target} onClose={() => setTarget(null)} onDone={(r) => { setResult(r); setTarget(null); onSaved?.() }} />}
    </div>
  )
}

export function Warnings({ items }: { items: { type: string; message: string }[] }) {
  if (items.length === 0) return null
  return (
    <ul role="status" className="flex flex-col gap-1.5 rounded-xl border border-gold/40 bg-gold-soft px-4 py-3 text-sm text-gold-text">
      {items.map((w, i) => <li key={i} className="flex items-start gap-2"><TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden /><span dir="auto">{w.message}</span></li>)}
    </ul>
  )
}

export function PushOutcome({ result }: { result: PushResult }) {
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
