import { lazy, Suspense } from 'react'
import { ArrowRight, BarChart3, CircleDashed, GitFork, History } from 'lucide-react'
import type { Experiment, ExperimentReport, Metrics } from './api/schema'
import { count, experimentActivity, label, latency, rate, usd, when } from './presentation'
import { Badge, Card, Empty, Skeleton, TextLink } from './ui'

const variants = [
  { key: 'baseline', title: 'Baseline', color: '#818CF8' },
  { key: 'candidate', title: 'Candidate', color: '#2DD4BF' },
] as const
const BenchmarkChart = lazy(() => import('./BenchmarkChart'))

export function ComparisonChart({ report, loading }: { report?: ExperimentReport; loading?: boolean }) {
  const metrics = [
    { name: 'Task success', key: 'task_success_rate' },
    { name: 'Intent', key: 'intent_accuracy' },
    { name: 'Action', key: 'action_accuracy' },
    { name: 'Format', key: 'format_compliance' },
  ] as const
  const data = report && metrics.map(({ name, key }) => ({
    name,
    baseline: report.by_model.baseline?.[key] ?? null,
    candidate: report.by_model.candidate?.[key] ?? null,
  }))
  const hasMeasured = data?.some((row) => row.baseline !== null || row.candidate !== null)
  return <Card title="Variant comparison"
    description={report ? report.experiment.config.name : 'Exact outcomes from the latest real benchmark'}
    actions={report?.data_kind === 'mock' && <Badge tone="warning">Mock run</Badge>}>
    <div className="chart-legend">
      {variants.map((variant) => <span key={variant.key}><i style={{ background: variant.color }} />{variant.title}</span>)}
    </div>
    {loading && !data ? <Skeleton label="Loading benchmark chart" className="skeleton-chart" />
      : hasMeasured && data ? <Suspense fallback={<Skeleton label="Loading chart" className="skeleton-chart" />}>
          <BenchmarkChart data={data} />
        </Suspense> : <div className="chart-empty"><Empty title="No benchmark results" icon={BarChart3}
          description="Completed attempts will appear here after an experiment runs." /></div>}
    {hasMeasured && report && <details className="chart-data">
      <summary>View exact comparison values</summary>
      <MetricsTable report={report} />
    </details>}
  </Card>
}

export function MetricsTable({ report }: { report: ExperimentReport }) {
  const rows: [string, (metrics: Metrics) => string][] = [
    ['Finished attempts', (m) => count(m.attempted)],
    ['Successful tasks', (m) => count(m.successful)],
    ['Task success rate', (m) => rate(m.task_success_rate)],
    ['Intent accuracy', (m) => rate(m.intent_accuracy)],
    ['Action accuracy', (m) => rate(m.action_accuracy)],
    ['Escalation accuracy', (m) => rate(m.escalation_accuracy)],
    ['Format compliance', (m) => rate(m.format_compliance)],
    ['Average latency', (m) => latency(m.average_latency_ms)],
    ['P95 latency', (m) => latency(m.p95_latency_ms)],
    ['Error rate', (m) => rate(m.error_rate)],
    ['Input tokens', (m) => count(m.input_tokens)],
    ['Output tokens', (m) => count(m.output_tokens)],
    ['Estimated total cost', (m) => usd(m.estimated_total_cost_usd)],
    ['Cost per success', (m) => usd(m.cost_per_success_usd)],
  ]
  const showUnassigned = (report.by_model.unassigned?.attempted ?? 0) > 0
  return <div className="table-scroll"><table>
    <caption className="sr-only">Benchmark metrics by model</caption>
    <thead><tr><th scope="col">Metric</th><th scope="col">Baseline</th><th scope="col">Candidate</th>{showUnassigned && <th scope="col">Unassigned</th>}</tr></thead>
    <tbody>{rows.map(([title, format]) => (
      <tr key={title}><th scope="row">{title}</th>
        <td>{report.by_model.baseline ? format(report.by_model.baseline) : 'Unavailable'}</td>
        <td>{report.by_model.candidate ? format(report.by_model.candidate) : 'Unavailable'}</td>
        {showUnassigned && <td>{format(report.by_model.unassigned)}</td>}
      </tr>
    ))}</tbody>
  </table></div>
}

export function Allocation({ report, loading }: { report?: ExperimentReport; loading?: boolean }) {
  const counts = variants.map(({ key, title, color }) => ({
    key, title, color,
    count: report?.experiment.config.mode === 'flagsmith_ab'
      ? report.attempts.filter((attempt) => attempt.status !== 'running' && attempt.model === key).length
      : 0,
  }))
  const total = counts.reduce((sum, data) => sum + data.count, 0)
  return <Card title="Traffic allocation" description="Observed assignments in a Flagsmith A/B run"
    actions={report?.data_kind === 'mock' && <Badge tone="warning">Mock run</Badge>}>
    {loading && !report ? <Skeleton label="Loading allocation" className="skeleton-row" /> :
      total > 0 ? <div className="allocation">
        <div className="allocation-bar" aria-hidden="true">{counts.map((item) =>
          <span key={item.key} style={{ width: `${item.count / total * 100}%`, background: item.color }} />)}</div>
        <div className="allocation-labels">{counts.map((item) => (
          <div key={item.key}><span><i style={{ background: item.color }} />{item.title}</span><strong>{rate(item.count / total)}</strong><small>{count(item.count)} assignments</small></div>
        ))}</div>
        {(report?.by_model.unassigned?.attempted ?? 0) > 0 &&
          <p className="muted">{count(report?.by_model.unassigned.attempted)} unassigned attempts</p>}
      </div> : <Empty icon={GitFork} title="Allocation unavailable"
        description="Run a Flagsmith A/B benchmark to measure traffic split." />}
  </Card>
}

export function ActivityTable({ experiments, limit = 8 }: { experiments: Experiment[]; limit?: number }) {
  const activity = experimentActivity(experiments).slice(0, limit)
  if (!activity.length) return <Empty title="No experiment activity" icon={History}
    description="Drafts and run events will appear here." />
  return <div className="table-scroll"><table>
    <caption className="sr-only">Experiment lifecycle activity</caption>
    <thead><tr><th scope="col">Experiment</th><th scope="col">Event</th><th scope="col">Time</th><th scope="col"><span className="sr-only">Open</span></th></tr></thead>
    <tbody>{activity.map(({ id, at, action, experiment }) => (
      <tr key={id}>
        <td><a className="table-link" href={`#experiments/${experiment.id}`}>{experiment.config.name}</a>
          {experiment.snapshot?.is_mock && <span className="inline-badge"><Badge tone="warning">Mock</Badge></span>}
        </td>
        <td><span className="table-event"><CircleDashed size={14} aria-hidden="true" />{label(action)}</span></td>
        <td><time dateTime={at}>{when(at)}</time></td>
        <td><a className="icon-button" href={`#experiments/${experiment.id}`}
          aria-label={`Open ${experiment.config.name}`}><ArrowRight size={16} /></a></td>
      </tr>
    ))}</tbody>
  </table></div>
}

export function LatestRunLink({ report }: { report?: ExperimentReport }) {
  return report ? <TextLink href={`#experiments/${report.experiment.id}`}>Open source run</TextLink> : null
}
