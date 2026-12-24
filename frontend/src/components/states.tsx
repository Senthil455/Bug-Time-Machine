import type { LucideIcon } from 'lucide-react'
import { CircleHelp, Loader2, RotateCw, TriangleAlert } from 'lucide-react'
import type { ReactNode } from 'react'
import { errorCode, errorMessage } from '../api/client'

export function LoadingState({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="flex items-center gap-2.5 px-4 py-10 text-sm text-slate-400" role="status">
      <Loader2 className="h-4 w-4 animate-spin text-slate-500" aria-hidden="true" />
      <span>{label}</span>
    </div>
  )
}

interface ErrorStateProps {
  error: unknown
  onRetry?: () => void
  title?: string
}

/**
 * Renders the API's `{error:{code,message}}` shape as an accessible banner.
 */
export function ErrorState({ error, onRetry, title = 'Request failed' }: ErrorStateProps) {
  const code = errorCode(error)
  return (
    <div
      role="alert"
      className="flex flex-wrap items-start gap-3 rounded-lg border border-red-900/70 bg-red-950/30 px-4 py-3.5"
    >
      <TriangleAlert className="mt-0.5 h-5 w-5 shrink-0 text-red-400" aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-red-200">{title}</p>
        <p className="mt-0.5 break-words text-sm text-red-300/90">{errorMessage(error)}</p>
        {code ? <p className="mono mt-1.5 text-slate-500">error code: {code}</p> : null}
      </div>
      {onRetry ? (
        <button type="button" className="btn-secondary" onClick={onRetry}>
          <RotateCw className="h-3.5 w-3.5" aria-hidden="true" />
          Retry
        </button>
      ) : null}
    </div>
  )
}

interface EmptyStateProps {
  icon?: LucideIcon
  title: string
  description?: string
  children?: ReactNode
  tone?: 'neutral' | 'warning'
}

export function EmptyState({
  icon: Icon = CircleHelp,
  title,
  description,
  children,
  tone = 'neutral',
}: EmptyStateProps) {
  const warning = tone === 'warning'
  return (
    <div
      className={
        warning
          ? 'flex flex-col items-center gap-3 rounded-lg border border-amber-700/70 bg-amber-950/20 px-6 py-12 text-center'
          : 'flex flex-col items-center gap-3 rounded-lg border border-dashed border-line px-6 py-12 text-center'
      }
    >
      <Icon
        className={`h-7 w-7 ${warning ? 'text-amber-400' : 'text-slate-600'}`}
        aria-hidden="true"
      />
      <div>
        <p className={`text-sm font-semibold ${warning ? 'text-amber-200' : 'text-slate-300'}`}>
          {title}
        </p>
        {description ? (
          <p
            className={`mx-auto mt-1.5 max-w-md text-sm ${warning ? 'text-amber-300/80' : 'text-slate-500'}`}
          >
            {description}
          </p>
        ) : null}
      </div>
      {children}
    </div>
  )
}
