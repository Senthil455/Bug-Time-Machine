import { useEffect, useRef } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import {
  BarChart3,
  Brain,
  Crosshair,
  FilePlus2,
  FileText,
  FlaskConical,
  History,
  LayoutDashboard,
  X,
} from 'lucide-react'

interface SidebarProps {
  mobileOpen: boolean
  onClose: () => void
}

const PRIMARY_LINKS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/new', label: 'New investigation', icon: FilePlus2, end: false },
  { to: '/benchmarks', label: 'Benchmarks', icon: BarChart3, end: false },
]

const INVESTIGATION_LINKS = [
  { suffix: '', label: 'Workspace', icon: Crosshair },
  { suffix: '/timeline', label: 'Time machine', icon: History },
  { suffix: '/hypotheses', label: 'Hypotheses', icon: Brain },
  { suffix: '/lab', label: 'Reproduction lab', icon: FlaskConical },
  { suffix: '/report', label: 'Report', icon: FileText },
]

function linkClasses(isActive: boolean): string {
  return [
    'flex items-center gap-2.5 rounded-md px-3 py-2 text-sm transition-colors',
    isActive
      ? 'bg-sky-950/60 font-medium text-sky-300'
      : 'text-slate-400 hover:bg-raised hover:text-slate-200',
  ].join(' ')
}

export function Sidebar({ mobileOpen, onClose }: SidebarProps) {
  const { pathname } = useLocation()
  const investigationMatch = pathname.match(/^\/investigations\/([^/]+)/)
  const investigationId = investigationMatch ? investigationMatch[1] : null

  // Close the off-canvas drawer on navigation and on Escape.
  const onCloseRef = useRef(onClose)
  onCloseRef.current = onClose

  useEffect(() => {
    if (!mobileOpen) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onCloseRef.current()
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [mobileOpen])

  useEffect(() => {
    onCloseRef.current()
  }, [pathname])

  return (
    <>
      {mobileOpen ? (
        <div
          className="fixed inset-0 z-30 bg-black/60 nav:hidden"
          onClick={onClose}
          aria-hidden="true"
        />
      ) : null}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-60 flex-col border-r border-line bg-panel ${
          mobileOpen ? 'flex' : 'hidden'
        } nav:flex`}
      >
        <div className="flex items-center justify-between gap-2 border-b border-line px-4 py-4">
          <NavLink to="/" className="flex items-center gap-2.5" onClick={onClose}>
            <span className="flex h-8 w-8 items-center justify-center rounded-md border border-amber-700/60 bg-amber-950/50">
              <History className="h-4 w-4 text-amber-400" aria-hidden="true" />
            </span>
            <span className="leading-tight">
              <span className="block text-[13px] font-semibold tracking-[0.14em] text-slate-100">
                BUG TIME MACHINE
              </span>
              <span className="block text-[10.5px] uppercase tracking-wider text-slate-500">
                Forensic console
              </span>
            </span>
          </NavLink>
          <button
            type="button"
            className="rounded-md p-1.5 text-slate-500 hover:text-slate-300 nav:hidden"
            onClick={onClose}
            aria-label="Close navigation"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        </div>

        <nav className="flex-1 overflow-y-auto px-3 py-4" aria-label="Primary navigation">
          <ul className="space-y-1">
            {PRIMARY_LINKS.map(({ to, label, icon: Icon, end }) => (
              <li key={to}>
                <NavLink to={to} end={end} className={({ isActive }) => linkClasses(isActive)} onClick={onClose}>
                  <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                  {label}
                </NavLink>
              </li>
            ))}
          </ul>

          {investigationId ? (
            <div className="mt-6">
              <p className="px-3 pb-2 text-[10.5px] font-semibold uppercase tracking-wider text-slate-600">
                Current investigation
              </p>
              <p className="mono mb-2 truncate px-3 text-slate-500" title={investigationId}>
                {investigationId.length > 14 ? `${investigationId.slice(0, 8)}…` : investigationId}
              </p>
              <ul className="space-y-1">
                {INVESTIGATION_LINKS.map(({ suffix, label, icon: Icon }) => (
                  <li key={suffix || 'workspace'}>
                    <NavLink
                      to={`/investigations/${investigationId}${suffix}`}
                      end={suffix === ''}
                      className={({ isActive }) => linkClasses(isActive)}
                      onClick={onClose}
                    >
                      <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                      {label}
                    </NavLink>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </nav>

        <div className="border-t border-line px-4 py-3">
          <p className="mono text-slate-600">GET /api/v1</p>
          <p className="mt-0.5 text-[11px] text-slate-600">client-side routing · SSE live feed</p>
        </div>
      </aside>
    </>
  )
}
