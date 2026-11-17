import { Bot, CircleAlert, CircleCheck, CircleHelp } from 'lucide-react'
import { useTranslation } from 'react-i18next'

import { isTitleOutput, type BoqOutput, type Fact, type RunOutput, type RunSnapshot, type TitleOutput } from '@/api/types'
import { BoqResult } from '@/components/boq'
import { RunFeedback } from '@/components/RunFeedback'
import { TitleResult } from '@/components/templates'
import { ProposalCard } from '@/components/proposals'
import { EmptyState, ErrorNote } from '@/components/states'
import { cn } from '@/lib/utils'

/** A value with where it came from: source, exact quote, whether the quote was found in the file, and confidence. */
export function EvidenceValue({ fact }: { fact: Fact }) {
  const { t } = useTranslation()
  const v = fact.evidence_verified
  const where = fact.evidence.cell ? `${fact.evidence.source} · ${fact.evidence.cell}` : fact.evidence.page ? `${fact.evidence.source} · ${t('run.page', { n: fact.evidence.page })}` : fact.evidence.source
  return (
    <li className="flex flex-col gap-1.5 rounded-xl border px-4 py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <span className="text-sm text-muted-foreground">{fact.label}</span>
        <span className="text-base font-semibold" dir="auto">{fact.value}</span>
      </div>
      <blockquote className="border-s-2 border-gold ps-3 text-sm leading-relaxed text-foreground/80" dir="auto">“{fact.evidence.quote}”</blockquote>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
        <span dir="auto">{where}</span>
        <span className={cn('inline-flex items-center gap-1 font-medium', v === true ? 'text-success' : v === false ? 'text-destructive' : '')}>
          {v === true ? <CircleCheck className="size-3.5" aria-hidden /> : v === false ? <CircleAlert className="size-3.5" aria-hidden /> : <CircleHelp className="size-3.5" aria-hidden />}
          {v === true ? t('run.verified') : v === false ? t('run.notVerified') : t('run.unchecked')}
        </span>
        <span>{t('run.confidence', { pct: Math.round(fact.confidence * 100) })}</span>
      </div>
    </li>
  )
}

/** The review panel: the answer with evidence, what was not found, and the drafts waiting for approval. */
export function RunResult({ run, output, readOnly = false, onChanged }: { run: RunSnapshot | null; output?: RunOutput | null; readOnly?: boolean; onChanged?: () => void }) {
  const { t } = useTranslation()
  if (!run) return <EmptyState icon={Bot} title={t('agent.reviewEmptyTitle')} text={t('agent.reviewEmptyText')} className="py-10" />
  if (run.error && run.status !== 'cancelled') return <ErrorNote message={run.error.message} />
  if (run.status === 'cancelled') return <p className="text-sm text-muted-foreground">{t('run.cancelled')}</p>
  const out = output ?? run.output
  if (!out) return <p className="text-sm text-muted-foreground">{t('run.working')}</p>
  const { answer, facts = [], not_found = [] } = out
  return (
    <div className="flex flex-col gap-5">
      <p className="text-base leading-relaxed" dir="auto">{answer}</p>
      {isTitleOutput(out) ? <TitleResult runId={run.id} output={out as TitleOutput} readOnly={readOnly || run.status === 'queued' || run.status === 'running'} onSaved={onChanged} />
        : out.lines ? <BoqResult output={out as unknown as BoqOutput} /> : null}
      {facts.length > 0 && (
        <div className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">{t('run.facts')}</h3>
          <ul className="flex flex-col gap-2">{facts.map((f, i) => <EvidenceValue key={i} fact={f} />)}</ul>
        </div>
      )}
      {not_found.length > 0 && (
        <div className="flex flex-col gap-1.5">
          <h3 className="text-sm font-semibold">{t('run.notFound')}</h3>
          <ul className="list-disc ps-5 text-sm text-muted-foreground">{not_found.map((n, i) => <li key={i} dir="auto">{n}</li>)}</ul>
        </div>
      )}
      {run.proposals.length > 0 && (
        <div className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">{t('run.proposals')}</h3>
          <ul className="flex flex-col gap-2">{run.proposals.map((p) => <ProposalCard key={p.id} p={p} />)}</ul>
          <p className="text-xs text-muted-foreground">{t('run.proposalsNote')}</p>
        </div>
      )}
      <RunFeedback runId={run.id} />
    </div>
  )
}
