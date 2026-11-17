import { useMutation } from '@tanstack/react-query'
import { Send } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'

import { api, V1 } from '@/api/client'
import type { RunSnapshot } from '@/api/types'
import { ErrorNote } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { messageOf } from '@/lib/errors'
import { cn } from '@/lib/utils'

/** Chat with the agent on its page (FR-AGT-12): tell it what is wrong and it answers again as a new version. */
export function RunChat({ run, canCorrect, onSent }: { run: RunSnapshot; canCorrect: boolean; onSent?: () => void }) {
  const { t } = useTranslation()
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const send = useMutation({
    mutationFn: (content: string) => api.post(`${V1}/runs/${run.id}/messages`, { content }),
    onSuccess: () => { setText(''); setError(''); onSent?.() },
    onError: (e) => setError(messageOf(e, t)),
  })
  const open = canCorrect && (run.status === 'completed' || run.status === 'awaiting_approval')
  const thread = (run.messages ?? []).filter((m) => m.kind === 'correction' || m.kind === 'message')

  function submit(e: FormEvent) {
    e.preventDefault()
    if (text.trim() && !send.isPending) send.mutate(text.trim())
  }
  return (
    <div className="flex flex-col gap-3">
      {thread.length === 0 && <p className="text-sm leading-relaxed text-muted-foreground">{t('agent.chat.empty')}</p>}
      <ul aria-label={t('agent.chat.title')} className="flex flex-col gap-2">
        {thread.map((m, i) => (
          <li key={i} className={cn('max-w-[92%] rounded-xl px-4 py-2.5 text-sm leading-relaxed', m.role === 'user' ? 'self-end bg-primary text-primary-foreground' : 'self-start border bg-card')}>
            <span dir="auto">{m.content}</span>
            {m.output_version && <span className="mt-1 block text-xs opacity-80">{t('agent.chat.madeVersion', { n: m.output_version })}</span>}
          </li>
        ))}
      </ul>
      {run.status === 'queued' || run.status === 'running' ? <p role="status" className="text-sm text-muted-foreground">{t('agent.chat.working')}</p> : null}
      {open && (
        <form onSubmit={submit} className="flex flex-col gap-2">
          <Label htmlFor="chat-text">{t('agent.chat.label')}</Label>
          <Textarea id="chat-text" rows={3} value={text} onChange={(e) => setText(e.target.value)} />
          {error && <ErrorNote message={error} />}
          <Button type="submit" disabled={!text.trim() || send.isPending} className="h-11 w-fit gap-2 px-6"><Send className="size-4 rtl:-scale-x-100" aria-hidden />{t('agent.chat.send')}</Button>
        </form>
      )}
    </div>
  )
}

/** Pick which version of the result to read; an older one is read-only. */
export function VersionPicker({ versions, value, onChange }: { versions: { version: number; reason: string }[]; value: number; onChange: (v: number) => void }) {
  const { t } = useTranslation()
  if (versions.length < 2) return null
  return (
    <label className="flex items-center gap-2 text-xs text-muted-foreground">
      {t('agent.version.label')}
      <select className="h-9 rounded-lg border bg-background px-2 text-sm text-foreground" value={value} onChange={(e) => onChange(Number(e.target.value))}>
        {versions.map((v) => <option key={v.version} value={v.version}>{t('agent.version.option', { n: v.version, reason: t(`agent.version.reason.${v.reason}`, { defaultValue: v.reason }) })}</option>)}
      </select>
    </label>
  )
}
