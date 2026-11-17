import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { toast } from 'sonner'

import { api, V1 } from '@/api/client'
import type { AdminAgentDetail } from '@/api/types'
import { ErrorNote, PageHeader } from '@/components/states'
import { ScanSettings } from '@/components/scan-settings'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useAdminAgent, useAdminAgents, useConnections, usePickableModels } from '@/hooks/queries'
import { pick } from '@/i18n'
import { messageOf } from '@/lib/errors'

const money = (n: number | null) => (n === null ? '?' : `$${n}`)

function AgentForm({ agent, onClose }: { agent: AdminAgentDetail; onClose: () => void }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const { data: connections = [] } = useConnections()
  const [connectionId, setConnectionId] = useState(agent.connection_id ?? '')
  const [modelId, setModelId] = useState(agent.model_id ?? '')
  const [enabled, setEnabled] = useState(agent.is_enabled)
  const [cap, setCap] = useState(String(agent.run_cost_cap_usd))
  const [timeout, setTimeoutS] = useState(String(agent.timeout_s))
  const [turns, setTurns] = useState(String(agent.max_turns))
  const [error, setError] = useState('')
  const { data: models = [], isFetching } = usePickableModels(connectionId || null, agent.required_capabilities)
  const save = useMutation({
    mutationFn: () => api.patch(`${V1}/admin/agents/${agent.id}`, {
      ...(connectionId && modelId ? { connection_id: connectionId, model_id: modelId } : {}),
      is_enabled: enabled, run_cost_cap_usd: Number(cap), timeout_s: Number(timeout), max_turns: Number(turns),
    }),
    onSuccess: () => { void qc.invalidateQueries({ queryKey: ['admin', 'agents'] }); void qc.invalidateQueries({ queryKey: ['admin', 'agent', agent.id] }); void qc.invalidateQueries({ queryKey: ['agent'] }); toast.success(t('admin.saved')); onClose() },
    onError: (e) => setError(messageOf(e, t)),
  })
  function submit(e: FormEvent) { e.preventDefault(); setError(''); save.mutate() }
  const select = 'h-11 rounded-md border border-input bg-background px-3 text-sm'
  return (
    <form onSubmit={submit} className="flex flex-col gap-4">
      <DialogHeader className="text-start"><DialogTitle>{agent.name_en}</DialogTitle><DialogDescription>{t('admin.agentHelp', { caps: agent.required_capabilities.join(', ') })}</DialogDescription></DialogHeader>
      {error && <ErrorNote message={error} />}
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="aconn">{t('admin.connection')}</Label>
        <select id="aconn" className={select} value={connectionId} onChange={(e) => { setConnectionId(e.target.value); setModelId('') }}>
          <option value="">{t('admin.choose')}</option>
          {connections.filter((c) => c.is_active).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
        </select>
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="amodel">{t('admin.model')}</Label>
        <select id="amodel" className={select} value={modelId} onChange={(e) => setModelId(e.target.value)} disabled={!connectionId} dir="ltr">
          <option value="">{isFetching ? t('common.wait') : t('admin.choose')}</option>
          {modelId && !models.some((m) => m.model_id === modelId) && <option value={modelId}>{modelId}</option>}
          {models.map((m) => <option key={m.model_id} value={m.model_id}>{m.model_id} — {money(m.price_in_per_mtok)} / {money(m.price_out_per_mtok)}</option>)}
        </select>
        <p className="text-xs text-muted-foreground">{t('admin.modelHelp')}</p>
      </div>
      <div className="grid grid-cols-3 gap-3">
        <div className="flex flex-col gap-1.5"><Label htmlFor="acap">{t('admin.runCap')}</Label><Input id="acap" inputMode="decimal" dir="ltr" className="h-11" value={cap} onChange={(e) => setCap(e.target.value)} /></div>
        <div className="flex flex-col gap-1.5"><Label htmlFor="atime">{t('admin.timeout')}</Label><Input id="atime" inputMode="numeric" dir="ltr" className="h-11" value={timeout} onChange={(e) => setTimeoutS(e.target.value)} /></div>
        <div className="flex flex-col gap-1.5"><Label htmlFor="aturns">{t('admin.maxTurns')}</Label><Input id="aturns" inputMode="numeric" dir="ltr" className="h-11" value={turns} onChange={(e) => setTurns(e.target.value)} /></div>
      </div>
      <label className="flex min-h-9 items-center gap-2.5 text-sm"><Checkbox checked={enabled} onCheckedChange={(v) => setEnabled(v === true)} />{t('admin.agentEnabled')}</label>
      <DialogFooter><Button type="submit" disabled={save.isPending} className="min-h-11">{t('admin.save')}</Button></DialogFooter>
    </form>
  )
}

function EditDialog({ id, onClose }: { id: string | null; onClose: () => void }) {
  const { data } = useAdminAgent(id)
  return (
    <Dialog open={id !== null} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>{data && data.id === id ? <AgentForm key={data.id} agent={data} onClose={onClose} /> : null}</DialogContent>
    </Dialog>
  )
}

export default function AdminAgentsPage() {
  const { t, i18n } = useTranslation()
  const { data = [], isLoading, error } = useAdminAgents()
  const [editing, setEditing] = useState<string | null>(null)
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title={t('admin.agentsTitle')} subtitle={t('admin.agentsSubtitle')} />
      {error ? <ErrorNote message={messageOf(error, t)} /> : null}
      <div className="overflow-x-auto rounded-2xl border bg-card">
        <Table className="min-w-[640px]">
          <TableHeader><TableRow>
            <TableHead className="px-4">{t('admin.agent')}</TableHead><TableHead>{t('admin.deptKey')}</TableHead><TableHead>{t('admin.model')}</TableHead><TableHead>{t('admin.status')}</TableHead><TableHead><span className="sr-only">{t('admin.edit')}</span></TableHead>
          </TableRow></TableHeader>
          <TableBody>
            {isLoading && <TableRow><TableCell colSpan={5} className="px-4 py-6 text-muted-foreground">{t('common.wait')}</TableCell></TableRow>}
            {data.map((a) => (
              <TableRow key={a.id} className="h-14">
                <TableCell className="px-4 font-semibold">{pick(a, 'name', i18n.language)}</TableCell>
                <TableCell dir="ltr" className="text-muted-foreground">{a.department}</TableCell>
                <TableCell dir="ltr" className="text-muted-foreground">{a.model_id ?? '—'}</TableCell>
                <TableCell><Badge variant="secondary" className={a.is_enabled ? 'bg-success-soft text-success' : ''}>{a.is_enabled ? t('admin.on') : t('admin.off')}</Badge></TableCell>
                <TableCell><Button variant="ghost" className="min-h-11 text-primary" onClick={() => setEditing(a.id)}>{t('admin.edit')}</Button></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
      <ScanSettings />
      <EditDialog id={editing} onClose={() => setEditing(null)} />
    </div>
  )
}
