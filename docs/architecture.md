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

## Planned components

- **Model routing.** FastAPI will use the Flagsmith Python SDK to select one of two model configurations. A provider interface will keep inference calls independent of routing.
- **Evaluation.** Versioned datasets will feed a backend evaluation flow. SQLAlchemy and SQLite will store experiment runs and results.
- **Releases.** The backend will create release proposals from evaluation results. An explicit human approval will precede any flag change through the Flagsmith Management API or CLI. Management and provider credentials belong on the backend.
- **UI.** Add shadcn/ui components and Recharts as experiment and release screens need them.
