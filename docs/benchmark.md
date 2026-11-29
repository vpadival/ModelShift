# Support benchmark

The [Northstar Desk policy](../datasets/support_policy.md) and [100 labelled tasks](../datasets/support_tasks.jsonl) cover account and login, billing and refunds, technical troubleshooting, product information, and orders and deliveries. Tasks are selected round-robin across the five categories. A subset of five covers every category once. [Dataset limits](../datasets/README.md)

## Run locally

Start the existing backend with your `.env` file. From PowerShell, create a small paired draft, queue it, and poll progress:

```powershell
$api = 'http://127.0.0.1:8081/api/experiments'
$body = @{
    name = 'Support benchmark'
    mode = 'paired'
    task_limit = 5
    max_requests = 10
} | ConvertTo-Json
$experiment = Invoke-RestMethod $api -Method Post -ContentType 'application/json' -Body $body
Invoke-RestMethod "$api/$($experiment.id)/run" -Method Post
Invoke-RestMethod "$api/$($experiment.id)"
Invoke-RestMethod "$api/$($experiment.id)/results"
```

Use [mock inference settings](inference.md#development-mock) for a no-network paired run. The standard deterministic mock returns text with a mock marker, so its format compliance and task success are zero. It tests execution and persistence. All runs carry a real or mock data label once queued, and each report covers a single experiment and provider. The list endpoint can filter by either data kind.

## Modes and scoring

- **Paired.** Every selected task reaches both models with identical prompts and generation settings. The order alternates across tasks. This mode does not evaluate Flagsmith identities or send events.
- **Flagsmith A/B.** Each scheduled task slot uses a distinct deterministic ID derived from the run, task, and repetition. Every selected task appears once per repetition before assignment. The worker evaluates IDs through the SDK and executes the returned multivariate model. The schedule is independent of variants and never retries allocation to fill a cohort. Smaller samples can have uneven variant counts or coverage. The report includes both attempted and distinct task coverage by category and arm. Slots without an eligible multivariate route count as errors.
- **Exact evaluation.** Each model must return a JSON object containing only `intent`, `action`, and a boolean `escalation`. Duplicate fields, surrounding prose, Markdown and type coercion fail format validation. Each field is compared exactly.

Task success, intent accuracy, action accuracy, escalation accuracy, format compliance, and error rate use all **finished** attempts as the denominator, including routing, provider, and interrupted failures. Format failures score zero on all accuracy metrics. Errors count execution failures. Progress shows planned, attempted and finished separately, so unattempted work remains visible. Latency covers assignment, local processing, and the provider call through scoring. P95 is nearest rank. Missing durations are omitted from latency only.

A run with no completed inference attempts is marked failed. The report still contains its finished failure rows and denominators.

Token totals sum reported counts and include counts of reporting attempts. Estimated total cost is null when any attempted provider call lacks pricing or usage. Cost per success divides a fully known total by exact successes, when there are any.

## Worker and budgets

Use one local FastAPI process. The SQLite queue holds at most five waiting jobs and the worker runs one request at a time. Started attempts are saved in advance, then updated with their output, score, usage, and any error. Drafts can be edited and deleted. Queued jobs can be cancelled immediately. Running jobs stop after the in-flight attempt. Completed attempts remain available after cancellation.

On restart, queued work resumes using its frozen model and dataset configuration. An interrupted running job is marked failed, or cancelled if cancellation was pending. An interrupted attempt counts as an error. Running jobs are not replayed, which avoids duplicate provider calls or native events. Model IDs, rates, generation settings, selected tasks, dataset and policy digests, and the evaluator version are recorded. Provider credentials come from the current backend environment.

`max_requests` rejects oversized plans before queueing. `max_output_tokens` caps each provider call. The optional USD limit requires input and output pricing for both models. It stops further calls at the estimated threshold or when a call has unknown cost. Actual usage arrives after the call, so the estimate can overshoot by one request. Use a provider-side spend limit if you need a hard billing cap. The local database defaults to `backend/experiments.sqlite3`.

Set `request_interval_seconds` to pace larger runs against your provider quota. The optional delay is cancellable and excluded from attempt latency. A provider rate-limit response remains a failed attempt. Partial paired reports can have different sample sizes between models after cancellation or a budget stop.

## Native Flagsmith events

For native measurements, approve the target project, environment, and existing running experiment before enabling synthetic events. Set `MODELSHIFT_BENCHMARK_NATIVE_EVENTS=1` and pass that experiment's `native_experiment_id` on a real-provider `flagsmith_ab` draft. Configure the read-only warehouse check for the same public SDK environment key. If you override the SDK URL, also configure `FLAGSMITH_EVENTS_API_URL` as described in the official self-hosting guide. Create the native `task_success` occurrence metric and configure the experiment in Flagsmith through your approved workflow. ModelShift creates or starts no native experiments. [Warehouse checks](flagsmith.md) · [Flagsmith experimentation](https://docs.flagsmith.com/experimentation/run-an-experiment) · [Self-hosted events](https://docs.flagsmith.com/experimentation/self-hosting)

The worker checks warehouse readiness and confirms keyed enrollment in the requested experiment. It queues exposure after the assigned provider returns text, then queues `task_success` only after an exact score, using the same synthetic identity. Provider failures count in the local benchmark denominator. Native conversion rates use exposed identities and can differ from local rates. The SDK drains its event buffer on close before the worker finalizes the run, with a ten-second deadline. The report records queued SDK events. Warehouse receipt requires checking the Flagsmith dashboard.

## Smoke test results

The mock comparison finished four attempts across two tasks and recorded zero execution errors. Its mock text failed schema validation as expected. The real comparison used the configured Groq models and one task from each category.

| Model | Exact successes | Mean latency | P95 | Input tokens | Output tokens |
| --- | --- | --- | --- | --- | --- |
| `openai/gpt-oss-20b` | 5 of 5 | 882 ms | 956 ms | 6,334 | 618 |
| `openai/gpt-oss-120b` | 5 of 5 | 1,148 ms | 1,329 ms | 6,334 | 582 |

Both models returned valid JSON for every smoke task. Five tasks per model provide a connectivity and scoring check with limited coverage. The full 100-task run is pending. Smoke records are in the separate local `backend/benchmark-smoke.sqlite3` database.

The live, read-only Flagsmith SDK test passed and the probe selected `active_model`. Live multivariate allocation and native event delivery remain unverified. The installed SDK's exposure/conversion buffer drain passed a test with intercepted HTTP transport. The smoke runs sent no native events.
