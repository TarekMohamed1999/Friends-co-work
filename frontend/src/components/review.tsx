import { useMutation } from '@tanstack/react-query'
import { ListPlus, TriangleAlert, Upload } from 'lucide-react'
import { useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { api, V1 } from '@/api/client'
import type { AddPlan, AddResult, ItemPrice, MatchLine, MatchOutput, PricingOutput, PushResult, RunSnapshot } from '@/api/types'
import { LineCard } from '@/components/line-card'
import { ErrorNote } from '@/components/states'
import { PushDialog, PushOutcome, pushStates, TitleTable, useTitleEdits, Warnings, type Target } from '@/components/templates'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { messageOf } from '@/lib/errors'

const PAGE = 50
const needsAttention = (l: MatchLine) => l.status === 'check' || l.status === 'suggested' || l.status === 'none' || l.problems.length > 0

/** The BOQ review screen (Sprint 2): every BOQ line with its template match, the proposed templates with their breakdowns, per-line approval
 * (M-52), Push approved and Add all to Tender, each behind a confirmation (M-36). All edits are saved together as one new version. */
export function ReviewScreen({ run, output, readOnly, onSaved, pricing }: { run: RunSnapshot; output: MatchOutput; readOnly: boolean; onSaved?: () => void; pricing?: { runId: string; output: PricingOutput; readOnly: boolean } }) {
  const { t } = useTranslation()
  const [matchEdits, setMatchEdits] = useState<Record<string, Partial<MatchLine>>>({})
  const tpl = useTitleEdits(output.templates)
  const [priceEdits, setPriceEdits] = useState<Record<string, Partial<ItemPrice>>>({})
  const prices = useMemo(() => (pricing?.output.items ?? []).map((i) => ({ ...i, ...priceEdits[i.table + i.item] })), [pricing, priceEdits])
  const editPrice = (p: ItemPrice, patch: Partial<ItemPrice>) => setPriceEdits((e) => ({ ...e, [p.table + p.item]: { ...e[p.table + p.item], ...patch } }))
  const [onlyFlagged, setOnlyFlagged] = useState(false)
  const [shown, setShown] = useState(PAGE)
  const [target, setTarget] = useState<Target | null>(null)
  const [adding, setAdding] = useState(false)
  const [pushed, setPushed] = useState<PushResult | null>(null)
  const [added, setAdded] = useState<AddResult | null>(null)
  const [error, setError] = useState('')

  const lines = useMemo(() => output.lines.map((l) => ({ ...l, ...matchEdits[l.boq_item_no] })), [output.lines, matchEdits])
  const planDirty = Object.keys(matchEdits).length > 0 || tpl.dirty
  const dirty = planDirty || Object.keys(priceEdits).length > 0
  const visible = (onlyFlagged ? lines.filter(needsAttention) : lines).slice(0, shown)
  const total = onlyFlagged ? lines.filter(needsAttention).length : lines.length
  const editMatch = (no: string, patch: Partial<MatchLine>) => setMatchEdits((e) => ({ ...e, [no]: { ...e[no], ...patch } }))
  const approvedLines = lines.filter((l) => l.approved).length + tpl.merged.filter((l) => l.approved).length

  const save = useMutation({
    mutationFn: async () => {
      if (planDirty) await api.patch(`${V1}/runs/${run.id}/output`, { output: { ...output, lines, templates: tpl.merged } })
      if (pricing && Object.keys(priceEdits).length > 0) await api.patch(`${V1}/runs/${pricing.runId}/output`, { output: { ...pricing.output, items: prices } })
    },
    onSuccess: () => { setMatchEdits({}); tpl.clear(); setPriceEdits({}); setError(''); onSaved?.() },
    onError: (e) => setError(messageOf(e, t)),
  })
  const afterSave = async (go: () => void) => { // pushing or adding needs the saved state: save first, then open the confirmation (the server checks again there)
    if (dirty) { try { await save.mutateAsync() } catch { return } }
    go()
  }
  const approveClean = () => {
    lines.forEach((l) => { if (!needsAttention(l) && !l.needs_template && !l.approved) editMatch(l.boq_item_no, { approved: true }) })
    tpl.merged.forEach((l) => { if (!l.blocked && l.hints.length === 0 && l.decision === 'new' && !l.approved) tpl.edit(l.boq_item_no, { approved: true }) })
  }
  const choose = (l: MatchLine, template: string) => {
    if (!template) return editMatch(l.boq_item_no, { template: null, template_name: null, status: 'none', needs_template: true, approved: false })
    const c = l.candidates.find((x) => x.template === template)
    editMatch(l.boq_item_no, { template, template_name: c?.template_name ?? template, status: 'chosen', needs_template: false, approved: false })
  }

  return (
    <div className="flex flex-col gap-6">
      <Warnings items={output.warnings} />
      {output.style && <p role="status" className="text-sm text-muted-foreground">{t('review.style', { style: t(`review.styleName.${output.style}`) })}</p>}
      {output.material_gaps.length > 0 && (
        <p role="status" className="flex items-start gap-2 rounded-xl border border-gold/40 bg-gold-soft px-4 py-3 text-sm text-gold-text">
          <TriangleAlert className="mt-0.5 size-4 shrink-0" aria-hidden /><span dir="auto">{t('review.gaps', { items: output.material_gaps.join(', ') })}</span>
        </p>
      )}
      {tpl.merged.some((l) => l.consistency?.changes.length) && (
        <p role="status" className="text-sm text-muted-foreground">{t('review.consistencyCount', { count: tpl.merged.filter((l) => l.consistency?.changes.length).length })}</p>
      )}
      {tpl.merged.some((l) => l.decision === 'new') && (
        <p role="status" className="text-sm text-muted-foreground">{t('review.sentCount', { done: tpl.merged.filter((l) => pushStates(run.proposals)[l.boq_item_no]?.status === 'executed').length, total: tpl.merged.filter((l) => l.decision === 'new').length })}</p>
      )}
      {run.package && run.package.total > 0 && (
        <p role="status" className="text-sm text-muted-foreground">{t('review.package', { done: run.package.executed, total: run.package.total })}{run.package.failed > 0 ? ` · ${t('review.packageFailed', { count: run.package.failed })}` : ''}</p>
      )}
      {!readOnly && (
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="outline" className="h-11" onClick={approveClean}>{t('templates.selectAll')}</Button>
          <Button type="button" variant="outline" className="h-11" disabled={!dirty || save.isPending} onClick={() => save.mutate()}>{t('templates.save')}</Button>
          {pricing && <Button type="button" className="h-11 gap-2" disabled={save.isPending || tpl.merged.filter((l) => l.approved).length === 0} onClick={() => void afterSave(() => setTarget({ numbers: [], approved: true }))}><Upload className="size-4" aria-hidden />{t('templates.pushApproved', { count: tpl.merged.filter((l) => l.approved).length })}</Button>}
          <Button type="button" className="h-11 gap-2" disabled={save.isPending || approvedLines === 0} onClick={() => void afterSave(() => setAdding(true))}><ListPlus className="size-4" aria-hidden />{t('review.addAll')}</Button>
          {dirty && <span className="text-xs text-muted-foreground">{t('templates.saveAuto')}</span>}
        </div>
      )}
      {error && <ErrorNote message={error} />}

      {pricing && (
        <section aria-label={t('review.matches')} className="flex flex-col gap-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold">{t('review.matches')} ({total})</h3>
            <label className="flex min-h-9 items-center gap-2 text-sm"><Checkbox checked={onlyFlagged} onCheckedChange={(c) => { setOnlyFlagged(c === true); setShown(PAGE) }} />{t('review.onlyFlagged')}</label>
          </div>
          <ul className="flex flex-col gap-4">
            {visible.map((l) => {
              const tl = tpl.merged.find((x) => x.boq_item_no === l.boq_item_no)
              return (
                <LineCard key={l.boq_item_no} line={l} tpl={tl} prices={prices.filter((p) => p.lines.includes(l.boq_item_no))} readOnly={readOnly} locked={save.isPending} dirtyTpl={tpl.changedContent(l.boq_item_no)}
                  push={pushStates(run.proposals)[l.boq_item_no]} onMatch={(patch) => editMatch(l.boq_item_no, patch)} onChoose={(v) => choose(l, v)} onTpl={(patch) => tpl.edit(l.boq_item_no, patch)}
                  onPush={() => void afterSave(() => setTarget({ numbers: [l.boq_item_no], approved: false }))} onPrice={editPrice} />
              )
            })}
          </ul>
          {shown < total && <Button type="button" variant="outline" className="h-11 w-fit" onClick={() => setShown((n) => n + PAGE)}>{t('boq.showAll', { count: total })}</Button>}
        </section>
      )}

      {!pricing && <section aria-label={t('review.matches')} className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold">{t('review.matches')} ({total})</h3>
          <label className="flex min-h-9 items-center gap-2 text-sm"><Checkbox checked={onlyFlagged} onCheckedChange={(c) => { setOnlyFlagged(c === true); setShown(PAGE) }} />{t('review.onlyFlagged')}</label>
        </div>
        <div className="overflow-x-auto rounded-xl border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{t('templates.approve')}</TableHead><TableHead>{t('boq.no')}</TableHead><TableHead>{t('templates.source')}</TableHead>
                <TableHead>{t('boq.qty')}</TableHead><TableHead>{t('review.template')}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {visible.map((l) => (
                <TableRow key={l.boq_item_no} className={needsAttention(l) ? 'bg-gold-soft/40' : undefined}>
                  <TableCell><Checkbox aria-label={t('templates.approveLine', { no: l.boq_item_no })} checked={l.approved} disabled={readOnly || l.needs_template} onCheckedChange={(c) => editMatch(l.boq_item_no, { approved: c === true })} /></TableCell>
                  <TableCell dir="ltr" className="text-start font-medium whitespace-nowrap">{l.boq_item_no}</TableCell>
                  <TableCell className="min-w-56 max-w-sm whitespace-normal text-xs"><span dir="auto" className="line-clamp-3" title={l.description}>{l.description}</span></TableCell>
                  <TableCell dir="ltr" className="text-start whitespace-nowrap">{l.quantity ?? '—'} {l.unit ?? ''}</TableCell>
                  <TableCell className="min-w-64 max-w-md whitespace-normal">
                    {l.needs_template ? (
                      <span className="text-sm text-muted-foreground">{t('review.proposedBelow')}</span>
                    ) : (
                      <span className="block text-sm" dir="auto">{l.template_name}</span>
                    )}
                    <span className="mt-0.5 block text-xs text-muted-foreground">{t(`review.status.${l.status}`)}{l.reason ? ` · ${l.reason}` : ''}</span>
                    {l.problems.map((p, i) => <span key={i} className="block text-xs text-gold-text">{p}</span>)}
                    {!readOnly && l.candidates.length > 0 && (
                      <select aria-label={t('review.change', { no: l.boq_item_no })} className="mt-1 h-9 max-w-full rounded-lg border bg-background px-2 text-xs" value={l.template ?? ''} onChange={(e) => choose(l, e.target.value)}>
                        <option value="">{t('review.noTemplate')}</option>
                        {l.candidates.map((c) => <option key={c.template} value={c.template}>{c.template_name} ({Math.round(c.score * 100)}%)</option>)}
                      </select>
                    )}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
        {shown < total && <Button type="button" variant="outline" className="h-11 w-fit" onClick={() => setShown((n) => n + PAGE)}>{t('boq.showAll', { count: total })}</Button>}
      </section>}

      {!pricing && tpl.merged.length > 0 && (
        <section aria-label={t('review.proposed')} className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">{t('review.proposed')} ({tpl.merged.length})</h3>
          <TitleTable lines={tpl.merged} readOnly={readOnly} locked={save.isPending} changedContent={tpl.changedContent} onEdit={tpl.edit} onPush={(tg) => void afterSave(() => setTarget(tg))} pushes={pushStates(run.proposals)} />
        </section>
      )}
      {pushed && <PushOutcome result={pushed} />}
      {added && <AddOutcome result={added} />}
      {target && <PushDialog runId={run.id} target={target} onChanged={onSaved} onClose={() => setTarget(null)} onDone={(r) => { setPushed(r); setTarget(null); onSaved?.() }} />}
      {adding && <AddDialog runId={run.id} onClose={() => setAdding(false)} onDone={(r) => { setAdded(r); setAdding(false); onSaved?.() }} />}
    </div>
  )
}

function AddOutcome({ result }: { result: AddResult }) {
  const { t } = useTranslation()
  const missing = Object.keys(result.added.missing ?? {})
  return (
    <div role="status" className="flex flex-col gap-1 rounded-xl border px-4 py-3 text-sm">
      <p className="font-medium">{t('review.added', { count: result.added.added?.length ?? 0, tender: result.tender })}</p>
      {(result.added.skipped?.length ?? 0) > 0 && <p className="text-muted-foreground">{t('review.alreadyThere', { count: result.added.skipped?.length })}</p>}
      {missing.length > 0 && <p className="text-destructive">{t('review.missingTemplates', { items: missing.join(', ') })}</p>}
      {result.left_out.length > 0 && <p className="text-muted-foreground">{t('review.leftOut', { count: result.left_out.length })}</p>}
    </div>
  )
}

/** Add all to Tender (M-36): the Tender name, then exactly what will be added and what is left out; confirming is the approval. */
export function AddDialog({ runId, onClose, onDone }: { runId: string; onClose: () => void; onDone: (r: AddResult) => void }) {
  const { t } = useTranslation()
  const [tender, setTender] = useState('')
  const [error, setError] = useState('')
  const body = { tender: tender.trim(), approved: true }
  const preview = useMutation({ mutationFn: () => api.post<AddPlan>(`${V1}/runs/${runId}/tender/add/preview`, body), onError: (e) => setError(messageOf(e, t)), onSuccess: () => setError('') })
  const add = useMutation({ mutationFn: () => api.post<AddResult>(`${V1}/runs/${runId}/tender/add`, { ...body, confirmed: true }), onSuccess: onDone, onError: (e) => setError(messageOf(e, t)) })
  const p = preview.data
  return (
    <Dialog open onOpenChange={(o) => { if (!o) onClose() }}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t('review.addTitle')}</DialogTitle>
          <DialogDescription>{t('review.addText')}</DialogDescription>
        </DialogHeader>
        <div className="flex gap-2">
          <Input aria-label={t('review.tenderName')} dir="ltr" placeholder="TND-2026-00001" value={tender} onChange={(e) => { setTender(e.target.value); preview.reset() }} />
          <Button type="button" variant="outline" className="h-10" disabled={!tender.trim() || preview.isPending} onClick={() => preview.mutate()}>{t('review.preview')}</Button>
        </div>
        {error && <ErrorNote message={error} />}
        {p && (
          <div className="flex max-h-72 flex-col gap-3 overflow-y-auto text-sm">
            <ul aria-label={t('review.willAdd')} className="flex flex-col gap-1.5">
              {p.add.map((i) => <li key={i.key} className="rounded-lg border px-3 py-2"><span dir="ltr" className="font-medium">{i.key}</span> · <span dir="auto">{i.template}</span> <span dir="ltr" className="text-xs text-muted-foreground">× {i.quantity}</span></li>)}
            </ul>
            {p.left_out.length > 0 && (
              <ul aria-label={t('review.leftOutTitle')} className="flex flex-col gap-1.5 text-muted-foreground">
                {p.left_out.map((i) => <li key={i.key} className="rounded-lg border border-dashed px-3 py-2"><span dir="ltr">{i.key}</span> · {i.reason}</li>)}
              </ul>
            )}
          </div>
        )}
        <DialogFooter>
          <Button type="button" variant="outline" className="h-11" onClick={onClose}>{t('common.cancel')}</Button>
          <Button type="button" className="h-11" disabled={!p || p.add.length === 0 || add.isPending} onClick={() => add.mutate()}>{add.isPending ? t('common.wait') : t('review.confirmAdd', { count: p?.add.length ?? 0 })}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
