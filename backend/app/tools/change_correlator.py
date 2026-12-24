"""MODULE 3 — CHANGE CORRELATOR.

Deterministic, explainable correlation between observed failures and
historical commits. Every score is a weighted sum of named signals, and
every candidate carries a human-readable explanation.

Core principle: temporal proximity is a WEAK signal and is never presented
as proof of causation. When total evidence is insufficient, the engine
explicitly reports "insufficient evidence" instead of inventing a culprit.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.utils.logging import get_logger
from app.utils.time_utils import parse_timestamp, to_utc

logger = get_logger(__name__)

# --- tunable weights (documented; no magic numbers without explanation) -----
WEIGHTS: dict[str, float] = {
    # Strong signals: direct technical linkage.
    "stack_overlap": 0.30,       # stack-trace file/function appears in the diff
    "file_overlap": 0.18,        # changed files appear in error traces/logs
    "symbol_overlap": 0.14,      # changed functions/classes named in errors
    # Medium signals: structural relevance.
    "dependency_relevance": 0.10,   # diff touches deps/config referenced by the error
    "error_keyword": 0.10,          # commit message mentions the failing component
    "test_regression": 0.10,        # commit modified tests covering the failure area
    # Weak signal: timing only.
    "temporal": 0.08,            # proximity of commit to first failure
    # Negative signal: commit unrelated to any failing artifact.
    "unrelated": -0.20,
}

# Below this total score a candidate is "insufficient evidence".
INSUFFICIENT_EVIDENCE_THRESHOLD = 0.25
# A candidate whose only positive signal is temporal is capped here so
# chronology alone can never dominate.
TEMPORAL_ONLY_CAP = 0.15


@dataclass
class CandidateChange:
    sha: str
    short_sha: str
    subject: str
    authored_at: str | None
    signals: dict[str, float] = field(default_factory=dict)
    score: float = 0.0
    explanation: str = ""
    matched_files: list[str] = field(default_factory=list)
    matched_symbols: list[str] = field(default_factory=list)
    evidence_sufficient: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "sha": self.sha,
            "short_sha": self.short_sha,
            "subject": self.subject,
            "authored_at": self.authored_at,
            "score": round(self.score, 4),
            "signals": {k: round(v, 4) for k, v in self.signals.items() if v},
            "explanation": self.explanation,
            "matched_files": self.matched_files,
            "matched_symbols": self.matched_symbols,
            "evidence_sufficient": self.evidence_sufficient,
        }


class ChangeCorrelator:
    """Deterministic relevance scoring of commits against failure evidence."""

    def __init__(
        self,
        commits: list[dict[str, Any]],
        *,
        failure_first_seen: datetime | None = None,
        stack_locations: list[dict[str, Any]] | None = None,
        error_keywords: list[str] | None = None,
        failing_files: list[str] | None = None,
        changed_functions_by_sha: dict[str, dict[str, set[str]]] | None = None,
        config_or_dep_paths: list[str] | None = None,
    ) -> None:
        self.commits = commits
        self.failure_first_seen = to_utc(failure_first_seen) if failure_first_seen else None
        self.stack_locations = stack_locations or []
        self.error_keywords = [k.lower() for k in (error_keywords or [])]
        self.failing_files = failing_files or []
        self.changed_functions_by_sha = changed_functions_by_sha or {}
        self.config_or_dep_paths = config_or_dep_paths or []

    # -- helpers -----------------------------------------------------------
    @staticmethod
    def _basename(path: str) -> str:
        return path.replace("\\", "/").split("/")[-1]

    def _stack_files(self) -> set[str]:
        return {
            str(f.get("file", ""))
            for f in self.stack_locations
            if isinstance(f, dict) and f.get("file")
        }

    def _stack_functions(self) -> set[str]:
        return {
            str(f.get("func", "") or f.get("function", ""))
            for f in self.stack_locations
            if isinstance(f, dict) and (f.get("func") or f.get("function"))
        }

    def _temporal_signal(self, commit_time: datetime | None) -> float:
        """Normalized 0..1 closeness of a commit to the first observed failure.

        Within 24h of the first failure => 1.0, decaying linearly to 0 at 7
        days. Returns 0.0 when the failure time is unknown (signal
        unavailable, never guessed).
        """
        if not self.failure_first_seen or not commit_time:
            return 0.0
        delta = abs((self.failure_first_seen - commit_time).total_seconds())
        if delta <= 86_400:
            return 1.0
        if delta >= 7 * 86_400:
            return 0.0
        return 1.0 - (delta - 86_400) / (6 * 86_400)

    # -- main scoring ------------------------------------------------------
    def correlate(self, *, limit: int = 20) -> dict[str, Any]:
        candidates: list[CandidateChange] = []

        for commit in self.commits:
            signals: dict[str, float] = {}
            matched_files: list[str] = []
            matched_symbols: list[str] = []

            files = [str(f) for f in commit.get("files_changed", [])]
            sha = commit["sha"]
            changed_funcs = self.changed_functions_by_sha.get(sha, {})
            changed_names: set[str] = set()
            for names in changed_funcs.values():
                changed_names |= set(names)

            # Signal: stack-trace overlap
            stack_files = self._stack_files()
            for sf in stack_files:
                if not sf:
                    continue
                if any(sf == f or sf.endswith("/" + f) or f.endswith("/" + sf) for f in files):
                    signals["stack_overlap"] = max(signals.get("stack_overlap", 0.0), 1.0)
                    matched_files.append(sf)

            # Signal: file overlap with failing files
            for ff in self.failing_files:
                if any(
                    ff == f or self._basename(ff) == self._basename(f) for f in files
                ):
                    signals["file_overlap"] = max(signals.get("file_overlap", 0.0), 1.0)
                    matched_files.append(ff)

            # Signal: symbol overlap (changed function named in error/stack)
            stack_funcs = self._stack_functions()
            overlap = changed_names & stack_funcs
            if overlap:
                signals["symbol_overlap"] = 1.0
                matched_symbols.extend(sorted(overlap)[:10])

            # Signal: error keyword in commit message or changed paths
            subject = (commit.get("subject") or "").lower()
            path_blob = " ".join(files).lower()
            for kw in self.error_keywords:
                if kw in subject:
                    signals["error_keyword"] = max(signals.get("error_keyword", 0.0), 1.0)
                if kw in path_blob:
                    signals["dependency_relevance"] = max(
                        signals.get("dependency_relevance", 0.0), 0.5
                    )

            # Signal: config/dependency paths touched
            for dep in self.config_or_dep_paths:
                if any(dep == f or self._basename(dep) == self._basename(f) for f in files):
                    signals["dependency_relevance"] = max(
                        signals.get("dependency_relevance", 0.0), 1.0
                    )

            # Signal: temporal proximity (weak)
            authored = commit.get("authored_at")
            commit_dt = parse_timestamp(authored) if authored else None
            t = self._temporal_signal(commit_dt)
            if t > 0:
                signals["temporal"] = t

            # Signal: unrelated (no overlap at all)
            meaningful = [
                k
                for k in signals
                if k
                in {
                    "stack_overlap",
                    "file_overlap",
                    "symbol_overlap",
                    "dependency_relevance",
                    "error_keyword",
                }
            ]
            if not meaningful:
                signals["unrelated"] = 1.0

            # Weighted sum
            score = sum(WEIGHTS.get(k, 0.0) * v for k, v in signals.items())

            # Guard: chronology alone never dominates.
            positive = {k: v for k, v in signals.items() if k != "unrelated" and v > 0}
            if set(positive) == {"temporal"}:
                score = min(score, TEMPORAL_ONLY_CAP)

            sufficient = score >= INSUFFICIENT_EVIDENCE_THRESHOLD and bool(meaningful)

            candidates.append(
                CandidateChange(
                    sha=sha,
                    short_sha=commit.get("short_sha", sha[:12]),
                    subject=commit.get("subject", ""),
                    authored_at=authored,
                    signals=signals,
                    score=score,
                    explanation=self._explain(
                        signals, matched_files, matched_symbols, score, sufficient
                    ),
                    matched_files=sorted(set(matched_files)),
                    matched_symbols=sorted(set(matched_symbols)),
                    evidence_sufficient=sufficient,
                )
            )

        candidates.sort(key=lambda c: c.score, reverse=True)
        top = candidates[:limit]

        sufficient = [c for c in top if c.evidence_sufficient]
        result: dict[str, Any] = {
            "candidates": [c.to_dict() for c in top],
            "insufficient_evidence": not sufficient,
            "methodology": {
                "weights": WEIGHTS,
                "insufficient_evidence_threshold": INSUFFICIENT_EVIDENCE_THRESHOLD,
                "temporal_only_cap": TEMPORAL_ONLY_CAP,
                "note": (
                    "Scores are deterministic weighted sums of named signals. "
                    "Temporal proximity alone is capped and never treated as causation."
                ),
            },
        }
        if not sufficient:
            result["conclusion"] = (
                "INSUFFICIENT EVIDENCE: no commit shows technical linkage to the "
                "observed failure beyond chronological proximity."
            )
        else:
            best = sufficient[0]
            result["top_candidate"] = best.to_dict()
            result["conclusion"] = (
                f"Strongest candidate {best.short_sha} with score {best.score:.2f} "
                f"— {best.explanation}"
            )
        return result

    def _explain(
        self,
        signals: dict[str, float],
        matched_files: list[str],
        matched_symbols: list[str],
        score: float,
        sufficient: bool,
    ) -> str:
        if not sufficient:
            if signals.get("unrelated"):
                return (
                    "No technical overlap between this change and the observed failure "
                    "artifacts (stack traces, failing files, error keywords)."
                )
            return (
                "Only chronological proximity links this change to the failure — "
                "insufficient evidence for causation."
            )
        parts: list[str] = []
        # Deduplicate while preserving order: the same file can match both
        # the stack trace and the failing-files signal.
        files_seen = list(dict.fromkeys(matched_files))
        if signals.get("stack_overlap") and signals.get("file_overlap"):
            parts.append(
                "diff touches files in the failure stack trace "
                f"({', '.join(files_seen[:3])})"
            )
        elif signals.get("stack_overlap"):
            parts.append(
                "diff touches files appearing in the failure stack trace "
                f"({', '.join(files_seen[:3])})"
            )
        elif signals.get("file_overlap"):
            parts.append(f"diff modifies failing files ({', '.join(files_seen[:3])})")
        if signals.get("symbol_overlap"):
            parts.append(
                f"changed functions overlap with error sites ({', '.join(matched_symbols[:5])})"
            )
        if signals.get("dependency_relevance"):
            parts.append("diff modifies configuration/dependency files relevant to the error")
        if signals.get("error_keyword"):
            parts.append("commit message references the failing component")
        if signals.get("test_regression"):
            parts.append("commit modified tests covering the failure area")
        if signals.get("temporal"):
            parts.append("commit occurred shortly before the first observed failure (weak signal)")
        return "; ".join(parts) + f" (score {score:.2f})"


def extract_stack_locations(error_summary: dict[str, Any]) -> list[dict[str, Any]]:
    """Pull top stack frames out of a Log Detective error summary."""
    frames: list[dict[str, Any]] = []
    for group in error_summary.get("error_groups", []):
        tf = group.get("top_frame")
        if tf:
            frames.append(tf)
    earliest = error_summary.get("earliest_error") or {}
    frames.extend(earliest.get("stack_frames", []))
    # Deduplicate by file+func
    seen: set[tuple] = set()
    out: list[dict[str, Any]] = []
    for f in frames:
        key = (f.get("file"), f.get("func"))
        if key not in seen:
            seen.add(key)
            out.append(f)
    return out[:30]


def failure_keywords(error_summary: dict[str, Any]) -> list[str]:
    """Derive search keywords from error types and stack frames (deterministic)."""
    keywords: set[str] = set()

    def harvest(frame: dict[str, Any]) -> None:
        func = frame.get("func")
        if func:
            keywords.add(str(func))
        file_ = frame.get("file")
        if file_:
            base = str(file_).replace("\\", "/").split("/")[-1]
            if "." in base:
                keywords.add(base.rsplit(".", 1)[0])

    for group in error_summary.get("error_groups", []):
        if group.get("exception_type"):
            keywords.add(str(group["exception_type"]))
        tf = group.get("top_frame") or {}
        if tf:
            harvest(tf)

    earliest = error_summary.get("earliest_error") or {}
    if earliest.get("exception_type"):
        keywords.add(str(earliest["exception_type"]))
    for frame in earliest.get("stack_frames", []):
        harvest(frame)

    return sorted(keywords)[:20]
