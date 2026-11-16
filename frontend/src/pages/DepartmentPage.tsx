import { ArrowRight, Bot, FileText, Lock } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link, useParams, useSearchParams } from 'react-router-dom'

import { ApiError } from '@/api/client'
import type { AgentCard } from '@/api/types'
import { ApprovalsList } from '@/pages/ApprovalsPage'
import { EmptyState, ErrorNote, LetterBadge, PageHeader } from '@/components/states'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { useDepartmentPage } from '@/hooks/queries'
import { pick } from '@/i18n'
import { cn } from '@/lib/utils'

export function AccessChip({ card }: { card: Pick<AgentCard, 'can_run' | 'can_approve'> }) {
  const { t } = useTranslation()
  const [text, tone] = card.can_approve
    ? [t('agents.canRunApprove'), 'bg-success-soft text-success']
    : card.can_run
      ? [t('agents.canRun'), 'bg-success-soft text-success']
      : [t('agents.noAccess'), 'bg-muted text-muted-foreground']
  return <span className={cn('rounded-full px-2.5 py-0.5 text-xs font-semibold', tone)}>{text}</span>
}

export function AgentCardView({ deptSlug, card }: { deptSlug: string; card: AgentCard }) {
  const { t, i18n } = useTranslation()
  const name = pick(card, 'name', i18n.language)
  const body = (
    <>
      <span className="flex size-11 items-center justify-center rounded-xl bg-accent text-primary"><FileText className="size-5" aria-hidden /></span>
      <div className="flex flex-1 flex-col gap-1.5">
        <span className="text-[17px] font-semibold">{name}</span>
        <span className="text-sm leading-relaxed text-muted-foreground">{pick(card, 'description', i18n.language)}</span>
      </div>
      <div className="flex items-center justify-between gap-2">
        <AccessChip card={card} />
        {card.can_run && <span className="flex items-center gap-1 text-sm font-semibold text-primary">{t('agents.open')}<ArrowRight className="size-4 rtl:-scale-x-100" aria-hidden /></span>}
      </div>
    </>
  )
  const base = 'flex flex-col gap-4 rounded-2xl border bg-card p-5'
  return card.can_run ? (
    <Link to={`/d/${deptSlug}/a/${card.slug}`} className={cn(base, 'shadow-xs transition-shadow hover:shadow-md focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none')}>{body}</Link>
  ) : (
    <div aria-disabled="true" className={cn(base, 'opacity-60')}>{body}</div>
  )
}

export default function DepartmentPage() {
  const { dept = '' } = useParams()
  const { t, i18n } = useTranslation()
  const [params, setParams] = useSearchParams()
  const { data, isLoading, error } = useDepartmentPage(dept)

  if (isLoading) return <p className="text-sm text-muted-foreground">{t('common.wait')}</p>
  if (error || !data) {
    const forbidden = error instanceof ApiError && (error.status === 403 || error.status === 404)
    return <ErrorNote message={forbidden ? t('departments.noAccess') : t('common.loadError')} />
  }
  const name = pick(data, 'name', i18n.language)
  const tab = params.get('tab') ?? 'agents'
  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center gap-4">
        <LetterBadge name={name} className="size-12 rounded-xl bg-accent text-xl" />
        <PageHeader title={name} subtitle={t('departments.subtitle')} />
      </div>
      <Tabs value={tab} onValueChange={(v) => setParams(v === 'agents' ? {} : { tab: v })}>
        <TabsList className="h-auto w-full justify-start gap-1 overflow-x-auto overflow-y-hidden rounded-none border-b bg-transparent p-0">
          {['agents', 'chat', 'runs', 'approvals'].map((k) => (
            <TabsTrigger key={k} value={k} className="min-h-11 flex-none rounded-none border-b-2 border-transparent px-4 data-[state=active]:border-gold data-[state=active]:bg-transparent data-[state=active]:font-semibold data-[state=active]:text-primary data-[state=active]:shadow-none">
              {t(`departments.tab.${k}`)}
            </TabsTrigger>
          ))}
        </TabsList>
        <TabsContent value="agents" className="pt-6">
          {data.agents.length === 0 ? (
            <EmptyState icon={Bot} title={t('departments.noAgentsTitle')} text={t('departments.noAgentsText')} />
          ) : (
            <div className="grid gap-5 sm:grid-cols-2 xl:grid-cols-3">
              {data.agents.map((a) => <AgentCardView key={a.slug} deptSlug={dept} card={a} />)}
            </div>
          )}
        </TabsContent>
        <TabsContent value="chat" className="pt-6">
          <EmptyState icon={Bot} title={t('departments.chatTitle')} text={data.chat_enabled ? t('departments.chatSoon') : t('departments.chatDisabled')} />
        </TabsContent>
        <TabsContent value="runs" className="pt-6"><EmptyState icon={Lock} title={t('departments.runsTitle')} text={t('departments.runsText')} /></TabsContent>
        <TabsContent value="approvals" className="pt-6"><ApprovalsList department={dept} /></TabsContent>
      </Tabs>
    </div>
  )
}
