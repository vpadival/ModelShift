import { useCallback } from 'react'
import {
  Activity, ArrowRight, ArrowUpRight, BadgeDollarSign, ChartNoAxesCombined, CircleCheck,
  Clock3, Cpu, Database, GitBranch, Plus, Radio, Server, SlidersHorizontal, Zap,
} from 'lucide-react'
import { api } from '../api/client'
import type { FlagSnapshot, IntegrationStatus, ModelListing } from '../api/schema'
import { ActivityTable, Allocation, ComparisonChart } from '../analytics'
import { configuredActive, count, label, latency, rate, unavailable, usd } from '../presentation'
import { useExperimentReport, useResource, type Resource } from '../resources'
import { Badge, Card, ErrorBanner, Metric, PageHeader, Skeleton, TextLink } from '../ui'

export type IntegrationResources = {
  flags: Resource<FlagSnapshot>
  integrations: Resource<IntegrationStatus>
  health: Resource<void>
}

export function IntegrationSummary({ integrations, health }: Pick<IntegrationResources, 'integrations' | 'health'>) {
  const status = integrations.data
  const sdk = status?.sdk === 'reachable' ? 'Connected' : status?.sdk ? label(status.sdk) : unavailable
  const checks = [
    { icon: Server, name: 'Backend API', value: health.loading && !health.error ? 'Checking' : health.error ? unavailable : 'Connected', good: !health.loading && !health.error },
    { icon: Radio, name: 'Flagsmith SDK', value: integrations.loading && !status ? 'Checking' : sdk, good: status?.sdk === 'reachable' },
    { icon: SlidersHorizontal, name: 'Required flags', value: status?.required_flags_present === true ? 'Configured' : status?.required_flags_present === false ? `${status.missing_flags.length} missing` : unavailable, good: status?.required_flags_present === true },
    { icon: Database, name: 'Native warehouse', value: status?.warehouse ? label(status.warehouse) : unavailable, good: status?.native_warehouse_ready === true },
  ]
  return <div className="integration-list">
    {checks.map(({ icon: Icon, name, value, good }) => (
      <div className="integration-row" key={name}>
        <span className="icon-tile icon-tile--neutral"><Icon size={17} aria-hidden="true" /></span>
        <div><strong>{name}</strong></div>
        <Badge tone={good ? 'good' : value === unavailable ? 'neutral' : 'warning'}>{value}</Badge>
      </div>
    ))}
  </div>
}

function RoutingOverview({ flags, models }: { flags: Resource<FlagSnapshot>; models: Resource<ModelListing[]> }) {
  const ready = flags.data && flags.data.missing_flags.length === 0
  const inExperiment = flags.data?.flags.experiment_enabled?.enabled && flags.data?.flags.ai_model_variant?.enabled
  const active = configuredActive(flags.data)
  return <section className="routing-card">
    <div className="routing-main">
      <span className="routing-icon"><GitBranch size={23} aria-hidden="true" /></span>
      <div>
        <h2>Model routing</h2>
        <p>Flagsmith selects the configuration for each identity.</p>
        <div className="routing-meta">
          <Badge tone={ready ? 'primary' : 'neutral'}><span className="status-dot" />
            {flags.loading && !flags.data ? 'Checking flags' : ready ? (inExperiment ? 'Multivariate routing' : 'Active model routing') : 'Routing status unavailable'}
          </Badge>
          <a href="#releases" className="text-link">Release control <ArrowRight size={14} aria-hidden="true" /></a>
        </div>
      </div>
    </div>
    <div className="route-models">
      {(['baseline', 'candidate'] as const).map((alias) => {
        const model = models.data?.find((entry) => entry.alias === alias)
        return <div className={`route-model route-model--${alias}`} key={alias}>
          <div><Cpu size={15} aria-hidden="true" /><strong>{label(alias)}</strong></div>
          <code title={model?.model_id}>{model?.model_id ?? (models.loading ? 'Loading…' : unavailable)}</code>
          {model?.is_mock ? <small>Mock provider</small>
            : ready && active === alias ? <small>{inExperiment ? 'Active outside experiment' : 'Active configuration'}</small>
              : null}
        </div>
      })}
    </div>
  </section>
}

export function Dashboard({ flags, integrations, models, health }: IntegrationResources & { models: Resource<ModelListing[]> }) {
  const load = useCallback((signal: AbortSignal) => api.experiments(signal, 'all', 25), [])
  const loadReal = useCallback((signal: AbortSignal) => api.experiments(signal, 'real', 25), [])
  const runs = useResource(load)
  const realRuns = useResource(loadReal)
  const latest = realRuns.data?.find((run) => (run.progress.finished ?? 0) > 0)
  const latestAB = realRuns.data?.find((run) =>
    run.config.mode === 'flagsmith_ab' && (run.progress.finished ?? 0) > 0)
  const stats = useExperimentReport(latest?.id)
  const abStats = useExperimentReport(latestAB?.id === latest?.id ? undefined : latestAB?.id)
  const metrics = stats.data?.overall
  const loading = realRuns.loading || stats.loading

  return <div className="page-stack">
    <PageHeader title="Overview" description="Monitor model routing, benchmark performance, and integration health."
      actions={<a className="button button--primary" href="#experiments/new"><Plus size={17} aria-hidden="true" /> New experiment</a>} />
    <ErrorBanner message={health.error ? 'The ModelShift API is unavailable. Check the backend and proxy configuration.' : undefined} retry={health.refresh} />
    <RoutingOverview flags={flags} models={models} />
    <section aria-labelledby="performance-title">
      <div className="section-heading"><div><h2 id="performance-title">Benchmark performance</h2>
        <p>{latest ? `Latest real run · ${latest.config.name}` : 'Latest real run with finished attempts'}</p></div>
        {latest ? <TextLink href={`#experiments/${latest.id}`}>View run</TextLink> : <TextLink href="#experiments">Experiments</TextLink>}
      </div>
      <ErrorBanner message={realRuns.error || stats.error} retry={realRuns.error ? realRuns.refresh : stats.refresh} />
      <div className="metric-grid">
        <Metric title="Total requests" value={count(metrics?.provider_requests)} hint="Provider calls in this run" icon={Zap} loading={loading} />
        <Metric title="Task success rate" value={rate(metrics?.task_success_rate)} hint="All finished attempts" icon={CircleCheck} tone="candidate" loading={loading} />
        <Metric title="Average latency" value={latency(metrics?.average_latency_ms)} hint={metrics?.p95_latency_ms == null ? 'P95 unavailable' : `P95 ${latency(metrics.p95_latency_ms)}`} icon={Clock3} tone="neutral" loading={loading} />
        <Metric title="Estimated cost" value={usd(metrics?.estimated_total_cost_usd)} hint="Based on configured prices" icon={BadgeDollarSign} tone="warning" loading={loading} />
      </div>
    </section>
    <div className="dashboard-split">
      <ComparisonChart report={stats.data} loading={loading} />
      <Card title="Integrations" description="Backend and Flagsmith connectivity" actions={<Activity size={18} className="muted" aria-hidden="true" />}>
        <ErrorBanner message={integrations.error} retry={integrations.refresh} />
        <IntegrationSummary integrations={integrations} health={health} />
        <div className="card-footer"><TextLink href="#settings">Integration settings</TextLink></div>
      </Card>
    </div>
    <div className="dashboard-split dashboard-split--activity">
      <Card title="Recent activity" description="Latest experiment lifecycle events" actions={<a className="icon-button" href="#audit" aria-label="Open audit history"><ArrowUpRight size={17} /></a>}>
        <ErrorBanner message={runs.error} retry={runs.refresh} />
        {runs.loading && !runs.data ? <Skeleton label="Loading recent activity" className="skeleton-row" />
          : !runs.error && <ActivityTable experiments={runs.data ?? []} limit={5} />}
      </Card>
      <Allocation report={latestAB && latestAB.id === latest?.id ? stats.data : abStats.data} loading={realRuns.loading || abStats.loading} />
    </div>
    <div className="dashboard-footnote"><ChartNoAxesCombined size={15} aria-hidden="true" />
      <span>Overview metrics are scoped to a benchmark run. Global inference totals are unavailable.</span></div>
  </div>
}
