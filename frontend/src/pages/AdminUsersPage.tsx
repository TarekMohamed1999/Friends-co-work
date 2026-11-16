import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'
import { toast } from 'sonner'

import { api, V1 } from '@/api/client'
import { ErrorNote, PageHeader } from '@/components/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useAdminUsers } from '@/hooks/queries'
import { messageOf } from '@/lib/errors'

function AddUserDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [name, setName] = useState('')
  const [admin, setAdmin] = useState(false)
  const [error, setError] = useState('')
  const create = useMutation({
    mutationFn: () => api.post(`${V1}/admin/users`, { erp_user: name.trim(), is_admin: admin }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['admin', 'users'] })
      toast.success(t('admin.userAdded'))
      setName(''); setAdmin(false); setError('')
      onOpenChange(false)
    },
    onError: (e) => setError(messageOf(e, t)),
  })
  function submit(e: FormEvent) { e.preventDefault(); create.mutate() }
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <form onSubmit={submit} className="flex flex-col gap-4">
          <DialogHeader className="text-start">
            <DialogTitle>{t('admin.addUser')}</DialogTitle>
            <DialogDescription>{t('admin.addUserHelp')}</DialogDescription>
          </DialogHeader>
          {error && <ErrorNote message={error} />}
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="erp_user">{t('admin.erpUser')}</Label>
            <Input id="erp_user" value={name} onChange={(e) => setName(e.target.value)} dir="ltr" className="h-11" required />
          </div>
          <label className="flex min-h-9 items-center gap-2.5 text-sm"><Checkbox checked={admin} onCheckedChange={(v) => setAdmin(v === true)} />{t('admin.makeAdmin')}</label>
          <DialogFooter><Button type="submit" disabled={!name.trim() || create.isPending} className="min-h-11">{t('admin.addUser')}</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

export default function AdminUsersPage() {
  const { t, i18n } = useTranslation()
  const { data: users = [], isLoading, error } = useAdminUsers()
  const [open, setOpen] = useState(false)
  const fmt = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(i18n.language === 'ar' ? 'ar-EG' : 'en-GB') : '—')
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title={t('admin.usersTitle')} subtitle={t('admin.usersSubtitle')} actions={<Button className="min-h-11" onClick={() => setOpen(true)}>{t('admin.addUser')}</Button>} />
      {error ? <ErrorNote message={messageOf(error, t)} /> : null}
      <div className="overflow-x-auto rounded-2xl border bg-card">
        <Table className="min-w-[640px]">
          <TableHeader>
            <TableRow>
              <TableHead className="px-4">{t('admin.user')}</TableHead>
              <TableHead>{t('admin.role')}</TableHead>
              <TableHead>{t('admin.departments')}</TableHead>
              <TableHead>{t('admin.lastLogin')}</TableHead>
              <TableHead>{t('admin.status')}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {isLoading && <TableRow><TableCell colSpan={5} className="px-4 py-6 text-muted-foreground">{t('common.wait')}</TableCell></TableRow>}
            {users.map((u) => (
              <TableRow key={u.id} className="h-14">
                <TableCell className="px-4">
                  <Link to={`/admin/users/${u.id}`} className="font-semibold text-primary hover:underline" dir="ltr">{u.erp_user}</Link>
                  {u.full_name && u.full_name !== u.erp_user && <p className="text-xs text-muted-foreground">{u.full_name}</p>}
                </TableCell>
                <TableCell>{u.is_admin ? t('admin.roleAdmin') : t('admin.roleOperator')}</TableCell>
                <TableCell>{u.is_admin ? t('admin.allDepartments') : (u.department_count ?? 0)}</TableCell>
                <TableCell>{fmt(u.last_login_at)}</TableCell>
                <TableCell><Badge variant={u.is_active ? 'secondary' : 'outline'} className={u.is_active ? 'bg-success-soft text-success' : ''}>{u.is_active ? t('admin.active') : t('admin.disabled')}</Badge></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <AddUserDialog open={open} onOpenChange={setOpen} />
    </div>
  )
}
