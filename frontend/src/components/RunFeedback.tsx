import { useMutation } from '@tanstack/react-query'
import { useState } from 'react'
import { useTranslation } from 'react-i18next'

import { api, V1 } from '@/api/client'
import { ErrorNote } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'

const VERDICTS = ['correct', 'partly', 'incorrect', 'hallucination'] as const

/** "Was this answer right?" Feeds the quality report; the note is read by people, never sent to the model. */
export function RunFeedback({ runId }: { runId: string }) {
  const { t } = useTranslation()
  const [verdict, setVerdict] = useState<(typeof VERDICTS)[number] | null>(null)
  const [note, setNote] = useState('')
  const send = useMutation({ mutationFn: () => api.post(`${V1}/runs/${runId}/feedback`, { verdict, note: note.trim() || null }) })
  if (send.isSuccess) return <p className="text-sm text-muted-foreground">{t('audit.feedbackThanks')}</p>
  return (
    <div className="flex flex-col gap-2 border-t pt-4">
      <h3 className="text-sm font-semibold">{t('audit.feedbackTitle')}</h3>
      <div className="flex flex-wrap gap-2">
        {VERDICTS.map((v) => (
          <Button key={v} type="button" size="sm" variant={verdict === v ? 'default' : 'outline'} aria-pressed={verdict === v} onClick={() => setVerdict(v)} className="min-h-10">
            {t(`audit.verdict.${v}`)}
          </Button>
        ))}
      </div>
      {verdict && verdict !== 'correct' && (
        <Textarea value={note} onChange={(e) => setNote(e.target.value)} placeholder={t('audit.feedbackNote')} maxLength={2000} rows={2} dir="auto" />
      )}
      {send.error ? <ErrorNote message={(send.error as Error).message} /> : null}
      {verdict && <Button type="button" disabled={send.isPending} onClick={() => send.mutate()} className="min-h-11 w-fit">{t('audit.feedbackSend')}</Button>}
    </div>
  )
}
