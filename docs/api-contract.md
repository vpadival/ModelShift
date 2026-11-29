# API contract

## GET /api/health

Reports process liveness. A successful response means FastAPI can serve requests. This call requires no authentication, query parameters, or request body.

**Status** `200 OK`  
**Content type** `application/json`

```json
{
  "status": "ok",
  "service": "modelshift-api"
}
```

Both fields are required and have the literal values shown above. The browser displays an unavailable state for a network error, timeout, non-success status, or unexpected response.

FastAPI publishes the schema at `GET /openapi.json` and interactive docs at `GET /docs`. The liveness handler has no database, Flagsmith, or inference dependency.

## GET /api/integrations/status

Returns `200 OK` with independent Flagsmith SDK and warehouse checks. A successful HTTP response means the diagnostic ran.

| Field | Values |
| --- | --- |
| `sdk` | `not_configured`, `reachable`, or `unavailable` |
| `required_flags_present` | Boolean after a successful environment read, otherwise `null` |
| `missing_flags` | Missing required flag names after a successful read, otherwise an empty array |
| `warehouse` | `not_checked` without management configuration, `not_configured` for an empty connection list, or Flagsmith's `created`, `pending_connection`, `connected`, or `errored` state. Failed checks return `unavailable`. |
| `native_warehouse_ready` | `true` for a connected warehouse, `false` for a known non-ready state, or `null` when readiness is unknown |

## GET /api/flags

Returns `200 OK` with `flags` and `missing_flags`. The `flags` object contains environment-level states for the ModelShift flags that exist. Each state has `enabled`, `value`, and `variant_key` (`null` when the SDK returns no key). Use the identity endpoint for an assigned variation.

## GET /api/flags/evaluate

Pass `identifier` as a stable opaque ID, for example `/api/flags/evaluate?identifier=account-42`. The endpoint accepts 1–128 letters, digits, periods, underscores, colons, or hyphens. Invalid or absent input returns `422`.

A `200 OK` response contains:

| Field | Values |
| --- | --- |
| `model` | `baseline` or `candidate` |
| `source` | `multivariate` or `active_model` |
| `experimental_assignment` | Whether the ModelShift experiment used the multivariate value |
| `native_experiment_assignment` | Whether the selected variant has a key and SDK metadata confirming native enrollment |
| `native_experiment_id` | The SDK's native experiment ID for that keyed enrollment, otherwise `null` |
| `flags` | The four identity-evaluated flag states in the same shape as `GET /api/flags` |

ModelShift selects the multivariate result when `experiment_enabled` and `ai_model_variant` are enabled. If Flagsmith explicitly marks the identity as outside the native experiment, ModelShift uses `active_model`. A disabled or empty `active_model` uses the baseline. All four flags must exist. Evaluation is transient and sends no exposure events.

Both flag endpoints return `503` with a body such as `{"detail":{"code":"flagsmith_unavailable"}}` when a read fails. Error codes are `flagsmith_not_configured`, `flagsmith_unavailable`, `required_flags_missing`, or `invalid_model_value`. A failed request produces no model assignment. The three integration endpoints send `Cache-Control: no-store` for successful and integration-error responses.

## GET /api/models

Returns the two configured model entries in baseline, candidate order. Each entry includes `alias`, `model_id`, `provider` (`openai`, `groq`, or `mock`), `is_mock`, and optional USD price per million tokens for input and output. Invalid or missing backend configuration returns `503`.

## POST /api/inference

Send `identifier` using the same format as flag evaluation and a nonblank `prompt` of up to 32,768 characters. Optional `temperature` defaults to 0.2, accepts 0 through 2, and can be `null` to omit it. Optional `max_output_tokens` is an integer from 1 to 4096 and defaults to 256.

```json
{
  "identifier": "account-42",
  "prompt": "Explain feature flags in two sentences.",
  "temperature": 0.2,
  "max_output_tokens": 128
}
```

Flagsmith selects an alias using the same rules as `GET /api/flags/evaluate`. The alias maps to a configured provider model. Success returns `200` with `result` and `request_latency_ms`. The result includes the generated `output` and the metadata below.

## POST /api/inference/compare

Send the same generation fields, omitting `identifier`. Optional `baseline_model_id` and `candidate_model_id` select models from `GET /api/models/comparison-options` for this request. Omitted or null selections use the configured models. Unsupported IDs return `422` before either provider call. The selected IDs are recorded with the results. Prices are available only for models with rates in the configured pair.

Returns `200` with `results` in baseline, candidate order and `request_latency_ms` for the comparison. Both models receive the same prompt, temperature, and output limit, sequentially. Inspect each result's `status` and `error` to detect partial or total provider failure. Each result includes its own ID and has `source: "comparison"`. Comparisons evaluate no identity and emit no native exposure or conversion events.

## GET /api/models/comparison-options

Returns `provider`, the configured `baseline_model_id` and `candidate_model_id`, and an ordered, deduplicated `model_ids` list. The list contains the configured pair, built-in Chat Completions options for that provider, and any additional backend-approved IDs from `MODELSHIFT_COMPARISON_MODEL_IDS`. Provider account permissions and quotas still apply.

## GET /api/inference/{id}

Returns stored metadata by UUID. The POST result includes the same metadata plus `output`. Metadata includes:

- Model alias, configured model ID, provider-reported model ID when available, provider name, source, and variant key when selected.
- Status, creation time, temperature, output limit, and elapsed `latency_ms` through provider completion. Routed latency includes Flagsmith evaluation. The POST response's `request_latency_ms` also includes SQLite persistence.
- Provider-reported `usage` with `input_tokens` and `output_tokens` when supplied. `estimated_cost_usd` is a decimal string and is `null` if either rate or token count is missing.
- `is_mock`, `benchmark_eligible`, `experimental_assignment`, and `native_experiment_assignment`. Mock and failed records are ineligible. Native assignment describes Flagsmith enrollment metadata.

The backend stores metadata for both successful and failed provider attempts. The lookup returns `404` for an unknown UUID. Prompt, output, and identity are omitted from SQLite.

## Inference errors

Application inference errors return a `detail` object with a stable `code`, a `message`, `retryable`, and nullable `retry_after_seconds`. A routed failure has an `inference_id` after metadata is saved. Invalid request data returns HTTP `422` with field locations, messages, and types. Submitted input values are omitted. Use the same origin for browser API writes and a loopback host for this local application.

| HTTP status | Inference errors |
| --- | --- |
| 403 | `cross_origin_write` when a browser attempts an API write from another origin |
| 404 | `inference_not_found` |
| 429 | `provider_rate_limited` or `provider_quota_exceeded` |
| 500 | `inference_storage_failed` |
| 502 | Transport failure, provider rejection, or invalid or empty provider response. `provider_output_limit` indicates a token limit was reached before any answer text was generated. |
| 503 | Invalid inference configuration or Flagsmith routing error |
| 504 | `provider_timeout` |

## Experiment endpoints

| Method and path | Behavior |
| --- | --- |
| `POST /api/experiments` | Create a draft, returning `201`. |
| `GET /api/experiments` | List by newest first with `limit` (1–100), `offset`, and optional `data_kind=real\|mock\|all`. Drafts appear in the default `all` view. |
| `GET /api/experiments/{id}` | Read state, progress, configuration, frozen run snapshot, and stop reason. |
| `PUT /api/experiments/{id}` | Replace a draft's configuration. |
| `DELETE /api/experiments/{id}` | Delete a draft, returning `204`. Queued, running, and historical runs are retained. |
| `POST /api/experiments/{id}/run` | Queue a draft, returning `202`. Full queue or state conflicts return `409`. |
| `POST /api/experiments/{id}/cancel` | Cancel a queued job or request cancellation after the current attempt on a running job. |
| `GET /api/experiments/{id}/results` | Return the experiment, `data_kind`, overall metrics, metrics grouped by model or unassigned, and saved attempts. |
| `GET /api/experiments/{id}/export` | Download that report as JSON. |

Create and update accept `name`, `mode` (`paired` or `flagsmith_ab`), `task_limit` (1–100), `ab_repetitions` (1–10, default 2), `temperature` (default null), `max_output_tokens` (default 1024), `max_requests` (1–1000, default 200), `request_interval_seconds` (0–120, default 0), optional `max_estimated_usd`, and optional `native_experiment_id` for approved native A/B traffic. State and progress remain available after restart. A completed run may contain failed attempts. See [metric definitions, budgets, and native approval](benchmark.md).

## Release analysis and control

Counts, rates, latency, estimated cost and uncertainty are calculated from persisted attempts in completed real benchmarks. Unavailable numbers are JSON `null`. USD decimals are strings.

| Method and path | Request | Response |
| --- | --- | --- |
| `GET /api/experiments/{experiment_id}/analysis` | Experiment UUID | Deterministic evidence with model snapshots, per-arm metrics, candidate-minus-baseline differences, Wilson intervals, paired test details, benchmark limits and promotion blockers. |
| `GET /api/releases/state` | Operator header | Current Demo Release `active_model` target, enabled status, value, revision and `versioning` (`legacy` or `v2`). |
| `GET /api/releases/proposals` | Operator header | Up to 50 proposals, most recently updated first. |
| `POST /api/releases/proposals` | Operator header and `{"experiment_id":"<uuid>"}` | HTTP 201 with the recommendation, evidence snapshot, previous and desired states, and human-readable diff. |
| `POST /api/releases/proposals/{id}/decision` | Operator header and `{"decision":"approve","confirmed":true}` or `{"decision":"reject","confirmed":true}` | Updated proposal. Advisory proposals can be rejected. |
| `POST /api/releases/proposals/{id}/apply` | Operator header and `{"confirmed":true}` | Proposal in `applied` after a fresh Flagsmith read confirms and records `applied_state` and `applied_revision`. |
| `POST /api/releases/proposals/{id}/rollback` | Operator header and `{"confirmed":true}` | Proposal in `rolled_back` after Flagsmith confirms the saved previous state. |
| `GET /api/releases/audit` | Operator header | Up to 100 events, newest first. Each includes sequence, proposal ID, action, status, timestamp and any error code. |

The operator header is `X-ModelShift-Operator` and the backend setting is `MODELSHIFT_OPERATOR_KEY`. Statuses are `proposed`, `approved`, `applying`, `applied`, `rejected`, `stale`, `failed`, `rolling_back`, and `rolled_back`. Standard API errors include HTTP 401 for bad operator credentials, 409 for ineligible runs or invalid transitions, 422 for invalid bodies, 502 for upstream or verification failures, and 503 for missing release configuration. See the [release guide](releases.md).
