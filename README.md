# 🕰️ Bug Time Machine

**Autonomous software failure investigation & digital forensics platform.**

Give it an incident (symptom + timestamps), the failure logs, and the repository —
it reconstructs the timeline, correlates the regression window with code changes,
generates ranked hypotheses, **experimentally validates** them in an isolated
sandbox, and produces a structured forensic report that clearly separates
*verified facts* from *correlations* from *hypotheses*.

> Correlation is never presented as causation. No LLM-generated evidence.
> Every claim in a report cites its source.

---

## What it does

```
                 ┌────────────────────────────────────────────────┐
                 │              FastAPI  (/api/v1)                │
                 │  incidents · investigations · reports · SSE    │
                 └───────────────────────┬────────────────────────┘
                                         │
        ┌────────────────────────────────▼─────────────────────────────────┐
        │                    LangGraph investigator                        │
        │  intake → inspect → logs → timeline → correlation → hypotheses  │
        │      → rank → plan → [reproduce] → evaluate → report            │
        └───┬──────────┬──────────┬───────────┬───────────────┬───────────┘
            │          │          │           │               │
   ┌────────▼──┐ ┌─────▼─────┐ ┌──▼────────┐ ┌▼────────────┐ ┌▼──────────────┐
   │  Module 1 │ │  Module 2 │ │ Module 3  │ │  Module 4   │ │   Module 5    │
   │    Git    │ │   Log     │ │  Change   │ │ Hypothesis  │ │ Reproduction  │
   │Archaeolo- │ │ Detective │ │Correlator │ │  Engine     │ │     Lab       │
   │ gist      │ │           │ │           │ │             │ │               │
   │ read-only │ │fingerprint│ │explainable│ │deterministic│ │ isolated,     │
   │ history   │ │failures   │ │scoring    │ │ranking +    │ │ non-root,     │
   │ inspection│ │& windows  │ │vs window  │ │experiment   │ │ no-network    │
   └───────────┘ └───────────┘ └───────────┘ │  updates    │ │ execution     │
                                             └─────────────┘ └───────────────┘
```

### The five forensic modules

| # | Module | Responsibility |
|---|--------|----------------|
| 1 | **Git Archaeologist** | Read-only history inspection: commits, diffs, file history, symbol extraction, boundary ranges (`last known working` → `first failing`). Never moves HEAD, never touches the worktree. |
| 2 | **Log Detective** | Parses multi-line log files, groups repeated failures into **fingerprints**, derives the failure window, extracts stack frames and correlation IDs. |
| 3 | **Change Correlator** | Scores candidate commits against the failure window, stack frames and touched symbols. Every score ships with a signal breakdown and a human-readable explanation. Refuses to name a culprit when evidence is insufficient. |
| 4 | **Hypothesis Engine** | Deterministic ranked hypotheses (H1, H2, …) with supporting evidence, confidence bounds and explicit *confidence basis* (`heuristic` vs `validated`). Competing hypotheses are always retained. |
| 5 | **Reproduction Lab** | Checks out candidate and baseline revisions into throwaway workspaces and runs the test suite. Classifies `reproduces` / `does_not_reproduce` / `passes_both` / `inconclusive`, verifies the source repository was never modified. |

---

## Quick start (local development)

Requirements: **Python 3.12+**, **Node 20+**, **git**. No Docker, PostgreSQL or
Redis needed — defaults are SQLite, an in-process cache and a **mock LLM** so the
whole pipeline runs offline.

```bash
# 1. Backend
cd backend
uv sync                       # or: pip install -e .
uv run uvicorn app.main:app --reload --port 8000

# 2. Frontend (second terminal)
cd frontend
npm install
npm run dev                   # http://localhost:5173 (proxies /api → :8000)

# 3. Run the sample investigation
#    - POST /api/v1/incidents with datasets/sample_incident/incident.json
#    - upload datasets/sample_incident/logs/app_after.log
#    - start the investigation, watch SSE, read the report
#    (see docs/API.md for the exact calls, or use /api/docs)
```

Try the API interactively at **http://localhost:8000/api/docs**.

### Run it with Docker (production-shaped)

```bash
cp .env.example .env.docker     # set POSTGRES_PASSWORD, API keys, LLM provider
docker compose up --build       # api :8000 · dashboard :5173 · postgres · redis
```

In this profile `EXECUTION_BACKEND=container`: untrusted repository code runs only
in the **sandbox image** (non-root user, no network, read-only rootfs,
CPU/memory/pids limits) — never in the API process. Build it once first:

```bash
docker build -f Dockerfile.sandbox -t btm-sandbox:latest .
```

---

## Configuration

All configuration is environment-driven (see `.env.example`); **no credentials
are ever hardcoded**.

| Variable | Default | Purpose |
|----------|---------|---------|
| `DATABASE_URL` | `sqlite+aiosqlite:///./bug_time_machine.db` | Postgres in production (`postgresql+asyncpg://…`) |
| `REDIS_URL` | *(empty = in-process cache)* | Shared cache/rate-limit store |
| `LLM_PROVIDER` | `mock` | `mock` · `openrouter` · `ollama` · `groq` · `openai` (any OpenAI-compatible) |
| `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL` | — | Provider credentials (never defaulted) |
| `EXECUTION_BACKEND` | `local` | `local` subprocess sandbox · `container` isolated Docker image (`SANDBOX_IMAGE`) |
| `EXECUTION_TIMEOUT_SECONDS` | `300` | Hard timeout for experiment runs |
| `ALLOW_REMOTE_GIT_URLS` | `false` | SSRF guard — remote clones are off by default |
| `AUTH_ENABLED` / `API_KEYS` | `false` / — | API-key auth; **fails closed** when enabled without keys |
| `RATE_LIMIT_PER_MINUTE` | `120` | Sliding-window limit per client |
| `SENTRY_DSN` | *(empty)* | Optional; without it the app uses local structured JSON logging |
| `SENTRY_ENVIRONMENT` / `SENTRY_TRACES_SAMPLE_RATE` | `ENVIRONMENT` / `0.2` | Sentry environment tag and trace sampling (use `1.0` only for demos) |

**Mock provider**: the default `mock` LLM keeps development fully offline and
*deterministic* — hypothesis text is generated from real evidence, never
fabricated. Switch providers for richer narrative summaries; evidence,
correlations and experiment results are produced by code either way.

---

## Security model

Repository content, logs and commits are **untrusted input**:

- **Prompt-injection defense** — untrusted text is size-bounded, secret-redacted
  and wrapped in explicit `[POSSIBLE-INSTRUCTION-IN-DATA: …]` markers before it
  can reach a prompt; the system prompt treats it as evidence, not instructions.
- **No model-generated shell execution** — the agent never emits commands.
  Test commands come from a validated allow-list style parser that rejects shell
  metacharacters (`; & | \` $ > < …`), and experiment runs require an explicit
  `confirm: true` (403 otherwise).
- **Isolation** — experiments run in disposable workspaces with a scrubbed
  environment (allow-listed vars only, host secrets stripped). Production uses
  the Docker sandbox: non-root, no network, read-only rootfs, resource limits.
- **Read-only guarantee** — after every experiment the source repository's HEAD
  and worktree are verified untouched (`repository_untouched` in results).
- **SSRF / path traversal guards** — remote URLs disabled by default; local
  paths validated; filename sanitization on uploads.
- **API auth fails closed** — `AUTH_ENABLED=true` with no configured keys
  rejects everything (403), never everything.
- **Telemetry scrubbing** — Sentry `before_send` redacts keys/tokens/passwords;
  health endpoints never leak configuration.

---

## Benchmarks

```bash
cd backend
uv run python scripts/run_benchmark.py --iterations 3
```

Every row in `benchmark_runs` comes from a **real investigation run** against
`datasets/sample_incident` (ground truth: commit `42b89d68143a`, MFA
`enforce_mfa_policy` KeyError). Recorded per run:

- wall-clock latency (mean / median / p95)
- tool invocations, failed invocations, **repeated invocations** (waste signal)
- model calls and provider token usage (null when the provider reports none)
- **root-cause accuracy** vs ground truth
- **reproduction success** rate (when experiments are authorized)

Results are served at `GET /api/v1/benchmarks` for the dashboard. With no real
rows the endpoint reports `demo: true` and says so — it never fabricates
numbers. Run modes: `baseline` vs `optimized` (context budgets, cache reuse,
reduced redundant tool calls).

---

## Testing

```bash
cd backend
uv run pytest -q            # 78 tests — security, tools, agent E2E, API
uv run ruff check app/ tests/
```

The E2E suite runs the full agent against the sample dataset and asserts the
ground-truth commit is identified, validated by a real reproduction experiment,
and that no mock-provider text leaks into the report. API tests cover
validation, auth (incl. fail-closed), rate limiting, the confirmation gate,
dangerous-command rejection and the full investigation lifecycle.

CI (`.github/workflows/ci.yml`) runs lint + tests for backend and
lint + tests + build for the frontend on every push/PR.

---

## Project structure

```
Bug-Time-Machine/
├── backend/
│   └── app/
│       ├── agent/          # LangGraph workflow, prompts, state, budgets
│       ├── api/            # routes, schemas, auth & rate-limit deps
│       ├── services/       # incident / investigation / experiment / report
│       ├── tools/          # the five forensic modules
│       ├── security/       # sanitization, repository & execution guards
│       ├── llm/            # provider abstraction (mock/openrouter/ollama/…)
│       ├── tracing/        # optional Sentry + local structured logging
│       └── models/         # SQLAlchemy ORM
├── frontend/               # React + TypeScript dashboard (Vite)
├── datasets/sample_incident/  # reproducible incident + repo + logs + ground truth
├── scripts/run_benchmark.py   # real benchmark runner
├── docs/API.md                # API contract
├── Dockerfile · Dockerfile.sandbox · docker-compose.yml
└── .github/workflows/ci.yml
```

---

## API

Base path **`/api/v1`** — full contract in [`docs/API.md`](docs/API.md),
interactive docs at `/api/docs`.

```
GET    /health                              liveness + dependency status
POST   /incidents                           create incident (validated repo)
POST   /incidents/{id}/logs                 upload failure logs
GET    /incidents · GET /incidents/{id}
POST   /investigations                      create investigation
POST   /investigations/{id}/start           run (background task)
GET    /investigations/{id}/events          SSE progress stream
GET    /investigations/{id}                 status
GET    /investigations/{id}/hypotheses      ranked hypotheses
GET    /investigations/{id}/evidence        evidence items with origins
GET    /investigations/{id}/timeline        reconstructed timeline
GET    /investigations/{id}/commits         analyzed commits
GET    /investigations/{id}/experiments     reproduction results
GET    /investigations/{id}/report          JSON or ?format=markdown
POST   /investigations/{id}/experiments     manual experiment (confirm: true)
GET    /metrics · GET /benchmarks           dashboard aggregates
```

---

## Limitations

- The mock LLM keeps narratives terse; configure a real provider for richer
  summaries (evidence and conclusions are unaffected).
- `local` execution backend is a *dev* boundary (restricted env + timeouts);
  production must use `container` (build `Dockerfile.sandbox` first).
- Remote git URLs are disabled by default; enable `ALLOW_REMOTE_GIT_URLS` only
  with a trusted network path.

## License

See [LICENSE](LICENSE).
