import { useCallback, useEffect, useRef, useState } from 'react'
import { QueryError } from './api/client'
import type { ApiError, Result } from './api/client'

type Task =
  | { kind: 'idle' }
  | { kind: 'pending'; source: Result['source'] }
  | { kind: 'canceled' }
  | { kind: 'failure'; message: string; detail?: ApiError; source: Result['source'] }

export function useQuery() {
  const [result, setResult] = useState<Result | null>(null)
  const [task, setTask] = useState<Task>({ kind: 'idle' })
  const active = useRef<AbortController | null>(null)

  const start = useCallback(async (source: Result['source'], load: (signal: AbortSignal) => Promise<Result>) => {
    active.current?.abort()
    const controller = new AbortController()
    active.current = controller
    setTask({ kind: 'pending', source })
    try {
      const next = await load(controller.signal)
      // Fixture imports cannot be aborted and a fetch may resolve during cancellation.
      if (active.current !== controller) return
      setResult(next)
      setTask({ kind: 'idle' })
    } catch (error) {
      if (active.current !== controller) return
      const detail = error instanceof QueryError ? error.detail : undefined
      const message = error instanceof Error ? error.message : 'The request could not be completed.'
      setTask({ kind: 'failure', source, message, detail })
    } finally {
      if (active.current === controller) active.current = null
    }
  }, [])

  const cancel = useCallback(() => {
    const controller = active.current
    active.current = null
    controller?.abort()
    setTask({ kind: 'canceled' })
  }, [])

  useEffect(() => () => {
    active.current?.abort()
    active.current = null
  }, [])

  return { result, task, start, cancel }
}
