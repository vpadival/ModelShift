import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Activity, ArrowUpRight, Box, ChevronRight, FlaskConical, GitBranch, History,
  LayoutDashboard, Menu, Radio, RefreshCw, Settings, Sparkles, Terminal, X,
} from 'lucide-react'
import { api } from './api/client'
import { checkHealth } from './api/health'
import { Dashboard } from './pages/Dashboard'
import { Experiments } from './pages/Experiments'
import { Integrations, Models } from './pages/Operations'
import { Playground } from './pages/Playground'
import { Analyst, ReleaseAudit, Releases } from './pages/ReleaseWorkflow'
import { useResource } from './resources'
import { ActivityTable } from './analytics'
import { Badge, Card, ErrorBanner, PageHeader, Skeleton, Toast, type Notify } from './ui'

const navigation = [
  { title: 'Workspace', links: [
    { id: 'overview', title: 'Overview', icon: LayoutDashboard },
    { id: 'playground', title: 'Playground', icon: Terminal },
    { id: 'experiments', title: 'Experiments', icon: FlaskConical },
    { id: 'models', title: 'Model registry', icon: Box },
  ] },
  { title: 'Operations', links: [
    { id: 'analyst', title: 'AI Analyst', icon: Sparkles },
    { id: 'releases', title: 'Release control', icon: GitBranch },
    { id: 'audit', title: 'Audit history', icon: History },
    { id: 'settings', title: 'Settings', icon: Settings },
  ] },
] as const
const links = navigation.flatMap((group) => [...group.links])

function readRoute() {
  const [slug, segment] = window.location.hash.slice(1).split('/')
  const page = links.find((link) => link.id === slug) ?? links[0]
  return { page, segment }
}

export default function App() {
  const [route, setRoute] = useState(readRoute)
  const [drawer, setDrawer] = useState(false)
  const [operatorKey, setOperatorKey] = useState('')
  const [toast, setToast] = useState<{ message: string; severity: NonNullable<Parameters<Notify>[1]> }>()
  const menuButton = useRef<HTMLButtonElement>(null)
  const main = useRef<HTMLElement>(null)
  const drawerDialog = useRef<HTMLDialogElement>(null)
  const health = useResource(checkHealth)
  const flags = useResource(api.flags)
  const integrations = useResource(api.integrations)
  const models = useResource(api.models)

  useEffect(() => {
    function routeChanged() {
      setRoute(readRoute())
      setDrawer(false)
      main.current?.focus()
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', routeChanged)
    return () => window.removeEventListener('hashchange', routeChanged)
  }, [])

  useEffect(() => {
    const dialog = drawerDialog.current
    if (drawer) dialog?.showModal()
    return () => dialog?.close()
  }, [drawer])

  useEffect(() => {
    const desktop = window.matchMedia('(min-width: 761px)')
    function closeOnDesktop(event: MediaQueryListEvent) {
      if (event.matches) setDrawer(false)
    }
    desktop.addEventListener('change', closeOnDesktop)
    return () => desktop.removeEventListener('change', closeOnDesktop)
  }, [])

  useEffect(() => {
    if (!toast || toast.severity === 'error') return
    const id = window.setTimeout(() => setToast(undefined), 5500)
    return () => window.clearTimeout(id)
  }, [toast])

  const notify: Notify = useCallback((message, severity = 'success') => {
    setToast({ message, severity })
  }, [])

  function refresh() {
    health.refresh()
    flags.refresh()
    integrations.refresh()
    models.refresh()
  }

  function closeDrawer() {
    setDrawer(false)
    menuButton.current?.focus()
  }

  const healthText = health.loading ? 'Checking API' : health.error ? 'API unavailable' : 'API connected'
  const healthTone = health.loading ? 'neutral' : health.error ? 'bad' : 'good'
  const sidebar = <>
    <a className="brand" href="#overview" onClick={() => setDrawer(false)}>
      <span className="brand-mark"><GitBranch size={20} strokeWidth={2.4} aria-hidden="true" /></span>
      <span>ModelShift</span>
    </a>
    <nav aria-label="Main navigation" className="sidebar-nav">
      {navigation.map((group) => <div className="nav-group" key={group.title}>
        <p>{group.title}</p>
        {group.links.map(({ id, title, icon: Icon }) => (
          <a href={`#${id}`} key={id} aria-current={route.page.id === id ? 'page' : undefined}
            onClick={() => setDrawer(false)}>
            <Icon size={17} strokeWidth={1.8} aria-hidden="true" /><span>{title}</span>
          </a>
        ))}
      </div>)}
    </nav>
    <div className="sidebar-footer">
      <a href="#settings" className="workspace-link" onClick={() => setDrawer(false)}>
        <span className="workspace-icon"><Activity size={17} aria-hidden="true" /></span>
        <span><strong>Local workspace</strong><small>Integration settings</small></span>
        <ArrowUpRight size={14} aria-hidden="true" />
      </a>
    </div>
  </>

  return <div className="app-shell">
    <a className="skip-link" href="#main-content" onClick={(event) => {
      event.preventDefault()
      main.current?.focus()
    }}>Skip to content</a>
    <aside className="sidebar">{sidebar}</aside>
    <dialog ref={drawerDialog} className="mobile-drawer" aria-label="Navigation"
      onCancel={(event) => { event.preventDefault(); closeDrawer() }}
      onClick={(event) => { if (event.target === event.currentTarget) closeDrawer() }}>
      <div className="drawer-inner">{sidebar}
        <button type="button" className="icon-button drawer-close" onClick={closeDrawer} aria-label="Close navigation"><X size={19} /></button>
      </div>
    </dialog>
    <div className="workspace">
      <header className="topbar">
        <div className="breadcrumb">
          <button ref={menuButton} type="button" className="icon-button menu-button" onClick={() => setDrawer(true)}
            aria-label="Open navigation" aria-expanded={drawer}><Menu size={21} /></button>
          <span className="breadcrumb-root">Workspace</span>
          <ChevronRight className="breadcrumb-root" size={13} aria-hidden="true" />
          <span aria-current="page">{route.page.title}</span>
        </div>
        <div className="topbar-actions">
          <Badge tone={healthTone}><Radio size={13} aria-hidden="true" />{healthText}</Badge>
          <button className="icon-button" type="button" title="Refresh integrations" aria-label="Refresh integrations"
            onClick={refresh} disabled={health.loading}><RefreshCw size={17} /></button>
        </div>
      </header>
      <main id="main-content" className="content" ref={main} tabIndex={-1}>
        {route.page.id === 'overview' && <Dashboard flags={flags} integrations={integrations} models={models} health={health} />}
        {route.page.id === 'playground' && <Playground notify={notify} models={models.data} />}
        {route.page.id === 'experiments' && <Experiments segment={route.segment} notify={notify} />}
        {route.page.id === 'models' && <Models models={models} flags={flags} />}
        {route.page.id === 'analyst' && <Analyst operatorKey={operatorKey} setOperatorKey={setOperatorKey} notify={notify} />}
        {route.page.id === 'releases' && <Releases key={route.segment} segment={route.segment} operatorKey={operatorKey} setOperatorKey={setOperatorKey} notify={notify} />}
        {route.page.id === 'audit' && <Audit operatorKey={operatorKey} setOperatorKey={setOperatorKey} />}
        {route.page.id === 'settings' && <Integrations flags={flags} integrations={integrations} health={health} refresh={refresh} />}
      </main>
    </div>
    {toast && <Toast {...toast} onDismiss={() => setToast(undefined)} />}
  </div>
}

function Audit(operator: Parameters<typeof ReleaseAudit>[0]) {
  const events = useResource(useCallback((signal: AbortSignal) => api.experiments(signal, 'all', 25), []))
  return <div className="page-stack">
    <PageHeader title="Audit history" description="Review experiment activity and release decisions." />
    <ReleaseAudit {...operator} />
    <Card title="Experiment activity" actions={<button type="button" className="button" onClick={events.refresh}>Refresh</button>}>
      <ErrorBanner message={events.error} retry={events.refresh} />
      {events.loading && !events.data ? <Skeleton label="Loading activity" className="skeleton-output" />
        : !events.error && <ActivityTable experiments={events.data ?? []} limit={100} />}
    </Card>
  </div>
}
