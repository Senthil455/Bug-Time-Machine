import type {
  CommitOut,
  EvidenceOut,
  ExperimentOut,
  Health,
  HypothesisOut,
  IncidentOut,
  InvestigationDetail,
  InvestigationReport,
  Metrics,
  TimelineEvent,
} from '../api/types'

export const healthFixture: Health = {
  status: 'ok',
  version: '0.1.0',
  environment: 'test',
  database: 'ok',
  llm_provider: 'stub',
  sentry_enabled: false,
}

export function metricsFixture(overrides: Partial<Metrics> = {}): Metrics {
  return {
    total_investigations: 0,
    active_investigations: 0,
    validated_hypotheses: 0,
    inconclusive_investigations: 0,
    avg_duration_seconds: 0,
    recent_incidents: [],
    recent_activity: [],
    success_rate: 0,
    ...overrides,
  }
}

export const incidentFixture: IncidentOut = {
  id: 'inc-1',
  title: 'Checkout service returns 500 on payment retry',
  description: 'Customers see HTTP 500 when a payment is retried after a timeout.',
  severity: 'sev1',
  reporter: 'oncall',
  repository_location: '/srv/repos/checkout-service',
  known_working_revision: '9f3a1c2',
  known_failing_revision: '4b7e88d',
  occurred_at: '2026-12-20T08:15:00Z',
  created_at: '2026-12-20T08:30:00Z',
  options: {},
  log_artifact_path: null,
}

export const investigationFixture: InvestigationDetail = {
  id: 'inv-1',
  incident_id: 'inc-1',
  status: 'draft',
  current_stage: 'created',
  started_at: null,
  completed_at: null,
  duration_seconds: null,
  error: null,
  created_at: '2026-12-20T08:31:00Z',
}

export const hypothesisFixture: HypothesisOut = {
  id: 'hyp-1',
  hypothesis_id: 'H1',
  description: 'Null pointer in the checkout retry handler introduced by commit a1b2c3d.',
  suspected_commit: 'a1b2c3d',
  suspected_file: 'src/checkout/retry.ts',
  suspected_function: 'scheduleRetry',
  supporting_evidence: [
    'Log line 42 shows a null payload before the crash',
    'Commit a1b2c3d touches src/checkout/retry.ts',
  ],
  contradicting_evidence: ['The failure predates the suspected commit'],
  confidence: 0.72,
  confidence_basis: 'heuristic',
  confidence_explanation: 'Two of three independent signals align with this commit.',
  recommended_experiment: 'Revert a1b2c3d and run the checkout test suite',
  experiment_result: null,
  status: 'Under Investigation',
  rank: 1,
  created_at: '2026-12-20T09:00:00Z',
}

export const evidenceFixture: EvidenceOut = {
  id: 'ev-1',
  kind: 'verified_fact',
  source: 'log',
  summary: 'Checkout logs contain a null payload before each 500 response.',
  origin: { line: 42 },
  excerpt: 'ERROR retry failed: payload=null',
  occurred_at: '2026-12-20T08:14:58Z',
  created_at: '2026-12-20T08:40:00Z',
}

export const commitFixture: CommitOut = {
  sha: 'a1b2c3d4e5f6789012345678901234567890abcd',
  short_sha: 'a1b2c3d',
  author: 'dev@example.com',
  authored_at: '2026-12-15T12:00:00Z',
  subject: 'retry: reuse payment payload across attempts',
  files_changed: ['src/checkout/retry.ts', 'src/checkout/index.ts'],
  insertions: 48,
  deletions: 12,
  is_last_known_working: false,
  is_first_known_failing: true,
}

export const experimentFixture: ExperimentOut = {
  id: 'exp-1',
  investigation_id: 'inv-1',
  hypothesis_id: 'hyp-1',
  revision_a: 'a1b2c3d',
  revision_b: '9f3a1c2',
  test_command: 'python -m pytest -q tests/checkout',
  status: 'succeeded',
  reproduction: 'reproduces',
  authorized_by: 'analyst-name',
  authorized_at: '2026-12-20T10:00:00Z',
  output_excerpt: 'FAILED tests/checkout/test_retry.py::test_payload - AssertionError',
  stderr_excerpt: '',
  exit_code: 1,
  duration_seconds: 12.5,
  environment: { python: '3.12' },
  error: null,
}

export const timelineFixture: TimelineEvent[] = [
  {
    seq: 1,
    stage: 'log_ingest',
    kind: 'observed_event',
    message: 'Parsed 1200 log lines from the failing pod.',
    data: { lines: 1200 },
    created_at: '2026-12-20T08:40:00Z',
  },
  {
    seq: 2,
    stage: 'change_correlation',
    kind: 'verified_fact',
    message: 'Commit a1b2c3d modified the retry handler two days before the incident.',
    data: { sha: 'a1b2c3d' },
    created_at: '2026-12-20T08:45:00Z',
  },
]

export const reportFixture: InvestigationReport = {
  investigation_id: 'inv-1',
  generated_at: '2026-12-20T11:00:00Z',
  executive_summary:
    'A null pointer in the retry handler caused checkout failures after the payment provider timeout.',
  incident: { title: 'Checkout service returns 500 on payment retry', severity: 'sev1' },
  scope: 'Repository /srv/repos/checkout-service between 9f3a1c2 and 4b7e88d.',
  timeline: [{ seq: 1, stage: 'log_ingest', message: 'Parsed 1200 log lines' }],
  conclusion: 'Root cause validated by experiment exp-1.',
  next_steps: ['Add a null guard in scheduleRetry', 'Ship a regression test'],
}
