import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Archive, FileText, Trash2, Upload } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'

import { api, V1 } from '@/api/client'
import type { InventoryDoc, InventoryList } from '@/api/types'
import { EmptyState, ErrorNote } from '@/components/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { messageOf } from '@/lib/errors'

const WORKING = ['queued', 'indexing']
const PRICE_TYPES = ['price_list', 'supplier_quotation']

function DocRow({ d, dept, canChange }: { d: InventoryDoc; dept: string; canChange: boolean }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [confirm, setConfirm] = useState(false)
  const refresh = () => qc.invalidateQueries({ queryKey: ['inventory', dept] })
  const toggle = useMutation({ mutationFn: () => api.patch(`${V1}/inventory/${d.id}`, { enabled: !d.enabled }), onSuccess: refresh })
  const remove = useMutation({ mutationFn: () => api.delete(`${V1}/inventory/${d.id}`), onSuccess: refresh })
  return (
    <li className="flex flex-col gap-1.5 rounded-xl border bg-card p-4">
      <div className="flex flex-wrap items-center gap-2">
        <FileText className="size-4 text-primary" aria-hidden />
        <span dir="auto" className="font-semibold">{d.title}</span>
        <Badge variant={d.status === 'failed' ? 'destructive' : 'secondary'}>{t(`inventory.status.${d.status}`)}</Badge>
        {!d.enabled && <Badge variant="outline">{t('inventory.disabled')}</Badge>}
        {canChange && (
          <span className="ms-auto flex items-center gap-1">
            <Button type="button" variant="ghost" className="h-9" onClick={() => toggle.mutate()}>{d.enabled ? t('inventory.disable') : t('inventory.enable')}</Button>
            {confirm
              ? <Button type="button" variant="destructive" className="h-9" onClick={() => remove.mutate()}>{t('inventory.confirmDelete')}</Button>
              : <Button type="button" variant="ghost" className="h-9" aria-label={t('inventory.delete', { title: d.title })} onClick={() => setConfirm(true)}><Trash2 className="size-4" aria-hidden /></Button>}
          </span>
        )}
      </div>
      <p className="text-xs text-muted-foreground">
        {d.source === 'run' ? t('inventory.fromRun') : d.filename}
        {d.uploader ? ` · ${d.uploader}` : ''}
        {d.status === 'ready' ? ` · ${t('inventory.passages', { count: d.chunk_count })}` : ''}
        {d.price_rows > 0 ? ` · ${t('inventory.priceRows', { count: d.price_rows })}` : ''}
        {d.supplier ? ` · ${d.supplier}` : ''}{d.list_date ? ` · ${d.list_date}` : ''}
      </p>
      {d.bad_rows > 0 && <p className="text-xs text-gold-text">{t('inventory.badRows', { count: d.bad_rows })}</p>}
      {d.status === 'failed' && d.error && <p role="alert" className="text-xs text-destructive" dir="auto">{d.error}</p>}
      {d.notes && <p dir="auto" className="text-xs">{d.notes}</p>}
    </li>
  )
}

/** The department's Inventory: the engineer's own reference documents, each with its type. The librarian agent finds the relevant ones when an agent runs (M-70). */
export function InventoryPanel({ dept, isAdmin, userName }: { dept: string; isAdmin: boolean; userName?: string }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [file, setFile] = useState<File | null>(null)
  const [type, setType] = useState('price_list')
  const [title, setTitle] = useState('')
  const [notes, setNotes] = useState('')
  const [supplier, setSupplier] = useState('')
  const [error, setError] = useState('')
  const list = useQuery({
    queryKey: ['inventory', dept],
    queryFn: () => api.get<InventoryList>(`${V1}/departments/${dept}/inventory`),
    refetchInterval: (q) => (q.state.data?.documents.some((d) => WORKING.includes(d.status)) ? 2000 : false),
  })
  const upload = useMutation({
    mutationFn: (form: FormData) => api.postForm(`${V1}/departments/${dept}/inventory`, form),
    onSuccess: () => { setFile(null); setTitle(''); setNotes(''); setSupplier(''); setError(''); void qc.invalidateQueries({ queryKey: ['inventory', dept] }) },
    onError: (e) => setError(messageOf(e, t)),
  })
  function submit(e: FormEvent) {
    e.preventDefault()
    if (!file) return
    const form = new FormData()
    form.append('file', file); form.append('doc_type', type); form.append('title', title); form.append('notes', notes)
    if (PRICE_TYPES.includes(type) && supplier.trim()) form.append('supplier', supplier.trim())
    upload.mutate(form)
  }
  if (list.isLoading) return <p className="text-sm text-muted-foreground">{t('common.wait')}</p>
  if (list.error || !list.data) return <ErrorNote message={t('common.loadError')} />
  const docs = list.data.documents
  const groups = [...list.data.types, 'approved_breakdown'].map((ty) => ({ ty, items: docs.filter((d) => d.doc_type === ty) })).filter((g) => g.items.length > 0)
  return (
    <section aria-label={t('inventory.title')} className="flex flex-col gap-5">
      <p className="text-sm text-muted-foreground">{t('inventory.hint')}</p>
      {!list.data.enabled && <ErrorNote message={t('inventory.off')} />}
      <form onSubmit={submit} className="flex flex-col gap-3 rounded-2xl border bg-card p-4">
        <h3 className="flex items-center gap-2 text-sm font-semibold"><Upload className="size-4" aria-hidden />{t('inventory.add')}</h3>
        <div className="grid gap-3 md:grid-cols-2">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="inv-type">{t('inventory.docType')}</Label>
            <select id="inv-type" className="h-10 rounded-lg border bg-background px-2 text-sm" value={type} onChange={(e) => setType(e.target.value)}>
              {list.data.types.map((ty) => <option key={ty} value={ty}>{t(`inventory.type.${ty}`)}</option>)}
            </select>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="inv-title">{t('inventory.docTitle')}</Label>
            <Input id="inv-title" dir="auto" value={title} onChange={(e) => setTitle(e.target.value)} />
          </div>
          {PRICE_TYPES.includes(type) && (
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="inv-supplier">{t('inventory.supplier')}</Label>
              <Input id="inv-supplier" dir="auto" value={supplier} onChange={(e) => setSupplier(e.target.value)} />
            </div>
          )}
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="inv-file">{t('inventory.file')}</Label>
            <input id="inv-file" type="file" accept=".xlsx,.xls,.ods,.csv,.pdf" className="text-sm" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </div>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="inv-notes">{t('inventory.notes')}</Label>
          <Textarea id="inv-notes" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
        </div>
        {error && <ErrorNote message={error} />}
        <Button type="submit" className="h-11 w-fit gap-2" disabled={!file || upload.isPending || !list.data.enabled}><Upload className="size-4" aria-hidden />{t('inventory.upload')}</Button>
      </form>
      {docs.length === 0 ? <EmptyState icon={Archive} title={t('inventory.emptyTitle')} text={t('inventory.emptyText')} className="py-8" /> : groups.map((g) => (
        <div key={g.ty} className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">{t(`inventory.type.${g.ty}`)} ({g.items.length})</h3>
          <ul className="flex flex-col gap-2">{g.items.map((d) => <DocRow key={d.id} d={d} dept={dept} canChange={isAdmin || d.uploader === userName} />)}</ul>
        </div>
      ))}
    </section>
  )
}
