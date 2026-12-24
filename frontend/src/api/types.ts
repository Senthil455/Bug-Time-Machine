/**
 * TypeScript interfaces matching `docs/API.md` (contract v1) exactly.
 * Every timestamp is ISO-8601 UTC.
 */

export type Severity = 'sev1' | 'sev2' | 'sev3' | 'sev4'

export type InvestigationStatus = 'draft' | 'running' | 'completed' | 'failed' | 'cancelled'

export type HypothesisStatus =
  | 'Proposed'
  | 'Under Investigation'
  | 'Supported'
  | 'Rejected'
  | 'Inconclusive'
  | 'Validated'

export type ConfidenceBasis = 'heuristic' | 'validated'

export type EvidenceKind = 'verified_fact' | 'observed_event' | 'correlation' | 'hypothesis' | 'validated'

export type EvidenceSource = 'git' | 'log' | 'correlation' | 'experiment' | 'report'

export type ExperimentStatus = 'pending' | 'running' | 'succeeded' | 'failed' | 'timeout' | 'blocked'

export type Reproduction = 'reproduces' | 'does_not_reproduce' | 'passes_both' | 'inconclusive'

/** Generic pagination envelope used by list endpoints. */
export interface Paginated<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

/** Error envelope used by every failing endpoint. */
export interface ApiErrorBody {
  error: {
    code: string
    message: string
  }
}

/* ------------------------------------------------------------------ */
/* Incident                                                            */
/* ------------------------------------------------------------------ */

export interface IncidentOut {
  id: string
  title: string
  description: string
  severity: Severity
  reporter: string
  repository_location: string
  known_working_revision: string | null
  known_failing_revision: string | null
  occurred_at: string | null
  created_at: string
  options: Record<string, unknown>
  log_artifact_path: string | null
}

/** `GET /incidents/{id}` additionally exposes the latest investigation id. */
export interface IncidentDetail extends IncidentOut {
  latest_investigation_id?: string | null
}

export interface IncidentIn {
  title: string
  description: string
  severity: Severity
  reporter?: string
  repository_location: string
  known_working_revision?: string | null
  known_failing_revision?: string | null
}

/* ------------------------------------------------------------------ */
/* Investigation                                                       */
/* ------------------------------------------------------------------ */

export interface InvestigationOut {
  id: string
  incident_id: string
  status: InvestigationStatus
  current_stage: string
  started_at: string | null
  completed_at: string | null
  duration_seconds: number | null
  error: string | null
  created_at: string
}

/**
 * `GET /investigations/{id}` — the API returns the investigation record; the
 * backend may attach the incident and any recorded experiments.
 */
export interface InvestigationDetail extends InvestigationOut {
  incident?: IncidentOut
  experiments?: ExperimentOut[]
}

export interface InvestigationIn {
  incident_id: string
  config?: Record<string, unknown>
}

/* ------------------------------------------------------------------ */
/* Hypothesis                                                          */
/* ------------------------------------------------------------------ */

export interface HypothesisOut {
  id: string
  hypothesis_id: string
  description: string
  suspected_commit: string | null
  suspected_file: string | null
  suspected_function: string | null
  supporting_evidence: string[]
  contradicting_evidence: string[]
  confidence: number
  confidence_basis: ConfidenceBasis
  confidence_explanation: string
  recommended_experiment: string
  experiment_result: string | null
  status: HypothesisStatus
  rank: number
  created_at: string
}

/** `GET /investigations/{id}/hypotheses` → `{items:[HypothesisOut]}` ranked. */
export interface HypothesisListResponse {
  items: HypothesisOut[]
  total?: number
  page?: number
  page_size?: number
}

/* ------------------------------------------------------------------ */
/* Evidence                                                            */
/* ------------------------------------------------------------------ */

export interface EvidenceOut {
  id: string
  kind: EvidenceKind
  source: EvidenceSource
  summary: string
  origin: Record<string, unknown>
  excerpt: string
  occurred_at: string | null
  created_at: string
}

export interface EvidenceListResponse {
  items: EvidenceOut[]
  total?: number
  page?: number
  page_size?: number
}

/* ------------------------------------------------------------------ */
/* Commits                                                             */
/* ------------------------------------------------------------------ */

export interface CommitOut {
  sha: string
  short_sha: string
  author: string
  authored_at: string | null
  subject: string
  files_changed: string[]
  insertions: number
  deletions: number
  is_last_known_working: boolean
  is_first_known_failing: boolean
}

export interface CommitListResponse {
  items: CommitOut[]
  total?: number
  page?: number
  page_size?: number
}

/* ------------------------------------------------------------------ */
/* Experiments                                                         */
/* ------------------------------------------------------------------ */

export interface ExperimentOut {
  id: string
  investigation_id: string
  hypothesis_id: string | null
  revision_a: string
  revision_b: string | null
  test_command: string
  status: ExperimentStatus
  reproduction: Reproduction
  authorized_by: string | null
  authorized_at: string | null
  output_excerpt: string
  stderr_excerpt: string
  exit_code: number
  duration_seconds: number
  environment: Record<string, unknown>
  error: string | null
}

export interface ExperimentIn {
  hypothesis_id?: string | null
  revision_a: string
  revision_b?: string | null
  test_command: string
  /** Must be `true` — the API answers 403 `confirmation_required` otherwise. */
  confirm: boolean
  authorized_by?: string | null
}

/* ------------------------------------------------------------------ */
/* Timeline & SSE                                                      */
/* ------------------------------------------------------------------ */

export interface TimelineEvent {
  seq: number
  stage: string
  kind: string
  message: string
  data?: unknown
  created_at: string
}

export interface TimelineResponse {
  items: TimelineEvent[]
}

/** `event: progress` payload from `GET /investigations/{id}/events`. */
export interface SseProgress {
  stage?: string
  message?: string
  status?: string
  seq?: number
  kind?: string
  data?: unknown
  created_at?: string
}

/** `event: status` payload from `GET /investigations/{id}/events`. */
export interface SseStatus {
  status: InvestigationStatus | string
}

export type SseEventName = 'progress' | 'status' | 'message'

/* ------------------------------------------------------------------ */
/* Metrics / health / benchmarks                                       */
/* ------------------------------------------------------------------ */

export interface MetricsRecentActivity {
  investigation_id: string
  stage: string
  status: InvestigationStatus
  created_at: string
}

export interface Metrics {
  total_investigations: number
  active_investigations: number
  validated_hypotheses: number
  inconclusive_investigations: number
  avg_duration_seconds: number
  recent_incidents: IncidentOut[]
  recent_activity: MetricsRecentActivity[]
  success_rate: number
}

export interface Health {
  status: string
  version: string
  environment: string
  database: string
  llm_provider: string
  sentry_enabled: boolean
}

/**
 * `GET /benchmarks` → `{items:[BenchmarkRunOut], summary, demo}`.
 * The backend never fabricates results; when `demo` is true the frontend must
 * show an empty state instead of numbers. Field names beyond the contract are
 * optional and read defensively by the benchmarks page.
 */
export interface BenchmarkRunOut {
  id?: string
  run_id?: string
  /** Which arm of the comparison this run belongs to (baseline | optimized). */
  variant?: string
  mode?: string
  label?: string
  scenario?: string
  optimized?: boolean
  created_at?: string
  avg_latency_seconds?: number
  p95_latency_seconds?: number
  total_tokens?: number
  est_cost_usd?: number
  tool_failures?: number
  repeated_calls?: number
  root_cause_accuracy?: number
  reproduction_success?: number
  [key: string]: unknown
}

export interface BenchmarksResponse {
  items: BenchmarkRunOut[]
  summary?: Record<string, unknown> | null
  demo: boolean
}

/* ------------------------------------------------------------------ */
/* Report                                                              */
/* ------------------------------------------------------------------ */

/**
 * `GET /investigations/{id}/report?format=json` — structured report body.
 * Sections are rendered generically so backend additions never break the UI.
 */
export interface InvestigationReport {
  investigation_id?: string
  generated_at?: string
  executive_summary?: string
  incident?: unknown
  scope?: unknown
  timeline?: unknown
  commits?: unknown
  log_findings?: unknown
  correlation?: unknown
  ranked_hypotheses?: unknown
  evidence?: unknown
  experiments?: unknown
  conclusion?: string
  uncertainty?: unknown
  next_steps?: unknown
  [key: string]: unknown
}

/** Canonical section order used by the report page. */
export const REPORT_SECTIONS: ReadonlyArray<{ key: string; title: string }> = [
  { key: 'executive_summary', title: 'Executive summary' },
  { key: 'incident', title: 'Incident' },
  { key: 'scope', title: 'Investigation scope' },
  { key: 'timeline', title: 'Timeline' },
  { key: 'commits', title: 'Commits' },
  { key: 'log_findings', title: 'Log findings' },
  { key: 'correlation', title: 'Correlation' },
  { key: 'ranked_hypotheses', title: 'Ranked hypotheses' },
  { key: 'evidence', title: 'Evidence' },
  { key: 'experiments', title: 'Experiments' },
  { key: 'conclusion', title: 'Conclusion' },
  { key: 'uncertainty', title: 'Uncertainty' },
  { key: 'next_steps', title: 'Next steps' },
]
