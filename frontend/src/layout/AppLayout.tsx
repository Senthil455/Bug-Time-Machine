import { useEffect, useState } from 'react'
import { Menu, Radio } from 'lucide-react'
import { Outlet, useLocation } from 'react-router-dom'
import { Sidebar } from './Sidebar'
import { ToastProvider } from '../components/toast/ToastProvider'
import { useHealth } from '../api/queries'

function pageTitle(pathname: string): string {
  if (pathname === '/') return 'Dashboard'
  if (pathname.startsWith('/new')) return 'New investigation'
  if (pathname.startsWith('/benchmarks')) return 'Benchmark dashboard'
  const sub = pathname.match(/^\/investigations\/[^/]+\/([a-z]+)/)
  if (sub) {
    const titles: Record<string, string> = {
      timeline: 'Time machine timeline',
      hypotheses: 'Hypothesis explorer',
      lab: 'Reproduction lab',
      report: 'Investigation report',
    }
    return titles[sub[1]] ?? 'Investigation'
  }
  if (/^\/investigations\/[^/]+$/.test(pathname)) return 'Investigation workspace'
  return 'Page not found'
}

function EnvironmentBadge() {
  const health = useHealth()

  if (health.isLoading) {
    return (
      <span
        className="h-6 w-32 animate-pulse rounded-full border border-line bg-raised"
        aria-label="Checking backend"
      />
    )
  }

  if (health.isError || !health.data) {
    return (
      <span
        className="chip border-red-800 bg-red-950/60 text-red-300"
        title="The backend API did not respond"
      >
        <span className="h-1.5 w-1.5 rounded-full bg-red-400" aria-hidden="true" />
        API offline
      </span>
    )
  }

  const { environment, version, status } = health.data
  const healthy = status === 'ok' || status === 'healthy'

  return (
    <span
      className={`chip ${healthy ? 'border-emerald-800 bg-emerald-950/60 text-emerald-300' : 'border-amber-800 bg-amber-950/60 text-amber-300'}`}
      title={`Backend status: ${status}`}
    >
      <span
        className={`h-1.5 w-1.5 rounded-full ${healthy ? 'bg-emerald-400' : 'bg-amber-400'}`}
        aria-hidden="true"
      />
      {environment}
      <span className="mono text-[10.5px] normal-case opacity-70">v{version}</span>
    </span>
  )
}

export function AppLayout() {
  const [mobileNavOpen, setMobileNavOpen] = useState(false)
  const { pathname } = useLocation()

  useEffect(() => {
    document.title = `${pageTitle(pathname)} · Bug Time Machine`
  }, [pathname])

  return (
    <ToastProvider>
      <div className="min-h-screen bg-canvas">
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:bg-sky-600 focus:px-3 focus:py-2 focus:text-sm focus:text-white"
        >
          Skip to content
        </a>

        <Sidebar mobileOpen={mobileNavOpen} onClose={() => setMobileNavOpen(false)} />

        <div className="nav:pl-60">
          <header className="sticky top-0 z-20 border-b border-line bg-canvas/90 backdrop-blur">
            <div className="flex h-14 items-center gap-3 px-4 nav:px-8">
              <button
                type="button"
                className="rounded-md border border-line bg-raised p-2 text-slate-400 hover:text-slate-200 nav:hidden"
                onClick={() => setMobileNavOpen(true)}
                aria-label="Open navigation"
                aria-expanded={mobileNavOpen}
              >
                <Menu className="h-4 w-4" aria-hidden="true" />
              </button>

              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-slate-300">
                  {pageTitle(pathname)}
                </p>
              </div>

              <span className="hidden items-center gap-1.5 text-[11.5px] uppercase tracking-wider text-slate-600 sm:flex">
                <Radio className="h-3.5 w-3.5" aria-hidden="true" />
                Live
              </span>
              <EnvironmentBadge />
            </div>
          </header>

          <main id="main-content" tabIndex={-1} className="mx-auto w-full max-w-[1500px] px-4 py-6 nav:px-8">
            <Outlet />
          </main>
        </div>
      </div>
    </ToastProvider>
  )
}
