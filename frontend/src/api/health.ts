export const healthPath = '/api/health'

export async function checkHealth(signal?: AbortSignal): Promise<void> {
  const timeout = AbortSignal.timeout(5_000)
  const response = await fetch(healthPath, {
    headers: { Accept: 'application/json' },
    cache: 'no-store',
    signal: signal ? AbortSignal.any([signal, timeout]) : timeout,
  })

  if (!response.ok) {
    throw new Error(`Health check failed (HTTP ${response.status}).`)
  }

  const result: unknown = await response.json()
  if (
    typeof result !== 'object' ||
    result === null ||
    !('status' in result) ||
    result.status !== 'ok' ||
    !('service' in result) ||
    result.service !== 'modelshift-api'
  ) {
    throw new Error('Unexpected health response.')
  }
}
