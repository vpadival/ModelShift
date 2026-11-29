import { useCallback, useState, type FormEvent } from 'react'
import {
  ArrowDownToLine, ArrowLeft, ArrowRight, ChevronLeft, ChevronRight,
  Database, FlaskConical, Play, Plus, RefreshCw, Square, Trash2,
} from 'lucide-react'
import { ActivityTable, Allocation, ComparisonChart } from '../analytics'
import { api, type DataKindFilter } from '../api/client'
import type { BenchmarkAttempt, Experiment, ExperimentConfigInput, ExperimentReport } from '../api/schema'
import { count, label, latency, modeLabel, rate, usd, when } from '../presentation'
import { activeExperiment, useExperimentReport, usePolling, useResource } from '../resources'
import {
  Badge, Card, Confirmation, Empty, ErrorBanner, ExperimentProgress,
  JsonViewer, Metric, PageHeader, Skeleton, StateBadge, type Notify,
} from '../ui'

const pageSize = 12
const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

function ExperimentForm({ draft, notify, onDone, onCancel }: {
  draft?: Experiment
  notify: Notify
  onDone: (experiment: Experiment) => void
  onCancel: () => void
}) {
  const config = draft?.config
  const [name, setName] = useState(config?.name ?? '')
  const [mode, setMode] = useState(config?.mode ?? 'paired')
  const [tasks, setTasks] = useState(String(config?.task_limit ?? 5))
  const [repetitions, setRepetitions] = useState(String(config?.ab_repetitions ?? 2))
  const [tokens, setTokens] = useState(String(config?.max_output_tokens ?? 1024))
  const [requestLimit, setRequestLimit] = useState(String(config?.max_requests ?? 200))
  const [temperature, setTemperature] = useState(config?.temperature == null ? '' : String(config.temperature))
  const [interval, setIntervalSeconds] = useState(String(config?.request_interval_seconds ?? 0))
  const [spend, setSpend] = useState(config?.max_estimated_usd ?? '')
  const [nativeId, setNativeId] = useState(config?.native_experiment_id == null ? '' : String(config.native_experiment_id))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const planned = Number(tasks) * (mode === 'paired' ? 2 : Number(repetitions))

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setError('')
    if (!name.trim()) { setError('Enter a name for the experiment.'); return }
    if (planned > Number(requestLimit)) { setError('Increase the request limit or reduce the task plan.'); return }
    const payload: ExperimentConfigInput = {
      name: name.trim(), mode, task_limit: Number(tasks), ab_repetitions: Number(repetitions),
      max_output_tokens: Number(tokens), max_requests: Number(requestLimit),
      temperature: temperature === '' ? null : Number(temperature),
      request_interval_seconds: Number(interval), max_estimated_usd: spend === '' ? null : spend,
      native_experiment_id: mode === 'flagsmith_ab' && nativeId ? Number(nativeId) : null,
    }
    setBusy(true)
    try {
      const experiment = draft ? await api.editExperiment(draft.id, payload) : await api.createExperiment(payload)
      notify(draft ? 'Draft updated.' : 'Draft created.')
      onDone(experiment)
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not save the draft.')
    } finally {
      setBusy(false)
    }
  }

  return <Card title="Run configuration" description="Save a draft before queueing provider requests.">
    <form onSubmit={save} className="experiment-form">
      <fieldset disabled={busy} className="form-stack">
        <ErrorBanner message={error} />
        <label className="field"><span>Experiment name</span>
          <input required maxLength={100} placeholder="Support quality comparison" value={name}
            onChange={(event) => setName(event.target.value)} />
        </label>
        <div className="form-grid">
          <label className="field"><span>Dataset</span>
            <select defaultValue="northstar"><option value="northstar">Northstar Desk · 100 labeled tasks</option></select>
            <small>The backend currently provides this dataset.</small>
          </label>
          <label className="field"><span>Run mode</span>
            <select value={mode} onChange={(event) => setMode(event.target.value === 'flagsmith_ab' ? 'flagsmith_ab' : 'paired')}>
              <option value="paired">Paired benchmark</option><option value="flagsmith_ab">Flagsmith A/B</option>
            </select>
            <small>{mode === 'paired' ? 'Each selected task runs on both models.' : 'Stable synthetic identities are allocated by Flagsmith.'}</small>
          </label>
          <label className="field"><span>Task limit</span><input type="number" value={tasks} onChange={(event) => setTasks(event.target.value)} required min="1" max="100" step="1" /></label>
          <label className="field"><span>Request limit</span><input type="number" value={requestLimit} onChange={(event) => setRequestLimit(event.target.value)} required min="1" max="1000" step="1" /></label>
          {mode === 'flagsmith_ab' && <label className="field"><span>Repetitions per task</span><input type="number" value={repetitions} onChange={(event) => setRepetitions(event.target.value)} required min="1" max="10" step="1" /></label>}
        </div>
        <details className="form-options">
          <summary>Generation and budget settings</summary>
          <div className="form-grid">
            <label className="field"><span>Temperature</span><input type="number" value={temperature} onChange={(event) => setTemperature(event.target.value)} min="0" max="2" step="any" placeholder="Provider default" /></label>
            <label className="field"><span>Max output tokens</span><input type="number" value={tokens} onChange={(event) => setTokens(event.target.value)} required min="1" max="4096" step="1" /></label>
            <label className="field"><span>Request interval (seconds)</span><input type="number" value={interval} onChange={(event) => setIntervalSeconds(event.target.value)} required min="0" max="120" step="any" /></label>
            <label className="field"><span>Estimated USD limit</span><input type="number" value={spend} onChange={(event) => setSpend(event.target.value)} min="0.00000001" step="any" placeholder="Optional" /></label>
            {mode === 'flagsmith_ab' && <label className="field"><span>Approved native experiment ID</span>
              <input type="number" value={nativeId} onChange={(event) => setNativeId(event.target.value)} min="1" step="1" placeholder="Optional" />
              <small>Leave blank to evaluate without sending native events.</small>
            </label>}
          </div>
        </details>
        <div className="form-footer"><span>{count(planned)} planned attempts</span><div className="actions">
          <button type="button" className="button" onClick={onCancel}>Cancel</button>
          <button type="submit" className="button button--primary">{busy ? 'Saving…' : 'Save draft'}</button>
        </div></div>
      </fieldset>
    </form>
  </Card>
}

function ExperimentsList() {
  const [filter, setFilter] = useState<DataKindFilter>('all')
  const [page, setPage] = useState(0)
  const load = useCallback((signal: AbortSignal) => api.experiments(signal, filter, pageSize + 1, page * pageSize), [filter, page])
  const list = useResource(load)
  usePolling(Boolean(list.data?.some(activeExperiment)), list.loading, list.refresh)
  const visible = list.data?.slice(0, pageSize)

  return <div className="page-stack">
    <PageHeader title="Experiments" description="Run a paired benchmark or measure Flagsmith A/B assignments."
      actions={<a className="button button--primary" href="#experiments/new"><Plus size={17} aria-hidden="true" /> New experiment</a>} />
    <Card title="Experiment runs" actions={<div className="actions">
      <select aria-label="Filter by data kind" value={filter} onChange={(event) => {
        const selected = event.target.value
        setFilter(selected === 'real' || selected === 'mock' ? selected : 'all')
        setPage(0)
      }}>
        <option value="all">All runs</option><option value="real">Real runs</option><option value="mock">Mock runs</option>
      </select>
      <button type="button" className="icon-button" aria-label="Refresh experiments" onClick={list.refresh}><RefreshCw size={16} /></button>
    </div>}>
      <ErrorBanner message={list.error} retry={list.refresh} />
      {list.loading && !visible ? <Skeleton label="Loading experiments" className="skeleton-output" />
        : visible?.length ? <div className="table-scroll"><table>
          <caption className="sr-only">Experiment runs</caption>
          <thead><tr><th scope="col">Experiment</th><th scope="col">Mode</th><th scope="col">State</th><th scope="col">Progress</th><th scope="col">Created</th><th scope="col"><span className="sr-only">Open</span></th></tr></thead>
          <tbody>{visible.map((run) => <tr key={run.id}>
            <td><a className="table-link" href={`#experiments/${run.id}`}>{run.config.name}</a>
              {run.snapshot?.is_mock && <span className="inline-badge"><Badge tone="warning">Mock</Badge></span>}
            </td><td>{modeLabel(run.config.mode)}</td><td><StateBadge state={run.state} /></td>
            <td>{count(run.progress.finished ?? 0)} / {count(run.progress.planned)}</td>
            <td><time dateTime={run.created_at}>{when(run.created_at)}</time></td>
            <td><a href={`#experiments/${run.id}`} className="icon-button" aria-label={`Open ${run.config.name}`}><ArrowRight size={16} /></a></td>
          </tr>)}</tbody>
        </table></div> : !list.error && <Empty icon={FlaskConical} title={filter === 'all' ? 'No experiments yet' : `No ${filter} runs`}
          description={filter === 'all' ? 'Create a draft to evaluate the Northstar Desk dataset.' : 'Change the filter to see other runs.'}
          action={filter === 'all' && <a href="#experiments/new" className="button">Create a draft</a>} />}
      {(page > 0 || (list.data?.length ?? 0) > pageSize) && <div className="table-pagination">
        <span>Page {page + 1}</span><div className="actions">
          <button type="button" className="icon-button" disabled={list.loading || page === 0} aria-label="Previous page" onClick={() => setPage(page - 1)}><ChevronLeft size={16} /></button>
          <button type="button" className="icon-button" disabled={list.loading || (list.data?.length ?? 0) <= pageSize} aria-label="Next page" onClick={() => setPage(page + 1)}><ChevronRight size={16} /></button>
        </div>
      </div>}
    </Card>
  </div>
}

function AttemptTable({ attempts }: { attempts: BenchmarkAttempt[] }) {
  const [page, setPage] = useState(0)
  const offset = page * pageSize
  if (!attempts.length) return <Empty icon={Database} title="No attempts recorded" description="Results will appear after the worker starts processing tasks." />
  return <>
    <div className="table-scroll"><table>
      <caption className="sr-only">Detailed experiment attempts</caption>
      <thead><tr><th scope="col">Task</th><th scope="col">Variant</th><th scope="col">Outcome</th><th scope="col">Latency</th><th scope="col">Details</th></tr></thead>
      <tbody>{attempts.slice(offset, offset + pageSize).map((attempt) => (
        <tr key={attempt.sequence}>
          <td><code>{attempt.task_id}</code><small className="table-secondary">{label(attempt.category)}</small></td>
          <td>{attempt.model ? label(attempt.model) : 'Unassigned'}</td>
          <td><Badge tone={attempt.score?.success ? 'good' : attempt.status === 'failed' ? 'bad' : 'neutral'}>
            {attempt.status === 'running' ? 'Running' : attempt.score?.success ? 'Exact success'
              : attempt.status === 'failed' ? label(attempt.error_code ?? 'failed') : attempt.score?.format_compliant ? 'Incorrect' : 'Invalid format'}
          </Badge></td>
          <td>{latency(attempt.latency_ms)}</td>
          <td><JsonViewer value={attempt} title={`Attempt ${attempt.sequence}`} /></td>
        </tr>
      ))}</tbody>
    </table></div>
    {attempts.length > pageSize && <div className="table-pagination">
      <span>{offset + 1}–{Math.min(offset + pageSize, attempts.length)} of {attempts.length}</span>
      <div className="actions">
        <button type="button" className="icon-button" disabled={page === 0} aria-label="Previous attempts" onClick={() => setPage(page - 1)}><ChevronLeft size={16} /></button>
        <button type="button" className="icon-button" disabled={offset + pageSize >= attempts.length} aria-label="Next attempts" onClick={() => setPage(page + 1)}><ChevronRight size={16} /></button>
      </div>
    </div>}
  </>
}

function Results({ report }: { report: ExperimentReport }) {
  return <>
    <div className="metric-grid">
      <Metric title="Exact success" value={rate(report.overall.task_success_rate)} hint={`${count(report.overall.successful)} exact matches`} icon={FlaskConical} />
      <Metric title="Format compliance" value={rate(report.overall.format_compliance)} hint="Valid structured output" icon={Database} tone="candidate" />
      <Metric title="Error rate" value={rate(report.overall.error_rate)} hint={`${count(report.overall.errors)} execution errors`} icon={Square} tone="warning" />
      <Metric title="Estimated cost" value={usd(report.overall.estimated_total_cost_usd)} hint={`Per success: ${usd(report.overall.cost_per_success_usd)}`} icon={Database} tone="neutral" />
    </div>
    <ComparisonChart report={report} />
    {report.experiment.config.mode === 'flagsmith_ab' && <Allocation report={report} />}
    <Card title="Attempts" description="Includes execution failures, format errors, and exact successes.">
      <AttemptTable attempts={report.attempts} />
    </Card>
    <JsonViewer value={report.experiment.snapshot ?? null} title="Run configuration snapshot" />
  </>
}

const actionLabels = {
  run: 'Queue run', cancel: 'Cancel run', delete: 'Delete draft',
}
type Action = keyof typeof actionLabels

function ExperimentDetail({ id, notify }: { id: string; notify: Notify }) {
  const load = useCallback((signal: AbortSignal) => api.experiment(id, signal), [id])
  const resource = useResource(load)
  const run = resource.data
  const active = activeExperiment(run)
  const report = useExperimentReport(run && run.state !== 'draft' ? id : undefined)
  const reportBehind = Boolean(run && report.data &&
    (run.state !== report.data.experiment.state || run.progress.finished !== report.data.experiment.progress.finished))
  usePolling(active, resource.loading, resource.refresh)
  usePolling(active || (reportBehind && !report.error), report.loading, report.refresh)
  const [editing, setEditing] = useState(false)
  const [action, setAction] = useState<Action>()
  const [busy, setBusy] = useState(false)
  const [actionError, setActionError] = useState('')

  async function confirm() {
    if (!action) return
    setBusy(true)
    setActionError('')
    try {
      if (action === 'delete') {
        await api.deleteExperiment(id)
        notify('Draft deleted.')
        window.location.hash = '#experiments'
      } else {
        const confirmed = action === 'run' ? await api.runExperiment(id) : await api.cancelExperiment(id)
        notify(action === 'run' ? 'Run queued.' : confirmed.state === 'cancelled' ? 'Run cancelled.' : 'Cancellation requested.')
        resource.refresh()
        report.refresh()
      }
      setAction(undefined)
    } catch (failure) {
      setActionError(failure instanceof Error ? failure.message : 'The action could not be completed.')
    } finally {
      setBusy(false)
    }
  }

  function ask(next: Action) {
    setActionError('')
    setAction(next)
  }

  return <div className="page-stack">
    <a href="#experiments" className="text-link"><ArrowLeft size={16} aria-hidden="true" /> All experiments</a>
    <ErrorBanner message={resource.error} retry={resource.refresh} />
    {!run && resource.loading && <Skeleton label="Loading experiment" className="skeleton-output" />}
    {run && <>
      <PageHeader title={run.config.name} description={`${modeLabel(run.config.mode)} · Northstar Desk`}
        actions={<>
          <StateBadge state={run.state} />
          {run.snapshot?.is_mock && <Badge tone="warning">Mock run</Badge>}
          {run.state === 'draft' && !editing && <>
            <button type="button" className="button" onClick={() => setEditing(true)}>Edit draft</button>
            <button type="button" className="button button--primary" onClick={() => ask('run')}><Play size={16} aria-hidden="true" /> Queue run</button>
          </>}
          {active && <button type="button" className="button" onClick={() => ask('cancel')} disabled={run.cancel_requested || busy}>
            <Square size={15} aria-hidden="true" />{run.cancel_requested ? 'Cancelling…' : 'Cancel run'}
          </button>}
          {run.state !== 'draft' && <a href={api.exportUrl(id)} className="button" download><ArrowDownToLine size={17} aria-hidden="true" /> Export JSON</a>}
        </>} />
      {editing && run.state === 'draft'
        ? <ExperimentForm draft={run} notify={notify} onCancel={() => setEditing(false)}
            onDone={() => { setEditing(false); resource.refresh() }} />
        : <Card title={run.state === 'draft' ? 'Draft summary' : 'Run progress'}>
            <ExperimentProgress experiment={run} />
            {run.stop_reason && <p className="run-stop">Stop reason: <code>{run.stop_reason}</code></p>}
            {run.state === 'draft' && <div className="card-footer">
              <button type="button" className="text-link danger" onClick={() => ask('delete')}><Trash2 size={15} aria-hidden="true" /> Delete draft</button>
            </div>}
          </Card>}
      <ErrorBanner message={report.error} retry={report.refresh} />
      {report.loading && !report.data && <Skeleton label="Loading experiment results" className="skeleton-output" />}
      {report.data && report.data.attempts.length > 0 && <Results report={report.data} />}
      {report.data && !report.data.attempts.length && <Card title="Results">
        <Empty icon={FlaskConical} title="No attempts yet" description="Metrics become available after the first attempt finishes." />
      </Card>}
      <Card title="Lifecycle"><ActivityTable experiments={[run]} /></Card>
      {action && <Confirmation title={actionLabels[action]} confirmLabel={actionLabels[action]}
        description={action === 'run'
          ? `This queues up to ${run.progress.planned} attempts.${run.config.native_experiment_id ? ` The backend can send synthetic native events to approved experiment ${run.config.native_experiment_id}.` : ''}`
          : action === 'cancel' ? 'The worker will finish any in-flight attempt and keep completed results.'
            : 'This permanently deletes the saved draft.'}
        onCancel={() => setAction(undefined)} onConfirm={() => void confirm()} busy={busy} error={actionError} />}
    </>}
  </div>
}

export function Experiments({ segment, notify }: { segment?: string; notify: Notify }) {
  if (segment === 'new') return <div className="page-stack">
    <a href="#experiments" className="text-link"><ArrowLeft size={16} aria-hidden="true" /> All experiments</a>
    <PageHeader title="New experiment" description="Choose the dataset and define a benchmark run." />
    <ExperimentForm notify={notify} onCancel={() => { window.location.hash = '#experiments' }}
      onDone={(run) => { window.location.hash = `#experiments/${run.id}` }} />
  </div>
  if (segment && uuid.test(segment)) return <ExperimentDetail id={segment} notify={notify} key={segment} />
  return <ExperimentsList />
}
