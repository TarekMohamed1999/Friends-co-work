import { useMutation, useQuery } from '@tanstack/react-query'
import { ArrowLeft } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useParams, useSearchParams } from 'react-router-dom'

import { api, ApiError, V1 } from '@/api/client'
import { RUN_DONE, type RunOutput } from '@/api/types'
import { RunChat, VersionPicker } from '@/components/chat'
import { FileDrop, PlanList, RunProgress } from '@/components/agent'
import { AnsweredQuestions, QuestionCard } from '@/components/question'
import { RunResult } from '@/components/run'
import { ErrorNote, PageHeader } from '@/components/states'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { useAgentPage } from '@/hooks/queries'
import { useRunStream } from '@/hooks/useRunStream'
import { pick } from '@/i18n'
import { messageOf } from '@/lib/errors'
import { AccessChip } from './DepartmentPage'

function Card({ title, children, aside }: { title: string; children: React.ReactNode; aside?: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-4 rounded-2xl border bg-card p-5 sm:p-6">
      <div className="flex items-center justify-between gap-3">
        <h2 className="text-base font-semibold">{title}</h2>
        {aside}
      </div>
      {children}
    </section>
  )
}

export default function AgentPage() {
  const { dept = '', agent = '' } = useParams()
  const { t, i18n } = useTranslation()
  const { data, isLoading, error } = useAgentPage(agent)
  const [params, setParams] = useSearchParams()
  const runId = params.get('run') // the run stays in the address, so a reload picks the stream up again
  const [nonce, setNonce] = useState(0)
  const refresh = () => setNonce((n) => n + 1)
  const run = useRunStream(runId, nonce)
  const [viewVersion, setViewVersion] = useState<number | null>(null)
  const [files, setFiles] = useState<Record<string, File | null>>({})
  const [values, setValues] = useState<Record<string, string>>({})
  const [startError, setStartError] = useState('')

  const start = useMutation({
    mutationFn: (form: FormData) => api.postForm<{ id: string }>(`${V1}/agents/${agent}/runs`, form),
    onSuccess: (r) => { setStartError(''); setParams({ run: r.id }) },
    onError: (e) => setStartError(messageOf(e, t)),
  })
  const latest = run?.version ?? null
  const older = viewVersion !== null && latest !== null && viewVersion !== latest
  const oldOutput = useQuery({
    queryKey: ['output', runId, viewVersion],
    queryFn: () => api.get<{ output: RunOutput }>(`${V1}/runs/${runId}/outputs/${viewVersion}`),
    enabled: !!runId && older,
  })
  const cancel = useMutation({ mutationFn: () => api.post(`${V1}/runs/${runId}/cancel`) })

  if (isLoading) return <p className="text-sm text-muted-foreground">{t('common.wait')}</p>
  if (error || !data) {
    const denied = error instanceof ApiError && (error.status === 403 || error.status === 404)
    return <ErrorNote message={denied ? t('agent.noAccess') : t('common.loadError')} />
  }
  const lang = i18n.language
  const active = !!runId && !(run && RUN_DONE.includes(run.status))
  const ready = data.is_enabled && data.inputs.every((f) => !f.required || (f.type === 'file' ? files[f.key] : values[f.key]?.trim()))

  function submit(e: FormEvent) {
    e.preventDefault()
    const form = new FormData()
    for (const f of data!.inputs) {
      if (f.type === 'file') { const file = files[f.key]; if (file) form.append(f.key, file) }
      else form.append(f.key, values[f.key] ?? '')
    }
    start.mutate(form)
  }
  function again() { setParams({}); setFiles({}); setValues({}); setViewVersion(null) }

  const back = (
    <Link to={`/d/${dept}`} className="inline-flex min-h-11 w-fit items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
      <ArrowLeft className="size-4 rtl:-scale-x-100" aria-hidden />
      {t('agent.back', { dept: pick(data.department, 'name', lang) })}
    </Link>
  )
  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        back={back}
        title={<span className="flex flex-wrap items-center gap-3">{pick(data, 'name', lang)}<AccessChip card={data} /></span>}
        subtitle={pick(data, 'description', lang)}
      />
      {!data.is_enabled && <ErrorNote message={t('agent.notEnabled')} />}
      <section aria-label={t('agent.progress')} aria-live="polite" className="flex flex-wrap items-center gap-x-6 gap-y-2 rounded-2xl border bg-card px-5 py-4">
        <span className="text-xs font-semibold tracking-wide text-muted-foreground uppercase">{t('agent.progress')}</span>
        <RunProgress steps={run?.steps ?? []} />
        {run && <span className="ms-auto text-xs text-muted-foreground">{t(`run.status.${run.status}`)}</span>}
      </section>
      <div className="flex flex-col gap-5 lg:flex-row lg:items-start">
        <div className="flex min-w-0 flex-1 flex-col gap-5">
          {runId && run?.question && <QuestionCard key={run.question.id} runId={runId} question={run.question} />}
          {run && run.questions && run.questions.some((q) => q.status !== 'open') && (
            <Card title={t('agent.question.history')}><AnsweredQuestions questions={run.questions} /></Card>
          )}
          <Card
            title={t('agent.review')}
            aside={run?.versions && latest ? <VersionPicker versions={run.versions} value={older ? viewVersion! : latest} onChange={(v) => setViewVersion(v === latest ? null : v)} /> : undefined}
          >
            {older && <p role="status" className="rounded-lg bg-gold-soft px-3 py-2 text-sm text-gold-text">{t('agent.version.readOnly', { n: viewVersion })}</p>}
            <RunResult run={runId ? run : null} output={older ? oldOutput.data?.output ?? null : undefined} readOnly={older} onChanged={refresh} />
          </Card>
        </div>
        <div className="flex w-full flex-col gap-5 lg:w-96 lg:shrink-0">
          <Card title={t('agent.inputs')}>
            <form onSubmit={submit} className="flex flex-col gap-4">
              {data.inputs.map((f) =>
                f.type === 'file' ? (
                  <div key={f.key} className="flex flex-col gap-1.5">
                    <Label>{pick(f, 'label', lang)}</Label>
                    <FileDrop types={data.limits.types} maxMb={data.limits.max_mb} maxPages={data.limits.max_pages} file={files[f.key] ?? null} onChange={(file) => setFiles((s) => ({ ...s, [f.key]: file }))} />
                  </div>
                ) : (
                  <div key={f.key} className="flex flex-col gap-1.5">
                    <Label htmlFor={f.key}>{pick(f, 'label', lang)}</Label>
                    <Textarea id={f.key} rows={3} value={values[f.key] ?? ''} onChange={(e) => setValues((s) => ({ ...s, [f.key]: e.target.value }))} />
                  </div>
                ),
              )}
              {startError && <ErrorNote message={startError} />}
              {active ? (
                <Button type="button" variant="outline" className="h-12 text-base" disabled={cancel.isPending} onClick={() => cancel.mutate()}>{t('agent.stop')}</Button>
              ) : runId ? (
                <Button type="button" className="h-12 text-base" onClick={again}>{t('agent.newRun')}</Button>
              ) : (
                <Button type="submit" disabled={!ready || start.isPending} className="h-12 text-base">{t('agent.run')}</Button>
              )}
              {!data.is_enabled || !data.can_run ? <p className="text-xs leading-relaxed text-muted-foreground">{t('agent.noAccess')}</p> : null}
            </form>
          </Card>
          <Card title={t('agent.planTitle')}><PlanList items={run?.plan ?? []} /></Card>
          {run && data.can_correct && <Card title={t('agent.chat.title')}><RunChat run={run} canCorrect={data.can_correct} onSent={refresh} /></Card>}
        </div>
      </div>
    </div>
  )
}
