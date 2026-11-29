// Types derived from the FastAPI OpenAPI component schemas.

export type BenchmarkAttempt = {
  sequence: number
  task_id: string
  category: "account_login" | "billing_refunds" | "technical_troubleshooting" | "product_information" | "orders_deliveries"
  identifier?: string | null
  model?: "baseline" | "candidate" | null
  model_id?: string | null
  variant_key?: string | null
  native_experiment_id?: number | null
  provider_called?: boolean
  status?: "running" | "completed" | "failed"
  score?: TaskScore
  latency_ms?: number | null
  usage?: TokenUsage | null
  output?: string | null
  estimated_cost_usd?: string | null
  error_code?: string | null
  exposure_queued?: boolean
  conversion_queued?: boolean
}

export type ComparisonOptions = {
  provider: "openai" | "groq" | "mock"
  baseline_model_id: string
  candidate_model_id: string
  model_ids: Array<string>
}

export type ComparisonRequest = {
  prompt: string
  temperature?: number | null
  max_output_tokens?: number
  baseline_model_id?: string | null
  candidate_model_id?: string | null
}

export type ComparisonResponse = {
  results: Array<InferenceResult>
  request_latency_ms: number
}

export type ErrorDetail = {
  code: string
  message: string
  retryable?: boolean
  retry_after_seconds?: number | null
}

export type Experiment = {
  id: string
  config: ExperimentConfigOutput
  state: "draft" | "queued" | "running" | "completed" | "failed" | "cancelled"
  created_at: string
  queued_at?: string | null
  started_at?: string | null
  finished_at?: string | null
  cancel_requested?: boolean
  stop_reason?: string | null
  snapshot?: ExperimentSnapshot | null
  progress: Progress
}

export type ExperimentConfigInput = {
  name: string
  mode?: "paired" | "flagsmith_ab"
  task_limit?: number
  ab_repetitions?: number
  temperature?: number | null
  max_output_tokens?: number
  max_requests?: number
  request_interval_seconds?: number
  max_estimated_usd?: number | string | null
  native_experiment_id?: number | null
}

export type ExperimentConfigOutput = {
  name: string
  mode?: "paired" | "flagsmith_ab"
  task_limit?: number
  ab_repetitions?: number
  temperature?: number | null
  max_output_tokens?: number
  max_requests?: number
  request_interval_seconds?: number
  max_estimated_usd?: string | null
  native_experiment_id?: number | null
}

export type ExperimentReport = {
  experiment: Experiment
  data_kind: "real" | "mock" | "unbound"
  overall: Metrics
  by_model: Record<string, Metrics>
  attempts: Array<BenchmarkAttempt>
}

export type ExperimentSnapshot = {
  baseline: ModelConfig
  candidate: ModelConfig
  timeout_seconds: number
  is_mock: boolean
  policy_sha256: string
  dataset_sha256: string
  evaluator_version: string
  task_ids: Array<string>
  flagsmith_target_sha256?: string | null
}

export type FlagEvaluation = {
  model: "baseline" | "candidate"
  source: "multivariate" | "active_model"
  experimental_assignment: boolean
  native_experiment_assignment: boolean
  flags: Record<string, FlagState>
  native_experiment_id?: number | null
}

export type FlagSnapshot = {
  flags: Record<string, FlagState>
  missing_flags: Array<string>
}

export type FlagState = {
  enabled: boolean
  value: string | number | boolean | null
  variant_key: string | null
}

export type GenerationRequest = {
  prompt: string
  temperature?: number | null
  max_output_tokens?: number
}

export type HTTPValidationError = {
  detail?: Array<ValidationError>
}

export type HealthResponse = {
  status: "ok"
  service: "modelshift-api"
}

export type InferenceMetadata = {
  id: string
  created_at: string
  model: "baseline" | "candidate"
  model_id: string
  provider_model_id?: string | null
  provider: "openai" | "groq" | "mock"
  source: "multivariate" | "active_model" | "comparison"
  variant_key?: string | null
  is_mock: boolean
  benchmark_eligible: boolean
  experimental_assignment: boolean
  native_experiment_assignment: boolean
  status: "succeeded" | "failed"
  latency_ms: number
  temperature: number | null
  max_output_tokens: number
  usage?: TokenUsage | null
  estimated_cost_usd?: string | null
  error?: ErrorDetail | null
}

export type InferenceRequest = {
  prompt: string
  temperature?: number | null
  max_output_tokens?: number
  identifier: string
}

export type InferenceResponse = {
  result: InferenceResult
  request_latency_ms: number
}

export type InferenceResult = {
  id: string
  created_at: string
  model: "baseline" | "candidate"
  model_id: string
  provider_model_id?: string | null
  provider: "openai" | "groq" | "mock"
  source: "multivariate" | "active_model" | "comparison"
  variant_key?: string | null
  is_mock: boolean
  benchmark_eligible: boolean
  experimental_assignment: boolean
  native_experiment_assignment: boolean
  status: "succeeded" | "failed"
  latency_ms: number
  temperature: number | null
  max_output_tokens: number
  usage?: TokenUsage | null
  estimated_cost_usd?: string | null
  error?: ErrorDetail | null
  output?: string | null
}

export type IntegrationStatus = {
  sdk: "not_configured" | "reachable" | "unavailable"
  required_flags_present: boolean | null
  missing_flags: Array<string>
  warehouse: "not_checked" | "not_configured" | "created" | "pending_connection" | "connected" | "errored" | "unavailable"
  native_warehouse_ready: boolean | null
}

export type Metrics = {
  attempted: number
  successful: number
  errors: number
  task_success_rate: number | null
  intent_accuracy: number | null
  action_accuracy: number | null
  escalation_accuracy: number | null
  format_compliance: number | null
  average_latency_ms: number | null
  p95_latency_ms: number | null
  error_rate: number | null
  input_tokens: number | null
  output_tokens: number | null
  input_usage_reported: number
  output_usage_reported: number
  provider_requests: number
  priced_requests: number
  estimated_total_cost_usd: string | null
  cost_per_success_usd: string | null
  attempts_by_category: Record<string, number>
  distinct_tasks_by_category: Record<string, number>
}

export type ReleaseEvidence = {
  experiment_id: string
  mode: 'paired' | 'flagsmith_ab'
  planned: number
  unassigned: number
  baseline_model: ModelConfig
  candidate_model: ModelConfig
  baseline: Metrics
  candidate: Metrics
  success_difference_pp: number | null
  baseline_success_interval: [number, number] | null
  candidate_success_interval: [number, number] | null
  matched_tasks: number
  paired_p_value: number | null
  average_latency_difference_ms: number | null
  p95_latency_difference_ms: number | null
  error_rate_difference_pp: number | null
  total_cost_difference_usd: string | null
  cost_per_success_difference_usd: string | null
  limitations: string[]
  promotion_blockers: string[]
}

export type ReleaseFlag = {
  feature_id: number
  state_id: number
  enabled: true
  value: 'baseline' | 'candidate'
}

export type ReleaseTarget = {
  environment: 'Demo Release'
  flag: 'active_model'
  fingerprint: string
  state: ReleaseFlag
  revision: string
  versioning: 'legacy' | 'v2'
}

type Recommendation = 'retain_baseline' | 'controlled_rollout' | 'promote_candidate' | 'collect_more_data'
type ReleaseStatus = 'proposed' | 'approved' | 'applying' | 'applied' | 'rejected' | 'stale' | 'failed' | 'rolling_back' | 'rolled_back'
export type ReleaseAction = 'approve' | 'reject' | 'apply' | 'rollback'

export type ReleaseProposal = {
  id: string
  experiment_id: string
  created_at: string
  updated_at: string
  status: ReleaseStatus
  evidence: ReleaseEvidence
  analyst_model_id: string
  interpretation: { recommendation: Recommendation; rationale: string; uncertainties: string[] }
  recommendation: Recommendation
  target: ReleaseTarget
  previous: ReleaseFlag
  desired: ReleaseFlag
  diff: string
  error_code: string | null
  applied_revision: string | null
  applied_state: ReleaseFlag | null
}

export type ReleaseAuditEvent = {
  sequence: number
  proposal_id: string
  at: string
  action: string
  status: ReleaseStatus
  error_code: string | null
}

export type ModelConfig = {
  alias: "baseline" | "candidate"
  model_id: string
  provider: "openai" | "groq" | "mock"
  input_usd_per_million?: string | null
  output_usd_per_million?: string | null
}

export type ModelListing = {
  alias: "baseline" | "candidate"
  model_id: string
  provider: "openai" | "groq" | "mock"
  input_usd_per_million?: string | null
  output_usd_per_million?: string | null
  is_mock: boolean
}

export type Progress = {
  planned: number
  attempted?: number
  finished?: number
}

export type TaskScore = {
  format_compliant?: boolean
  intent_correct?: boolean
  action_correct?: boolean
  escalation_correct?: boolean
  success?: boolean
}

export type TokenUsage = {
  input_tokens?: number | null
  output_tokens?: number | null
}

export type ValidationError = {
  loc: Array<string | number>
  msg: string
  type: string
  input?: unknown
  ctx?: Record<string, unknown>
}
