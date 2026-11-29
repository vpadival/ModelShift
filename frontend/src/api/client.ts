import type {
  ComparisonOptions, ComparisonRequest, ComparisonResponse, Experiment, ExperimentConfigInput, ExperimentReport,
  FlagSnapshot, InferenceMetadata, InferenceRequest,
  InferenceResponse, IntegrationStatus, ModelListing,
  ReleaseAction, ReleaseAuditEvent, ReleaseEvidence, ReleaseProposal, ReleaseTarget,
} from './schema'

export class ApiError extends Error {
  readonly status: number
  readonly code?: string
  readonly inferenceId?: string

  constructor(message: string, status: number, code?: string, inferenceId?: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.inferenceId = inferenceId
  }
}

const errorLabels: Record<string, string> = {
  flagsmith_not_configured: 'Set the Flagsmith SDK environment key on the backend.',
  flagsmith_unavailable: 'The backend could not reach Flagsmith.',
  required_flags_missing: 'Set up the required ModelShift flags in Flagsmith.',
  invalid_model_value: 'Flagsmith returned an unsupported model alias.',
  invalid_inference_configuration: 'The inference provider or model configuration is incomplete.',
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  timeoutMs = 10_000,
): Promise<T> {
  const timeout = AbortSignal.timeout(timeoutMs)
  let response: Response
  try {
    response = await fetch(path, {
      ...options,
      headers: { Accept: 'application/json', ...options.headers },
      cache: 'no-store',
      signal: options.signal ? AbortSignal.any([options.signal, timeout]) : timeout,
    })
  } catch (error) {
    if (options.signal?.aborted) throw error
    throw new ApiError(
      timeout.aborted ? 'The API request timed out.' : 'The ModelShift API could not be reached.',
      0,
    )
  }

  if (response.status === 204) return undefined as T
  const payload: unknown = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = payload && typeof payload === 'object' && 'detail' in payload
      ? payload.detail
      : null
    if (Array.isArray(detail)) {
      const first = detail[0] as { loc?: unknown[]; msg?: unknown } | undefined
      const field = first?.loc?.at(-1)
      const message = typeof first?.msg === 'string' ? first.msg : 'Check the submitted fields.'
      throw new ApiError(field ? `${field}: ${message}` : message, response.status)
    }
    if (detail && typeof detail === 'object') {
      const code = 'code' in detail && typeof detail.code === 'string' ? detail.code : undefined
      const message = 'message' in detail && typeof detail.message === 'string'
        ? detail.message
        : code && errorLabels[code]
      const inferenceId = 'inference_id' in detail && typeof detail.inference_id === 'string'
        ? detail.inference_id
        : undefined
      throw new ApiError(message || `The API returned HTTP ${response.status}.`, response.status, code, inferenceId)
    }
    throw new ApiError(`The API returned HTTP ${response.status}.`, response.status)
  }
  if (payload === null) throw new ApiError('The API returned an unreadable response.', response.status)
  return payload as T
}

function write<T>(path: string, method: 'POST' | 'PUT', body?: unknown, timeout?: number) {
  return request<T>(path, {
    method,
    ...(body === undefined ? {} : {
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),
  }, timeout)
}

const experimentPath = (id: string) => `/api/experiments/${encodeURIComponent(id)}`
const releasesPath = '/api/releases'

function releaseRequest<T>(path: string, key: string, signal?: AbortSignal, body?: unknown) {
  return request<T>(`${releasesPath}${path}`, {
    signal,
    redirect: 'error',
    headers: {
      'X-ModelShift-Operator': key,
      ...(body === undefined ? {} : { 'Content-Type': 'application/json' }),
    },
    ...(body === undefined ? {} : { method: 'POST', body: JSON.stringify(body) }),
  }, 180_000)
}
export type DataKindFilter = 'all' | 'real' | 'mock'

export const api = {
  integrations: (signal: AbortSignal) => request<IntegrationStatus>('/api/integrations/status', { signal }, 25_000),
  flags: (signal: AbortSignal) => request<FlagSnapshot>('/api/flags', { signal }, 20_000),
  models: (signal: AbortSignal) => request<ModelListing[]>('/api/models', { signal }),
  comparisonOptions: (signal: AbortSignal) =>
    request<ComparisonOptions>('/api/models/comparison-options', { signal }),
  inference: (body: InferenceRequest) => write<InferenceResponse>('/api/inference', 'POST', body, 155_000),
  compare: (body: ComparisonRequest) => write<ComparisonResponse>('/api/inference/compare', 'POST', body, 260_000),
  inferenceRecord: (id: string, signal?: AbortSignal) =>
    request<InferenceMetadata>(`/api/inference/${encodeURIComponent(id)}`, { signal }),
  experiments: (signal: AbortSignal, dataKind: DataKindFilter = 'all', limit = 50, offset = 0) =>
    request<Experiment[]>(`/api/experiments?${new URLSearchParams({
      data_kind: dataKind, limit: String(limit), offset: String(offset),
    })}`, { signal }),
  experiment: (id: string, signal: AbortSignal) => request<Experiment>(experimentPath(id), { signal }),
  createExperiment: (body: ExperimentConfigInput) => write<Experiment>('/api/experiments', 'POST', body),
  editExperiment: (id: string, body: ExperimentConfigInput) => write<Experiment>(experimentPath(id), 'PUT', body),
  deleteExperiment: (id: string) => request<void>(experimentPath(id), { method: 'DELETE' }),
  runExperiment: (id: string) => write<Experiment>(`${experimentPath(id)}/run`, 'POST'),
  cancelExperiment: (id: string) => write<Experiment>(`${experimentPath(id)}/cancel`, 'POST'),
  results: (id: string, signal: AbortSignal) =>
    request<ExperimentReport>(`${experimentPath(id)}/results`, { signal }),
  exportUrl: (id: string) => `${experimentPath(id)}/export`,
  analysis: (id: string, signal: AbortSignal) =>
    request<ReleaseEvidence>(`${experimentPath(id)}/analysis`, { signal }),
  releaseState: (key: string, signal: AbortSignal) => releaseRequest<ReleaseTarget>('/state', key, signal),
  releaseProposals: (key: string, signal: AbortSignal) => releaseRequest<ReleaseProposal[]>('/proposals', key, signal),
  createProposal: (key: string, id: string) =>
    releaseRequest<ReleaseProposal>('/proposals', key, undefined, { experiment_id: id }),
  changeProposal: (key: string, id: string, action: ReleaseAction) => {
    const path = `/proposals/${encodeURIComponent(id)}`
    return action === 'approve' || action === 'reject'
      ? releaseRequest<ReleaseProposal>(`${path}/decision`, key, undefined, { decision: action, confirmed: true })
      : releaseRequest<ReleaseProposal>(`${path}/${action}`, key, undefined, { confirmed: true })
  },
  releaseAudit: (key: string, signal: AbortSignal) => releaseRequest<ReleaseAuditEvent[]>('/audit', key, signal),
}
