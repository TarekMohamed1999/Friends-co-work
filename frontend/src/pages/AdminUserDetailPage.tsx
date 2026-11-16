import { useMutation, useQueryClient } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams } from 'react-router-dom'
import { toast } from 'sonner'

import { api, V1 } from '@/api/client'
import type { AdminUserDetail, Grant } from '@/api/types'
import { ErrorNote, PageHeader } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useAdminAgents, useAdminDepartments, useAdminUser } from '@/hooks/queries'
import { pick } from '@/i18n'
import { messageOf } from '@/lib/errors'
import { useSession } from '@/session/SessionContext'

function Section({ title, hint, children }: { title: string; hint?: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-4 rounded-2xl border bg-card p-5 sm:p-6">
      <div><h2 className="text-base font-semibold">{title}</h2>{hint && <p className="mt-1 text-sm text-muted-foreground">{hint}</p>}</div>
      {children}
    </section>
  )
}

export default function AdminUserDetailPage() {
  const { id = '' } = useParams()
  const { t, i18n } = useTranslation()
  const qc = useQueryClient()
  const { me } = useSession()
  const { data: user, error } = useAdminUser(id)
  const { data: departments = [] } = useAdminDepartments()
  const { data: agents = [] } = useAdminAgents()
  const [depts, setDepts] = useState<string[]>([])
  const [grants, setGrants] = useState<Record<string, Grant>>({})
  const [isActive, setActive] = useState(true)
  const [isAdmin, setAdmin] = useState(false)
  const [budget, setBudget] = useState('')
  const [formError, setFormError] = useState('')

  useEffect(() => {
    if (!user) return
    setDepts(user.departments)
    setGrants(Object.fromEntries(user.grants.map((g) => [g.agent, g])))
    setActive(user.is_active)
    setAdmin(user.is_admin)
    setBudget(user.monthly_budget_usd != null ? String(user.monthly_budget_usd) : '')
  }, [user])

  const done = (key: string) => {
    void qc.invalidateQueries({ queryKey: ['admin'] })
    toast.success(t(key))
    setFormError('')
  }
  const saveAccount = useMutation({
    mutationFn: () => api.patch<AdminUserDetail>(`${V1}/admin/users/${id}`, {
      is_active: isActive, is_admin: isAdmin, ...(budget.trim() === '' ? { clear_budget: true } : { monthly_budget_usd: Number(budget) }),
    }),
    onSuccess: () => done('admin.saved'),
    onError: (e) => setFormError(messageOf(e, t)),
  })
  const saveAccess = useMutation({
    mutationFn: () => api.put(`${V1}/admin/users/${id}/access`, {
      departments: depts,
      grants: Object.values(grants).filter((g) => g.can_run || g.can_approve),
    }),
    onSuccess: () => done('admin.saved'),
    onError: (e) => setFormError(messageOf(e, t)),
  })

  if (error) return <ErrorNote message={messageOf(error, t)} />
  if (!user) return <p className="text-sm text-muted-foreground">{t('common.wait')}</p>
  const self = me?.id === user.id
  const lang = i18n.language

  function setGrant(agent: string, patch: Partial<Grant>) {
    setGrants((cur) => {
      const g: Grant = { ...(cur[agent] ?? { agent, can_run: false, can_approve: false }), ...patch }
      if (g.can_approve) g.can_run = true // approve implies run
      return { ...cur, [agent]: g }
    })
  }
  function toggleDept(slug: string, on: boolean) {
    setDepts((cur) => (on ? [...cur, slug] : cur.filter((s) => s !== slug)))
    if (!on) setGrants((cur) => Object.fromEntries(Object.entries(cur).filter(([a]) => !a.startsWith(`${slug}.`))))
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        back={<Link to="/admin/users" className="inline-flex min-h-11 w-fit items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"><ArrowLeft className="size-4 rtl:-scale-x-100" aria-hidden />{t('admin.backToUsers')}</Link>}
        title={<span dir="ltr">{user.erp_user}</span>}
        subtitle={user.full_name !== user.erp_user ? user.full_name : undefined}
      />
      {formError && <ErrorNote message={formError} />}
      <Section title={t('admin.account')}>
        <label className="flex min-h-9 items-center gap-2.5 text-sm"><Checkbox checked={isActive} disabled={self} onCheckedChange={(v) => setActive(v === true)} />{t('admin.accountActive')}</label>
        <label className="flex min-h-9 items-center gap-2.5 text-sm"><Checkbox checked={isAdmin} disabled={self} onCheckedChange={(v) => setAdmin(v === true)} />{t('admin.makeAdmin')}</label>
        {self && <p className="text-xs text-muted-foreground">{t('admin.selfNote')}</p>}
        <div className="flex max-w-xs flex-col gap-1.5">
          <Label htmlFor="budget">{t('admin.budget')}</Label>
          <Input id="budget" inputMode="decimal" value={budget} onChange={(e) => setBudget(e.target.value)} placeholder={t('admin.budgetNone')} dir="ltr" className="h-11" />
        </div>
        <Button className="min-h-11 w-fit" onClick={() => saveAccount.mutate()} disabled={saveAccount.isPending}>{t('admin.save')}</Button>
      </Section>
      <Section title={t('admin.accessTitle')} hint={t('admin.accessHint')}>
        <fieldset className="grid gap-x-6 gap-y-1 sm:grid-cols-2 lg:grid-cols-3">
          <legend className="sr-only">{t('admin.departments')}</legend>
          {departments.map((d) => (
            <label key={d.slug} className="flex min-h-10 items-center gap-2.5 text-sm">
              <Checkbox checked={depts.includes(d.slug)} onCheckedChange={(v) => toggleDept(d.slug, v === true)} />{pick(d, 'name', lang)}
            </label>
          ))}
        </fieldset>
        <div className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">{t('admin.agents')}</h3>
          {agents.filter((a) => depts.includes(a.department)).length === 0 && <p className="text-sm text-muted-foreground">{t('admin.noAgentsForDepartments')}</p>}
          {agents.filter((a) => depts.includes(a.department)).map((a) => {
            const g = grants[a.slug]
            return (
              <div key={a.slug} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3">
                <span className="text-sm font-medium">{pick(a, 'name', lang)}{!a.is_enabled && <span className="ms-2 text-xs text-muted-foreground">({t('admin.agentOff')})</span>}</span>
                <div className="flex gap-5">
                  <label className="flex min-h-9 items-center gap-2 text-sm"><Checkbox checked={!!g?.can_run} onCheckedChange={(v) => setGrant(a.slug, { can_run: v === true, ...(v !== true ? { can_approve: false } : {}) })} />{t('admin.canRun')}</label>
                  <label className="flex min-h-9 items-center gap-2 text-sm"><Checkbox checked={!!g?.can_approve} onCheckedChange={(v) => setGrant(a.slug, { can_approve: v === true })} />{t('admin.canApprove')}</label>
                </div>
              </div>
            )
          })}
          <p className="text-xs text-muted-foreground">{t('admin.approveNote')}</p>
        </div>
        <Button className="min-h-11 w-fit" onClick={() => saveAccess.mutate()} disabled={saveAccess.isPending}>{t('admin.saveAccess')}</Button>
      </Section>
    </div>
  )
}
