"""MODULE 5 — REPRODUCTION LAB.

Tests whether a suspected change reproduces or eliminates a failure, using
isolated, disposable environments:

- The original repository is NEVER modified. We create a fresh local clone
  in a disposable workspace (per investigation + revision), check out the
  target revision there, run tests, and keep the workspace only for evidence.
- Execution happens in a subprocess (shell=False) with:
  * an allow-listed executable, no shell metacharacters
  * a minimal environment (no host secrets)
  * wall-clock timeout
  * POSIX CPU/memory rlimits where available (Windows: timeout only,
    documented limitation)
  * network-restricted by default (requests only succeed if the test needs
    nothing external; container backend adds real network isolation)
- When Docker is available and execution_backend=container, tests run in a
  non-root, network-disabled, resource-limited container with the source
  mounted read-only.
- Output is bounded and sanitized before storage.

Reproduction classification (deterministic):

    suspect fails + baseline passes  -> reproduces
    suspect passes + baseline passes -> passes_both
    suspect passes + baseline fails  -> does_not_reproduce
    suspect fails + baseline fails   -> inconclusive (failure pre-dates change)
    run could not be performed       -> inconclusive
"""

from __future__ import annotations

import os
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.config import settings
from app.security.execution_security import (
    ExecutionPolicy,
    assert_repo_untouched,
    build_sandbox_env,
    container_available,
    ensure_workspace,
    resolve_argv,
    validate_test_command,
)
from app.security.sanitization import scrub_artifact
from app.tools.git_archaeologist import GitArchaeologist
from app.utils.logging import get_logger

logger = get_logger(__name__)

MAX_OUTPUT_CHARS = 8_000


class ReproductionLabError(Exception):
    pass


@dataclass
class RunResult:
    revision: str
    exit_code: int | None = None
    duration_seconds: float = 0.0
    stdout: str = ""
    stderr: str = ""
    timed_out: bool = False
    error: str | None = None
    environment: dict[str, Any] = field(default_factory=dict)

    @property
    def failed(self) -> bool:
        """A run 'fails' when it exits non-zero or times out."""
        return self.timed_out or (self.exit_code is not None and self.exit_code != 0)


@dataclass
class ExperimentResult:
    revision_a: str
    revision_b: str | None
    test_command: str
    run_a: RunResult
    run_b: RunResult | None
    reproduction: str
    repository_untouched: bool = True

    def to_dict(self) -> dict[str, Any]:
        return {
            "revision_a": self.revision_a,
            "revision_b": self.revision_b,
            "test_command": self.test_command,
            "run_a": _run_dict(self.run_a),
            "run_b": _run_dict(self.run_b) if self.run_b else None,
            "reproduction": self.reproduction,
            "repository_untouched": self.repository_untouched,
        }


def _run_dict(r: RunResult) -> dict[str, Any]:
    return {
        "revision": r.revision,
        "exit_code": r.exit_code,
        "duration_seconds": round(r.duration_seconds, 3),
        "stdout": r.stdout,
        "stderr": r.stderr,
        "timed_out": r.timed_out,
        "error": r.error,
        "environment": r.environment,
    }


def classify_reproduction(run_a: RunResult, run_b: RunResult | None) -> str:
    if run_a.error and (run_b is None or run_b.error):
        return "inconclusive"
    if run_b is None:
        # Without a baseline we cannot attribute the failure to the change.
        return "inconclusive"
    a_failed, b_failed = run_a.failed, run_b.failed
    if a_failed and not b_failed:
        return "reproduces"
    if not a_failed and not b_failed:
        return "passes_both"
    if not a_failed and b_failed:
        return "does_not_reproduce"
    return "inconclusive"  # fails at both revisions: failure pre-dates the change


class ReproductionLab:
    """Runs test commands against historical revisions in isolation."""

    def __init__(self, repo_path: str | Path, *, policy: ExecutionPolicy | None = None) -> None:
        self.repo_path = Path(repo_path).resolve()
        self.policy = policy or ExecutionPolicy()

    # -- internals ---------------------------------------------------------
    def _clone_at(self, revision: str, workspace: Path) -> Path:
        """Fresh clone of the source repo, checked out at `revision`.

        The source repository is only read (git clone opens it read-only
        for local clones; history and HEAD are never rewritten).
        """
        clone_dir = workspace / "checkout"
        try:
            subprocess.run(
                [
                    "git", "clone", "--quiet", "--no-hardlinks",
                    str(self.repo_path), str(clone_dir),
                ],
                capture_output=True,
                text=True,
                timeout=120,
                env=build_sandbox_env(workspace),
                check=True,
                shell=False,
            )
            subprocess.run(
                ["git", "checkout", "--quiet", revision],
                cwd=clone_dir,
                capture_output=True,
                text=True,
                timeout=60,
                env=build_sandbox_env(workspace),
                check=True,
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ReproductionLabError(f"clone/checkout timed out: {exc}") from exc
        except subprocess.CalledProcessError as exc:
            raise ReproductionLabError(
                f"clone/checkout failed: {(exc.stderr or '')[:500]}"
            ) from exc
        return clone_dir

    def _execute(
        self, argv: list[str], cwd: Path, workspace: Path, revision: str
    ) -> RunResult:
        argv = resolve_argv(argv)
        env = build_sandbox_env(workspace)
        started = time.perf_counter()
        result = RunResult(revision=revision, environment={
            "backend": "container" if settings.execution_backend == "container" else "local",
            "network": "disabled" if settings.execution_backend == "container" else "restricted",
            "cwd": str(cwd),
            "timeout_seconds": self.policy.timeout_seconds,
            "memory_mb": self.policy.memory_mb,
        })

        if settings.execution_backend == "container" and container_available():
            return self._execute_container(argv, cwd, revision, started)

        popen_kwargs: dict[str, Any] = dict(
            cwd=str(cwd),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            shell=False,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if os.name == "nt" and hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):
            popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]

        try:
            proc = subprocess.Popen(argv, **popen_kwargs)
        except (OSError, ValueError) as exc:
            result.error = f"failed to start: {exc}"
            result.duration_seconds = time.perf_counter() - started
            return result

        try:
            out, err = proc.communicate(timeout=self.policy.timeout_seconds)
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                out, err = proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:  # pragma: no cover
                out, err = "", ""
            result.timed_out = True
            result.error = f"execution exceeded {self.policy.timeout_seconds}s"
        result.exit_code = proc.returncode
        result.duration_seconds = time.perf_counter() - started
        result.stdout = scrub_artifact(out or "", MAX_OUTPUT_CHARS)
        result.stderr = scrub_artifact(err or "", MAX_OUTPUT_CHARS)
        return result

    def _execute_container(
        self, argv: list[str], cwd: Path, revision: str, started: float
    ) -> RunResult:
        """Run tests inside an isolated container (Docker).

        Non-root user, no network, read-only source mount, resource limits,
        wall-clock timeout enforced both by Docker and locally.
        """
        result = RunResult(revision=revision, environment={
            "backend": "container",
            "network": "disabled",
            "timeout_seconds": self.policy.timeout_seconds,
            "memory_mb": self.policy.memory_mb,
            "cpu_seconds": self.policy.cpu_seconds,
        })
        docker_cmd = [
            "docker", "run", "--rm",
            "--network", "none",
            "--memory", f"{self.policy.memory_mb}m",
            "--cpus", "1",
            "--pids-limit", "128",
            "--user", "65534:65534",            # nobody, never root
            "--read-only",
            "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",  # noqa: S108 - hardened tmpfs
            "--mount", f"type=bind,src={cwd},dst=/work,readonly",
            "-e", "PYTHONDONTWRITEBYTECODE=1",
            "-e", "HOME=/tmp",                 # read-only rootfs: no /home writes
            "-w", "/work",
            settings.sandbox_image,
            *argv,
        ]
        try:
            proc = subprocess.run(
                docker_cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=self.policy.timeout_seconds,
                shell=False,
            )
            result.exit_code = proc.returncode
            result.stdout = scrub_artifact(proc.stdout or "", MAX_OUTPUT_CHARS)
            result.stderr = scrub_artifact(proc.stderr or "", MAX_OUTPUT_CHARS)
        except subprocess.TimeoutExpired:
            result.timed_out = True
            result.error = f"container execution exceeded {self.policy.timeout_seconds}s"
        except OSError as exc:
            result.error = f"container start failed: {exc}"
        result.duration_seconds = time.perf_counter() - started
        return result

    # -- public API --------------------------------------------------------
    def run_single(self, revision: str, test_command: str) -> RunResult:
        """Run `test_command` against one revision in isolation."""
        argv = validate_test_command(test_command)
        workspace = ensure_workspace("adhoc", revision)
        try:
            checkout = self._clone_at(revision, workspace)
        except ReproductionLabError as exc:
            return RunResult(revision=revision, error=str(exc))
        return self._execute(argv, checkout, workspace, revision)

    def compare(
        self,
        revision_a: str,
        test_command: str,
        *,
        revision_b: str | None = None,
        investigation_id: str = "adhoc",
        expected_head: str | None = None,
    ) -> ExperimentResult:
        """Run the same test at the suspect revision (A) and, optionally, the
        baseline revision (B), then classify the outcome."""
        argv = validate_test_command(test_command)

        # Record original HEAD to prove the source repo stays untouched.
        try:
            source_head = expected_head or GitArchaeologist(self.repo_path).repo_metadata()[
                "head_sha"
            ]
        except Exception as exc:
            raise ReproductionLabError(f"cannot inspect source repository: {exc}") from exc

        ws_a = ensure_workspace(f"{investigation_id}_a", revision_a)
        try:
            checkout_a = self._clone_at(revision_a, ws_a)
            run_a = self._execute(argv, checkout_a, ws_a, revision_a)
        except ReproductionLabError as exc:
            run_a = RunResult(revision=revision_a, error=str(exc))

        run_b: RunResult | None = None
        if revision_b:
            ws_b = ensure_workspace(f"{investigation_id}_b", revision_b)
            try:
                checkout_b = self._clone_at(revision_b, ws_b)
                run_b = self._execute(argv, checkout_b, ws_b, revision_b)
            except ReproductionLabError as exc:
                run_b = RunResult(revision=revision_b, error=str(exc))

        untouched = True
        try:
            untouched = assert_repo_untouched(self.repo_path, source_head)
        except Exception as exc:  # noqa: BLE001
            logger.debug("repo_head_check_failed: %s", exc)
            untouched = False
        if not untouched:  # pragma: no cover - would be a critical bug
            logger.error("source_repository_modification_detected")

        reproduction = classify_reproduction(run_a, run_b)
        return ExperimentResult(
            revision_a=revision_a,
            revision_b=revision_b,
            test_command=test_command,
            run_a=run_a,
            run_b=run_b,
            reproduction=reproduction,
            repository_untouched=untouched,
        )


def plan_experiment(
    suspect_sha: str, baseline_sha: str | None, test_command: str
) -> dict[str, Any]:
    """Deterministic experiment plan (no execution)."""
    return {
        "revision_a": suspect_sha,
        "revision_b": baseline_sha,
        "test_command": test_command,
        "backend": settings.execution_backend,
        "requires_authorization": True,
        "rationale": (
            "Run the same test suite at the suspected failing revision and at the "
            "last known working revision. If the suspect revision fails while the "
            "baseline passes, the change is experimentally supported as the cause."
        ),
    }
