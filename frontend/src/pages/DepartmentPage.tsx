import { ArrowRight, Bot, FileText, History } from 'lucide-react'
import { useTranslation } from 'react-i18next'
import { Link, useParams, useSearchParams } from 'react-router-dom'

import { ApiError } from '@/api/client'
import type { AgentCard } from '@/api/types'
import { ChatPanel } from '@/components/chat-panel'
import { InventoryPanel } from '@/components/inventory-panel'
import { ApprovalsList } from '@/pages/ApprovalsPage'
import { EmptyState, ErrorNote, LetterBadge, PageHeader } from '@/components/states'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Badge } from '@/components/ui/badge'
import { useDepartmentPage, useDepartmentRuns } from '@/hooks/queries'
import { pick } from '@/i18n'
import { useSession } from '@/session/SessionContext'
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

const FEATURED = new Set(['tender.boq_to_tender'])

export function AgentCardView({ deptSlug, card }: { deptSlug: string; card: AgentCard }) {
  const { t, i18n } = useTranslation()
  const name = pick(card, 'name', i18n.language)
  const body = (
    <>
      <span className="flex size-11 items-center justify-center rounded-xl bg-accent text-primary"><FileText className="size-5" aria-hidden /></span>
      <div className="flex flex-1 flex-col gap-1.5">
        <span className="flex flex-wrap items-center gap-2 text-[17px] font-semibold">{name}{FEATURED.has(card.slug) && <Badge>{t('agents.startHere')}</Badge>}</span>
        <span className="text-sm leading-relaxed text-muted-foreground">{pick(card, 'description', i18n.language)}</span>
      </div>
      <div className="flex items-center justify-between gap-2">
        <AccessChip card={card} />
        {card.can_run && <span className="flex items-center gap-1 text-sm font-semibold text-primary">{t('agents.open')}<ArrowRight className="size-4 rtl:-scale-x-100" aria-hidden /></span>}
      </div>
    </>
  )
  const featured = FEATURED.has(card.slug)
  const base = cn('flex flex-col gap-4 rounded-2xl border bg-card p-5', featured && 'border-gold/60 bg-gold-soft/30 sm:col-span-2 xl:col-span-3')
  return card.can_run ? (
    <Link to={`/d/${deptSlug}/a/${card.slug}`} className={cn(base, 'shadow-xs transition-shadow hover:shadow-md focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none')}>{body}</Link>
  ) : (
    <div aria-disabled="true" className={cn(base, 'opacity-60')}>{body}</div>
  )
}

/** The department's recent runs, newest first; each opens its agent page on that run. */
export function RunsList({ dept }: { dept: string }) {
  const { t, i18n } = useTranslation()
  const { data, isLoading, error } = useDepartmentRuns(dept)
  if (isLoading) return <p className="text-sm text-muted-foreground">{t('common.wait')}</p>
  if (error) return <ErrorNote message={t('common.loadError')} />
  if (!data || data.length === 0) return <EmptyState icon={History} title={t('departments.runsTitle')} text={t('departments.runsText')} />
  return (
    <ul className="flex flex-col gap-3">
      {data.map((r) => (
        <li key={r.id}>
          <Link to={`/d/${dept}/a/${r.agent}?run=${r.id}`} className="flex flex-col gap-1.5 rounded-xl border bg-card p-4 shadow-xs transition-shadow hover:shadow-md focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
            <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="font-semibold">{pick({ name_en: r.agent_name_en, name_ar: r.agent_name_ar }, 'name', i18n.language)}</span>
              <Badge variant={r.status === 'failed' || r.status === 'blocked' ? 'destructive' : 'secondary'}>{t(`run.status.${r.status}`, { defaultValue: r.status })}</Badge>
              <span className="ms-auto text-xs text-muted-foreground">{new Date(r.created_at).toLocaleString(i18n.language)}</span>
            </span>
            {r.summary && <span className="line-clamp-2 text-sm text-muted-foreground">{r.summary}</span>}
          </Link>
        </li>
      ))}
    </ul>
  )
}

export default function DepartmentPage() {
  const { dept = '' } = useParams()
  const { t, i18n } = useTranslation()
  const [params, setParams] = useSearchParams()
  const { data, isLoading, error } = useDepartmentPage(dept)
  const { me } = useSession()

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
          {['agents', 'chat', 'runs', 'inventory', 'approvals'].map((k) => (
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
              {[...data.agents].sort((a, b) => Number(FEATURED.has(b.slug)) - Number(FEATURED.has(a.slug))).map((a) => <AgentCardView key={a.slug} deptSlug={dept} card={a} />)}
            </div>
          )}
        </TabsContent>
        <TabsContent value="chat" className="pt-6">
          <ChatPanel dept={dept} enabled={data.chat_enabled} ready={data.chat_ready ?? false} />
        </TabsContent>
        <TabsContent value="runs" className="pt-6"><RunsList dept={dept} /></TabsContent>
        <TabsContent value="inventory" className="pt-6"><InventoryPanel dept={dept} isAdmin={!!me?.is_admin} userName={me?.full_name} /></TabsContent>
        <TabsContent value="approvals" className="pt-6"><ApprovalsList department={dept} /></TabsContent>
      </Tabs>
    </div>
  )
}
