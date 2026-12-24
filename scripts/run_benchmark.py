#!/usr/bin/env python
"""BUG TIME MACHINE — benchmark runner (baseline vs optimized).

Runs the sample incident investigation N times per mode and records REAL
measurements in the `benchmark_runs` table, which the dashboard reads
(GET /api/v1/benchmarks). Nothing here is simulated: every row comes from
an actual investigation run.

Metrics per run:
- latency_ms               wall clock of the full investigation
- model_calls              LLM invocations (mock provider => 0 billed tokens)
- tool_invocations         forensic tool calls made by the agent
- failed_tool_invocations  tool calls that could not complete
- repeated_tool_invocations total calls minus distinct tools (waste signal)
- correct_root_cause       top hypothesis == ground-truth commit
- reproduction_success     experiment classified 'reproduces' (when enabled)
- input/output_tokens      provider usage when available (null otherwise)

Usage (from the repository root or backend/):

    uv run python scripts/run_benchmark.py --iterations 3
    uv run python scripts/run_benchmark.py --modes baseline --iterations 5
    uv run python scripts/run_benchmark.py --no-experiments
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND = REPO_ROOT / "backend"
sys.path.insert(0, str(BACKEND))

DATASET = REPO_ROOT / "datasets" / "sample_incident"

DEFAULT_DATABASE_URL = f"sqlite+aiosqlite:///{BACKEND / 'bug_time_machine.db'}"


def load_incident() -> tuple[dict, dict]:
    incident = json.loads((DATASET / "incident.json").read_text(encoding="utf-8"))
    ground_truth = json.loads((DATASET / "ground_truth.json").read_text(encoding="utf-8"))
    incident["id"] = f"benchmark-{uuid.uuid4().hex[:8]}"
    incident["log_artifact_path"] = str(Path(incident["log_files"]["after"]))
    return incident, ground_truth


def run_once(mode: str, *, authorize_experiments: bool) -> dict:
    from app.agent.investigator import run_sync_for_tests

    incident, _ = load_incident()
    config = {
        "mode": mode,
        "authorize_experiments": authorize_experiments,
        "test_command": "python -m pytest -q tests/",
    }
    started = time.perf_counter()
    result = run_sync_for_tests(incident, config)
    elapsed_ms = (time.perf_counter() - started) * 1000
    return {"result": result, "latency_ms": elapsed_ms}


def evaluate(result: dict, ground_truth: dict, *, experiments: bool) -> dict:
    hypotheses = result.get("hypotheses") or []
    top = hypotheses[0] if hypotheses else None
    correct = bool(top and top.get("suspected_commit") == ground_truth["expected_suspect_sha"])

    reproduction: bool | None = None
    if experiments:
        exp_results = result.get("experiment_results") or []
        reproduction = bool(exp_results and exp_results[0].get("reproduction") == "reproduces")

    counters = result.get("counters") or {}
    return {
        "correct_root_cause": correct,
        "reproduction_success": reproduction,
        "tool_invocations": int(counters.get("tool_calls", 0)),
        "failed_tool_invocations": int(counters.get("failed_tool_calls", 0)),
        "repeated_tool_invocations": int(counters.get("repeated_tool_calls", 0)),
        "model_calls": int(counters.get("model_calls", 0)),
        "stage": result.get("stage"),
        "error": result.get("error"),
        "top_status": top.get("status") if top else None,
        "hypothesis_count": len(hypotheses),
        "limitations": result.get("limitations") or [],
    }


async def persist(rows: list[dict], database_url: str) -> None:
    from sqlalchemy.ext.asyncio import create_async_engine

    from app.database.base import Base
    from app.models import BenchmarkRun

    engine = create_async_engine(database_url)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    from sqlalchemy.ext.asyncio import async_sessionmaker

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        for row in rows:
            session.add(BenchmarkRun(id=str(uuid.uuid4()), **row))
        await session.commit()
    await engine.dispose()


def summarize(rows: list[dict]) -> dict:
    out: dict = {}
    for mode in sorted({r["mode"] for r in rows}):
        subset = [r for r in rows if r["mode"] == mode]
        latencies = sorted(r["latency_ms"] for r in subset)
        out[mode] = {
            "runs": len(subset),
            "latency_mean_ms": round(sum(latencies) / len(latencies), 1),
            "latency_p95_ms": round(latencies[min(len(latencies) - 1, int(len(latencies) * 0.95))], 1),
            "tool_invocations_mean": round(
                sum(r["tool_invocations"] for r in subset) / len(subset), 2
            ),
            "repeated_tool_invocations_mean": round(
                sum(r["repeated_tool_invocations"] for r in subset) / len(subset), 2
            ),
            "failed_tool_invocations_total": sum(
                r["failed_tool_invocations"] for r in subset
            ),
            "model_calls_mean": round(sum(r["model_calls"] for r in subset) / len(subset), 2),
            "root_cause_accuracy": round(
                sum(1 for r in subset if r["correct_root_cause"]) / len(subset), 3
            ),
            "reproduction_success_rate": (
                round(
                    sum(1 for r in subset if r["reproduction_success"]) / len(subset), 3
                )
                if subset and subset[0]["reproduction_success"] is not None
                else None
            ),
        }
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description="Run real benchmark investigations")
    parser.add_argument("--iterations", type=int, default=3, help="runs per mode")
    parser.add_argument(
        "--modes",
        nargs="+",
        default=["baseline", "optimized"],
        choices=["baseline", "optimized"],
    )
    parser.add_argument(
        "--no-experiments",
        action="store_true",
        help="skip reproduction experiments (faster; reproduction metric = null)",
    )
    parser.add_argument(
        "--database-url",
        default=__import__("os").environ.get("DATABASE_URL", DEFAULT_DATABASE_URL),
        help="where to store benchmark rows",
    )
    parser.add_argument("--json", action="store_true", help="print JSON summary only")
    args = parser.parse_args()

    authorize = not args.no_experiments
    _, ground_truth = load_incident()
    rows: list[dict] = []

    for mode in args.modes:
        for i in range(1, args.iterations + 1):
            print(f"[{mode}] run {i}/{args.iterations} ...", flush=True)
            outcome = run_once(mode, authorize_experiments=authorize)
            metrics = evaluate(outcome["result"], ground_truth, experiments=authorize)
            if metrics["error"]:
                print(f"  !! run failed: {metrics['error']}", flush=True)
            rows.append(
                {
                    "dataset": "sample_incident/acme_auth_mfa_regression",
                    "mode": mode,
                    "iteration": i,
                    "is_demo_data": False,
                    "latency_ms": round(outcome["latency_ms"], 1),
                    "input_tokens": None,  # mock provider reports no usage
                    "output_tokens": None,
                    "tool_invocations": metrics["tool_invocations"],
                    "failed_tool_invocations": metrics["failed_tool_invocations"],
                    "repeated_tool_invocations": metrics["repeated_tool_invocations"],
                    "model_calls": metrics["model_calls"],
                    "correct_root_cause": metrics["correct_root_cause"],
                    "reproduction_success": metrics["reproduction_success"],
                    "details": {
                        "stage": metrics["stage"],
                        "top_status": metrics["top_status"],
                        "hypothesis_count": metrics["hypothesis_count"],
                        "limitations": metrics["limitations"],
                        "experiments_authorized": authorize,
                    },
                }
            )
            print(
                f"  latency={rows[-1]['latency_ms']}ms "
                f"tools={rows[-1]['tool_invocations']} "
                f"repeated={rows[-1]['repeated_tool_invocations']} "
                f"correct_root_cause={rows[-1]['correct_root_cause']} "
                f"reproduced={rows[-1]['reproduction_success']}",
                flush=True,
            )

    asyncio.run(persist(rows, args.database_url))
    summary = summarize(rows)
    if args.json:
        print(json.dumps(summary, indent=2))
    else:
        print("\n=== BENCHMARK SUMMARY (real runs) ===")
        print(json.dumps(summary, indent=2))
        print(f"\nStored {len(rows)} row(s) in benchmark_runs via {args.database_url}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
