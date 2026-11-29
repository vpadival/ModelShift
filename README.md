# ModelShift

ModelShift is a WeMakeDevs Flagsmith Toggle Wars project for experimenting with AI model configurations and managing releases with human approval. It includes a React dashboard, Flagsmith-backed routing, real and mock inference, and a SQLite-backed benchmark and release workflow.

## Prerequisites

- Node.js 24 LTS with npm
- Python 3.12–3.14 and `uv`

Run the commands from the repository root. Open separate terminals for the frontend and backend. In WSL2, run both services inside the same distro and install their dependencies there.

### Windows PowerShell

Install dependencies:

```powershell
uv --directory backend sync --locked --no-managed-python
npm.cmd --prefix frontend ci
```

Backend terminal:

```powershell
$modelShiftEnvFile = (Resolve-Path -LiteralPath .env).Path.Replace('\', '/')
uv --directory backend run --locked --no-managed-python --env-file "$modelShiftEnvFile" uvicorn app.main:app --host 127.0.0.1 --port 8080 --reload
```

Frontend terminal:

```powershell
npm.cmd --prefix frontend run dev
```

### WSL2 or Linux

Install dependencies:

```bash
uv --directory backend sync --locked --no-managed-python
npm --prefix frontend ci
```

Backend terminal:

```bash
uv --directory backend run --locked --no-managed-python --env-file "$(pwd)/.env" uvicorn app.main:app --host 127.0.0.1 --port 8080 --reload
```

Frontend terminal:

```bash
npm --prefix frontend run dev
```

Open the [frontend](http://127.0.0.1:5173). Check the [direct health endpoint](http://127.0.0.1:8080/api/health) or [interactive API docs](http://127.0.0.1:8080/docs).

For app workflows, copy the root `.env.example` to `.env` if you have not already created one. For a liveness-only check, omit `--env-file` and its argument. To point Vite at a different backend, edit `MODELSHIFT_API_TARGET` and restart Vite. See [Flagsmith setup](docs/flagsmith.md) for feature evaluation credentials and the Cloud or self-hosted configuration. A local Flagsmith instance uses port 8000 by default.

If port 8080 is in use, change Uvicorn's `--port` to a free port and set `MODELSHIFT_API_TARGET` to the matching URL before starting Vite. For example, use `--port 8081` and `MODELSHIFT_API_TARGET=http://127.0.0.1:8081` in the root `.env`.

## Checks

In PowerShell, use `npm.cmd` in place of `npm`.

```sh
npm --prefix frontend run lint
npm --prefix frontend test
npm --prefix frontend run build
uv --directory backend run --locked --no-managed-python ruff check
uv --directory backend run --locked --no-managed-python ruff format --check
uv --directory backend run --locked --no-managed-python pytest
```

See the [dashboard guide](docs/frontend.md), [architecture](docs/architecture.md), [API contract](docs/api-contract.md), [inference setup](docs/inference.md), [benchmark guide](docs/benchmark.md), [native Flagsmith setup](FLAGSMITH_SETUP.md), and [Demo Release setup](docs/releases.md).
