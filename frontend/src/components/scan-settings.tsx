import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { api, V1 } from '@/api/client'
import { ErrorNote } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { useAdminSettings } from '@/hooks/queries'
import { messageOf } from '@/lib/errors'

type Settings = Record<string, unknown>

function Form({ settings }: { settings: Settings }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [reader, setReader] = useState(String(settings['scan.reader'] ?? 'vision_model'))
  const [url, setUrl] = useState(String(settings['scan.ocr_url'] ?? ''))
  const [model, setModel] = useState(String(settings['scan.ocr_model'] ?? ''))
  const [conf, setConf] = useState(String(settings['scan.min_confidence'] ?? 0.8))
  const [error, setError] = useState('')
  const save = useMutation({
    mutationFn: () => api.patch(`${V1}/admin/settings`, {
      values: { 'scan.reader': reader, 'scan.ocr_url': url.trim() || null, 'scan.ocr_model': model.trim() || null, 'scan.min_confidence': Number(conf) },
    }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ['admin', 'settings'] }); toast.success(t('admin.saved')) },
    onError: (e) => setError(messageOf(e, t)),
  })
  function submit(e: FormEvent) { e.preventDefault(); setError(''); save.mutate() }
  const select = 'h-11 rounded-md border border-input bg-background px-3 text-sm'
  return (
    <form onSubmit={submit} className="flex flex-col gap-4 rounded-2xl border bg-card p-4">
      <div><h2 className="text-lg font-semibold">{t('admin.scanTitle')}</h2><p className="text-sm text-muted-foreground">{t('admin.scanHelp')}</p></div>
      {error && <ErrorNote message={error} />}
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="scanreader">{t('admin.scanReader')}</Label>
        <select id="scanreader" className={select} value={reader} onChange={(e) => setReader(e.target.value)}>
          <option value="vision_model">{t('admin.scanReaderVision')}</option>
          <option value="ocr_service">{t('admin.scanReaderOcr')}</option>
        </select>
      </div>
      {reader === 'ocr_service' && (
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="flex flex-col gap-1.5"><Label htmlFor="ocrurl">{t('admin.scanOcrUrl')}</Label><Input id="ocrurl" dir="ltr" className="h-11" placeholder="http://localhost:8080" value={url} onChange={(e) => setUrl(e.target.value)} /></div>
          <div className="flex flex-col gap-1.5"><Label htmlFor="ocrmodel">{t('admin.scanOcrModel')}</Label><Input id="ocrmodel" dir="ltr" className="h-11" value={model} onChange={(e) => setModel(e.target.value)} /></div>
        </div>
      )}
      <div className="flex max-w-40 flex-col gap-1.5"><Label htmlFor="scanconf">{t('admin.scanMinConf')}</Label><Input id="scanconf" inputMode="decimal" dir="ltr" className="h-11" value={conf} onChange={(e) => setConf(e.target.value)} /></div>
      <div><Button type="submit" disabled={save.isPending} className="min-h-11">{t('admin.save')}</Button></div>
    </form>
  )
}

export function ScanSettings() {
  const { t } = useTranslation()
  const { data, error } = useAdminSettings()
  if (error) return <ErrorNote message={messageOf(error, t)} />
  return data ? <Form settings={data} /> : null
}
