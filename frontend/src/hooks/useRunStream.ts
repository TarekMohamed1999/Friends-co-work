import { useEffect, useState } from 'react'

import { api, V1 } from '@/api/client'
import { RUN_DONE, type RunSnapshot } from '@/api/types'

/** Live state of a run over server-sent events. Every event carries the full state, so a reload or a
 * dropped connection just reconnects (and falls back to one plain read) without losing anything. */
export function useRunStream(runId: string | null, nonce = 0): RunSnapshot | null {
  const [run, setRun] = useState<RunSnapshot | null>(null)
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    if (!runId) {
      setRun(null)
      return
    }
    let stopped = false
    let timer: ReturnType<typeof setTimeout> | undefined
    const es = new EventSource(`${V1}/runs/${runId}/events`)
    es.addEventListener('state', (e) => {
      const snap = JSON.parse((e as MessageEvent).data) as RunSnapshot
      setRun(snap)
      if (RUN_DONE.includes(snap.status)) es.close()
    })
    es.onerror = () => {
      es.close()
      if (stopped) return
      void api
        .get<RunSnapshot>(`${V1}/runs/${runId}`)
        .then((snap) => {
          if (stopped) return
          setRun(snap)
          if (!RUN_DONE.includes(snap.status)) timer = setTimeout(() => setAttempt((a) => a + 1), 3000)
        })
        .catch(() => {
          if (!stopped) timer = setTimeout(() => setAttempt((a) => a + 1), 5000)
        })
    }
    return () => {
      stopped = true
      es.close()
      if (timer) clearTimeout(timer)
    }
  }, [runId, attempt, nonce])

  return run
}
