# ModelShift dashboard

Start FastAPI and Vite using the commands in the [README](../README.md). The browser sends requests through the Vite `/api/` proxy. If FastAPI runs on port 8081, set `MODELSHIFT_API_TARGET=http://127.0.0.1:8081` in your local root `.env` or in Vite's terminal before starting it. Check **Settings** for connectivity and Flagsmith configuration.

Frontend types come from the FastAPI OpenAPI component schemas. The [API contract](api-contract.md) describes the request and response behavior.

| View | Data and actions |
| --- | --- |
| Overview | Integration status, configured routing, recent experiment activity, and metrics from the most recent of up to 25 real runs with finished attempts. The allocation panel uses an actual Flagsmith A/B report. |
| Playground | Identity-routed inference, direct paired comparison with a model picker, outputs, usage, costs, and saved failure metadata. Picker changes apply only to that comparison. Mock responses are identified. |
| Experiments | Draft creation, editing and deletion, confirmed queue and cancel actions, polling, per-variant metrics, attempt records, and JSON export. The dataset selector shows the backend's fixed Northstar Desk dataset. |
| Model registry | Baseline and candidate configuration, active alias outside the experiment, provider, and configured prices. |
| AI Analyst | Select a completed real benchmark, inspect deterministic evidence, and generate a saved recommendation. |
| Release control | Read the Demo Release active_model value, review saved diffs, and separately confirm approval, apply, or rollback. |
| Audit history | Lifecycle timestamps for the 25 most recent experiments and the latest 100 release audit events. |
| Settings | Read-only backend, Flagsmith, warehouse, and flag checks. Configure credentials and integration settings on the backend. |

Global inference totals, configured traffic weights, and a dataset catalog are absent from OpenAPI. Null metrics display as unavailable. Local experiment metrics retain their scope and real/mock labels. Release views use a ModelShift operator key entered for the current browser tab. Provider and Flagsmith management credentials stay on the backend. See the [release guide](releases.md) for configuration.
