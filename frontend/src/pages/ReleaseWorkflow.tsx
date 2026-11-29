import { useCallback, useState } from 'react'
import { GitBranch, History, LockKeyhole, Sparkles } from 'lucide-react'
import { api } from '../api/client'
import type { Metrics, ReleaseAction, ReleaseEvidence, ReleaseProposal } from '../api/schema'
import { count, label, latency, modeLabel, rate, usd, when } from '../presentation'
import { useReleaseEvidence, useResource } from '../resources'
import { Badge, Card, Confirmation, Empty, ErrorBanner, PageHeader, Skeleton, type Notify } from '../ui'

type Operator = { operatorKey: string; setOperatorKey: (value: string) => void }

function OperatorAccess({ operatorKey, setOperatorKey }: Operator) {
  return <Card title="Operator access" actions={<LockKeyhole size={17} aria-hidden="true" />}>
    {operatorKey ? <div className="actions">
      <span className="muted">Operator key entered for this tab</span>
      <button className="button" type="button" onClick={() => setOperatorKey('')}>Clear key</button>
    </div> : <form className="release-form" onSubmit={(event) => {
      event.preventDefault()
      const key = new FormData(event.currentTarget).get('operator-key')
      if (typeof key === 'string' && key.trim()) setOperatorKey(key.trim())
    }}>
      <label className="field">ModelShift operator key
        <input type="password" name="operator-key" required autoComplete="off" />
      </label>
      <button className="button" type="submit">Use operator key</button>
    </form>}
  </Card>
}

const evidenceRows: [string, (metrics: Metrics) => string][] = [
  ['Attempts', (metrics) => count(metrics.attempted)],
  ['Exact task success', (metrics) => `${count(metrics.successful)} / ${count(metrics.attempted)} · ${rate(metrics.task_success_rate)}`],
  ['Average latency', (metrics) => latency(metrics.average_latency_ms)],
  ['P95 latency', (metrics) => latency(metrics.p95_latency_ms)],
  ['Execution error rate', (metrics) => rate(metrics.error_rate)],
  ['Estimated total cost', (metrics) => usd(metrics.estimated_total_cost_usd)],
  ['Estimated cost per success', (metrics) => usd(metrics.cost_per_success_usd)],
]

function Evidence({ evidence }: { evidence: ReleaseEvidence }) {
  const interval = (value: ReleaseEvidence['baseline_success_interval']) =>
    value ? value.map(rate).join(' – ') : 'Unavailable'
  return <div className="release-evidence">
    <div className="table-scroll"><table>
      <caption className="sr-only">Deterministic benchmark evidence</caption>
      <thead><tr><th scope="col">Metric</th><th scope="col">Baseline</th><th scope="col">Candidate</th></tr></thead>
      <tbody>
        <tr><th scope="row">Model ID</th><td><code>{evidence.baseline_model.model_id}</code></td>
          <td><code>{evidence.candidate_model.model_id}</code></td></tr>
        {evidenceRows.map(([name, render]) => <tr key={name}><th scope="row">{name}</th>
          <td>{render(evidence.baseline)}</td><td>{render(evidence.candidate)}</td></tr>)}
        <tr><th scope="row">95% success intervals</th><td>{interval(evidence.baseline_success_interval)}</td>
          <td>{interval(evidence.candidate_success_interval)}</td></tr>
      </tbody>
    </table></div>
    <dl className="data-points">
      <div><dt>Candidate success difference</dt><dd>{evidence.success_difference_pp == null
        ? 'Unavailable' : `${evidence.success_difference_pp > 0 ? '+' : ''}${evidence.success_difference_pp} pp`}</dd></div>
      <div><dt>Exact paired p-value</dt><dd>{evidence.paired_p_value?.toPrecision(3) ?? 'Unavailable'}</dd></div>
      <div><dt>Matched tasks</dt><dd>{count(evidence.matched_tasks)}</dd></div>
      <div><dt>Unassigned attempts</dt><dd>{count(evidence.unassigned)}</dd></div>
    </dl>
    <details><summary>Benchmark limitations</summary>
      <ul>{evidence.limitations.map((item) => <li key={item}>{item}</li>)}</ul>
    </details>
    {evidence.promotion_blockers.length > 0 && <details>
      <summary>Promotion requirements still unmet</summary>
      <ul>{evidence.promotion_blockers.map((item) => <li key={item}>{item}</li>)}</ul>
    </details>}
  </div>
}

function Proposal({ proposal, showEvidence = false }: { proposal: ReleaseProposal; showEvidence?: boolean }) {
  return <div className="release-evidence">
    <div className="actions">
      <Badge tone="primary">{label(proposal.recommendation)}</Badge>
      <Badge>{label(proposal.status)}</Badge>
    </div>
    <p>{proposal.interpretation.rationale}</p>
    {proposal.recommendation !== proposal.interpretation.recommendation &&
      <p className="panel-note">The analyst recommended {label(proposal.interpretation.recommendation).toLowerCase()}, but the release requirements were unmet.</p>}
    <code className="release-diff">{proposal.diff}</code>
    {proposal.recommendation === 'controlled_rollout' &&
      <p className="panel-note">Advisory recommendation. Traffic allocation must be reviewed separately.</p>}
    {proposal.error_code && <p className="panel-note">Latest write outcome <code>{proposal.error_code}</code></p>}
    <details><summary>Analyst uncertainties</summary>
      <ul>{proposal.interpretation.uncertainties.map((item, index) => <li key={index}>{item}</li>)}</ul>
    </details>
    {showEvidence && <details><summary>Release evidence</summary><Evidence evidence={proposal.evidence} /></details>}
    <p className="muted">Analyst model <code>{proposal.analyst_model_id}</code></p>
  </div>
}

export function Analyst({ notify, ...operator }: Operator & { notify: Notify }) {
  const [selection, setSelection] = useState('')
  const [generated, setGenerated] = useState<ReleaseProposal>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  const runs = useResource(useCallback((signal: AbortSignal) => api.experiments(signal, 'real'), []))
  const completed = runs.data?.filter((run) => run.state === 'completed') ?? []
  const id = completed.find((run) => run.id === selection)?.id ?? completed[0]?.id
  const evidence = useReleaseEvidence(id)
  const availableProposal = operator.operatorKey && generated?.experiment_id === id ? generated : undefined

  async function generate() {
    if (!id || busy) return
    setBusy(true)
    setError(undefined)
    try {
      setGenerated(await api.createProposal(operator.operatorKey, id))
      notify('Release proposal saved for review.')
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'The proposal could not be generated.')
    } finally {
      setBusy(false)
    }
  }

  return <div className="page-stack">
    <PageHeader title="AI Analyst" description="Review completed benchmark evidence and request a release recommendation." />
    <OperatorAccess {...operator} />
    <div className="two-columns operations-grid">
      <Card title="Benchmark evidence">
        <ErrorBanner message={runs.error} retry={runs.refresh} />
        <ErrorBanner message={evidence.error} retry={evidence.refresh} />
        {runs.loading && !runs.data ? <Skeleton label="Loading completed runs" className="skeleton-output" />
          : completed.length > 0 ? <label className="field">Completed real experiment
            <select value={id ?? ''} onChange={(event) => { setSelection(event.target.value); setError(undefined) }} disabled={busy}>
              {completed.map((run) => <option key={run.id} value={run.id}>{run.config.name} · {modeLabel(run.config.mode)}</option>)}
            </select>
          </label> : !runs.error && <Empty title="No completed real experiments" icon={Sparkles}
            action={<a className="button" href="#experiments/new">New experiment</a>} />}
        {evidence.loading && <Skeleton label="Calculating tradeoffs" className="skeleton-output" />}
        {evidence.data && <Evidence evidence={evidence.data} />}
      </Card>
      <Card title="AI recommendation">
        <ErrorBanner message={error} />
        {availableProposal && <Proposal proposal={availableProposal} showEvidence />}
        <div className="actions card-footer">
          <button className="button button--primary" type="button" onClick={() => void generate()}
            disabled={!operator.operatorKey || !evidence.data || busy}>{busy ? 'Analyzing…' : 'Generate proposal'}</button>
          {availableProposal && <a className="button" href={`#releases/${availableProposal.id}`}>Review in Release control</a>}
        </div>
      </Card>
    </div>
  </div>
}

const actionCopy: Record<ReleaseAction, { title: string; description: string; success: string }> = {
  approve: { title: 'Approve proposal', description: 'Approve the displayed configuration change for a separate apply step.', success: 'Proposal approved.' },
  reject: { title: 'Reject proposal', description: 'Close this proposal and prevent it from being applied.', success: 'Proposal rejected.' },
  apply: { title: 'Apply release', description: 'Write the approved candidate default to Demo Release after checking the current flag.', success: 'Candidate release applied and verified.' },
  rollback: { title: 'Roll back release', description: 'Restore the saved baseline default after verifying that the applied candidate is still current.', success: 'Baseline restored and verified.' },
}

export function Releases({ notify, segment, ...operator }: Operator & { notify: Notify; segment?: string }) {
  const [selection, setSelection] = useState<string>()
  const [action, setAction] = useState<ReleaseAction>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string>()
  const key = operator.operatorKey
  const loadState = useCallback((signal: AbortSignal) => api.releaseState(key, signal), [key])
  const loadProposals = useCallback((signal: AbortSignal) => api.releaseProposals(key, signal), [key])
  const target = useResource(key ? loadState : null)
  const proposals = useResource(key ? loadProposals : null)
  const requestedId = selection ?? segment
  const proposal = requestedId
    ? proposals.data?.find((item) => item.id === requestedId)
    : proposals.data?.[0]
  const actionable = proposal && proposal.previous.value !== proposal.desired.value
  const copy = action ? actionCopy[action] : undefined

  async function confirm() {
    if (!action || !proposal || busy) return
    setError(undefined)
    setBusy(true)
    try {
      await api.changeProposal(key, proposal.id, action)
      notify(actionCopy[action].success)
      setAction(undefined)
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'The release action could not be verified.')
    } finally {
      proposals.refresh()
      target.refresh()
      setBusy(false)
    }
  }

  function button(verb: ReleaseAction, primary = false) {
    return <button className={`button${primary ? ' button--primary' : ''}`} type="button"
      disabled={proposals.loading || busy} onClick={() => { setError(undefined); setAction(verb) }}>
      {actionCopy[verb].title}
    </button>
  }
  return <div className="page-stack">
    <PageHeader title="Release control" description="Review and confirm model changes for the Demo Release environment." />
    <OperatorAccess {...operator} />
    <div className="two-columns operations-grid">
      <Card title="Demo Release default" description="Flagsmith active_model" actions={<GitBranch size={18} aria-hidden="true" />}>
        <ErrorBanner message={target.error} retry={target.refresh} />
        {target.loading && <Skeleton label="Checking Demo Release" className="skeleton-output" />}
        {target.data && <Badge tone={target.data.state.value === 'candidate' ? 'good' : 'primary'}>{label(target.data.state.value)}</Badge>}
        {!key && <Empty title="Enter an operator key to check the current model" icon={LockKeyhole} />}
      </Card>
      <Card title="Saved release proposals">
        <ErrorBanner message={proposals.error} retry={proposals.refresh} />
        {proposals.loading && !proposals.data && <Skeleton label="Loading proposals" className="skeleton-output" />}
        {proposal && <div className="release-evidence">
          <label className="field">Proposal
            <select value={proposal.id} onChange={(event) => setSelection(event.target.value)} disabled={busy || Boolean(action)}>
              {proposals.data?.map((item) => <option key={item.id} value={item.id}>
                {when(item.created_at)} · {label(item.recommendation)} · {label(item.status)}
              </option>)}
            </select>
          </label>
          <Proposal proposal={proposal} showEvidence />
          <div className="actions">
            {proposal.status === 'proposed' && <>{actionable && button('approve', true)}{button('reject')}</>}
            {proposal.status === 'approved' && button('apply', true)}
            {proposal.status === 'applied' && button('rollback')}
          </div>
        </div>}
        {key && proposals.data?.length === 0 && <Empty title="No release proposals" icon={Sparkles}
          action={<a className="button" href="#analyst">Open AI Analyst</a>} />}
        {requestedId && proposals.data?.length && !proposal ? <Empty title="Proposal unavailable in this list"
          action={<a className="button" href="#releases">View latest proposals</a>} /> : null}
        {!key && <Empty title="Enter an operator key to review proposals" icon={LockKeyhole} />}
      </Card>
    </div>
    {copy && <Confirmation title={copy.title} description={copy.description}
      confirmLabel={copy.title} busy={busy} error={error}
      onCancel={() => setAction(undefined)} onConfirm={() => void confirm()} />}
  </div>
}

export function ReleaseAudit(operator: Operator) {
  const key = operator.operatorKey
  const load = useCallback((signal: AbortSignal) => api.releaseAudit(key, signal), [key])
  const events = useResource(key ? load : null)
  return <>
    <OperatorAccess {...operator} />
    <Card title="Release audit" actions={<History size={18} aria-hidden="true" />}>
      <ErrorBanner message={events.error} retry={events.refresh} />
      {events.loading && !events.data && <Skeleton label="Loading release audit" className="skeleton-output" />}
      {!key && <Empty title="Enter an operator key to view release audit" icon={LockKeyhole} />}
      {events.data?.length === 0 && <Empty title="No release activity yet" icon={History} />}
      {events.data && events.data.length > 0 && <div className="table-scroll"><table>
        <caption className="sr-only">Latest release audit events</caption>
        <thead><tr><th scope="col">Time</th><th scope="col">Action</th><th scope="col">Status</th><th scope="col">Proposal</th></tr></thead>
        <tbody>{events.data.map((event) => <tr key={event.sequence}>
          <td>{when(event.at)}</td><td>{label(event.action)}{event.error_code && <div><code>{event.error_code}</code></div>}</td>
          <td><Badge>{label(event.status)}</Badge></td><td><a href={`#releases/${event.proposal_id}`}><code>{event.proposal_id.slice(0, 8)}</code></a></td>
        </tr>)}</tbody>
      </table></div>}
    </Card>
  </>
}
