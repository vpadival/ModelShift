# AI analysis and Demo Release

## Configure the demo environment

1. In your approved Flagsmith project, choose a separate environment named **Demo Release**. The environment must use legacy feature versioning and have no Flagsmith change-request requirement. Set `active_model` to enabled with the string value `baseline`. Keep multivariate allocation in the experiment environment.
2. Set `FLAGSMITH_MANAGEMENT_API_URL` to the management base ending in `/api/v1/`. Set `FLAGSMITH_MANAGEMENT_API_KEY` to an organisation token that can read the environment, list its experiments, and update that environment’s feature state. Use scoped permissions where available. Self-hosted development can use HTTP over loopback.
3. In the repository root `.env`, set `MODELSHIFT_RELEASE_ENVIRONMENT_KEY` to the Demo Release public environment key and `MODELSHIFT_RELEASE_FEATURE_ID` to the numeric feature ID of `active_model`. The SDK and the management environment keys for experimentation still point at the experiment environment. With a server-side SDK key, set `FLAGSMITH_MANAGEMENT_ENVIRONMENT_KEY` to its corresponding public environment key.
4. Generate a random operator key and set it as `MODELSHIFT_OPERATOR_KEY` before restarting FastAPI. Enter it in the dashboard’s **Operator access** form. The dashboard keeps it in tab memory. The backend keeps the provider and Flagsmith Management API keys. Bind the development server to loopback and use TLS if proxying operator requests remotely.
5. Configure the real provider, baseline and candidate IDs, and USD-per-million-token prices used by the benchmark. Missing prices or usage prevent promotion. In **AI Analyst**, select a completed run and generate a proposal. In **Release control**, review its diff and approve, apply, or roll back as separate steps. **Audit history** records the results.

[Flagsmith Management API](https://docs.flagsmith.com/integrating-with-flagsmith/flagsmith-api-overview/management-api) · [Authentication](https://docs.flagsmith.com/integrating-with-flagsmith/flagsmith-api-overview/management-api/authentication) · [Feature-state writes and versioning rules](https://github.com/Flagsmith/flagsmith/blob/main/api/features/views.py)

## How the recommendation is gated

The analyst sends aggregate evidence to the configured baseline LLM. It validates the response against a fixed schema. Raw dataset prompts, benchmark responses and experiment names stay local. The server derives the proposal’s target and values from its allowlist and measured results.

A promotion requires a completed real paired run with at least 20 matched tasks, all planned attempts assigned, at least a five percentage-point improvement in exact success and a two-sided exact McNemar p-value at most 0.05. Candidate error rate may rise by at most two percentage points. Mean latency, P95 latency and cost per success must all be available and no more than 125% of baseline. Both aliases must match the benchmark’s provider and model IDs. Failed attempts remain in the denominator. Wilson intervals describe arm-level uncertainty. Reused task patterns weaken independence, and these synthetic scores give limited evidence about real support traffic.

`retain_baseline`, `collect_more_data`, and `controlled_rollout` are advisory. Rollout percentages require a separate workflow. A blocked promotion becomes a `collect_more_data` proposal with the blocked criteria recorded. Applying a proposal updates the Demo Release default. Existing inference routes still serve the SDK environment in `FLAGSMITH_SDK_ENVIRONMENT_KEY`.

## Apply, recover and roll back

ModelShift stores the previous and desired default states and checks the current revision and state immediately before writing. It checks Flagsmith’s experiment list and stops if the flag is locked or if the list cannot be verified. Apply and rollback read back the result. The legacy Management API has no documented conditional update on this endpoint, so external writes can race between the read and write. The SQLite lock serializes ModelShift writes sharing the same experiment database.

If a write times out, reports an ambiguous error or cannot be verified, ModelShift records `release_write_uncertain` and retains the lock. A process interruption retains the lock and its `applying` or `rolling_back` audit trail. Stop the backend and inspect the Demo Release flag and upstream history. Resolve the remote state with a separately authorized manual change if necessary. Once verified, back up the experiment database and remove the singleton row from its `release_write_lock` table using SQLite. Keep the original proposal and audit rows for diagnosis and create a fresh proposal. Restart alone retains the lock.
