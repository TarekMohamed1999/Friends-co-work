import { Activity, Bot, Building2, ChartColumn, ScrollText, ChevronsUpDown, History, Home, Inbox, LogOut, Menu, PlugZap, UserRound, Users } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { useTranslation } from 'react-i18next'
import { NavLink, Outlet, useNavigate } from 'react-router-dom'

import { Button } from '@/components/ui/button'
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger } from '@/components/ui/dropdown-menu'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { useDepartments, useProposals } from '@/hooks/queries'
import { pick } from '@/i18n'
import { cn } from '@/lib/utils'
import { useSession } from '@/session/SessionContext'
import { BudgetBanner } from './BudgetBanner'
import { HealthBanner } from './HealthBanner'
import { LanguageSwitch } from './LanguageSwitch'
import { Logo, LogoMark } from './Logo'
import { LetterBadge } from './states'

function NavItem({ to, icon: Icon, children, end, onNavigate, count }: { to: string; icon?: typeof Home; children: ReactNode; end?: boolean; onNavigate?: () => void; count?: number }) {
  return (
    <NavLink
      to={to}
      end={end}
      onClick={onNavigate}
      className={({ isActive }) =>
        cn(
          'flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm transition-colors hover:bg-muted',
          isActive ? 'bg-accent font-semibold text-accent-foreground' : 'text-foreground/80',
        )
      }
    >
      {Icon && <Icon className="size-4 shrink-0" aria-hidden />}
      {children}
      {!!count && <span className="ms-auto rounded-full bg-gold px-2 py-0.5 text-xs font-semibold text-white" aria-label={String(count)}>{count}</span>}
    </NavLink>
  )
}

function Heading({ children }: { children: ReactNode }) {
  return <div className="px-3 pb-1 text-xs font-semibold tracking-wide text-muted-foreground uppercase">{children}</div>
}

function NavContent({ onNavigate }: { onNavigate?: () => void }) {
  const { t, i18n } = useTranslation()
  const { me } = useSession()
  const { data: departments = [] } = useDepartments()
  const pending = useProposals('pending').data?.length ?? 0
  return (
    <nav aria-label={t('nav.main')} className="flex flex-col gap-6">
      <div className="flex flex-col gap-0.5">
        <NavItem to="/" end icon={Home} onNavigate={onNavigate}>{t('nav.home')}</NavItem>
        <NavItem to="/approvals" icon={Inbox} onNavigate={onNavigate} count={pending}>{t('nav.approvals')}</NavItem>
        <NavItem to="/runs" icon={History} onNavigate={onNavigate}>{t('nav.runs')}</NavItem>
      </div>
      {departments.length > 0 && (
        <div className="flex flex-col gap-0.5">
          <Heading>{t('nav.departments')}</Heading>
          {departments.map((d) => {
            const name = pick(d, 'name', i18n.language)
            return (
              <NavItem key={d.slug} to={`/d/${d.slug}`} onNavigate={onNavigate}>
                <LetterBadge name={name} />
                <span className="truncate">{name}</span>
              </NavItem>
            )
          })}
        </div>
      )}
      {me?.is_admin && (
        <div className="flex flex-col gap-0.5">
          <Heading>{t('nav.admin')}</Heading>
          <NavItem to="/admin/users" icon={Users} onNavigate={onNavigate}>{t('nav.adminUsers')}</NavItem>
          <NavItem to="/admin/departments" icon={Building2} onNavigate={onNavigate}>{t('nav.adminDepartments')}</NavItem>
          <NavItem to="/admin/agents" icon={Bot} onNavigate={onNavigate}>{t('nav.adminAgents')}</NavItem>
          <NavItem to="/admin/usage" icon={ChartColumn} onNavigate={onNavigate}>{t('nav.adminUsage')}</NavItem>
          <NavItem to="/admin/audit" icon={ScrollText} onNavigate={onNavigate}>{t('nav.adminAudit')}</NavItem>
          <NavItem to="/admin/health" icon={Activity} onNavigate={onNavigate}>{t('nav.adminHealth')}</NavItem>
          <NavItem to="/admin/connections" icon={PlugZap} onNavigate={onNavigate}>{t('nav.adminConnections')}</NavItem>
        </div>
      )}
    </nav>
  )
}

function UserMenu() {
  const { t } = useTranslation()
  const { me, logout } = useSession()
  const navigate = useNavigate()
  if (!me) return null
  const initials = me.full_name.split(/\s+/).map((p) => p.charAt(0)).slice(0, 2).join('').toUpperCase()
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button type="button" className="flex min-h-12 w-full items-center gap-3 rounded-lg p-2 text-start hover:bg-muted">
          <span className="flex size-9 shrink-0 items-center justify-center rounded-full bg-primary text-sm font-semibold text-primary-foreground">{initials}</span>
          <span className="min-w-0 flex-1">
            <span className="block truncate text-sm font-semibold">{me.full_name}</span>
            <span className="block truncate text-xs text-muted-foreground">{me.erp_user}</span>
          </span>
          <ChevronsUpDown className="size-4 text-muted-foreground" aria-hidden />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-64">
        <DropdownMenuLabel className="font-normal"><LanguageSwitch /></DropdownMenuLabel>
        <DropdownMenuSeparator />
        <DropdownMenuItem onSelect={() => navigate('/profile')}><UserRound /> {t('nav.profile')}</DropdownMenuItem>
        <DropdownMenuItem onSelect={() => void logout()}><LogOut /> {t('auth.signOut')}</DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

export function AppShell() {
  const { t, i18n } = useTranslation()
  const [open, setOpen] = useState(false)
  const rtl = i18n.language === 'ar'
  return (
    <div className="flex min-h-screen">
      {/* Desktop sidebar: on the start side (left in English, right in Arabic) */}
      <aside className="sticky top-0 hidden h-screen w-64 shrink-0 flex-col gap-4 overflow-hidden border-e bg-card p-4 md:flex">
        <div className="flex flex-col gap-1 px-2 pt-1">
          <Logo />
          <span className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">{t('app.name')}</span>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto pe-1"><NavContent /></div>
        <div className="border-t pt-3"><UserMenu /></div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Phone top bar */}
        <header className="sticky top-0 z-30 flex items-center justify-between border-b bg-card px-4 py-2.5 md:hidden">
          <div className="flex items-center gap-2.5">
            <LogoMark />
            <span className="text-sm font-semibold">{t('app.name')}</span>
          </div>
          <Button variant="outline" size="icon" aria-label={t('nav.menu')} onClick={() => setOpen(true)} className="size-11 rounded-xl">
            <Menu aria-hidden />
          </Button>
        </header>
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6 pb-24 sm:px-8 sm:py-10 md:pb-10">
          <HealthBanner />
          <BudgetBanner />
          <Outlet />
        </main>
        {/* Phone bottom tabs */}
        <nav aria-label={t('nav.quick')} className="fixed inset-x-0 bottom-0 z-30 flex border-t bg-card px-2 py-1.5 md:hidden">
          {[
            { to: '/', label: t('nav.home'), icon: Home, end: true },
            { to: '/approvals', label: t('nav.approvals'), icon: Inbox },
            { to: '/runs', label: t('nav.runs'), icon: History },
            { to: '/profile', label: t('nav.profile'), icon: UserRound },
          ].map((i) => (
            <NavLink
              key={i.to}
              to={i.to}
              end={i.end}
              className={({ isActive }) =>
                cn('flex min-h-14 flex-1 flex-col items-center justify-center gap-0.5 rounded-lg text-xs', isActive ? 'font-semibold text-primary' : 'text-muted-foreground')
              }
            >
              <i.icon className="size-5" aria-hidden />
              {i.label}
            </NavLink>
          ))}
        </nav>
      </div>

      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent side={rtl ? 'right' : 'left'} className="w-72 gap-4 overflow-y-auto p-4">
          <SheetHeader className="p-0 text-start">
            <SheetTitle className="sr-only">{t('nav.menu')}</SheetTitle>
            <SheetDescription className="sr-only">{t('nav.main')}</SheetDescription>
            <Logo />
          </SheetHeader>
          <NavContent onNavigate={() => setOpen(false)} />
          <div className="mt-auto border-t pt-3"><UserMenu /></div>
        </SheetContent>
      </Sheet>
    </div>
  )
}
