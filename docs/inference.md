# Inference setup

Add the inference settings from the root `.env.example` to your existing ignored `.env`. Keep provider credentials in backend environment variables. Both model configurations share a provider and the same generation request.

## Real provider

Set `MODELSHIFT_INFERENCE_PROVIDER=openai` and supply `OPENAI_API_KEY`. Set `MODELSHIFT_BASELINE_MODEL_ID` and `MODELSHIFT_CANDIDATE_MODEL_ID` to Chat Completions model IDs available to your account. Examples are `gpt-4.1-mini` and `gpt-4.1-nano`. To compare models that require their default sampling behavior, send `"temperature": null` to omit the temperature for both. [Chat Completions reference](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)

The provider connect and read timeouts default to 30 seconds. Set `MODELSHIFT_PROVIDER_TIMEOUT_SECONDS` to a value from 1 to 120. The backend reports timeouts and rate limits and forwards a numeric `Retry-After` when provided. Clients decide whether to retry.

Set both `*_INPUT_USD_PER_MILLION` and `*_OUTPUT_USD_PER_MILLION` for each model to estimate costs. The estimate is the sum of the corresponding token counts multiplied by those rates, divided by one million. It uses the configured rates as written, including for cached input tokens. Usage and estimates can be `null`. The backend uses provider-reported counts without approximation.

## Development mock

```dotenv
MODELSHIFT_APP_ENV=development
MODELSHIFT_INFERENCE_PROVIDER=mock
MODELSHIFT_BASELINE_MODEL_ID=mock-baseline
MODELSHIFT_CANDIDATE_MODEL_ID=mock-candidate
```

The mock produces deterministic output with a `[MOCK]` prefix. Every mock record has `is_mock: true` and `benchmark_eligible: false`, with no token counts or cost. Test mode also permits the mock. Production mode rejects it.

## Run and test

From the repository root, run `uv --directory backend sync --locked --no-managed-python`, then start the backend:

```powershell
uv --directory backend run --locked --no-managed-python --env-file ../.env uvicorn app.main:app --host 127.0.0.1 --port 8080 --reload
```

If port 8080 is occupied, use `--port 8081` and use 8081 in the URLs below. Open [Swagger UI](http://127.0.0.1:8080/docs) or send a comparison in PowerShell:

```powershell
$body = @{ prompt = 'Summarize how leaves change color in autumn.' } | ConvertTo-Json
Invoke-RestMethod http://127.0.0.1:8080/api/inference/compare -Method Post -ContentType 'application/json' -Body $body
```

For routed inference, call `POST /api/inference` with the same prompt and an opaque `identifier`. It requires the four Flagsmith flags. For historical metadata, use the result's ID with `GET /api/inference/{id}`. The default SQLite file is `backend/modelshift.sqlite3`. Automated inference tests mock the provider transport and use temporary SQLite databases.
