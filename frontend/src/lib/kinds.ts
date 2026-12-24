import type {
  ConfidenceBasis,
  EvidenceKind,
  ExperimentStatus,
  HypothesisStatus,
  InvestigationStatus,
  Reproduction,
  Severity,
} from '../api/types'

export interface MetaEntry {
  label: string
  /** Tailwind classes for a bordered chip. */
  chipClass: string
  /** Tailwind classes for a small status dot. */
  dotClass: string
}

export const INVESTIGATION_STATUS_META: Record<InvestigationStatus, MetaEntry> = {
  draft: {
    label: 'Draft',
    chipClass: 'border-slate-600 bg-slate-800/70 text-slate-300',
    dotClass: 'bg-slate-400',
  },
  running: {
    label: 'Running',
    chipClass: 'border-sky-700 bg-sky-950/70 text-sky-300',
    dotClass: 'bg-sky-400 animate-pulse-dot',
  },
  completed: {
    label: 'Completed',
    chipClass: 'border-emerald-700 bg-emerald-950/70 text-emerald-300',
    dotClass: 'bg-emerald-400',
  },
  failed: {
    label: 'Failed',
    chipClass: 'border-red-800 bg-red-950/70 text-red-300',
    dotClass: 'bg-red-400',
  },
  cancelled: {
    label: 'Cancelled',
    chipClass: 'border-amber-800 bg-amber-950/70 text-amber-300',
    dotClass: 'bg-amber-400',
  },
}

export const SEVERITY_META: Record<Severity, MetaEntry> = {
  sev1: {
    label: 'SEV1',
    chipClass: 'border-red-700 bg-red-950/70 text-red-300',
    dotClass: 'bg-red-500',
  },
  sev2: {
    label: 'SEV2',
    chipClass: 'border-amber-700 bg-amber-950/70 text-amber-300',
    dotClass: 'bg-amber-500',
  },
  sev3: {
    label: 'SEV3',
    chipClass: 'border-sky-700 bg-sky-950/70 text-sky-300',
    dotClass: 'bg-sky-500',
  },
  sev4: {
    label: 'SEV4',
    chipClass: 'border-slate-600 bg-slate-800/70 text-slate-300',
    dotClass: 'bg-slate-500',
  },
}

export const HYPOTHESIS_STATUS_META: Record<HypothesisStatus, MetaEntry> = {
  Proposed: {
    label: 'Proposed',
    chipClass: 'border-slate-600 bg-slate-800/70 text-slate-300',
    dotClass: 'bg-slate-400',
  },
  'Under Investigation': {
    label: 'Under investigation',
    chipClass: 'border-sky-700 bg-sky-950/70 text-sky-300',
    dotClass: 'bg-sky-400',
  },
  Supported: {
    label: 'Supported',
    chipClass: 'border-teal-700 bg-teal-950/70 text-teal-300',
    dotClass: 'bg-teal-400',
  },
  Rejected: {
    label: 'Rejected',
    chipClass: 'border-red-800 bg-red-950/70 text-red-300',
    dotClass: 'bg-red-400',
  },
  Inconclusive: {
    label: 'Inconclusive',
    chipClass: 'border-amber-800 bg-amber-950/70 text-amber-300',
    dotClass: 'bg-amber-400',
  },
  Validated: {
    label: 'Validated',
    chipClass: 'border-emerald-700 bg-emerald-950/70 text-emerald-300',
    dotClass: 'bg-emerald-400',
  },
}

export const EXPERIMENT_STATUS_META: Record<ExperimentStatus, MetaEntry> = {
  pending: {
    label: 'Pending',
    chipClass: 'border-slate-600 bg-slate-800/70 text-slate-300',
    dotClass: 'bg-slate-400',
  },
  running: {
    label: 'Running',
    chipClass: 'border-sky-700 bg-sky-950/70 text-sky-300',
    dotClass: 'bg-sky-400 animate-pulse-dot',
  },
  succeeded: {
    label: 'Succeeded',
    chipClass: 'border-emerald-700 bg-emerald-950/70 text-emerald-300',
    dotClass: 'bg-emerald-400',
  },
  failed: {
    label: 'Failed',
    chipClass: 'border-red-800 bg-red-950/70 text-red-300',
    dotClass: 'bg-red-400',
  },
  timeout: {
    label: 'Timeout',
    chipClass: 'border-amber-800 bg-amber-950/70 text-amber-300',
    dotClass: 'bg-amber-400',
  },
  blocked: {
    label: 'Blocked',
    chipClass: 'border-violet-800 bg-violet-950/70 text-violet-300',
    dotClass: 'bg-violet-400',
  },
}

export const REPRODUCTION_META: Record<Reproduction, MetaEntry> = {
  reproduces: {
    label: 'Reproduces',
    chipClass: 'border-red-800 bg-red-950/60 text-red-300',
    dotClass: 'bg-red-400',
  },
  does_not_reproduce: {
    label: 'Does not reproduce',
    chipClass: 'border-sky-800 bg-sky-950/60 text-sky-300',
    dotClass: 'bg-sky-400',
  },
  passes_both: {
    label: 'Passes both',
    chipClass: 'border-teal-800 bg-teal-950/60 text-teal-300',
    dotClass: 'bg-teal-400',
  },
  inconclusive: {
    label: 'Inconclusive',
    chipClass: 'border-amber-800 bg-amber-950/60 text-amber-300',
    dotClass: 'bg-amber-400',
  },
}

/**
 * Visual meaning for evidence / timeline kinds — the palette carries status
 * semantics only: emerald = verified, slate-blue = observed, amber =
 * correlation, violet = AI hypothesis, green check = validated finding.
 */
export const EVIDENCE_KIND_META: Record<EvidenceKind | string, MetaEntry & { icon: 'check' | 'dot' }> = {
  verified_fact: {
    label: 'Verified evidence',
    chipClass: 'border-emerald-700 bg-emerald-950/70 text-emerald-300',
    dotClass: 'bg-emerald-400',
    icon: 'dot',
  },
  observed_event: {
    label: 'Observed event',
    chipClass: 'border-sky-700 bg-sky-950/70 text-sky-300',
    dotClass: 'bg-sky-400',
    icon: 'dot',
  },
  correlation: {
    label: 'Correlation',
    chipClass: 'border-amber-700 bg-amber-950/70 text-amber-300',
    dotClass: 'bg-amber-400',
    icon: 'dot',
  },
  hypothesis: {
    label: 'AI hypothesis',
    chipClass: 'border-violet-700 bg-violet-950/70 text-violet-300',
    dotClass: 'bg-violet-400',
    icon: 'dot',
  },
  validated: {
    label: 'Validated finding',
    chipClass: 'border-emerald-600 bg-emerald-950/70 text-emerald-200',
    dotClass: 'bg-emerald-400',
    icon: 'check',
  },
}

export const CONFIDENCE_BASIS_META: Record<ConfidenceBasis, { label: string; barClass: string; textClass: string }> = {
  heuristic: {
    label: 'Heuristic estimate',
    barClass: 'bg-amber-500',
    textClass: 'text-amber-300',
  },
  validated: {
    label: 'Validated',
    barClass: 'bg-emerald-500',
    textClass: 'text-emerald-300',
  },
}

export function evidenceKindMeta(kind: string): MetaEntry & { icon: 'check' | 'dot' } {
  return (
    EVIDENCE_KIND_META[kind] ?? {
      label: kind.replace(/_/g, ' '),
      chipClass: 'border-slate-600 bg-slate-800/70 text-slate-300',
      dotClass: 'bg-slate-400',
      icon: 'dot',
    }
  )
}

export function hypothesisStatusMeta(status: string): MetaEntry {
  return (
    HYPOTHESIS_STATUS_META[status as HypothesisStatus] ?? {
      label: status,
      chipClass: 'border-slate-600 bg-slate-800/70 text-slate-300',
      dotClass: 'bg-slate-400',
    }
  )
}

export function investigationStatusMeta(status: string): MetaEntry {
  return (
    INVESTIGATION_STATUS_META[status as InvestigationStatus] ?? {
      label: status,
      chipClass: 'border-slate-600 bg-slate-800/70 text-slate-300',
      dotClass: 'bg-slate-400',
    }
  )
}

export function experimentStatusMeta(status: string): MetaEntry {
  return (
    EXPERIMENT_STATUS_META[status as ExperimentStatus] ?? {
      label: status,
      chipClass: 'border-slate-600 bg-slate-800/70 text-slate-300',
      dotClass: 'bg-slate-400',
    }
  )
}

export function reproductionMeta(reproduction: string): MetaEntry {
  return (
    REPRODUCTION_META[reproduction as Reproduction] ?? {
      label: reproduction.replace(/_/g, ' '),
      chipClass: 'border-slate-600 bg-slate-800/70 text-slate-300',
      dotClass: 'bg-slate-400',
    }
  )
}
