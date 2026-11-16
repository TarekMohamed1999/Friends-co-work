import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { api, V1 } from '@/api/client'
import type { AdminDepartment } from '@/api/types'
import { ErrorNote, PageHeader } from '@/components/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useAdminDepartments } from '@/hooks/queries'
import { messageOf } from '@/lib/errors'

interface Form { slug: string; name_en: string; name_ar: string; sort_order: string; is_active: boolean }
const EMPTY: Form = { slug: '', name_en: '', name_ar: '', sort_order: '1000', is_active: true }

function DepartmentDialog({ editing, onClose }: { editing: AdminDepartment | 'new' | null; onClose: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const isNew = editing === 'new'
  const [form, setForm] = useState<Form>(EMPTY)
  const [error, setError] = useState('')
  const [seed, setSeed] = useState<typeof editing>(null)
  if (seed !== editing) {
    setSeed(editing)
    setError('')
    setForm(editing && editing !== 'new' ? { slug: editing.slug, name_en: editing.name_en, name_ar: editing.name_ar, sort_order: String(editing.sort_order), is_active: editing.is_active } : EMPTY)
  }
  const save = useMutation({
    mutationFn: () => {
      const body = { name_en: form.name_en.trim(), name_ar: form.name_ar.trim(), sort_order: Number(form.sort_order) || 0 }
      return isNew ? api.post(`${V1}/admin/departments`, { ...body, slug: form.slug.trim() })
        : api.patch(`${V1}/admin/departments/${(editing as AdminDepartment).id}`, { ...body, is_active: form.is_active })
    },
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ['admin', 'departments'] }); void qc.invalidateQueries({ queryKey: ['departments'] }); toast.success(t('admin.saved')); onClose() },
    onError: (e) => setError(messageOf(e, t)),
  })
  const set = (k: keyof Form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm((f) => ({ ...f, [k]: e.target.value }))
  function submit(e: FormEvent) { e.preventDefault(); save.mutate() }
  return (
    <Dialog open={editing !== null} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <form onSubmit={submit} className="flex flex-col gap-4">
          <DialogHeader className="text-start"><DialogTitle>{isNew ? t('admin.addDepartment') : t('admin.editDepartment')}</DialogTitle><DialogDescription>{t('admin.departmentHelp')}</DialogDescription></DialogHeader>
          {error && <ErrorNote message={error} />}
          {isNew && (
            <div className="flex flex-col gap-1.5"><Label htmlFor="slug">{t('admin.deptKey')}</Label><Input id="slug" value={form.slug} onChange={set('slug')} dir="ltr" className="h-11" required placeholder="legal" /><p className="text-xs text-muted-foreground">{t('admin.deptKeyHelp')}</p></div>
          )}
          <div className="flex flex-col gap-1.5"><Label htmlFor="name_en">{t('admin.nameEn')}</Label><Input id="name_en" value={form.name_en} onChange={set('name_en')} dir="ltr" className="h-11" required /></div>
          <div className="flex flex-col gap-1.5"><Label htmlFor="name_ar">{t('admin.nameAr')}</Label><Input id="name_ar" value={form.name_ar} onChange={set('name_ar')} dir="rtl" className="h-11" required /></div>
          <div className="flex flex-col gap-1.5"><Label htmlFor="order">{t('admin.order')}</Label><Input id="order" inputMode="numeric" value={form.sort_order} onChange={set('sort_order')} dir="ltr" className="h-11 w-32" /></div>
          {!isNew && <label className="flex min-h-9 items-center gap-2.5 text-sm"><Checkbox checked={form.is_active} onCheckedChange={(v) => setForm((f) => ({ ...f, is_active: v === true }))} />{t('admin.deptActive')}</label>}
          <DialogFooter><Button type="submit" disabled={save.isPending} className="min-h-11">{t('admin.save')}</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

export default function AdminDepartmentsPage() {
  const { t } = useTranslation()
  const { data = [], isLoading, error } = useAdminDepartments()
  const [editing, setEditing] = useState<AdminDepartment | 'new' | null>(null)
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title={t('admin.deptsTitle')} subtitle={t('admin.deptsSubtitle')} actions={<Button className="min-h-11" onClick={() => setEditing('new')}>{t('admin.addDepartment')}</Button>} />
      {error ? <ErrorNote message={messageOf(error, t)} /> : null}
      <div className="overflow-x-auto rounded-2xl border bg-card">
        <Table className="min-w-[600px]">
          <TableHeader><TableRow>
            <TableHead className="px-4">{t('admin.nameEn')}</TableHead><TableHead>{t('admin.nameAr')}</TableHead><TableHead>{t('admin.deptKey')}</TableHead><TableHead>{t('admin.status')}</TableHead><TableHead><span className="sr-only">{t('admin.edit')}</span></TableHead>
          </TableRow></TableHeader>
          <TableBody>
            {isLoading && <TableRow><TableCell colSpan={5} className="px-4 py-6 text-muted-foreground">{t('common.wait')}</TableCell></TableRow>}
            {data.map((d) => (
              <TableRow key={d.id} className="h-14">
                <TableCell className="px-4 font-semibold">{d.name_en}</TableCell>
                <TableCell>{d.name_ar}</TableCell>
                <TableCell dir="ltr" className="text-muted-foreground">{d.slug}</TableCell>
                <TableCell><Badge variant={d.is_active ? 'secondary' : 'outline'} className={d.is_active ? 'bg-success-soft text-success' : ''}>{d.is_active ? t('admin.active') : t('admin.hidden')}</Badge></TableCell>
                <TableCell><Button variant="ghost" className="min-h-11 text-primary" onClick={() => setEditing(d)}>{t('admin.edit')}</Button></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <DepartmentDialog editing={editing} onClose={() => setEditing(null)} />
    </div>
  )
}
