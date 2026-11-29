import type { Experiment, FlagSnapshot } from './api/schema'

export const unavailable = 'Unavailable'
const integer = new Intl.NumberFormat('en-US')
const percent = new Intl.NumberFormat('en-US', { style: 'percent', maximumFractionDigits: 1 })
const currency = new Intl.NumberFormat('en-US', {
  style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumFractionDigits: 8,
})
const dateTime = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' })

export const count = (value?: number | null) => value == null ? unavailable : integer.format(value)
export const rate = (value?: number | null) => value == null ? unavailable : percent.format(value)
export const latency = (value?: number | null) => value == null ? unavailable : `${integer.format(Math.round(value))} ms`
export const usd = (value?: string | null) =>
  value == null || value.trim() === '' || !Number.isFinite(Number(value))
    ? unavailable
    : currency.format(Number(value))
export const when = (value: string) => dateTime.format(new Date(value))
export const label = (value: string) =>
  value.replaceAll('_', ' ').replace(/^[a-z]/, (letter) => letter.toUpperCase())
export const modeLabel = (mode?: string) => mode === 'flagsmith_ab' ? 'Flagsmith A/B' : 'Paired'

export function configuredActive(snapshot?: FlagSnapshot) {
  const flag = snapshot?.flags.active_model
  if (!flag) return null
  if (!flag.enabled || flag.value == null || flag.value === '') return 'baseline'
  return flag.value === 'baseline' || flag.value === 'candidate' ? flag.value : null
}

export function experimentActivity(experiments: Experiment[]) {
  return experiments.flatMap((experiment) => {
    const stamps = [
      { at: experiment.created_at, action: 'Draft created' },
      { at: experiment.queued_at, action: 'Run queued' },
      { at: experiment.started_at, action: 'Run started' },
      { at: experiment.finished_at, action: `Run ${experiment.state}` },
    ]
    return stamps.flatMap(({ at, action }) => at ? [{
      id: `${experiment.id}-${action}`, at, action, experiment,
    }] : [])
  }).sort((a, b) => Date.parse(b.at) - Date.parse(a.at))
}
