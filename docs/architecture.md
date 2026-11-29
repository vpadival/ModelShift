# Architecture

## Foundation

| Directory | Responsibility |
| --- | --- |
| `frontend/` | React, TypeScript, Vite, Tailwind CSS, and Lucide. The status shell calls the API through an HTTP client. |
| `backend/` | FastAPI application, Pydantic response schema, and pytest tests. |
| `datasets/` | Versioned synthetic support tasks and the scoring policy. |
| `scripts/` | Reserved for local development and demo scripts. |
| `docs/` | Architecture and API contracts. |

The browser requests the local API through the frontend origin. Vite proxies `/api/` to FastAPI on port 8080 by default. The backend accepts loopback hostnames and same-origin browser writes. Deployment beyond loopback requires a separately configured gateway and access policy.

FastAPI serves liveness without external dependencies. The frontend shows checking, reachable, or unavailable and lets the user recheck manually. The [API contract](api-contract.md) defines what counts as a successful response.

## Flagsmith integration

ModelShift uses the Flagsmith Python SDK in remote evaluation mode. It passes an opaque, stable application identifier to Flagsmith, which owns multivariate bucketing. It returns the SDK's flag states and picks a configured model alias. The integration can report SDK reachability and required flag presence independently of warehouse readiness, which it checks through a separate read-only Management API request.

Diagnostic evaluations are transient and emit no exposures. A Flagsmith outage or incomplete routing configuration returns an explicit error before any assignment can be produced. See the [Flagsmith setup guide](flagsmith.md) for the flag definitions, credential scopes, and warehouse checks.

## Inference

The inference service maps Flagsmith's `baseline` and `candidate` aliases to two backend-configured model IDs. The provider interface accepts a generation request and one validated model configuration. OpenAI and Groq use fixed API endpoints and separate backend credentials. The development mock is explicitly opt-in and its records are ineligible for benchmark and experiment analysis.

Comparison calls the two model configurations directly with the same generation settings and has no Flagsmith dependency. Routed inference records the assignment metadata alongside the provider outcome. The dedicated native benchmark path can record SDK events when enabled for an approved experiment.

SQLAlchemy persists inference metadata to SQLite. Prompts, model outputs and identity IDs are omitted from storage. See [inference setup](inference.md) for configuration and cost calculation.

## Release control and dashboard

- **Releases.** The backend creates proposals from completed real runs. The operator approves and applies changes separately. A durable lock, fresh Flagsmith reads and post-write verification guard apply and rollback. Management and provider credentials belong on the backend.
- **UI.** The dashboard provides routing diagnostics, inference, benchmark results, analyst recommendations, and operator-protected release controls and audit history.

## Benchmarking

One worker thread executes a SQLite-backed queue with one provider request in flight. It evaluates the versioned synthetic support tasks with a strict JSON scorer and persists each outcome. Paired runs go straight to both configured models. A/B runs use transient, stable synthetic identities with real Flagsmith allocation. Only explicitly authorized runs targeting an existing native experiment can enqueue native events. See the [benchmark guide](benchmark.md).
