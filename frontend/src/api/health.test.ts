import { afterEach, expect, test, vi } from 'vitest'
import { checkHealth } from './health'

afterEach(() => vi.unstubAllGlobals())

test('checks the health endpoint and accepts the API response', async () => {
  const fetchMock = vi.fn().mockResolvedValue(
    Response.json({ status: 'ok', service: 'modelshift-api' }),
  )
  vi.stubGlobal('fetch', fetchMock)

  await expect(checkHealth()).resolves.toBeUndefined()
  expect(fetchMock).toHaveBeenCalledWith(
    '/api/health',
    expect.objectContaining({ headers: { Accept: 'application/json' } }),
  )
})

test('rejects a failed HTTP response', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(null, { status: 503 })))

  await expect(checkHealth()).rejects.toThrow('HTTP 503')
})

test('rejects a response from an unexpected service', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(
    Response.json({ status: 'ok', service: 'another-api' }),
  ))

  await expect(checkHealth()).rejects.toThrow('Unexpected health response.')
})
