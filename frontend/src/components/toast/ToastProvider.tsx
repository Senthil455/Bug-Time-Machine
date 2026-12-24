import { useCallback, useMemo, useRef, useState, type ReactNode } from 'react'
import { CircleCheck, CircleX, Info, X } from 'lucide-react'
import { ToastContext, type ToastItem, type ToastTone } from './toastContext'

const TONE_STYLES: Record<ToastTone, { border: string; icon: typeof Info; iconClass: string }> = {
  info: { border: 'border-sky-700', icon: Info, iconClass: 'text-sky-400' },
  success: { border: 'border-emerald-700', icon: CircleCheck, iconClass: 'text-emerald-400' },
  error: { border: 'border-red-700', icon: CircleX, iconClass: 'text-red-400' },
}

const AUTO_DISMISS_MS = 6000

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([])
  const nextId = useRef(1)

  const dismiss = useCallback((id: number) => {
    setToasts((current) => current.filter((toast) => toast.id !== id))
  }, [])

  const push = useCallback(
    (toast: Omit<ToastItem, 'id'>) => {
      const id = nextId.current
      nextId.current += 1
      setToasts((current) => [...current, { ...toast, id }].slice(-4))
      window.setTimeout(() => dismiss(id), AUTO_DISMISS_MS)
    },
    [dismiss],
  )

  const api = useMemo(() => ({ push, dismiss }), [push, dismiss])

  return (
    <ToastContext.Provider value={api}>
      {children}
      <div
        className="pointer-events-none fixed right-4 top-4 z-50 flex w-[min(380px,calc(100vw-2rem))] flex-col gap-2"
        role="status"
        aria-live="polite"
        aria-label="Notifications"
      >
        {toasts.map((toast) => {
          const style = TONE_STYLES[toast.tone]
          const Icon = style.icon
          return (
            <div
              key={toast.id}
              className={`pointer-events-auto flex items-start gap-2.5 rounded-md border ${style.border} border-l-4 bg-panel px-3.5 py-3 shadow-xl shadow-black/40`}
            >
              <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${style.iconClass}`} aria-hidden="true" />
              <div className="min-w-0 flex-1">
                <p className="text-sm text-slate-200">{toast.message}</p>
                {toast.detail ? (
                  <p className="mono mt-1 break-words text-slate-500">{toast.detail}</p>
                ) : null}
              </div>
              <button
                type="button"
                onClick={() => dismiss(toast.id)}
                className="rounded p-1 text-slate-500 transition-colors hover:text-slate-300"
                aria-label="Dismiss notification"
              >
                <X className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </div>
          )
        })}
      </div>
    </ToastContext.Provider>
  )
}
