import { useCallback } from 'react'
import {
  BadgeCheck, Box, ClipboardList, Database, GitBranch, History, LockKeyhole,
  RefreshCw, RotateCcw, ShieldCheck, SlidersHorizontal, Sparkles,
} from 'lucide-react'
import { api } from '../api/client'
import type { FlagSnapshot, ModelListing } from '../api/schema'
import { ActivityTable, ComparisonChart, LatestRunLink } from '../analytics'
import { configuredActive, count, label, rate, unavailable, usd, when } from '../presentation'
import { useLatestRealReport, useResource, type Resource } from '../resources'
import { Badge, Card, Empty, ErrorBanner, JsonViewer, PageHeader, Skeleton, TextLink } from '../ui'
import { IntegrationSummary, type IntegrationResources } from './Dashboard'

type ModelResources = {
  models: Resource<ModelListing[]>
  flags: Resource<FlagSnapshot>
}

export function Models({ models, flags }: ModelResources) {
  const active = configuredActive(flags.data)
  return <div className="page-stack">
    <PageHeader title="Model registry" description="Inspect the two model configurations served by the backend."
      actions={<button className="button" type="button" onClick={models.refresh}><RefreshCw size={16} aria-hidden="true" /> Refresh models</button>} />
    <ErrorBanner message={models.error} retry={models.refresh} />
    {models.loading && !models.data && <Skeleton label="Loading model configurations" className="skeleton-output" />}
    {models.data && <div className="two-columns">{models.data.map((model) => (
      <Card key={model.alias} className={`registry-card registry-card--${model.alias}`}>
        <div className="registry-heading">
          <span className={`icon-tile icon-tile--${model.alias === 'baseline' ? 'primary' : 'candidate'}`}><Box size={21} aria-hidden="true" /></span>
          <div><h2>{label(model.alias)}</h2><span className="muted">{label(model.provider)}</span></div>
          <Badge tone={model.is_mock ? 'warning' : model.alias === active ? 'good' : 'neutral'}>
            {model.is_mock ? 'Mock' : model.alias === active ? 'Active outside experiment' : 'Configured'}
          </Badge>
        </div>
        <code className="model-id">{model.model_id}</code>
        <dl className="data-points">
          <div><dt>Input / 1M tokens</dt><dd>{usd(model.input_usd_per_million)}</dd></div>
          <div><dt>Output / 1M tokens</dt><dd>{usd(model.output_usd_per_million)}</dd></div>
        </dl>
      </Card>
    ))}</div>}
    {!models.loading && (!models.data?.length) && <Card title="Configured models">
      <Empty title="Model configuration unavailable" description="Set the provider and both model IDs on the backend." icon={Box} />
    </Card>}
    {models.data?.length ? <Card title="Configuration comparison" description="Prices are configured estimates in USD per million tokens.">
      <div className="table-scroll"><table>
        <caption className="sr-only">Configured model details</caption>
        <thead><tr><th scope="col">Alias</th><th scope="col">Model ID</th><th scope="col">Provider</th><th scope="col">Input price</th><th scope="col">Output price</th></tr></thead>
        <tbody>{models.data.map((model) => <tr key={model.alias}>
          <th scope="row">{label(model.alias)}{model.is_mock && <span className="inline-badge"><Badge tone="warning">Mock</Badge></span>}</th>
          <td><code>{model.model_id}</code></td><td>{label(model.provider)}</td>
          <td>{usd(model.input_usd_per_million)}</td><td>{usd(model.output_usd_per_million)}</td>
        </tr>)}</tbody>
      </table></div>
    </Card> : null}
  </div>
}

export function Analyst() {
  const evidence = useLatestRealReport()
  return <div className="page-stack">
    <PageHeader title="AI Analyst" description="Review benchmark evidence and release proposals." />
    <div className="two-columns operations-grid">
      <Card title="Benchmark evidence" description="Latest real experiment with finished attempts"
        actions={<LatestRunLink report={evidence.data} />}>
        <ErrorBanner message={evidence.error} retry={evidence.refresh} />
        {evidence.loading && !evidence.data ? <Skeleton label="Loading benchmark evidence" className="skeleton-output" />
          : evidence.data ? <div className="evidence">
            <strong>{evidence.data.experiment.config.name}</strong>
            <dl className="data-points">
              <div><dt>Finished attempts</dt><dd>{count(evidence.data.overall.attempted)}</dd></div>
              <div><dt>Exact success rate</dt><dd>{rate(evidence.data.overall.task_success_rate)}</dd></div>
              <div><dt>Execution errors</dt><dd>{count(evidence.data.overall.errors)}</dd></div>
              <div><dt>Cost per success</dt><dd>{usd(evidence.data.overall.cost_per_success_usd)}</dd></div>
            </dl>
          </div> : !evidence.error && <Empty title="No evidence yet" icon={ClipboardList}
            description="A real benchmark with finished attempts will appear here."
            action={<a className="button" href="#experiments/new">New experiment</a>} />}
      </Card>
      <Card title="Proposal review" actions={<Badge>Unavailable</Badge>}>
        <Empty title="Proposal service unavailable" icon={Sparkles} description="The API does not currently generate proposals or accept approval decisions." />
        <div className="card-footer">
          <button type="button" className="button" disabled><LockKeyhole size={15} aria-hidden="true" /> Review proposal</button>
        </div>
      </Card>
    </div>
    {evidence.data && <ComparisonChart report={evidence.data} />}
  </div>
}

export function Releases({ flags, models }: ModelResources) {
  const alias = configuredActive(flags.data)
  const current = models.data?.find((model) => model.alias === alias)
  const experiment = flags.data?.flags.experiment_enabled?.enabled && flags.data?.flags.ai_model_variant?.enabled
  return <div className="page-stack">
    <PageHeader title="Release control" description="Inspect active routing and review release actions." />
    <ErrorBanner message={flags.error} retry={flags.refresh} />
    <Card title="Current model" description={experiment ? 'Default outside the active experiment' : 'Default model from Flagsmith'}
      actions={current?.is_mock ? <Badge tone="warning">Mock</Badge> : alias ? <Badge tone="primary">{label(alias)}</Badge> : <Badge>{unavailable}</Badge>}>
      <div className="current-model">
        <span className="routing-icon"><GitBranch size={23} aria-hidden="true" /></span>
        <div><strong>{alias ? label(alias) : flags.loading ? 'Checking flags…' : unavailable}</strong>
          <code>{current?.model_id ?? unavailable}</code>
        </div>
        <TextLink href="#models">Model registry</TextLink>
      </div>
      {experiment && <p className="panel-note">Eligible identities can receive a different model through multivariate routing.</p>}
    </Card>
    <Card title="Release actions" description="Approval, apply, and rollback require a release-management API." actions={<Badge tone="warning">Unavailable</Badge>}>
      <div className="release-actions">
        <div><span className="icon-tile icon-tile--primary"><ShieldCheck size={19} aria-hidden="true" /></span>
          <strong>Approval</strong><p>Review and approve a saved release proposal.</p><button type="button" className="button" disabled>Approve proposal</button></div>
        <div><span className="icon-tile icon-tile--candidate"><BadgeCheck size={19} aria-hidden="true" /></span>
          <strong>Apply release</strong><p>Apply an approved model change.</p><button type="button" className="button" disabled>Apply release</button></div>
        <div><span className="icon-tile icon-tile--warning"><RotateCcw size={19} aria-hidden="true" /></span>
          <strong>Rollback</strong><p>Restore a previous model release.</p><button type="button" className="button" disabled>Roll back</button></div>
      </div>
    </Card>
  </div>
}

export function Audit() {
  const load = useCallback((signal: AbortSignal) => api.experiments(signal, 'all', 25), [])
  const events = useResource(load)
  const updated = events.data?.[0]?.created_at
  return <div className="page-stack">
    <PageHeader title="Audit history" description="Review timestamps recorded by the experiment service."
      actions={<button className="button" type="button" onClick={events.refresh}><RefreshCw size={16} aria-hidden="true" /> Refresh activity</button>} />
    <Card title="Experiment activity" description={updated ? `Latest draft created ${when(updated)}` : 'Lifecycle events for the 25 most recent experiments'}
      actions={<History size={18} className="muted" aria-hidden="true" />}>
      <ErrorBanner message={events.error} retry={events.refresh} />
      {events.loading && !events.data ? <Skeleton label="Loading activity" className="skeleton-output" />
        : !events.error && <ActivityTable experiments={events.data ?? []} limit={100} />}
    </Card>
    <Card title="Release audit" actions={<Badge>Unavailable</Badge>}>
      <Empty title="Release audit unavailable" icon={ClipboardList} description="The API does not expose approval, release, or rollback history." />
    </Card>
  </div>
}

export function Integrations({ flags, integrations, health, refresh }: IntegrationResources & { refresh: () => void }) {
  const names = ['ai_model_variant', 'active_model', 'experiment_enabled', 'fallback_enabled']
  return <div className="page-stack">
    <PageHeader title="Settings" description="Check backend connectivity, flag configuration, and native warehouse readiness."
      actions={<button className="button" type="button" onClick={refresh} disabled={health.loading}><RefreshCw size={16} aria-hidden="true" /> Refresh checks</button>} />
    <div className="two-columns operations-grid">
      <Card title="Integration status">
        <ErrorBanner message={health.error || integrations.error} retry={refresh} />
        <IntegrationSummary integrations={integrations} health={health} />
      </Card>
      <Card title="Backend configuration" actions={<Badge>Read only</Badge>}>
        <div className="config-note">
          <span className="icon-tile icon-tile--primary"><LockKeyhole size={17} aria-hidden="true" /></span>
          <div><strong>Environment settings</strong><p>Manage provider credentials and Flagsmith access in the backend environment. Restart the backend after editing the local <code>.env</code>.</p></div>
        </div>
        <div className="config-note">
          <span className="icon-tile icon-tile--neutral"><Database size={17} aria-hidden="true" /></span>
          <div><strong>Native warehouse</strong><p>Connect the warehouse in Flagsmith and configure its read-only management check on the backend.</p></div>
        </div>
      </Card>
    </div>
    <Card title="Feature flags" description="Environment-level Flagsmith values" actions={<SlidersHorizontal size={18} className="muted" aria-hidden="true" />}>
      <ErrorBanner message={flags.error} retry={flags.refresh} />
      {flags.loading && !flags.data ? <Skeleton label="Loading feature flags" className="skeleton-output" />
        : flags.data ? <div className="table-scroll"><table>
          <caption className="sr-only">Environment-level feature flags</caption>
          <thead><tr><th scope="col">Flag</th><th scope="col">State</th><th scope="col">Value</th><th scope="col">Variant key</th></tr></thead>
          <tbody>{names.map((name) => {
            const flag = flags.data?.flags[name]
            return <tr key={name}><th scope="row"><code>{name}</code></th>
              <td><Badge tone={flag?.enabled ? 'good' : flag ? 'neutral' : 'warning'}>{flag ? flag.enabled ? 'Enabled' : 'Disabled' : 'Missing'}</Badge></td>
              <td>{flag?.value == null ? unavailable : <code>{String(flag.value)}</code>}</td>
              <td>{flag?.variant_key ? <code>{flag.variant_key}</code> : unavailable}</td>
            </tr>
          })}</tbody>
        </table></div> : <Empty title="Flags unavailable" description="A successful Flagsmith connection is required to read flag values." />}
    </Card>
    {integrations.data && <JsonViewer value={integrations.data} title="Integration diagnostic JSON" />}
  </div>
}
