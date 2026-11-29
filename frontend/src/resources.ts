import { useCallback, useEffect, useState } from 'react'
import { api } from './api/client'
import type { Experiment } from './api/schema'

type Loader<T> = (signal: AbortSignal) => Promise<T>
export type Resource<T> = ReturnType<typeof useResource<T>>

export function useResource<T>(loader: Loader<T> | null) {
  const [version, setVersion] = useState(0)
  const [response, setResponse] = useState<{
    loader: Loader<T>
    version: number
    data?: T
    error?: string
  }>()
  const refresh = useCallback(() => setVersion((value) => value + 1), [])

  useEffect(() => {
    if (!loader) return
    const controller = new AbortController()
    void loader(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setResponse({ loader, version, data })
      },
      (error: unknown) => {
        if (!controller.signal.aborted) {
          const message = error instanceof Error ? error.message : 'The API request failed.'
          setResponse({ loader, version, error: message })
        }
      },
    )
    return () => controller.abort()
  }, [loader, version])

  const current = response?.loader === loader ? response : undefined
  return {
    data: current?.data,
    error: current?.error,
    loading: Boolean(loader) && current?.version !== version,
    refresh,
  }
}

export function usePolling(active: boolean, loading: boolean, refresh: () => void) {
  useEffect(() => {
    if (!active || loading) return
    const timeout = window.setTimeout(refresh, 2000)
    return () => window.clearTimeout(timeout)
  }, [active, loading, refresh])
}

export function useExperimentReport(id?: string) {
  const load = useCallback((signal: AbortSignal) => api.results(id!, signal), [id])
  return useResource(id ? load : null)
}

export function useReleaseEvidence(id?: string) {
  const load = useCallback((signal: AbortSignal) => api.analysis(id!, signal), [id])
  return useResource(id ? load : null)
}

export function activeExperiment(experiment?: Experiment) {
  return experiment?.state === 'queued' || experiment?.state === 'running'
}

export function useLatestRealReport(mode?: 'flagsmith_ab') {
  const load = useCallback((signal: AbortSignal) => api.experiments(signal, 'real', 25), [])
  const list = useResource(load)
  const selected = list.data?.find((run) =>
    (!mode || run.config.mode === mode) && (run.progress.finished ?? 0) > 0,
  )
  const report = useExperimentReport(selected?.id)
  return {
    ...report,
    loading: report.loading || list.loading,
    error: list.error || report.error,
    refresh: list.error ? list.refresh : report.refresh,
  }
}
