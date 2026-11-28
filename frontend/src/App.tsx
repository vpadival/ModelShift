import { Activity, CircleCheck, CircleX, GitBranch, RefreshCw } from 'lucide-react'
import { useEffect, useState } from 'react'
import { checkHealth, healthPath } from './api/health'

type HealthStatus = 'checking' | 'connected' | 'unavailable'

const healthDetails = {
  checking: {
    icon: Activity,
    label: 'Checking connection',
    description: 'Waiting for a response from the ModelShift API.',
    color: 'text-slate-300',
  },
  connected: {
    icon: CircleCheck,
    label: 'API reachable',
    description: 'The ModelShift API responded successfully.',
    color: 'text-emerald-300',
  },
  unavailable: {
    icon: CircleX,
    label: 'API unavailable',
    description: 'Start the ModelShift API and check again.',
    color: 'text-rose-300',
  },
} satisfies Record<HealthStatus, {
  icon: typeof Activity
  label: string
  description: string
  color: string
}>

export default function App() {
  const [status, setStatus] = useState<HealthStatus>('checking')
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    const controller = new AbortController()

    void checkHealth(controller.signal).then(
      () => {
        if (!controller.signal.aborted) setStatus('connected')
      },
      () => {
        if (!controller.signal.aborted) setStatus('unavailable')
      },
    )

    return () => controller.abort()
  }, [attempt])

  const { icon: StatusIcon, label, description, color } = healthDetails[status]

  return (
    <div className="min-h-dvh">
      <header className="border-b border-slate-800/80">
        <div className="mx-auto flex max-w-5xl items-center gap-3 px-6 py-4 sm:px-10">
          <span className="grid size-9 place-items-center rounded-lg bg-cyan-300 text-slate-950">
            <GitBranch size={20} aria-hidden="true" />
          </span>
          <span className="font-semibold tracking-tight">ModelShift</span>
        </div>
      </header>

      <main className="mx-auto max-w-5xl px-6 pt-16 pb-14 sm:px-10 sm:pt-24">
        <h1 className="max-w-2xl text-4xl leading-tight font-semibold tracking-tight sm:text-6xl">
          AI model experiments &amp; releases
        </h1>

        <section
          aria-labelledby="health-title"
          className="mt-10 max-w-2xl rounded-2xl border border-slate-800 bg-slate-900/90 shadow-xl shadow-black/15"
        >
          <div className="border-b border-slate-800 px-5 py-4 sm:px-6">
            <h2 id="health-title" className="font-medium">Backend health</h2>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-5 p-5 sm:p-6">
            <div role="status" className="flex items-start gap-3">
              <StatusIcon size={22} className={`mt-0.5 shrink-0 ${color}`} aria-hidden="true" />
              <div>
                <p className={`font-medium ${color}`}>{label}</p>
                <p className="mt-1 text-sm leading-relaxed text-slate-300">{description}</p>
              </div>
            </div>
            <button
              type="button"
              disabled={status === 'checking'}
              onClick={() => {
                setStatus('checking')
                setAttempt((previous) => previous + 1)
              }}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-700 px-3 py-2 text-sm font-medium text-slate-100 hover:bg-slate-800 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-cyan-300 disabled:cursor-wait disabled:opacity-60"
            >
              <RefreshCw size={15} aria-hidden="true" />
              Check again
            </button>
          </div>
          <div className="border-t border-slate-800 px-5 py-3 sm:px-6">
            <code className="text-xs text-slate-400">GET {healthPath}</code>
          </div>
        </section>
      </main>
    </div>
  )
}
