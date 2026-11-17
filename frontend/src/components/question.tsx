import { useMutation } from '@tanstack/react-query'
import { MessageCircleQuestion } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'

import { api, V1 } from '@/api/client'
import type { RunQuestion } from '@/api/types'
import { ErrorNote } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { messageOf } from '@/lib/errors'

/** The agent's question with its options (FR-AGT-11). The run waits until it is answered; the stream brings the run back to life. */
export function QuestionCard({ runId, question }: { runId: string; question: RunQuestion }) {
  const { t } = useTranslation()
  const [option, setOption] = useState<string | null>(null)
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const answer = useMutation({
    mutationFn: (body: { option?: string; text?: string }) => api.post(`${V1}/runs/${runId}/answer`, body),
    onError: (e) => setError(messageOf(e, t)),
    onSuccess: () => setError(''),
  })
  const typed = text.trim()
  const canSend = (option !== null || (question.allow_free_text && typed !== '')) && !answer.isPending

  function submit(e: FormEvent) {
    e.preventDefault()
    if (!canSend) return
    answer.mutate(option !== null ? { option } : { text: typed })
  }
  return (
    <section aria-labelledby="question-title" className="flex flex-col gap-4 rounded-2xl border border-gold/50 bg-gold-soft p-5 sm:p-6">
      <div className="flex items-start gap-3">
        <MessageCircleQuestion className="mt-0.5 size-5 shrink-0 text-gold-text" aria-hidden />
        <div className="flex flex-col gap-1">
          <h2 id="question-title" className="text-base font-semibold">{t('agent.question.title')}</h2>
          <p className="text-sm leading-relaxed">{question.question}</p>
        </div>
      </div>
      <form onSubmit={submit} className="flex flex-col gap-3">
        {question.options.length > 0 && (
          <fieldset className="flex flex-col gap-2">
            <legend className="sr-only">{t('agent.question.options')}</legend>
            {question.options.map((o) => (
              <label key={o.value} className="flex min-h-11 cursor-pointer items-center gap-3 rounded-xl border bg-background px-4 text-sm has-[:checked]:border-primary has-[:checked]:ring-1 has-[:checked]:ring-primary">
                <input type="radio" name="option" className="size-4 accent-primary" checked={option === o.value} onChange={() => { setOption(o.value); setText('') }} />
                <span>{o.label}</span>
              </label>
            ))}
          </fieldset>
        )}
        {question.allow_free_text && (
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="question-text">{question.options.length > 0 ? t('agent.question.other') : t('agent.question.yourAnswer')}</Label>
            <Textarea id="question-text" rows={2} value={text} onChange={(e) => { setText(e.target.value); if (e.target.value) setOption(null) }} />
          </div>
        )}
        {error && <ErrorNote message={error} />}
        <Button type="submit" disabled={!canSend} className="h-12 w-full text-base sm:w-fit sm:px-8">{answer.isPending ? t('common.wait') : t('agent.question.send')}</Button>
      </form>
    </section>
  )
}

/** Earlier questions and the answers given, kept visible on the run. */
export function AnsweredQuestions({ questions }: { questions: RunQuestion[] }) {
  const { t } = useTranslation()
  const done = questions.filter((q) => q.status !== 'open')
  if (done.length === 0) return null
  return (
    <ul aria-label={t('agent.question.history')} className="flex flex-col gap-2 text-sm">
      {done.map((q) => (
        <li key={q.id} className="rounded-xl border px-4 py-3">
          <p className="text-muted-foreground">{q.question || t('agent.question.purged')}</p>
          <p className="mt-1 font-medium">{q.status === 'expired' ? t('agent.question.expired') : q.answer ?? t('agent.question.purged')}</p>
        </li>
      ))}
    </ul>
  )
}
