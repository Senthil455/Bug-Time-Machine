import { CircleCheck } from 'lucide-react'
import type { ReactNode } from 'react'
import {
  EVIDENCE_KIND_META,
  experimentStatusMeta,
  hypothesisStatusMeta,
  investigationStatusMeta,
  reproductionMeta,
  SEVERITY_META,
  type MetaEntry,
} from '../lib/kinds'
import type { Severity } from '../api/types'

function Chip({ meta, children }: { meta: MetaEntry; children?: ReactNode }) {
  return (
    <span className={`chip ${meta.chipClass}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${meta.dotClass}`} aria-hidden="true" />
      {children ?? meta.label}
    </span>
  )
}

export function InvestigationStatusBadge({ status }: { status: string }) {
  return <Chip meta={investigationStatusMeta(status)} />
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  return <Chip meta={SEVERITY_META[severity] ?? SEVERITY_META.sev4} />
}

export function HypothesisStatusChip({ status }: { status: string }) {
  return <Chip meta={hypothesisStatusMeta(status)} />
}

export function ExperimentStatusChip({ status }: { status: string }) {
  return <Chip meta={experimentStatusMeta(status)} />
}

export function ReproductionChip({ reproduction }: { reproduction: string }) {
  return <Chip meta={reproductionMeta(reproduction)} />
}

export function EvidenceKindChip({ kind }: { kind: string }) {
  const meta = EVIDENCE_KIND_META[kind] ?? {
    label: kind.replace(/_/g, ' '),
    chipClass: 'border-slate-600 bg-slate-800/70 text-slate-300',
    dotClass: 'bg-slate-400',
    icon: 'dot' as const,
  }
  if (meta.icon === 'check') {
    return (
      <span className={`chip ${meta.chipClass}`}>
        <CircleCheck className="h-3 w-3" aria-hidden="true" />
        {meta.label}
      </span>
    )
  }
  return <Chip meta={meta} />
}
