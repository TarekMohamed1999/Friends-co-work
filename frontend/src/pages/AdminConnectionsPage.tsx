import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { api, V1 } from '@/api/client'
import type { Connection } from '@/api/types'
import { ErrorNote, PageHeader } from '@/components/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useConnections } from '@/hooks/queries'
import { messageOf } from '@/lib/errors'

function AddDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [form, setForm] = useState({ name: '', kind: 'openrouter', base_url: 'https://openrouter.ai/api/v1', api_key: '' })
  const [error, setError] = useState('')
  const save = useMutation({
    mutationFn: () => api.post(`${V1}/admin/connections`, { ...form, name: form.name.trim(), base_url: form.base_url.trim(), api_key: form.api_key.trim() }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ['admin', 'connections'] }); toast.success(t('admin.saved')); setForm({ ...form, name: '', api_key: '' }); onClose() },
    onError: (e) => setError(messageOf(e, t)),
  })
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setForm((f) => ({ ...f, [k]: e.target.value }))
  function submit(e: FormEvent) { e.preventDefault(); setError(''); save.mutate() }
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <form onSubmit={submit} className="flex flex-col gap-4">
          <DialogHeader className="text-start"><DialogTitle>{t('admin.addConnection')}</DialogTitle><DialogDescription>{t('admin.connectionHelp')}</DialogDescription></DialogHeader>
          {error && <ErrorNote message={error} />}
          <div className="flex flex-col gap-1.5"><Label htmlFor="cname">{t('admin.connName')}</Label><Input id="cname" value={form.name} onChange={set('name')} className="h-11" required /></div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="ckind">{t('admin.connKind')}</Label>
            <select id="ckind" value={form.kind} onChange={set('kind')} className="h-11 rounded-md border border-input bg-background px-3 text-sm">
              <option value="openrouter">OpenRouter</option>
              <option value="openai_compatible">{t('admin.kindCompatible')}</option>
            </select>
          </div>
          <div className="flex flex-col gap-1.5"><Label htmlFor="curl">{t('admin.connUrl')}</Label><Input id="curl" value={form.base_url} onChange={set('base_url')} dir="ltr" className="h-11" required /></div>
          <div className="flex flex-col gap-1.5"><Label htmlFor="ckey">{t('admin.connKey')}</Label><Input id="ckey" type="password" autoComplete="off" value={form.api_key} onChange={set('api_key')} dir="ltr" className="h-11" required /><p className="text-xs text-muted-foreground">{t('admin.connKeyHelp')}</p></div>
          <DialogFooter><Button type="submit" disabled={save.isPending} className="min-h-11">{t('admin.save')}</Button></DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function Row({ c }: { c: Connection }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const refreshList = () => qc.invalidateQueries({ queryKey: ['admin', 'connections'] })
  const test = useMutation({
    mutationFn: () => api.post<{ ok: boolean; status: number | null }>(`${V1}/admin/connections/${c.id}/test`),
    onSuccess: (r) => (r.ok ? toast.success(t('admin.testOk')) : toast.error(t('admin.testFail'))),
    onError: (e) => toast.error(messageOf(e, t)),
  })
  const refresh = useMutation({
    mutationFn: () => api.post<{ models: number }>(`${V1}/admin/connections/${c.id}/refresh-models`),
    onSuccess: (r) => { void refreshList(); toast.success(t('admin.modelsLoaded', { n: r.models })) },
    onError: (e) => toast.error(messageOf(e, t)),
  })
  const attest = useMutation({ mutationFn: () => api.post(`${V1}/admin/connections/${c.id}/attest-zdr`), onSuccess: () => void refreshList(), onError: (e) => toast.error(messageOf(e, t)) })
  const makeDefault = useMutation({ mutationFn: () => api.patch(`${V1}/admin/connections/${c.id}`, { is_default: true }), onSuccess: () => void refreshList() })
  const zdrOk = c.kind === 'openrouter' || !!c.zdr_attested_at
  return (
    <TableRow className="min-h-14 align-top">
      <TableCell className="px-4 py-3">
        <div className="font-semibold">{c.name} {c.is_default && <Badge variant="secondary" className="ms-1">{t('admin.default')}</Badge>}</div>
        <div className="text-xs text-muted-foreground" dir="ltr">{c.base_url} · ••••{c.key_last4}</div>
      </TableCell>
      <TableCell className="py-3">{c.kind === 'openrouter' ? 'OpenRouter' : t('admin.kindCompatible')}</TableCell>
      <TableCell className="py-3">
        <Badge variant="secondary" className={zdrOk ? 'bg-success-soft text-success' : 'bg-destructive/10 text-destructive'}>
          {c.kind === 'openrouter' ? t('admin.zdrEnforced') : c.zdr_attested_at ? t('admin.attested') : t('admin.notAttested')}
        </Badge>
      </TableCell>
      <TableCell className="py-3">{c.models}</TableCell>
      <TableCell className="py-3">
        <div className="flex flex-wrap gap-1">
          <Button variant="ghost" className="min-h-11 text-primary" disabled={test.isPending} onClick={() => test.mutate()}>{t('admin.test')}</Button>
          {c.kind === 'openrouter' && <Button variant="ghost" className="min-h-11 text-primary" disabled={refresh.isPending} onClick={() => refresh.mutate()}>{t('admin.refreshModels')}</Button>}
          {c.kind !== 'openrouter' && !c.zdr_attested_at && <Button variant="ghost" className="min-h-11 text-primary" onClick={() => attest.mutate()}>{t('admin.attest')}</Button>}
          {!c.is_default && <Button variant="ghost" className="min-h-11 text-primary" onClick={() => makeDefault.mutate()}>{t('admin.makeDefault')}</Button>}
        </div>
      </TableCell>
    </TableRow>
  )
}

export default function AdminConnectionsPage() {
  const { t } = useTranslation()
  const { data = [], isLoading, error } = useConnections()
  const [adding, setAdding] = useState(false)
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title={t('admin.connectionsTitle')} subtitle={t('admin.connectionsSubtitle')} actions={<Button className="min-h-11" onClick={() => setAdding(true)}>{t('admin.addConnection')}</Button>} />
      {error ? <ErrorNote message={messageOf(error, t)} /> : null}
      <div className="overflow-x-auto rounded-2xl border bg-card">
        <Table className="min-w-[720px]">
          <TableHeader><TableRow>
            <TableHead className="px-4">{t('admin.connName')}</TableHead><TableHead>{t('admin.connKind')}</TableHead><TableHead>{t('admin.zdr')}</TableHead><TableHead>{t('admin.modelsCol')}</TableHead><TableHead><span className="sr-only">{t('admin.edit')}</span></TableHead>
          </TableRow></TableHeader>
          <TableBody>
            {isLoading && <TableRow><TableCell colSpan={5} className="px-4 py-6 text-muted-foreground">{t('common.wait')}</TableCell></TableRow>}
            {!isLoading && data.length === 0 && <TableRow><TableCell colSpan={5} className="px-4 py-6 text-muted-foreground">{t('admin.noConnections')}</TableCell></TableRow>}
            {data.map((c) => <Row key={c.id} c={c} />)}
          </TableBody>
        </Table>
      </div>
      <AddDialog open={adding} onClose={() => setAdding(false)} />
    </div>
  )
}
