import { CONFIDENCE_BASIS_META } from '../lib/kinds'
import type { ConfidenceBasis } from '../api/types'

interface ConfidenceBarProps {
  /** 0..1 fraction (values above 1 are treated as percentages). */
  value: number
  basis: ConfidenceBasis
  showLabel?: boolean
}

function toFraction(value: number): number {
  if (!Number.isFinite(value)) return 0
  const fraction = value > 1 ? value / 100 : value
  return Math.min(Math.max(fraction, 0), 1)
}

export function ConfidenceBar({ value, basis, showLabel = true }: ConfidenceBarProps) {
  const fraction = toFraction(value)
  const percent = Math.round(fraction * 100)
  const meta = CONFIDENCE_BASIS_META[basis] ?? CONFIDENCE_BASIS_META.heuristic

  return (
    <div className="w-full">
      <div className="mb-1.5 flex items-baseline justify-between gap-2">
        <span className="text-[12.5px] font-medium text-slate-400">Confidence</span>
        <span className="flex items-baseline gap-2">
          <span className="text-sm font-semibold tabular-nums text-slate-100">{percent}%</span>
          {showLabel ? (
            <span className={`text-[11px] font-medium uppercase tracking-wide ${meta.textClass}`}>
              {meta.label}
            </span>
          ) : null}
        </span>
      </div>
      <div
        className="h-2 w-full overflow-hidden rounded-full bg-slate-800"
        role="progressbar"
        aria-valuenow={percent}
        aria-valuemin={0}
        aria-valuemax={100}
        aria-label={`Confidence ${percent}% — ${meta.label}`}
      >
        <div
          className={`h-full rounded-full ${meta.barClass} transition-[width] duration-500`}
          style={{ width: `${percent}%` }}
        />
      </div>
    </div>
  )
}
