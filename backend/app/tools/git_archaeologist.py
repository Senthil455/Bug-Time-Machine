"""MODULE 1 — GIT ARCHAEOLOGIST.

Read-only historical analysis of a target repository. The original
repository is never modified: all operations use read-only GitPython
access; historical snapshots are obtained later (if needed) via isolated
worktrees by the Reproduction Lab.

All returned structures are plain, JSON-serializable dicts so they can be
persisted and cited as evidence.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import git

from app.security.repository_security import (
    validate_local_path,
    validate_revision,
)
from app.security.sanitization import MAX_DIFF_CHARS, truncate
from app.utils.caching import cache_get, cache_set
from app.utils.logging import get_logger
from app.utils.time_utils import to_utc

logger = get_logger(__name__)

# Cache TTLs (seconds)
_TTL_REPO_META = 600
_TTL_HISTORY = 300
_TTL_DIFF = 600


class GitArchaeologistError(Exception):
    pass


def _cache_key(repo: Path, kind: str, *parts: str) -> str:
    return f"git:{kind}:{repo.as_posix().lower()}:{':'.join(parts)}"


def _subject(commit: Any) -> str:
    """First line of a commit message, bounded."""
    message = commit.message or ""
    lines = message.splitlines()
    return lines[0][:300] if lines else ""


class GitArchaeologist:
    """Read-only git history analysis with query caching."""

    def __init__(self, repo_path: str | Path, *, use_cache: bool = True) -> None:
        self.path = validate_local_path(str(repo_path))
        self.use_cache = use_cache
        if not self.path.exists():
            raise GitArchaeologistError(f"Repository path does not exist: {self.path}")
        try:
            self.repo = git.Repo(str(self.path), search_parent_directories=True)
        except (git.exc.NoSuchPathError, git.exc.InvalidGitRepositoryError) as exc:
            raise GitArchaeologistError(f"Not a valid git repository: {self.path}") from exc
        if self.repo.bare:
            raise GitArchaeologistError(f"Repository is bare: {self.path}")

    # -- basic metadata ----------------------------------------------------
    def repo_metadata(self) -> dict[str, Any]:
        key = _cache_key(self.path, "meta")
        if self.use_cache:
            hit = cache_get(key)
            if hit is not None:
                return hit
        result = {
            "path": str(self.path),
            "is_bare": self.repo.bare,
            "head_sha": self.repo.head.commit.hexsha,
            "current_branch": self._current_branch(),
            "branches": [b.name for b in self.repo.branches],
            "tags": [t.name for t in self.repo.tags],
            "commit_count": self._commit_count(),
        }
        if self.use_cache:
            cache_set(key, result, _TTL_REPO_META)
        return result

    def _current_branch(self) -> str | None:
        try:
            return self.repo.active_branch.name
        except TypeError:
            return None

    def _commit_count(self) -> int:
        try:
            return sum(1 for _ in self.repo.iter_commits())
        except (git.exc.GitCommandError, ValueError):
            return 0

    # -- history -----------------------------------------------------------
    def commit_history(
        self,
        *,
        limit: int = 200,
        skip: int = 0,
        since: datetime | None = None,
        until: datetime | None = None,
        paths: list[str] | None = None,
        rev: str = "HEAD",
    ) -> list[dict[str, Any]]:
        """Chronological (newest first) commit metadata + changed files."""
        rev = validate_revision(rev)
        key = _cache_key(
            self.path,
            "history",
            str(limit),
            str(skip),
            str(since),
            str(until),
            ",".join(paths or []),
            rev,
        )
        if self.use_cache:
            hit = cache_get(key)
            if hit is not None:
                return hit

        kwargs: dict[str, Any] = {"max_count": limit, "skip": skip, "rev": rev}
        if since:
            kwargs["since"] = since
        if until:
            kwargs["until"] = until
        if paths:
            kwargs["paths"] = paths

        commits: list[dict[str, Any]] = []
        try:
            for commit in self.repo.iter_commits(**kwargs):
                try:
                    stats = commit.stats.total
                    insertions, deletions = stats["insertions"], stats["deletions"]
                    files_key = stats.get("files")
                    if isinstance(files_key, dict):
                        files = list(files_key.keys())
                    else:
                        files = []
                except (ValueError, KeyError, git.exc.GitCommandError):
                    insertions = deletions = 0
                    files = []
                if not files:
                    files = self._changed_files(commit)
                commits.append(
                    {
                        "sha": commit.hexsha,
                        "short_sha": commit.hexsha[:12],
                        "author": str(commit.author),
                        "authored_at": to_utc(commit.authored_datetime).isoformat(),
                        "committed_at": to_utc(commit.committed_datetime).isoformat(),
                        "subject": _subject(commit),
                        "parents": [p.hexsha for p in commit.parents],
                        "files_changed": files[:100],
                        "insertions": insertions,
                        "deletions": deletions,
                    }
                )
        except git.exc.GitCommandError as exc:
            raise GitArchaeologistError(f"git history query failed: {exc}") from exc

        if self.use_cache:
            cache_set(key, commits, _TTL_HISTORY)
        return commits

    def _changed_files(self, commit: Any) -> list[str]:
        try:
            if commit.parents:
                diff = commit.parents[0].diff(commit)
            else:
                diff = commit.diff(git.NULL_TREE)
            return [d.a_path or d.b_path for d in diff][:100]
        except (git.exc.GitCommandError, Exception):  # noqa: BLE001
            return []

    # -- diffs -------------------------------------------------------------
    def commit_diff(self, sha: str, *, max_chars: int = MAX_DIFF_CHARS) -> dict[str, Any]:
        sha = validate_revision(sha)
        key = _cache_key(self.path, "diff", sha, str(max_chars))
        if self.use_cache:
            hit = cache_get(key)
            if hit is not None:
                return hit
        try:
            commit = self.repo.commit(sha)
        except (git.exc.BadName, git.exc.GitCommandError, ValueError) as exc:
            raise GitArchaeologistError(f"Unknown revision: {sha}") from exc

        try:
            # `git show --format=` yields the raw patch without the commit
            # header; works for root commits too. (GitPython's Diff.diff
            # attribute is unreliable across versions.)
            raw_patch = self.repo.git.show(sha, "--no-color", "--format=")
        except git.exc.GitCommandError as exc:
            raise GitArchaeologistError(f"diff failed for {sha}: {exc}") from exc

        files: list[dict[str, Any]] = []
        raw_diff_parts: list[str] = []
        current: dict[str, Any] | None = None
        current_lines: list[str] = []
        for line in str(raw_patch).splitlines():
            if line.startswith("diff --git "):
                if current is not None:
                    current["diff"] = truncate("".join(current_lines), 4_000)
                    files.append(current)
                # "diff --git a/path b/path"
                parts = line.split(" b/", 1)
                path = parts[1] if len(parts) == 2 else line
                current = {"path": path, "change_type": "M", "diff": ""}
                current_lines = []
            elif current is not None:
                if line.startswith(("new file", "deleted file", "rename ")):
                    current["change_type"] = line.split(" ", 1)[0][0].upper()
                current_lines.append(line + "\n")
                raw_diff_parts.append(line + "\n")
        if current is not None:
            current["diff"] = truncate("".join(current_lines), 4_000)
            files.append(current)

        result = {
            "sha": commit.hexsha,
            "subject": (commit.message or "").splitlines()[0] if commit.message else "",
            "files": files,
            "raw_diff": truncate("".join(raw_diff_parts), max_chars),
        }
        if self.use_cache:
            cache_set(key, result, _TTL_DIFF)
        return result

    def file_history(self, filepath: str, *, limit: int = 100) -> list[dict[str, Any]]:
        """Commits touching a specific file."""
        return self.commit_history(limit=limit, paths=[filepath])

    def show_file_at(self, filepath: str, rev: str) -> str | None:
        """Contents of a file at a revision (read-only)."""
        rev = validate_revision(rev)
        try:
            blob = self.repo.git.show(f"{rev}:{filepath}")
            return truncate(str(blob), 20_000)
        except git.exc.GitCommandError:
            return None

    # -- working / failing revision detection ------------------------------
    def last_commit_before(self, moment: datetime) -> dict[str, Any] | None:
        """Most recent commit strictly before `moment` (last-known-working candidate)."""
        moment = to_utc(moment)
        history = self.commit_history(limit=500)
        for c in history:  # newest first
            authored = datetime.fromisoformat(c["authored_at"])
            if authored < moment:
                return c
        return None

    def first_commit_after(self, moment: datetime) -> dict[str, Any] | None:
        """Oldest commit strictly after `moment` (first-failing candidate)."""
        moment = to_utc(moment)
        history = self.commit_history(limit=500)
        for c in reversed(history):
            authored = datetime.fromisoformat(c["authored_at"])
            if authored > moment:
                return c
        return None

    def commits_between(self, old_rev: str, new_rev: str) -> list[dict[str, Any]]:
        """Commits reachable from new_rev but not old_rev (the change set)."""
        old_rev, new_rev = validate_revision(old_rev), validate_revision(new_rev)
        try:
            shas = list(self.repo.iter_commits(f"{old_rev}..{new_rev}"))
        except git.exc.GitCommandError as exc:
            raise GitArchaeologistError(f"range query failed: {exc}") from exc
        wanted = {c.hexsha for c in shas}
        return [c for c in self.commit_history(limit=500) if c["sha"] in wanted]

    def verify_repo_unchanged(self, expected_head: str) -> bool:
        """Read-only guarantee check: HEAD still at expected revision."""
        try:
            return self.repo.head.commit.hexsha == expected_head
        except Exception:  # noqa: BLE001
            return False


def extract_symbols_from_diff(raw_diff: str) -> dict[str, set[str]]:
    """Best-effort extraction of changed function/class names from a unified diff.

    Deterministic heuristics only — no LLM involved.
    """
    import re

    functions: set[str] = set()
    classes: set[str] = set()
    current_file = ""
    func_re = re.compile(r"^(?:\+\+\+ b/|\s{4})?(?P<file>\S+)$")
    changed_re = re.compile(r"^[+-]\s*(?:async\s+)?def\s+(?P<name>\w+)")
    class_re = re.compile(r"^[+-]\s*class\s+(?P<name>\w+)")
    js_func_re = re.compile(r"^[+-]\s*(?:export\s+)?(?:async\s+)?function\s+(?P<name>\w+)")
    js_method_re = re.compile(
        r"^[+-]\s*(?:public|private|protected)?\s*(?:async\s+)?(?P<name>\w+)\s*\("
    )

    for line in raw_diff.splitlines():
        if line.startswith("+++ b/"):
            current_file = line[6:]
            continue
        if not line.startswith(("+", "-")):
            continue
        for rx in (changed_re, class_re, js_func_re):
            m = rx.match(line)
            if m:
                (classes if rx is class_re else functions).add(m.group(1))
        if current_file.endswith((".js", ".ts", ".tsx", ".jsx")):
            m = js_method_re.match(line)
            if m and m.group(1) not in {"if", "for", "while", "switch", "catch", "return"}:
                functions.add(m.group(1))
    _ = func_re  # reserved for future path parsing
    return {"functions": functions, "classes": classes}
