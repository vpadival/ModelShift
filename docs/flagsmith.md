# Flagsmith setup

Use the Flagsmith dashboard for setup. Confirm the project, target environment, and changes below before creating or changing live resources. The backend uses the official Python SDK for remote flag evaluation and a read-only Management API call for warehouse readiness. A CLI is optional.

## Configure the development environment

1. Open the target project and development environment in the Flagsmith dashboard. Create the following features and verify their values in that environment. [Flagsmith quick start](https://docs.flagsmith.com/getting-started/quick-start)

   | Feature | Type | Development setup |
   | --- | --- | --- |
   | `ai_model_variant` | Multivariate | Enable it. Set the base value to `baseline`. Add one variation with value and key `candidate`. Give it 50% weight for standalone identity bucketing, leaving the remainder on the base value. If you later use a native experiment, set standalone variation weights to 0% and manage allocations in that experiment. |
   | `active_model` | Remote config | Enable it and set the value to `baseline`. Set it to `candidate` only when you intentionally want that model outside experimental routing. |
   | `experiment_enabled` | Boolean | Start off. Enable in development when you are ready to preview multivariate routing. |
   | `fallback_enabled` | Boolean | Start off. This phase reports its state and fails explicitly on SDK outages. |

2. Copy the root `.env.example` to `.env`. Set `FLAGSMITH_SDK_ENVIRONMENT_KEY` to the target environment's SDK environment key. For Cloud, leave `FLAGSMITH_SDK_API_URL` unset to use the SDK default. For a local Flagsmith instance, use `http://127.0.0.1:8000/api/v1/`. Keep model values limited to the aliases in the table. [Flagsmith flag configuration](https://docs.flagsmith.com/managing-flags/core-management)
3. For the optional warehouse check, set `FLAGSMITH_MANAGEMENT_API_URL` to `https://api.flagsmith.com/api/v1/` for Cloud or the local instance's `/api/v1/` URL. Set `FLAGSMITH_MANAGEMENT_ENVIRONMENT_KEY` to the **public environment key** for the same project/environment. Set `FLAGSMITH_MANAGEMENT_API_KEY` to a separate **Organisation API token** with permission to read that environment's warehouse connection. The SDK key is for flag evaluation. The Organisation token authorizes Management API requests and belongs only in backend configuration. Keep both out of source control and browser variables. [Management API authentication](https://docs.flagsmith.com/integrating-with-flagsmith/flagsmith-api-overview/management-api/authentication)
4. From the project root, start the backend with the ignored env file:

   ```text
   uv --directory backend run --locked --no-managed-python --env-file ../.env uvicorn app.main:app --host 127.0.0.1 --port 8080 --reload
   ```

5. Call `GET /api/integrations/status`, `GET /api/flags`, and `GET /api/flags/evaluate?identifier=modelshift-demo`. Repeat with the same opaque ID to check a stable assignment under the same Flagsmith configuration. Use a stable account or anonymous ID for each caller, and keep personal data out of the query parameter. These are local diagnostic endpoints.

## Verify the native experiment warehouse

Open **Environment Settings → Warehouse** for the same development environment. The warehouse should show **Connected** before you rely on native experimentation. Flagsmith Cloud offers a managed warehouse. A self-hosted instance needs `EXPERIMENTATION_ENABLED=true` on the Flagsmith API and a supported warehouse. For a local trial, Flagsmith can store events in its own PostgreSQL database. [Cloud warehouse setup](https://docs.flagsmith.com/experimentation/connect-a-warehouse) · [Self-hosted setup](https://docs.flagsmith.com/experimentation/self-hosting)

With Management API configuration in place, `GET /api/integrations/status` checks Flagsmith's environment warehouse connection list. Native readiness requires a connected warehouse, a reachable SDK and the same public environment key in both settings. Missing management configuration, permission errors, and unsupported server versions leave warehouse readiness unknown. This read-only check sends no events. [Flagsmith experiment setup](https://docs.flagsmith.com/experimentation/set-up-with-a-coding-agent)

## Optional live smoke test

Point the env file at a development environment with all four flags configured. If a Management API token is set, the test also expects a connected warehouse. Set `$env:MODELSHIFT_FLAGSMITH_LIVE = '1'` in PowerShell or `export MODELSHIFT_FLAGSMITH_LIVE=1` in WSL2/Linux, then run from the project root:

```text
uv --directory backend run --locked --no-managed-python --env-file ../.env pytest tests/test_flagsmith_live.py
```

The smoke test reads environment flags, evaluates one transient identity twice, and checks warehouse readiness when configured. The standard pytest run skips this test.
