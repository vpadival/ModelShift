import { afterEach, expect, test, vi } from 'vitest'
import { api, ApiError } from './client'

afterEach(() => vi.unstubAllGlobals())

test('uses the distinct OpenAPI request shapes for routed and paired inference', async () => {
  const fetchMock = vi.fn().mockImplementation(() => Promise.resolve(Response.json({})))
  vi.stubGlobal('fetch', fetchMock)
  const generation = { prompt: 'Test prompt', temperature: null, max_output_tokens: 64 }

  await api.inference({ ...generation, identifier: 'synthetic-42' })
  await api.compare(generation)

  const [routed, paired] = fetchMock.mock.calls
  expect(routed[0]).toBe('/api/inference')
  expect(JSON.parse(routed[1].body)).toEqual({ ...generation, identifier: 'synthetic-42' })
  expect(paired[0]).toBe('/api/inference/compare')
  expect(JSON.parse(paired[1].body)).toEqual(generation)
})

test('uses server pagination and data-kind filtering for experiments', async () => {
  const fetchMock = vi.fn().mockResolvedValue(Response.json([]))
  vi.stubGlobal('fetch', fetchMock)
  await api.experiments(new AbortController().signal, 'real', 13, 12)
  expect(fetchMock).toHaveBeenCalledWith('/api/experiments?data_kind=real&limit=13&offset=12',
    expect.objectContaining({ cache: 'no-store' }))
})

test('retrieves comparison options and submits the selected pair', async () => {
  const fetchMock = vi.fn().mockImplementation(() => Promise.resolve(Response.json({})))
  vi.stubGlobal('fetch', fetchMock)
  await api.comparisonOptions(new AbortController().signal)
  const request = { prompt: 'Compare', baseline_model_id: 'openai/gpt-oss-20b', candidate_model_id: 'qwen/qwen3.8-27b' }
  await api.compare(request)

  expect(fetchMock.mock.calls[0][0]).toBe('/api/models/comparison-options')
  expect(JSON.parse(fetchMock.mock.calls[1][1].body)).toEqual(request)
})

test('retains a stored inference ID from a structured provider error', async () => {
  const response = Response.json({
    detail: { code: 'provider_unavailable', message: 'Could not reach Groq.', inference_id: 'saved-id' },
  }, { status: 502 })
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response))
  await expect(api.inference({ prompt: 'Test', identifier: 'test-id' })).rejects.toMatchObject({
    status: 502, code: 'provider_unavailable', inferenceId: 'saved-id',
  })
})

test('shows the validation error without echoing the rejected input', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json({
    detail: [{ loc: ['body', 'task_limit'], msg: 'Must be greater than zero', input: 'private' }],
  }, { status: 422 })))
  await expect(api.createExperiment({ name: 'Example', task_limit: 0 }))
    .rejects.toEqual(new ApiError('task_limit: Must be greater than zero', 422))
})

test('accepts the draft delete endpoint’s empty response', async () => {
  const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }))
  vi.stubGlobal('fetch', fetchMock)
  await expect(api.deleteExperiment('draft-id')).resolves.toBeUndefined()
  expect(fetchMock).toHaveBeenCalledWith('/api/experiments/draft-id', expect.objectContaining({ method: 'DELETE' }))
})

test('uses separate, explicitly confirmed release actions without following redirects', async () => {
  const fetchMock = vi.fn().mockImplementation(() => Promise.resolve(Response.json({})))
  vi.stubGlobal('fetch', fetchMock)

  await api.changeProposal('test-operator', 'proposal-id', 'approve')
  await api.changeProposal('test-operator', 'proposal-id', 'apply')
  await api.changeProposal('test-operator', 'proposal-id', 'rollback')

  expect(fetchMock.mock.calls.map(([path, options]) => [
    path, options.method, options.redirect, options.headers['X-ModelShift-Operator'],
    JSON.parse(options.body),
  ])).toEqual([
    ['/api/releases/proposals/proposal-id/decision', 'POST', 'error', 'test-operator', { decision: 'approve', confirmed: true }],
    ['/api/releases/proposals/proposal-id/apply', 'POST', 'error', 'test-operator', { confirmed: true }],
    ['/api/releases/proposals/proposal-id/rollback', 'POST', 'error', 'test-operator', { confirmed: true }],
  ])
})
