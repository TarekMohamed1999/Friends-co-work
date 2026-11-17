import { Check, Circle, CircleDot, Loader2, X } from 'lucide-react'
import { useRef, useState } from 'react'
import { useTranslation } from 'react-i18next'

import { cn } from '@/lib/utils'

// Shapes of the run API (doc 03 §6/§8); filled by the run engine from day 3.
export interface RunStep {
  kind: 'file_read' | 'model_call' | 'tool_call' | 'evidence_check' | 'other'
  label: string
  state: 'running' | 'done' | 'failed'
}
export interface PlanItem {
  title: string
  state: 'todo' | 'doing' | 'done' | 'skipped'
  note?: string | null
}

export function RunProgress({ steps }: { steps: RunStep[] }) {
  const { t } = useTranslation()
  if (steps.length === 0) return <p className="text-sm text-muted-foreground">{t('agent.progressEmpty')}</p>
  return (
    <ol aria-label={t('agent.progress')} className="flex flex-wrap gap-x-6 gap-y-2">
      {steps.map((s, i) => (
        <li key={i} className={cn('flex items-center gap-2 text-sm', s.state === 'running' ? 'font-semibold' : s.state === 'failed' ? 'text-destructive' : 'text-foreground/80')}>
          <span className={cn('flex size-5.5 items-center justify-center rounded-full text-white', s.state === 'done' ? 'bg-primary' : s.state === 'failed' ? 'bg-destructive' : 'bg-gold')}>
            {s.state === 'done' ? <Check className="size-3.5" aria-hidden /> : s.state === 'failed' ? <X className="size-3.5" aria-hidden /> : <Loader2 className="size-3.5 animate-spin" aria-hidden />}
          </span>
          {s.label}
          <span className="sr-only">{t(`agent.step.${s.state}`)}</span>
        </li>
      ))}
    </ol>
  )
}

export function PlanList({ items }: { items: PlanItem[] }) {
  const { t } = useTranslation()
  if (items.length === 0) return <p className="text-sm leading-relaxed text-muted-foreground">{t('agent.planEmpty')}</p>
  const done = items.filter((i) => i.state === 'done' || i.state === 'skipped').length
  return (
    <div className="flex flex-col gap-3">
      <span className="text-sm text-muted-foreground">{t('agent.planCount', { done, total: items.length })}</span>
      <div className="h-1.5 overflow-hidden rounded-full bg-muted" role="progressbar" aria-valuemin={0} aria-valuemax={items.length} aria-valuenow={done}>
        <div className="h-full bg-primary transition-all" style={{ width: `${(done / items.length) * 100}%` }} />
      </div>
      <ol aria-label={t('agent.planTitle')} className="flex gap-0 overflow-x-auto pb-1">
        {items.map((it, i) => (
          <li key={i} className={cn('relative flex min-w-32 flex-1 flex-col items-center gap-1.5 px-2 text-center text-sm', it.state === 'doing' ? 'font-semibold' : it.state === 'todo' ? 'text-muted-foreground' : 'text-foreground/80', it.state === 'skipped' && 'line-through')}>
            {i > 0 && <span aria-hidden className={cn('absolute top-3 -start-1/2 h-0.5 w-full', items[i - 1].state === 'done' || items[i - 1].state === 'skipped' ? 'bg-primary' : 'bg-muted')} />}
            <span className="relative z-10 flex size-6 items-center justify-center rounded-full border bg-background" aria-hidden>
              {it.state === 'done' ? <Check className="size-4 text-primary" /> : it.state === 'doing' ? <CircleDot className="size-4 text-gold" /> : it.state === 'skipped' ? <X className="size-4" /> : <Circle className="size-4" />}
            </span>
            <span>
              {it.title}
              <span className="sr-only"> ({t(`agent.plan.${it.state}`)})</span>
              {it.note && <span className="block text-xs font-normal text-muted-foreground">{it.note}</span>}
            </span>
          </li>
        ))}
      </ol>
    </div>
  )
}

export type FileProblem = 'type' | 'size' | null
export function checkFile(file: { name: string; size: number }, types: string[], maxMb: number): FileProblem {
  const ext = file.name.split('.').pop()?.toLowerCase() ?? ''
  const alias: Record<string, string> = { jpg: 'jpeg', tif: 'tiff' }
  if (!types.includes(alias[ext] ?? ext)) return 'type'
  if (file.size > maxMb * 1024 * 1024) return 'size'
  return null
}

export function FileDrop({ types, maxMb, maxPages, file, onChange }: { types: string[]; maxMb: number; maxPages: number; file: File | null; onChange: (f: File | null) => void }) {
  const { t } = useTranslation()
  const input = useRef<HTMLInputElement>(null)
  const [problem, setProblem] = useState<FileProblem>(null)
  const [over, setOver] = useState(false)

  function take(f: File | undefined) {
    if (!f) return
    const p = checkFile(f, types, maxMb)
    setProblem(p)
    onChange(p ? null : f)
  }
  return (
    <div className="flex flex-col gap-3">
      <div
        onDragOver={(e) => { e.preventDefault(); setOver(true) }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); take(e.dataTransfer.files[0]) }}
        className={cn('flex flex-col items-center gap-1.5 rounded-xl border-[1.5px] border-dashed bg-muted/40 px-4 py-7 text-center', over ? 'border-primary bg-accent' : 'border-input')}
      >
        <button type="button" onClick={() => input.current?.click()} className="min-h-11 rounded-lg px-3 text-sm font-semibold text-primary underline-offset-4 hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none">
          {t('agent.dropTitle')}
        </button>
        <span className="text-xs text-muted-foreground">{t('agent.dropHelp', { types: `\u2066${types.join(', ').toUpperCase()}\u2069`, mb: maxMb, pages: maxPages })}</span>
        <input ref={input} type="file" hidden data-testid="file-input" onChange={(e) => take(e.target.files?.[0])} />
      </div>
      {problem && <p role="alert" className="text-sm text-destructive">{problem === 'type' ? t('agent.errType') : t('agent.errSize', { mb: maxMb })}</p>}
      {file && (
        <div className="flex items-center justify-between gap-3 rounded-lg border px-3 py-2">
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold" dir="ltr">{file.name}</p>
            <p className="text-xs text-muted-foreground">{(file.size / 1024 / 1024).toFixed(1)} MB</p>
          </div>
          <button type="button" aria-label={t('agent.removeFile')} onClick={() => { onChange(null); setProblem(null) }} className="flex size-11 items-center justify-center rounded-lg text-muted-foreground hover:bg-muted"><X className="size-4" aria-hidden /></button>
        </div>
      )}
    </div>
  )
}
