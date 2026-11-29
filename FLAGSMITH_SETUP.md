# Native Flagsmith experimentation

## Verified state on November 29, 2026

Read-only checks targeted **ModelShift** (Flagsmith project **57031**), **Development**, with v2 feature versioning. The SDK key resolves to Development and differs from the Demo Release key.

| Check | Observed |
| --- | --- |
| Flagsmith CLI | Installed the official, checksum-verified Windows binary v2.0.0 in the ignored workspace cache. Both authenticated `feature get ai_model_variant` and a direct `flagsmith api` feature read returned the expected feature ID. |
| Python SDK | Installed `flagsmith 6.7.0`. The documented experimentation minimum is `6.3.0`. The installed version exposes `track_exposure_event`, `track_event`, and a bounded `close` that drains the event buffer. |
| Flags and routing | All four required flags were present. Two transient reads with the same synthetic identity returned Baseline through `active_model`. Analytics and experiment events were disabled throughout the probe. |
| Experiment flag | `ai_model_variant` (**308927**) is enabled and multivariate. Its control value is `baseline` with reserved key `control`. Variation **39352** has key `Variant_1` and value `candidate`. Development already allocates 50% to that variation and the remainder to control in its environment default. |
| Routing gate | `experiment_enabled` is off. `active_model` is enabled with `baseline`. The separate Demo Release environment was outside the scope of these checks. |
| Warehouse | The Management API returned one Flagsmith-managed warehouse in `pending_connection`. ModelShift reported `native_warehouse_ready=false` when checked against the verified Development key. |
| Metric and experiment | The metrics list contained no `task_success` metric. The Development experiment list was empty. |
| Model provider | The worker's Python HTTP stack reached Groq and received HTTP 401 on a request without authentication. Model access, account rate limits, and live inference remain to be checked before traffic. |
| Event instrumentation | 34 SDK integration and benchmark tests passed. An intercepted SDK transport confirmed that the worker drains a pending exposure and conversion with the same identity. Warehouse delivery remains unverified. |

The root `.env` still needs `FLAGSMITH_MANAGEMENT_ENVIRONMENT_KEY` for the running backend to report Development warehouse readiness. Set it to the same public Development key as `FLAGSMITH_SDK_ENVIRONMENT_KEY`. Keep `MODELSHIFT_BENCHMARK_NATIVE_EVENTS` unset until the smoke traffic is approved. The Management API token stays on the backend.

## Proposed changes for approval

Apply these changes only in **ModelShift / Development**. No resource changes or event traffic were performed during preflight.

1. In **Environment Settings → Warehouse**, use the existing connection's **Send your first event** action once. This is a Flagsmith warehouse diagnostic. Wait for **Connected**. Flagsmith notes that the first event can take hours to appear. If the status remains pending or becomes errored, stop and record the blocker. [Connect a Warehouse](https://docs.flagsmith.com/experimentation/connect-a-warehouse)
2. Create the **task_success** experiment metric. Use event `task_success`, aggregation `occurrence`, direction `up`, and definition version `1`. If the metric already exists by then, match those settings before reusing it.
3. Create **ModelShift Northstar Desk — 50/50** on `ai_model_variant` with **100% rollout within Development**, unless an approved audience restriction is available. Set control to the string `baseline`, and assign candidate variation **39352** 50%. Flagsmith assigns the other 50% to control. Use `task_success` as the primary metric, with expected direction **increase**. Reuse the existing keyed variation.
4. Once the warehouse is connected and a provider preflight for both model IDs succeeds, start the experiment, verify its running status, then enable the existing **Development** `experiment_enabled` flag. This switches eligible Development requests to experiment routing. Flagsmith locks the experiment flag when the experiment starts. Use an isolated smoke window if Development has other users. Keep `active_model` at `baseline`.
5. After the smoke results are verified, turn the Development routing gate off if the experiment is waiting for a decision about larger traffic. Confirm that routed evaluation returns to `active_model`. Any eventual experiment completion or rollout decision is a separate release action.

**Hypothesis.** On the Northstar Desk synthetic support tasks, `candidate` will increase the share of exposed synthetic identities whose response passes exact intent, action, escalation, and format checks compared with `baseline`. Latency, execution errors, and estimated cost are secondary ModelShift measures. The smoke run tests instrumentation and allocation coverage. A larger, separately approved run is needed to assess the hypothesis.

### Reproduce the checks

Install the [official CLI release](https://github.com/Flagsmith/flagsmith-cli/releases/tag/v2.0.0) and run `flagsmith --version`. The Flagsmith guide requires CLI v2 or later. This Windows checkout can also use the verified binary in `backend/.pytest_cache/flagsmith-cli-v2.0.0/`. The backend uses the installed Python SDK for flag evaluation and event buffering.

From the repository root in PowerShell:

```powershell
$modelShiftEnvFile = (Resolve-Path -LiteralPath .env).Path.Replace('\', '/')
uv --directory backend run --locked --no-managed-python --env-file "$modelShiftEnvFile" python -c "import importlib.metadata; print(importlib.metadata.version('flagsmith'))"
uv --directory backend run --locked --no-managed-python --env-file "$modelShiftEnvFile" uvicorn app.main:app --host 127.0.0.1 --port 8081 --reload
```

Use the backend port configured for your checkout. Open `GET /api/integrations/status` and confirm the SDK status and warehouse state. Check the environment SDK selection in **Flagsmith → ModelShift → Development → Environment Settings**. With an authenticated Flagsmith CLI, the Management API GET paths for the same check are `/api/v1/environments/<development-key>/`, `.../warehouse-connections/`, `.../featurestates/?feature_name=ai_model_variant`, `.../experiment-metrics/`, and `.../experiments/`. Use `flagsmith api` for these reads and the project feature endpoints to verify the candidate key and ID. [Flagsmith coding-agent setup](https://docs.flagsmith.com/experimentation/set-up-with-a-coding-agent)

### Run the approved smoke

Create the resource in the Flagsmith dashboard or use the Management API documented in the coding-agent guide. Its metric and experiment collection endpoints accept POST. The start action is `POST /api/v1/environments/<development-key>/experiments/<native-id>/start/`. Verify the returned experiment is running before proceeding. Never send events through a guessed endpoint.

After approval, set `MODELSHIFT_BENCHMARK_NATIVE_EVENTS=1` in the backend environment and restart FastAPI. Set the current Development warehouse key as described above. Confirm the provider account supports the two configured models and the approved rate and spend. Run one ordinary generation on each model before the smoke. The proposed initial cap is **20 requests** and **$0.05 estimated spend**. The app's budget check uses actual reported usage after inference and can overshoot by one request. A hard billing ceiling belongs at the provider.

In ModelShift create a real **Flagsmith A/B** run with the following settings, replacing the example native ID with the verified running Flagsmith experiment ID.

```json
{
  "name": "Native Development smoke",
  "mode": "flagsmith_ab",
  "native_experiment_id": 123,
  "task_limit": 5,
  "ab_repetitions": 4,
  "max_requests": 20,
  "request_interval_seconds": 12,
  "temperature": null,
  "max_output_tokens": 2048,
  "max_estimated_usd": "0.05"
}
```

Submit those fields to `POST /api/experiments`, then queue with `POST /api/experiments/<local-id>/run`. Poll `GET /api/experiments/<local-id>/results` until terminal. Five tasks cover the five support categories. Each slot uses a stable identity derived from the local run ID, task ID and repetition. A 50/50 split is an allocation probability and 20 identities may produce uneven counts.

### Verify delivery and compare results

- The worker records exposure only after serving model text for a keyed enrollment in the approved native experiment. It sends `task_success` only for a deterministic pass on the same identity. Its `finally` block calls the installed SDK's `close(timeout_seconds=10)` before the worker finalizes the run. A separately written short-lived Python event script can use the documented `EventProcessorConfig(max_buffer_items=1)`. Verify warehouse receipt independently of queued markers and drain completion. [Run an Experiment](https://docs.flagsmith.com/experimentation/run-an-experiment)
- In the Flagsmith experiment Results view, confirm exposures for both `control` and `Variant_1`. After acquisition, use the documented `POST .../experiments/<native-id>/results/refresh/` action if required, then read `GET .../experiments/<native-id>/results/`. The refresh action has a five-minute cooldown. Compare positive local conversion counts with native occurrence counts. If the evaluator confirms zero successes, zero conversion events are expected and the positive conversion path remains unverified. Never send a fabricated success.
- Compare the same time window and arm keys. ModelShift stores attempts and provider failures, including unassigned rows. Flagsmith's metric uses exposed identities, and native results can lag. Repeated or unrelated Development traffic can also change native totals. Use the queued per-arm exposure and conversion counts as the comparable local subset. Keep also the full local success denominator and execution-error rates.
- Run larger traffic only after confirming both arms, native receipt, provider account limits, and an approved cap. When blocked on the warehouse, keep native event opt-in off. Ordinary routed inference and local evaluation can continue. A local benchmark without a native ID does not verify Flagsmith's warehouse, exposure, conversion, or results pipeline.
