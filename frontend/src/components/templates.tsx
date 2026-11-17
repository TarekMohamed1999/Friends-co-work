import { useMutation, useQuery } from '@tanstack/react-query'
import { Check, CircleAlert, Loader2, TriangleAlert, Upload } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { api, V1 } from '@/api/client'
import type { BreakdownLine, PushPlan, PushResult, RunProposal, TitleLine, TitleOutput } from '@/api/types'
import { BreakdownEditor } from '@/components/breakdown'
import { ErrorNote } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { messageOf } from '@/lib/errors'
import { cn } from '@/lib/utils'

export type Target = { numbers: string[]; approved: boolean }
const CONTENT: (keyof TitleLine)[] = ['template_name', 'uom', 'description'] // a changed title needs the server's checks before approving or pushing; the breakdown checks run on the screen

/** Edits of proposed templates, kept until saved. A line whose content changed cannot be approved or pushed until the server has checked it again. */
/** The breakdown checks of the server (no ERP item, no quantity), run on the screen too, so a warning goes away as soon as its cause is fixed. The server checks again on Save. */
export function breakdownProblems(breakdown: BreakdownLine[]): string[] {
  const out: string[] = []
  breakdown.forEach((b, i) => {
    if (!(b.item ?? '').trim()) out.push(`breakdown line ${i + 1} (${b.item_label || '?'}): no ERP item code, enter an existing item`)
    if (!b.qty_per_unit || b.qty_per_unit <= 0) out.push(`breakdown line ${i + 1}: quantity per unit must be more than 0`)
  })
  return out
}

export function useTitleEdits(lines: TitleLine[]) {
  const [edits, setEdits] = useState<Record<string, Partial<TitleLine>>>({})
  const merged = useMemo(() => lines.map((l) => ({ ...l, ...edits[l.boq_item_no] })), [lines, edits])
  const edit = (no: string, patch: Partial<TitleLine>) => setEdits((e) => {
    let p = patch
    if (patch.breakdown) { // the breakdown warnings follow the breakdown at once; the title checks stay as the server gave them
      const base = { ...lines.find((l) => l.boq_item_no === no), ...e[no] } as TitleLine
      const problems = [...(base.problems ?? []).filter((x) => !x.startsWith('breakdown line')), ...breakdownProblems(patch.breakdown)]
      p = { ...patch, problems, blocked: problems.length > 0 && base.decision === 'new' }
    }
    return { ...e, [no]: { ...e[no], ...p } }
  })
  const changedContent = (no: string) => CONTENT.some((k) => edits[no] && k in (edits[no] as object))
  return { edits, merged, edit, dirty: Object.keys(edits).length > 0, changedContent, clear: () => setEdits({}) }
}

/** What the ERP did with each pushed template, from the run's proposals (kept on the server, so it is still there after a reload):
 * the newest proposal of a line wins; replaced ones are ignored. */
export function pushStates(proposals: RunProposal[] | undefined): Record<string, RunProposal> {
  const out: Record<string, RunProposal> = {}
  for (const p of proposals ?? []) {
    const key = (p.preview as { key?: string } | null)?.key
    if (key && p.status !== 'superseded') out[key] = p
  }
  return out
}

/** What the consistency reviewer changed on this item to match its similar items (M-69), each change with its reason, and Undo to get the original breakdown back. */
export function ConsistencyNote({ tpl, readOnly, onUndo }: { tpl: TitleLine; readOnly: boolean; onUndo: () => void }) {
  const { t } = useTranslation()
  const c = tpl.consistency
  if (!c || c.changes.length === 0) return null
  const others = c.cluster.filter((n) => n !== tpl.boq_item_no).join(', ')
  return (
    <div role="status" className="flex flex-col gap-1.5 rounded-lg border border-gold/50 bg-gold-soft/40 px-3 py-2 text-xs">
      <p className="font-semibold">{t('consistency.note', { items: others, count: c.changes.length })}</p>
      <ul className="flex list-disc flex-col gap-0.5 ps-5">
        {c.changes.map((ch, i) => (
          <li key={i} dir="auto">{t(`consistency.action.${ch.action}`)}: <span className="font-medium">{ch.item_label ?? ''}</span>{ch.from != null || ch.to != null ? <span dir="ltr" className="text-muted-foreground"> ({ch.from ?? '—'} → {ch.to ?? '—'})</span> : null} · <span className="text-muted-foreground">{ch.reason}</span></li>
        ))}
      </ul>
      {!readOnly && tpl.breakdown_before && <Button type="button" variant="outline" className="h-9 w-fit" onClick={onUndo}>{t('consistency.undo')}</Button>}
    </div>
  )
}

/** Which Inventory documents the agent based this breakdown on (titles only): the engineer can see where a suggestion came from (M-70). */
export function ReferencesNote({ tpl }: { tpl: TitleLine }) {
  const { t } = useTranslation()
  if (!tpl.references || tpl.references.length === 0) return null
  return <p className="text-xs text-muted-foreground"><span className="font-semibold">{t('inventory.basedOn')}:</span> <span dir="auto">{tpl.references.map((r) => r.title).join(' · ')}</span></p>
}

/** The field that says an item is in the ERP: shown on the item once its template was created, with the template's name. */
export function SentField({ name }: { name: string }) {
  const { t } = useTranslation()
  return <p role="status" className="flex items-center gap-2 rounded-lg bg-success-soft px-3 py-2 text-sm font-semibold text-success"><Check className="size-4" aria-hidden />{t('templates.sentField')}: <span dir="auto">{name}</span></p>
}

export function PushState({ p }: { p: RunProposal }) {
  const { t } = useTranslation()
  if (p.status === 'executed') return <span role="status" className="flex items-center gap-1.5 text-xs font-medium text-success"><Check className="size-3.5" aria-hidden />{t('templates.stateCreated', { name: p.result_name ?? '' })}</span>
  if (p.status === 'executing') return <span role="status" className="flex items-center gap-1.5 text-xs font-medium"><Loader2 className="size-3.5 animate-spin" aria-hidden />{t('templates.stateCreating')}</span>
  if (p.status === 'failed') return <span role="alert" className="flex items-start gap-1.5 rounded-lg bg-destructive/10 px-3 py-2 text-xs font-medium text-destructive"><CircleAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden /><span dir="auto">{t('templates.stateFailed', { message: p.erp_error ?? '' })}</span></span>
  if (p.status === 'pending') return <span role="status" className="text-xs text-muted-foreground">{t('templates.stateWaiting')}</span>
  return null
}

/** The proposed templates: editable title and breakdown, per-line approval, Push per line (M-33, M-35, M-52). */
export function TitleTable({ lines, readOnly, locked, changedContent, onEdit, onPush, onApproveClean, pushes }: {
  lines: TitleLine[]; readOnly: boolean; locked: boolean; changedContent: (no: string) => boolean
  onEdit: (no: string, patch: Partial<TitleLine>) => void; onPush: (t: Target) => void; onApproveClean?: () => void; pushes?: Record<string, RunProposal>
}) {
  const { t } = useTranslation()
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
      <ul className="flex flex-col gap-4">
        {lines.map((l) => {
          const dirtyLine = changedContent(l.boq_item_no)
          const sent = pushes?.[l.boq_item_no]?.status === 'executed' // created in the ERP: the card is done and locked
          return (
            <li key={l.boq_item_no} className={cn('flex flex-col gap-3 rounded-2xl border p-4', sent ? 'border-success/40 bg-success-soft/30' : l.blocked ? 'border-destructive/40 bg-destructive/5' : l.hints.length ? 'bg-gold-soft/40' : 'bg-card')}>
              <div className="flex flex-wrap items-start gap-3">
                <Checkbox className="mt-3" aria-label={t('templates.approveLine', { no: l.boq_item_no })} checked={l.approved} disabled={readOnly || sent || l.blocked || dirtyLine || l.decision === 'reuse'}
                  onCheckedChange={(c) => onEdit(l.boq_item_no, { approved: c === true })} />
                <span dir="ltr" className="mt-2.5 rounded-md bg-muted px-2 py-0.5 text-sm font-semibold">{l.boq_item_no}</span>
                <div className="min-w-60 flex-1">
                  {l.decision === 'reuse' ? (
                    <p className="mt-2 text-sm font-medium" dir="auto">{t('templates.reuse', { name: l.existing_template })}</p>
                  ) : (
                    <Input aria-label={t('templates.titleOf', { no: l.boq_item_no })} dir="auto" className="font-medium" value={l.template_name} readOnly={readOnly || sent} onChange={(e) => onEdit(l.boq_item_no, { template_name: e.target.value, approved: false })} />
                  )}
                  <p dir="auto" className="mt-1 line-clamp-3 text-xs text-muted-foreground" title={l.source_text}>{l.source_text}</p>
                </div>
                <span dir="ltr" className="mt-2.5 text-sm text-muted-foreground">{l.uom ?? '—'}</span>
                {!readOnly && !sent && l.decision === 'new' && (
                  <Button type="button" variant="outline" className="h-10" disabled={locked || l.blocked || dirtyLine} onClick={() => onPush({ numbers: [l.boq_item_no], approved: false })}>{t('templates.push')}</Button>
                )}
              </div>
              {pushes?.[l.boq_item_no] && <PushState p={pushes[l.boq_item_no]} />}
              {sent && <SentField name={pushes![l.boq_item_no].result_name ?? ''} />}
              {l.problems.map((p, i) => <span key={i} className="flex items-start gap-1 text-xs text-destructive"><CircleAlert className="mt-0.5 size-3.5 shrink-0" aria-hidden />{p}</span>)}
              {l.hints.map((h, i) => <span key={i} className="block text-xs text-gold-text">{h}</span>)}
              {dirtyLine && <span className="block text-xs text-muted-foreground">{t('templates.saveToCheck')}</span>}
              {l.decision === 'new' && <ReferencesNote tpl={l} />}
              {l.decision === 'new' && !sent && <ConsistencyNote tpl={l} readOnly={readOnly} onUndo={() => onEdit(l.boq_item_no, { breakdown: l.breakdown_before ?? l.breakdown, breakdown_before: null, consistency: null, approved: false })} />}
              {l.decision === 'new' && <BreakdownEditor lines={l.breakdown} readOnly={readOnly || sent} onChange={(b) => onEdit(l.boq_item_no, { breakdown: b, approved: false })} />}
            </li>
          )
        })}
      </ul>
    </div>
  )
}

/** T3's own result: the table plus its own Save and the Push dialogs. */
export function TitleResult({ runId, output, readOnly, onSaved, proposals }: { runId: string; output: TitleOutput; readOnly: boolean; onSaved?: () => void; proposals?: RunProposal[] }) {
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
  const pushAfterSave = async (tg: Target) => { // a fix needs no separate Save: the screen saves, then the server's own check runs in the confirmation
    if (dirty) { try { await save.mutateAsync() } catch { return } }
    setTarget(tg)
  }
  const approveClean = () => merged.forEach((l) => { if (!l.blocked && l.hints.length === 0 && l.decision === 'new' && !l.approved) edit(l.boq_item_no, { approved: true }) })
  return (
    <div className="flex flex-col gap-4">
      <Warnings items={output.warnings} />
      {!readOnly && (
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="outline" className="h-11" disabled={!dirty || save.isPending} onClick={() => save.mutate()}>{t('templates.save')}</Button>
          {dirty && <span className="text-xs text-muted-foreground">{t('templates.saveAuto')}</span>}
        </div>
      )}
      {error && <ErrorNote message={error} />}
      <TitleTable lines={merged} readOnly={readOnly} locked={save.isPending} changedContent={changedContent} onEdit={edit} onPush={pushAfterSave} onApproveClean={approveClean} pushes={pushStates(proposals)} />
      {merged.length > 0 && merged.every((l) => l.blocked || l.decision === 'reuse') && <p className="text-sm text-muted-foreground">{t('templates.noneReady')}</p>}
      {result && <PushOutcome result={result} />}
      {target && <PushDialog runId={runId} target={target} onChanged={onSaved} onClose={() => setTarget(null)} onDone={(r) => { setResult(r); setTarget(null); onSaved?.() }} />}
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
export function PushDialog({ runId, target, onClose, onDone, onChanged }: { runId: string; target: Target; onClose: () => void; onDone: (r: PushResult) => void; onChanged?: () => void }) {
  const { t } = useTranslation()
  const [error, setError] = useState('')
  const [failed, setFailed] = useState<PushResult | null>(null)
  const body = { numbers: target.numbers, approved: target.approved }
  const plan = useQuery({ queryKey: ['push', runId, body], queryFn: () => api.post<PushPlan>(`${V1}/runs/${runId}/push/preview`, body), retry: false })
  const push = useMutation({
    mutationFn: () => api.post<PushResult>(`${V1}/runs/${runId}/push`, { ...body, confirmed: true }),
    onSuccess: (r) => { if (r.failed) { setFailed(r); onChanged?.() } else onDone(r) },  // a refusal by the ERP stays on screen, in the dialog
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
        {push.isPending && <p role="status" className="flex items-center gap-2 rounded-lg bg-muted px-3 py-2 text-sm font-medium"><Loader2 className="size-4 animate-spin" aria-hidden />{t('templates.pushing', { count: p?.create.length ?? 0 })}</p>}
        {error && <ErrorNote message={error} />}
        {failed?.failed && <PushOutcome result={failed} />}
        <DialogFooter>
          <Button type="button" variant="outline" className="h-11" onClick={failed ? () => onDone(failed) : onClose}>{failed ? t('common.close') : t('common.cancel')}</Button>
          {!failed && <Button type="button" className="h-11" disabled={!p || blocked || p.create.length === 0 || push.isPending} onClick={() => push.mutate()}>{push.isPending ? t('templates.pushingShort') : t('templates.confirm', { count: p?.create.length ?? 0 })}</Button>}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
