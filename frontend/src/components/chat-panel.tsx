import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bot, Paperclip, Send, X } from 'lucide-react'
import { useRef, useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router-dom'

import { api, V1 } from '@/api/client'
import type { ChatConversation, ChatMessage } from '@/api/types'
import { EmptyState, ErrorNote } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import { pick } from '@/i18n'
import { messageOf } from '@/lib/errors'
import { cn } from '@/lib/utils'

const WORKING = ['queued', 'running']

export function Bubble({ m, dept }: { m: ChatMessage; dept: string }) {
  const { t, i18n } = useTranslation()
  const mine = m.role === 'user'
  if (!mine && m.status && WORKING.includes(m.status)) return <p role="status" className="text-sm text-muted-foreground">{t('chat.working')}</p>
  if (!mine && !m.content && !m.error && !(m.runs?.length)) return <li><p className="text-sm text-muted-foreground">{t('chat.noAnswer')}</p></li>
  return (
    <li className={cn('flex flex-col gap-2', mine ? 'items-end' : 'items-start')}>
      {(mine || m.content || m.error) && (
        <p dir="auto" className={cn('max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed whitespace-pre-wrap', mine ? 'bg-primary text-primary-foreground' : m.error ? 'bg-destructive/10 text-destructive' : 'bg-muted')}>{m.content ?? m.error}</p>
      )}
      {!mine && (m.runs ?? []).map((r) => (
        <Link key={r.run_id} to={`/d/${dept}/a/${r.agent}?run=${r.run_id}`} className="flex max-w-[85%] items-center gap-2 rounded-xl border bg-card px-4 py-2.5 text-sm shadow-xs hover:shadow-md focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
          <Bot className="size-4 text-primary" aria-hidden />
          <span className="font-medium">{t('chat.openRun', { name: pick({ name_en: r.name_en, name_ar: r.name_ar }, 'name', i18n.language) })}</span>
          <span className="text-xs text-muted-foreground">{t(`run.status.${r.status}`, { defaultValue: r.status })}</span>
        </Link>
      ))}
    </li>
  )
}

/** The department chat (FR-ORC-01): say what you need, optionally attach a file, and the right agent is started; each started run is a card that opens it. */
export function ChatPanel({ dept, enabled, ready }: { dept: string; enabled: boolean; ready: boolean }) {
  const { t } = useTranslation()
  const qc = useQueryClient()
  const [conv, setConv] = useState<string | null>(null)
  const [text, setText] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [error, setError] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const thread = useQuery({
    queryKey: ['conversation', conv],
    queryFn: () => api.get<ChatConversation>(`${V1}/conversations/${conv}`),
    enabled: !!conv,
    refetchInterval: (q) => (q.state.data?.messages.some((m) => m.role === 'assistant' && m.status && WORKING.includes(m.status)) ? 1500 : false),
  })
  const send = useMutation({
    mutationFn: (form: FormData) => api.postForm<{ conversation_id: string; run_id: string }>(`${V1}/departments/${dept}/chat`, form),
    onSuccess: (r) => { setError(''); setText(''); setFile(null); setConv(r.conversation_id); void qc.invalidateQueries({ queryKey: ['conversation', r.conversation_id] }) },
    onError: (e) => setError(messageOf(e, t)),
  })
  if (!enabled) return <EmptyState icon={Bot} title={t('departments.chatTitle')} text={t('departments.chatDisabled')} />
  if (!ready) return <EmptyState icon={Bot} title={t('departments.chatTitle')} text={t('chat.notReady')} />
  const busy = send.isPending || !!thread.data?.messages.some((m) => m.role === 'assistant' && m.status && WORKING.includes(m.status))
  function submit(e: FormEvent) {
    e.preventDefault()
    if (!text.trim() || busy) return
    const form = new FormData()
    form.append('message', text.trim())
    if (conv) form.append('conversation_id', conv)
    if (file) form.append('file', file)
    send.mutate(form)
  }
  return (
    <section aria-label={t('departments.chatTitle')} className="flex flex-col gap-4">
      <div className="flex items-center justify-between gap-2">
        <p className="text-sm text-muted-foreground">{t('chat.hint')}</p>
        {conv && <Button type="button" variant="outline" className="h-10" onClick={() => { setConv(null); setError('') }}>{t('chat.new')}</Button>}
      </div>
      {thread.data && thread.data.messages.length > 0 ? (
        <ul aria-label={t('chat.messages')} className="flex flex-col gap-3 rounded-2xl border bg-card p-4">
          {thread.data.messages.map((m) => <Bubble key={m.id} m={m} dept={dept} />)}
        </ul>
      ) : <EmptyState icon={Bot} title={t('chat.emptyTitle')} text={t('chat.emptyText')} className="py-10" />}
      {error && <ErrorNote message={error} />}
      <form onSubmit={submit} className="flex flex-col gap-2">
        <Textarea aria-label={t('chat.message')} rows={3} value={text} onChange={(e) => setText(e.target.value)} />
        <div className="flex flex-wrap items-center gap-2">
          <input ref={input} type="file" className="sr-only" aria-label={t('chat.attach')} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          <Button type="button" variant="outline" className="h-11 gap-2" onClick={() => input.current?.click()}><Paperclip className="size-4" aria-hidden />{t('chat.attach')}</Button>
          {file && <span className="flex items-center gap-1 text-sm"><span dir="auto">{file.name}</span><button type="button" aria-label={t('chat.removeFile')} className="rounded p-1 hover:bg-muted" onClick={() => setFile(null)}><X className="size-4" aria-hidden /></button></span>}
          <Button type="submit" className="ms-auto h-11 gap-2" disabled={!text.trim() || busy}><Send className="size-4 rtl:-scale-x-100" aria-hidden />{t('chat.send')}</Button>
        </div>
      </form>
    </section>
  )
}
