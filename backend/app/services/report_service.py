"""Report service: renders the persisted investigation report as JSON or
Markdown (and returns structured sections for the frontend)."""

from __future__ import annotations

import json
from typing import Any


def to_markdown(report: dict[str, Any]) -> str:
    """Render the report as a Markdown document."""
    lines: list[str] = ["# Bug Time Machine — Investigation Report", ""]
    lines += ["## 1. Executive Summary", "", report.get("executive_summary", "_none_"), ""]

    incident = report.get("incident") or {}
    lines += [
        "## 2. Incident",
        "",
        f"- **Title:** {incident.get('title', '')}",
        f"- **Severity:** {incident.get('severity', '')}",
        f"- **Occurred:** {incident.get('occurred_at') or 'unknown'}",
        f"- **Repository:** {incident.get('repository') or 'none'}",
        "",
        incident.get("description", ""),
        "",
    ]

    scope = report.get("scope") or {}
    lines += [
        "## 3. Investigation Scope",
        "",
        f"- Commits analyzed: {scope.get('commits_analyzed', 0)}",
        f"- Log errors found: "
        f"{scope.get('log_errors') if scope.get('log_errors') is not None else 'n/a'}",
        f"- Agent mode: {scope.get('mode', '')}",
        f"- Experiments authorized: {scope.get('experiments_authorized')}",
        "",
        "## 4. Timeline",
        "",
    ]
    for event in (report.get("timeline") or [])[:100]:
        lines.append(
            f"- `{event.get('at') or 'unknown'}` **{event.get('kind')}** — {event.get('title')}"
        )
    lines.append("")

    lines += ["## 5. Relevant Commits", ""]
    for c in report.get("relevant_commits") or []:
        lines.append(
            f"- **{c.get('short_sha')}** {c.get('subject')} "
            f"(score {c.get('score')}, sufficient={c.get('evidence_sufficient')})"
        )
        if c.get("explanation"):
            lines.append(f"  - {c['explanation']}")
    lines.append("")

    lines += ["## 6. Log Findings", ""]
    log = report.get("log_findings")
    if log:
        lines.append(
            f"- {log.get('error_count', 0)} error events, "
            f"{log.get('distinct_error_fingerprints', 0)} distinct fingerprints"
        )
        window = log.get("failure_window") or {}
        lines.append(
            f"- Failure window: {window.get('first_error_at')} → {window.get('last_error_at')}"
        )
        for g in (log.get("error_groups") or [])[:10]:
            lines.append(
                f"- `{g.get('fingerprint')}` x{g.get('count')} "
                f"{g.get('exception_type') or ''}: {g.get('sample_message', '')[:160]}"
            )
    else:
        lines.append("- No logs analyzed.")
    lines.append("")

    lines += ["## 7. Correlation Analysis", ""]
    corr = report.get("correlation")
    if corr:
        lines.append(f"- {corr.get('conclusion', '')}")
        method = corr.get("methodology") or {}
        if method.get("note"):
            lines.append(f"- Method: {method['note']}")
    else:
        lines.append("- Correlation not possible with available evidence.")
    lines.append("")

    lines += ["## 8. Ranked Hypotheses", ""]
    for h in report.get("ranked_hypotheses") or []:
        lines += [
            f"### {h.get('hypothesis_id')} (rank {h.get('rank')}) — {h.get('status')}",
            "",
            h.get("description", ""),
            "",
            f"- Confidence: **{h.get('confidence')}** ({h.get('confidence_basis')}) — "
            f"{h.get('confidence_explanation', '')}",
            f"- Suspected commit: `{h.get('suspected_commit') or 'n/a'}`",
            f"- Suspected file: `{h.get('suspected_file') or 'n/a'}`",
            f"- Suspected function: `{h.get('suspected_function') or 'n/a'}`",
            "",
            "**Supporting evidence:**",
        ]
        for s in h.get("supporting_evidence") or []:
            lines.append(f"- {s}")
        lines += ["", "**Contradicting evidence:**"]
        contra = h.get("contradicting_evidence") or []
        lines += [f"- {c}" for c in contra] or ["- none"]
        lines += [
            "",
            f"**Recommended experiment:** {h.get('recommended_experiment', '')}",
            "",
        ]

    lines += ["## 9. Supporting Evidence", ""]
    for e in report.get("supporting_evidence") or []:
        lines.append(f"- [{e.get('kind')}/{e.get('source')}] {e.get('summary')}")
    lines.append("")

    lines += ["## 10. Contradicting Evidence", ""]
    contra = report.get("contradicting_evidence") or []
    lines += [f"- {c}" for c in contra] or ["- none"]
    lines.append("")

    lines += ["## 11. Reproduction Experiments", ""]
    exps = report.get("reproduction_experiments") or []
    if exps:
        for e in exps:
            run_a = e.get("run_a") or {}
            run_b = e.get("run_b") or {}
            lines += [
                f"- Result: **{e.get('reproduction')}**",
                f"  - Suspect `{str(e.get('revision_a'))[:12]}` exit={run_a.get('exit_code')} "
                f"({run_a.get('duration_seconds')}s)",
                f"  - Baseline `{str(e.get('revision_b'))[:12] if e.get('revision_b') else 'n/a'}` "
                f"exit={run_b.get('exit_code') if run_b else 'n/a'}",
                f"  - Command: `{e.get('test_command')}`",
                f"  - Source repository untouched: {e.get('repository_untouched')}",
            ]
    else:
        not_run = report.get("experiment_plans_not_run") or []
        lines.append("- No experiments executed.")
        for p in not_run:
            lines.append(
                f"  - Planned (awaiting authorization): `{p.get('test_command')}` at "
                f"{str(p.get('revision_a'))[:12]}"
            )
    lines.append("")

    lines += [
        "## 12. Final Conclusion",
        "",
        report.get("final_conclusion", "_none_"),
        "",
        "## 13. Remaining Uncertainty",
        "",
    ]
    uncertainty = report.get("remaining_uncertainty") or []
    lines += [f"- {u}" for u in uncertainty] or ["- none"]
    lines += ["", "## 14. Recommended Next Steps", ""]
    steps = report.get("recommended_next_steps") or []
    lines += [f"{i}. {s}" for i, s in enumerate(steps, 1)] or ["1. none"]
    lines += [
        "",
        "---",
        f"_Generated at {report.get('generated_at', 'unknown')} by Bug Time Machine._",
        "",
    ]
    return "\n".join(lines)


def render(report: dict[str, Any], fmt: str) -> tuple[str, str]:
    """Return (content, media_type) for the requested format."""
    if fmt == "markdown":
        return to_markdown(report), "text/markdown; charset=utf-8"
    return json.dumps(report, indent=2, default=str), "application/json; charset=utf-8"
