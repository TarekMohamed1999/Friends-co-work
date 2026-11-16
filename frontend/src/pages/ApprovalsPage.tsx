import { Inbox } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import { ProposalCard } from '@/components/proposals'
import { EmptyState, ErrorNote, PageHeader } from '@/components/states'
import { Skeleton } from '@/components/ui/skeleton'
import { useProposals } from '@/hooks/queries'

/** Every draft the user's agents proposed: waiting ones first, then the recently handled. */
export function ApprovalsList({ department }: { department?: string }) {
  const { t, i18n } = useTranslation()
  const { data, isLoading, error } = useProposals()
  if (isLoading) return <Skeleton className="h-32 w-full rounded-xl" />
  if (error) return <ErrorNote message={(error as Error).message} />
  const all = (data ?? []).filter((p) => !department || p.agent?.startsWith(`${department}.`))
  const pending = all.filter((p) => p.status === 'pending')
  const handled = all.filter((p) => p.status !== 'pending').slice(0, 20)
  if (all.length === 0) return <EmptyState icon={Inbox} title={t('approvals.noneTitle')} text={t('approvals.noneText')} />
  const meta = (p: (typeof all)[number]) => (
    <p className="flex flex-wrap gap-x-3 text-xs text-muted-foreground">
      {p.agent && <span>{t('approvals.by', { agent: p.agent })}</span>}
      {p.status === 'pending' && <span>{t('approvals.expires', { date: new Date(p.expires_at).toLocaleDateString(i18n.language) })}</span>}
      <Link to={`/d/${(p.agent ?? '').split('.')[0]}/a/${p.agent}?run=${p.run_id}`} className="text-primary underline-offset-4 hover:underline">{t('approvals.openRun')}</Link>
    </p>
  )
  return (
    <div className="flex flex-col gap-8">
      {pending.length > 0 && (
        <section className="flex flex-col gap-3">
          <h2 className="text-base font-semibold">{t('approvals.pendingTitle')}</h2>
          <ul className="flex flex-col gap-3">{pending.map((p) => <ProposalCard key={p.id} p={p} meta={meta(p)} />)}</ul>
        </section>
      )}
      {handled.length > 0 && (
        <section className="flex flex-col gap-3">
          <h2 className="text-base font-semibold">{t('approvals.handledTitle')}</h2>
          <ul className="flex flex-col gap-3">{handled.map((p) => <ProposalCard key={p.id} p={p} meta={meta(p)} />)}</ul>
        </section>
      )}
    </div>
  )
}

export default function ApprovalsPage() {
  const { t } = useTranslation()
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title={t('approvals.approvalsTitle')} subtitle={t('approvals.approvalsSubtitle')} />
      <ApprovalsList />
    </div>
  )
}
