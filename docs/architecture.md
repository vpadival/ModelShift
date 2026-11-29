# Architecture

## Foundation

| Directory | Responsibility |
| --- | --- |
| `frontend/` | React, TypeScript, Vite, Tailwind CSS, and Lucide. The status shell calls the API through an HTTP client. |
| `backend/` | FastAPI application, Pydantic response schema, and pytest tests. |
| `datasets/` | Reserved for versioned evaluation fixtures. |
| `scripts/` | Reserved for repeatable local development and demo scripts. |
| `docs/` | Architecture and API contracts. |

The browser requests `GET /api/health` from the frontend origin. Vite proxies `/api/` to FastAPI on port 8080 in development and preview. This keeps the HTTP contract independent of the backend host and avoids cross-origin setup in development. A future static deployment needs a reverse proxy that serves the frontend and forwards `/api/` on the same origin.

FastAPI serves liveness without external dependencies. The frontend shows checking, reachable, or unavailable and lets the user recheck manually. The [API contract](api-contract.md) defines what counts as a successful response.

## Flagsmith integration

ModelShift uses the Flagsmith Python SDK in remote evaluation mode. It passes an opaque, stable application identifier to Flagsmith, which owns multivariate bucketing. It returns the SDK's flag states and picks a configured model alias. The integration can report SDK reachability and required flag presence independently of warehouse readiness, which it checks through a separate read-only Management API request.

Diagnostic evaluations are transient and emit no exposures. A Flagsmith outage or incomplete routing configuration returns an explicit error before any assignment can be produced. See the [Flagsmith setup guide](flagsmith.md) for the flag definitions, credential scopes, and warehouse checks.

## Inference

The inference service maps Flagsmith's `baseline` and `candidate` aliases to two backend-configured model IDs. The provider interface accepts a generation request and one validated model configuration. OpenAI and Groq use fixed API endpoints and separate backend credentials. The development mock is explicitly opt-in and its records are ineligible for benchmark and experiment analysis.

Comparison calls the two model configurations directly with the same generation settings and has no Flagsmith dependency. Routed inference records the assignment metadata alongside the provider outcome. Native experiment events can be added at the point where real output is served and a conversion is defined.

SQLAlchemy persists inference metadata to SQLite. Prompts, model outputs and identity IDs are omitted from storage. See [inference setup](inference.md) for configuration and cost calculation.

## Planned components

- **Releases.** The backend will create release proposals from evaluation results. An explicit human approval will precede any flag change through the Flagsmith Management API or CLI. Management and provider credentials belong on the backend.
- **UI.** Add shadcn/ui components and Recharts as experiment and release screens need them.

## Benchmarking

One worker thread executes a SQLite-backed queue with one provider request in flight. It evaluates the versioned synthetic support tasks with a strict JSON scorer and persists each outcome. Paired runs go straight to both configured models. A/B runs use transient, stable synthetic identities with real Flagsmith allocation. Only explicitly authorized runs targeting an existing native experiment can enqueue native events. See the [benchmark guide](benchmark.md).
