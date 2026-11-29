import { useState, type FormEvent } from 'react'
import { Braces, Cpu, GitBranch, Play, Split, Terminal } from 'lucide-react'
import { api, ApiError } from '../api/client'
import type { InferenceMetadata, InferenceResult, ModelListing } from '../api/schema'
import { count, label, latency, usd } from '../presentation'
import { useResource } from '../resources'
import { Badge, Card, Empty, ErrorBanner, JsonViewer, PageHeader, Skeleton, type Notify } from '../ui'

function ResponseCard({ result }: { result: InferenceResult }) {
  return <Card title={label(result.model)} description={result.model_id} className={`response-card response-card--${result.model}`}
    actions={<div className="actions">
      {result.is_mock && <Badge tone="warning">Mock output</Badge>}
      <Badge tone={result.status === 'succeeded' ? 'good' : 'bad'}>{label(result.status)}</Badge>
    </div>}>
    <div className="response-text">{result.output ?? result.error?.message ?? 'No output returned.'}</div>
    <dl className="data-points">
      <div><dt>Latency</dt><dd>{latency(result.latency_ms)}</dd></div>
      <div><dt>Input tokens</dt><dd>{count(result.usage?.input_tokens)}</dd></div>
      <div><dt>Output tokens</dt><dd>{count(result.usage?.output_tokens)}</dd></div>
      <div><dt>Estimated cost</dt><dd>{usd(result.estimated_cost_usd)}</dd></div>
    </dl>
    <div className="response-meta"><span>{label(result.source)}</span>
      {result.variant_key && <code>{result.variant_key}</code>}<code title={result.id}>{result.id}</code></div>
  </Card>
}

function ResponseTable({ results }: { results: InferenceResult[] }) {
  return <div className="table-scroll"><table>
    <caption className="sr-only">Side-by-side model comparison</caption>
    <thead><tr><th scope="col">Model</th><th scope="col">Status</th><th scope="col">Latency</th><th scope="col">Input tokens</th><th scope="col">Output tokens</th><th scope="col">Cost</th></tr></thead>
    <tbody>{results.map((result) => <tr key={result.id}>
      <th scope="row">{label(result.model)}{result.is_mock && <span className="inline-badge"><Badge tone="warning">Mock</Badge></span>}
        <code className="table-secondary">{result.model_id}</code>
      </th>
      <td>{label(result.status)}</td><td>{latency(result.latency_ms)}</td>
      <td>{count(result.usage?.input_tokens)}</td><td>{count(result.usage?.output_tokens)}</td>
      <td>{usd(result.estimated_cost_usd)}</td>
    </tr>)}</tbody>
  </table></div>
}

export function Playground({ notify, models }: { notify: Notify; models?: ModelListing[] }) {
  const [mode, setMode] = useState<'routed' | 'compare'>('routed')
  const [baseline, setBaseline] = useState('')
  const [candidate, setCandidate] = useState('')
  const [prompt, setPrompt] = useState('')
  const [identifier, setIdentifier] = useState('modelshift-demo')
  const [temperature, setTemperature] = useState('0.2')
  const [providerDefault, setProviderDefault] = useState(false)
  const [tokens, setTokens] = useState('2048')
  const [busy, setBusy] = useState(false)
  const [results, setResults] = useState<InferenceResult[]>([])
  const [response, setResponse] = useState<unknown>()
  const [totalLatency, setTotalLatency] = useState<number>()
  const [error, setError] = useState('')
  const [failedId, setFailedId] = useState<string>()
  const [record, setRecord] = useState<InferenceMetadata>()
  const [loadingRecord, setLoadingRecord] = useState(false)
  const mock = models?.some((model) => model.is_mock)
  const options = useResource(mode === 'compare' ? api.comparisonOptions : null)
  const catalog = options.data
  const baselineId = catalog?.model_ids.includes(baseline) ? baseline : catalog?.baseline_model_id
  const candidateId = catalog?.model_ids.includes(candidate) ? candidate : catalog?.candidate_model_id

  function choose(nextMode: typeof mode) {
    setMode(nextMode)
    setResults([])
    setResponse(undefined)
    setError('')
    setFailedId(undefined)
    setRecord(undefined)
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!prompt.trim()) {
      setError('Enter a prompt before running inference.')
      return
    }
    if (mode === 'compare' && (!baselineId || !candidateId)) {
      setError('Load the comparison options and select two models.')
      return
    }
    setBusy(true)
    setError('')
    setResults([])
    setResponse(undefined)
    setFailedId(undefined)
    setRecord(undefined)
    const shared = { prompt, temperature: providerDefault ? null : Number(temperature), max_output_tokens: Number(tokens) }
    try {
      const payload = mode === 'routed'
        ? await api.inference({ ...shared, identifier })
        : await api.compare({ ...shared, baseline_model_id: baselineId, candidate_model_id: candidateId })
      const entries = 'results' in payload ? payload.results : [payload.result]
      setResults(entries)
      setResponse(payload)
      setTotalLatency(payload.request_latency_ms)
      const failures = entries.filter((entry) => entry.status === 'failed').length
      notify(failures ? `${failures} model ${failures === 1 ? 'request failed' : 'requests failed'}.` : 'Inference completed.',
        failures ? 'info' : 'success')
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Inference failed.')
      setFailedId(failure instanceof ApiError ? failure.inferenceId : undefined)
    } finally {
      setBusy(false)
    }
  }

  async function viewRecord(id: string) {
    setLoadingRecord(true)
    try {
      setRecord(await api.inferenceRecord(id))
    } catch (failure) {
      notify(failure instanceof Error ? failure.message : 'Could not load saved metadata.', 'error')
    } finally {
      setLoadingRecord(false)
    }
  }

  return <div className="page-stack">
    <PageHeader title="Playground" description="Send a routed request or choose two models to compare with the same prompt." />
    {mock && <div className="banner banner--warning" role="status"><Braces size={17} aria-hidden="true" /><p>The backend is configured for mock inference. Mock outputs are benchmark-ineligible.</p></div>}
    <div className="playground-grid">
      <Card title="Request" actions={<Terminal size={18} className="muted" aria-hidden="true" />}>
        <div className="segmented" aria-label="Inference mode">
          <button type="button" aria-pressed={mode === 'routed'} disabled={busy || loadingRecord} onClick={() => choose('routed')}><GitBranch size={16} aria-hidden="true" /> Routed</button>
          <button type="button" aria-pressed={mode === 'compare'} disabled={busy || loadingRecord} onClick={() => choose('compare')}><Split size={16} aria-hidden="true" /> Side by side</button>
        </div>
        <form className="form-stack" onSubmit={submit}>
          {mode === 'compare' && <div className="comparison-picker">
            <ErrorBanner message={options.error} retry={options.refresh} />
            {options.loading && !catalog && <Skeleton label="Loading comparison models" className="skeleton-row" />}
            {catalog && <>
              <div className="picker-heading"><strong>Comparison models</strong><Badge>{catalog.provider === 'openai' ? 'OpenAI' : label(catalog.provider)}</Badge></div>
              <label className="field"><span>Baseline model</span>
                <select required disabled={busy} value={baselineId}
                  onChange={(event) => setBaseline(event.target.value)}>
                  {catalog.model_ids.map((id) => <option key={id} value={id}>{id}</option>)}
                </select>
              </label>
              <label className="field"><span>Candidate model</span>
                <select required disabled={busy} value={candidateId}
                  onChange={(event) => setCandidate(event.target.value)}>
                  {catalog.model_ids.map((id) => <option key={id} value={id}>{id}</option>)}
                </select>
              </label>
              <p>Selections apply to this comparison only.</p>
            </>}
          </div>}
          <label className="field">
            <span>Prompt</span>
            <textarea rows={8} required maxLength={32768} placeholder="Enter a prompt for both models…"
              value={prompt} onChange={(event) => setPrompt(event.target.value)} />
          </label>
          <button className="text-link field-example" type="button" disabled={busy} onClick={() =>
            setPrompt('Explain in one sentence how feature flags make releases safer.')}>Use example prompt</button>
          {mode === 'routed' && <label className="field">
            <span>Identity</span>
            <input required pattern="[A-Za-z0-9._:\-]+" maxLength={128} value={identifier}
              onChange={(event) => setIdentifier(event.target.value)} spellCheck={false} />
            <small>Use a stable ID without personal information.</small>
          </label>}
          <div className="form-grid">
            <label className="field"><span>Temperature</span>
              <input type="number" min="0" max="2" step="any" required disabled={providerDefault}
                value={temperature} onChange={(event) => setTemperature(event.target.value)} />
            </label>
            <label className="field"><span>Max output tokens</span>
              <input type="number" min={1} max={4096} step={1} required value={tokens}
                onChange={(event) => setTokens(event.target.value)} />
              <small>May include reasoning tokens on reasoning models.</small>
            </label>
          </div>
          <label className="check-field"><input type="checkbox" checked={providerDefault}
            onChange={(event) => setProviderDefault(event.target.checked)} />Use the provider’s default temperature</label>
          <button className="button button--primary full-button" type="submit"
            disabled={busy || loadingRecord || (mode === 'compare' && (!baselineId || !candidateId))}>
            <Play size={16} aria-hidden="true" />{busy ? 'Running inference…' : mode === 'compare' ? 'Compare models' : 'Run inference'}
          </button>
        </form>
      </Card>
      <section className="response-area" aria-label="Inference results" aria-busy={busy}>
        <ErrorBanner message={error} />
        {failedId && <button className="button" type="button" disabled={loadingRecord}
          onClick={() => void viewRecord(failedId)}>{loadingRecord ? 'Loading…' : 'View saved failure'}</button>}
        {record && <JsonViewer value={record} title="Saved failure metadata" />}
        {busy ? <Card title="Response"><Skeleton label="Waiting for inference" className="skeleton-output" /></Card>
          : !results.length && !error ? <Card title="Response" className="response-empty">
              <Empty title="No response yet" description="Run a request to see its output, token usage, and latency." icon={Cpu} />
            </Card> : null}
        {results.length > 0 && <>
          <div className="response-title"><h2>Response</h2><Badge>{latency(totalLatency)} total</Badge></div>
          <div className={results.length === 2 ? 'response-columns' : 'response-single'}>
            {results.map((result) => <ResponseCard result={result} key={result.id} />)}
          </div>
          {results.length > 1 && <Card title="Comparison"><ResponseTable results={results} /></Card>}
          <JsonViewer value={response} />
        </>}
      </section>
    </div>
  </div>
}
