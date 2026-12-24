# BUG TIME MACHINE — REST API Contract (v1)

Base URL: `/api/v1` · Content type: `application/json` · Auth: optional
`X-API-Key` header when `AUTH_ENABLED=true` (disabled by default for local dev).

All timestamps are ISO-8601 UTC. List endpoints are paginated with
`?page=1&page_size=20` and return `{items, total, page, page_size}`.

Error responses use a consistent shape:

```json
{ "error": { "code": "not_found", "message": "..." } }
```

## Shared schemas

### IncidentOut
```json
{
  "id": "uuid", "title": "str", "description": "str",
  "severity": "sev1|sev2|sev3|sev4", "reporter": "str",
  "repository_location": "str",
  "known_working_revision": "str|null",
  "known_failing_revision": "str|null",
  "occurred_at": "iso|null", "created_at": "iso",
  "options": {}, "log_artifact_path": "str|null"
}
```

### InvestigationOut
```json
{
  "id": "uuid", "incident_id": "uuid",
  "status": "draft|running|completed|failed|cancelled",
  "current_stage": "str", "started_at": "iso|null",
  "completed_at": "iso|null", "duration_seconds": "float|null",
  "error": "str|null", "created_at": "iso"
}
```

### HypothesisOut
```json
{
  "id": "uuid", "hypothesis_id": "H1", "description": "str",
  "suspected_commit": "sha|null", "suspected_file": "str|null",
  "suspected_function": "str|null",
  "supporting_evidence": ["str"], "contradicting_evidence": ["str"],
  "confidence": 0.0, "confidence_basis": "heuristic|validated",
  "confidence_explanation": "str",
  "recommended_experiment": "str", "experiment_result": "str|null",
  "status": "Proposed|Under Investigation|Supported|Rejected|Inconclusive|Validated",
  "rank": 1, "created_at": "iso"
}
```

### EvidenceOut
```json
{
  "id": "uuid",
  "kind": "verified_fact|observed_event|correlation|hypothesis|validated",
  "source": "git|log|correlation|experiment|report",
  "summary": "str", "origin": {}, "excerpt": "str",
  "occurred_at": "iso|null", "created_at": "iso"
}
```

### CommitOut
```json
{
  "sha": "str", "short_sha": "str", "author": "str",
  "authored_at": "iso|null", "subject": "str",
  "files_changed": ["str"], "insertions": 0, "deletions": 0,
  "is_last_known_working": false, "is_first_known_failing": false
}
```

### ExperimentOut
```json
{
  "id": "uuid", "investigation_id": "uuid", "hypothesis_id": "uuid|null",
  "revision_a": "sha", "revision_b": "sha|null", "test_command": "str",
  "status": "pending|running|succeeded|failed|timeout|blocked",
  "reproduction": "reproduces|does_not_reproduce|passes_both|inconclusive",
  "authorized_by": "str|null", "authorized_at": "iso|null",
  "output_excerpt": "str", "stderr_excerpt": "str",
  "exit_code": 0, "duration_seconds": 0.0, "environment": {}, "error": "str|null"
}
```

## Endpoints

| Method | Path | Notes |
|---|---|---|
| GET | `/health` | `{status, version, environment, database, llm_provider, sentry_enabled}` |
| POST | `/incidents` | create incident (IncidentIn) → 201 IncidentOut |
| GET | `/incidents` | paginated list |
| GET | `/incidents/{id}` | single incident (+ latest investigation id) |
| POST | `/incidents/{id}/logs` | multipart upload of log file (`file`), size-limited |
| POST | `/repositories/inspect` | `{location}` → repo metadata or 400 with reason |
| POST | `/investigations` | `{incident_id, config?}` → 201 InvestigationOut (draft) |
| GET | `/investigations` | paginated list, optional `?status=` filter |
| GET | `/investigations/{id}` | single investigation |
| POST | `/investigations/{id}/start` | → 202; runs agent in background task |
| POST | `/investigations/{id}/cancel` | → 200 |
| GET | `/investigations/{id}/timeline` | `{items:[{seq, stage, kind, message, data, created_at}]}` |
| GET | `/investigations/{id}/events` | **SSE stream** of live progress (`data: {…}` JSON) |
| GET | `/investigations/{id}/hypotheses` | `{items:[HypothesisOut]}` ranked |
| GET | `/investigations/{id}/evidence` | `{items:[EvidenceOut]}` |
| GET | `/investigations/{id}/commits` | `{items:[CommitOut]}` |
| GET | `/investigations/{id}/report?format=json\|markdown` | full report body |
| POST | `/investigations/{id}/experiments` | body requires `"confirm": true` (403 otherwise) → 201 ExperimentOut |
| GET | `/experiments/{id}` | ExperimentOut |
| GET | `/metrics` | dashboard metrics (see below) |
| GET | `/benchmarks` | `{items:[BenchmarkRunOut], summary, demo: bool}` — never fabricates results |

### GET /metrics
```json
{
  "total_investigations": 0, "active_investigations": 0,
  "validated_hypotheses": 0, "inconclusive_investigations": 0,
  "avg_duration_seconds": 0.0,
  "recent_incidents": [IncidentOut],
  "recent_activity": [{investigation_id, stage, status, created_at}],
  "success_rate": 0.0
}
```

### POST /investigations/{id}/experiments
```json
{
  "hypothesis_id": "uuid|null",
  "revision_a": "sha", "revision_b": "sha|null",
  "test_command": "python -m pytest -q",
  "confirm": true,
  "authorized_by": "analyst-name"
}
```
Security: without `confirm: true` → **403** `confirmation_required`. Commands are
validated against the allow-list (see `execution_security.py`).

## SSE event format

```
event: progress
data: {"stage":"change_correlation","message":"...","status":"running"}

event: status
data: {"status":"completed"}
```
