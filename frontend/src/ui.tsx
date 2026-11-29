import { useEffect, useId, useRef, type ReactNode } from 'react'
import {
  AlertCircle, ArrowUpRight, Braces, ChevronDown, CircleCheck,
  Clock3, Inbox, RefreshCw, X, type LucideIcon,
} from 'lucide-react'
import type { Experiment } from './api/schema'
import { count, label, rate, unavailable } from './presentation'

export type Notify = (message: string, severity?: 'success' | 'error' | 'info') => void

export function PageHeader({ title, description, actions }: {
  title: string
  description: string
  actions?: ReactNode
}) {
  return <div className="page-header">
    <div><h1>{title}</h1><p>{description}</p></div>
    {actions && <div className="actions">{actions}</div>}
  </div>
}

export function Card({ title, description, actions, className = '', children }: {
  title?: string
  description?: string
  actions?: ReactNode
  className?: string
  children: ReactNode
}) {
  return <section className={`card ${className}`}>
    {title && <header className="card-heading">
      <div><h2>{title}</h2>{description && <p>{description}</p>}</div>
      {actions}
    </header>}
    {children}
  </section>
}

export function Badge({ children, tone = 'neutral' }: {
  children: ReactNode
  tone?: 'neutral' | 'good' | 'warning' | 'bad' | 'primary' | 'candidate'
}) {
  return <span className={`badge badge--${tone}`}>{children}</span>
}

export function StateBadge({ state }: { state: Experiment['state'] }) {
  const tone = state === 'completed' ? 'good'
    : state === 'failed' ? 'bad'
      : state === 'cancelled' ? 'warning'
        : state === 'running' || state === 'queued' ? 'primary' : 'neutral'
  return <Badge tone={tone}><span className="status-dot" />{label(state)}</Badge>
}

export function Metric({ title, value, hint, icon: Icon, tone = 'primary', loading }: {
  title: string
  value: string
  hint: string
  icon: LucideIcon
  tone?: 'primary' | 'candidate' | 'warning' | 'neutral'
  loading?: boolean
}) {
  return <div className="card metric">
    <div className="metric-label"><span>{title}</span><span className={`icon-tile icon-tile--${tone}`}><Icon size={17} aria-hidden="true" /></span></div>
    {loading ? <Skeleton label={`Loading ${title.toLowerCase()}`} className="skeleton-metric" /> : (
      <strong className={value === unavailable ? 'metric-missing' : ''}>{value}</strong>
    )}
    <small>{hint}</small>
  </div>
}

export function Empty({ title, description, icon: Icon = Inbox, action }: {
  title: string
  description?: string
  icon?: LucideIcon
  action?: ReactNode
}) {
  return <div className="empty">
    <span className="empty-icon"><Icon size={21} aria-hidden="true" /></span>
    <strong>{title}</strong>{description && <p>{description}</p>}
    {action}
  </div>
}

export function Skeleton({ label, className = '' }: { label: string; className?: string }) {
  return <div className={`skeleton ${className}`} role="status" aria-label={label} />
}

export function ErrorBanner({ message, retry }: { message?: string; retry?: () => void }) {
  if (!message) return null
  return <div className="banner banner--error" role="alert">
    <AlertCircle size={17} aria-hidden="true" />
    <p>{message}</p>
    {retry && <button type="button" className="button button--subtle" onClick={retry}>
      <RefreshCw size={14} aria-hidden="true" /> Retry
    </button>}
  </div>
}

export function JsonViewer({ value, title = 'JSON response' }: { value: unknown; title?: string }) {
  return <details className="json-viewer">
    <summary><Braces size={16} aria-hidden="true" />{title}<ChevronDown size={16} className="details-arrow" aria-hidden="true" /></summary>
    <pre tabIndex={0}>{JSON.stringify(value, null, 2)}</pre>
  </details>
}

export function Confirmation({ title, description, confirmLabel, busy, error, onCancel, onConfirm }: {
  title: string
  description: string
  confirmLabel: string
  busy: boolean
  error?: string
  onCancel: () => void
  onConfirm: () => void
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  const descriptionId = useId()
  useEffect(() => {
    const dialog = ref.current
    dialog?.showModal()
    return () => dialog?.close()
  }, [])
  return <dialog ref={ref} className="dialog" aria-labelledby={titleId} aria-describedby={descriptionId}
    onCancel={(event) => { event.preventDefault(); if (!busy) onCancel() }}>
    <div className="dialog-body">
      <div className="card-heading">
        <h2 id={titleId}>{title}</h2>
        <button className="icon-button" type="button" aria-label="Close confirmation" onClick={onCancel} disabled={busy}><X size={17} /></button>
      </div>
      <p id={descriptionId}>{description}</p>
      <ErrorBanner message={error} />
      <div className="actions dialog-actions">
        <button type="button" className="button" onClick={onCancel} disabled={busy} autoFocus>Back</button>
        <button type="button" className="button button--primary" onClick={onConfirm} disabled={busy}>{busy ? 'Working…' : confirmLabel}</button>
      </div>
    </div>
  </dialog>
}

export function Toast({ message, severity, onDismiss }: {
  message: string
  severity: 'success' | 'error' | 'info'
  onDismiss: () => void
}) {
  const Icon = severity === 'success' ? CircleCheck : severity === 'error' ? AlertCircle : Clock3
  return <div className={`toast toast--${severity}`} role={severity === 'error' ? 'alert' : 'status'}>
    <Icon size={19} aria-hidden="true" />
    <span>{message}</span>
    <button className="icon-button" type="button" onClick={onDismiss} aria-label="Dismiss notification"><X size={16} /></button>
  </div>
}

export function ExperimentProgress({ experiment }: { experiment: Experiment }) {
  const finished = experiment.progress.finished ?? 0
  const planned = experiment.progress.planned
  return <div className="experiment-progress">
    <div><strong>Progress</strong><span>{count(finished)} of {count(planned)} finished</span></div>
    <progress aria-label="Experiment progress" value={finished} max={planned} />
    <div className="muted"><span>{count(experiment.progress.attempted ?? 0)} attempted</span><span>{rate(finished / planned)}</span></div>
  </div>
}

export function TextLink({ href, children }: { href: string; children: ReactNode }) {
  return <a className="text-link" href={href}>{children}<ArrowUpRight size={14} aria-hidden="true" /></a>
}
