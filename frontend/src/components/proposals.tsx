import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ExternalLink } from 'lucide-react'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { api, V1 } from '@/api/client'
import type { Proposal, RunProposal } from '@/api/types'
import { ErrorNote } from '@/components/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'

/** Approve or reject one pending proposal. Nothing reaches the ERP before Approve. `onDone` gets the decided proposal. */
export function ProposalActions({ id, onDone }: { id: string; onDone: (p: Proposal) => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [rejecting, setRejecting] = useState(false)
  const [note, setNote] = useState('')
  const after = (p: Proposal) => {
    onDone(p)
    void qc.invalidateQueries({ queryKey: ['proposals'] })
  }
  const approve = useMutation({ mutationFn: () => api.post<Proposal>(`${V1}/proposals/${id}/approve`), onSuccess: after })
  const reject = useMutation({ mutationFn: () => api.post<Proposal>(`${V1}/proposals/${id}/reject`, { note: note.trim() || null }), onSuccess: after })
  const busy = approve.isPending || reject.isPending
  const error = (approve.error ?? reject.error) as Error | null
  return (
    <div className="flex flex-col gap-2">
      {error && <ErrorNote message={error.message} />}
      {rejecting ? (
        <div className="flex flex-col gap-2">
          <Textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder={t('approvals.rejectNote')} maxLength={1000} rows={2} dir="auto" />
          <div className="flex gap-2">
            <Button variant="destructive" disabled={busy} onClick={() => reject.mutate()} className="min-h-11">{t('approvals.confirmReject')}</Button>
            <Button variant="outline" disabled={busy} onClick={() => setRejecting(false)} className="min-h-11">{t('approvals.cancel')}</Button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap gap-2">
          <Button disabled={busy} onClick={() => approve.mutate()} className="min-h-11">{approve.isPending ? t('approvals.executing') : t('approvals.approve')}</Button>
          <Button variant="outline" disabled={busy} onClick={() => setRejecting(true)} className="min-h-11">{t('approvals.reject')}</Button>
        </div>
      )}
    </div>
  )
}

/** A proposed ERP draft: its fields, its status, and (while pending) the approve and reject buttons. */
export function ProposalCard({ p, meta }: { p: RunProposal; meta?: ReactNodeLike }) {
  const { t } = useTranslation()
  const [decided, setDecided] = useState<Proposal | null>(null)
  const cur: RunProposal & Partial<Proposal> = decided ?? p
  return (
    <li className="flex flex-col gap-2 rounded-xl border bg-muted/30 px-4 py-3">
      <div className="flex items-center justify-between gap-3">
        <span className="text-sm font-semibold">{t('run.draftOf', { doctype: cur.preview?.title ?? cur.doctype })}</span>
        <Badge variant="secondary">{t(`run.proposal.${cur.status}`, { defaultValue: cur.status })}</Badge>
      </div>
      {meta}
      <dl className="flex flex-col gap-1 text-sm">
        {(cur.preview?.fields ?? []).map((f) => (
          <div key={f.label} className="flex flex-col gap-0.5 sm:flex-row sm:gap-3">
            <dt className="shrink-0 text-muted-foreground sm:w-28">{f.label}</dt>
            <dd dir="auto">{f.value}</dd>
          </div>
        ))}
      </dl>
      {cur.status === 'executed' && cur.result_name && (
        <p className="flex flex-wrap items-center gap-2 text-sm text-success">
          {t('approvals.approvedNote')} <span dir="ltr" className="font-medium">{cur.result_name}</span>
          {cur.erp_link && (
            <a href={cur.erp_link} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-primary underline-offset-4 hover:underline">
              {t('approvals.openInErp')} <ExternalLink className="size-3.5" aria-hidden />
            </a>
          )}
        </p>
      )}
      {cur.status === 'failed' && cur.erp_error && <ErrorNote message={cur.erp_error} />}
      {cur.status === 'pending' && <ProposalActions id={p.id} onDone={setDecided} />}
    </li>
  )
}

type ReactNodeLike = React.ReactNode
