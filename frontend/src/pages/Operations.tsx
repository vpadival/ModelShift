import {
  Box, Database, LockKeyhole, RefreshCw, SlidersHorizontal,
} from 'lucide-react'
import type { FlagSnapshot, ModelListing } from '../api/schema'
import { configuredActive, label, unavailable, usd } from '../presentation'
import type { Resource } from '../resources'
import { Badge, Card, Empty, ErrorBanner, JsonViewer, PageHeader, Skeleton } from '../ui'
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
