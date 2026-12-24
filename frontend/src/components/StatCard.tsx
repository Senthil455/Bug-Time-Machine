import type { LucideIcon } from 'lucide-react'

const TONE_CLASSES: Record<string, string> = {
  neutral: 'text-slate-400 bg-slate-800/60 border-line',
  sky: 'text-sky-400 bg-sky-950/50 border-sky-900/70',
  emerald: 'text-emerald-400 bg-emerald-950/50 border-emerald-900/70',
  amber: 'text-amber-400 bg-amber-950/50 border-amber-900/70',
  red: 'text-red-400 bg-red-950/50 border-red-900/70',
  violet: 'text-violet-400 bg-violet-950/50 border-violet-900/70',
}

interface StatCardProps {
  label: string
  value: string
  hint?: string
  icon: LucideIcon
  tone?: keyof typeof TONE_CLASSES
}

export function StatCard({ label, value, hint, icon: Icon, tone = 'neutral' }: StatCardProps) {
  return (
    <div className="panel flex flex-col gap-3 px-4 py-4">
      <div className="flex items-start justify-between gap-2">
        <p className="text-[12.5px] font-medium uppercase tracking-wider text-slate-500">
          {label}
        </p>
        <span
          className={`flex h-7 w-7 items-center justify-center rounded-md border ${TONE_CLASSES[tone]}`}
        >
          <Icon className="h-3.5 w-3.5" aria-hidden="true" />
        </span>
      </div>
      <div>
        <p className="text-2xl font-semibold tabular-nums text-slate-100">{value}</p>
        {hint ? <p className="mt-1 text-xs text-slate-500">{hint}</p> : null}
      </div>
    </div>
  )
}
