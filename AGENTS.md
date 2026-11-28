# ModelShift project conventions

- Keep the solo hackathon MVP small. Follow the requested phase and add dependencies when an implemented feature uses them.
- Keep React, TypeScript, and Tailwind in `frontend/`. Put browser HTTP calls in `frontend/src/api/`. Use strict TypeScript and handle loading and errors in the UI.
- Keep FastAPI and Pydantic in `backend/app/` and backend tests in `backend/tests/`. Keep API handlers thin and use typed response models.
- Use HTTP and JSON for the frontend/backend boundary. Put browser-facing API routes under `/api/` and update `docs/api-contract.md` when a contract changes.
- Use ports 5173 for Vite, 8080 for FastAPI, and 8000 for local Flagsmith if introduced.
- Keep Flagsmith management and provider credentials on the backend. Commit only example configuration and treat all `VITE_*` variables as public. Keep local SQLite files and sensitive dataset contents out of source control.
- Keep `frontend/package-lock.json` and `backend/uv.lock` alongside manifest changes. Use `npm ci` and `uv sync --locked` for repeatable installs.
- Cover behavior with Vitest or pytest. Run the relevant build, lint, and test commands from the README and report any command that could not run.
