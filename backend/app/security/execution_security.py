"""Execution security for the Reproduction Lab.

Principles:
- Never execute model-generated shell strings. Test commands come from an
  allow-listed profile or a validated user-provided argv.
- Tests never run inside the main application process; they run in a
  subprocess (or container when Docker is available) with resource limits.
- The original repository is never mutated: work happens in disposable
  git worktrees/clones under a dedicated workspace directory.
- Host secrets and environment variables are not passed through.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from app.config import settings
from app.security.sanitization import sanitize_filename


class ExecutionSecurityError(Exception):
    """Raised when an execution request fails a security check."""


# Predefined, safe test profiles. The agent may only choose from these
# (plus user-provided argv that passes validation below).
TEST_PROFILES: dict[str, list[str]] = {
    "pytest": ["python", "-m", "pytest", "-x", "-q", "--timeout=120"],
    "pytest-verbose": ["python", "-m", "pytest", "-q", "--timeout=120"],
    "unittest": ["python", "-m", "unittest", "discover", "-v"],
    "npm-test": ["npm", "test", "--", "--runInBand"],
    "npm-run": ["npm", "run", "test"],
}

# Characters never permitted in a user-supplied command string.
_FORBIDDEN_SHELL_CHARS = re.compile(r"[;&|`$><\n\r\\]")

# Environment allow-list: minimal, no host secrets.
_ENV_ALLOWLIST = {
    "PATH",
    "HOME",
    "LANG",
    "LC_ALL",
    "TMPDIR",
    "PYTHONIOENCODING",
    "NODE_ENV",
}


def _default_python() -> str:
    import sys

    return settings.execution_python or sys.executable


@dataclass
class ExecutionPolicy:
    timeout_seconds: int = field(default_factory=lambda: settings.execution_timeout_seconds)
    memory_mb: int = field(default_factory=lambda: settings.execution_memory_mb)
    cpu_seconds: int = field(default_factory=lambda: settings.execution_cpu_seconds)
    network_allowed: bool = False  # restricted by default
    workspace: Path = field(default_factory=lambda: Path(settings.work_dir))
    # Interpreter used when the test command starts with python/pytest.
    python_executable: str = field(default_factory=_default_python)


def resolve_argv(argv: list[str]) -> list[str]:
    """Map generic interpreter names to the configured test interpreter.

    Keeps user-facing commands portable ('python -m pytest -q') while the
    actual execution uses an interpreter that has test dependencies.
    """
    if not argv:
        return argv
    exe = Path(argv[0]).name.lower().replace(".exe", "")
    if exe in {"python", "python3"}:
        return [ *[_default_python()], *argv[1:] ]
    if exe == "pytest":
        return [_default_python(), "-m", "pytest", *argv[1:]]
    return argv


def validate_test_command(command: str) -> list[str]:
    """Validate a user-supplied test command and return it as argv.

    Only simple commands without shell metacharacters are accepted; they are
    executed with shell=False, so this is defense in depth.
    """
    if not command or not command.strip():
        raise ExecutionSecurityError("Test command is empty")
    command = command.strip()
    if len(command) > 500:
        raise ExecutionSecurityError("Test command too long")
    if _FORBIDDEN_SHELL_CHARS.search(command):
        raise ExecutionSecurityError(
            "Test command contains shell metacharacters; use a simple command "
            "(e.g. 'python -m pytest -q')"
        )
    argv = shlex.split(command, posix=os.name != "nt")
    if not argv:
        raise ExecutionSecurityError("Test command produced no arguments")
    executable = Path(argv[0]).name.lower()
    allowed_prefixes = {
        "python", "python3", "pytest", "npm", "node", "npx",
        "go", "cargo", "make", "ruby", "bundle",
    }
    exe = executable.replace(".exe", "")
    if executable not in allowed_prefixes and exe not in allowed_prefixes:
        raise ExecutionSecurityError(
            f"Executable '{argv[0]}' not in allow-list: {sorted(allowed_prefixes)}"
        )
    return argv


def build_sandbox_env(workspace: Path) -> dict[str, str]:
    """Minimal environment for sandboxed execution — no host secrets."""
    env = {k: v for k, v in os.environ.items() if k in _ENV_ALLOWLIST}
    if os.name == "nt":
        # Windows needs these system variables to load DLLs/providers
        # (without them WinError 10106 occurs). They contain no secrets.
        for key in ("SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "PATHEXT", "USERPROFILE"):
            if key in os.environ:
                env[key] = os.environ[key]
    env["HOME"] = str(workspace)
    env["TMPDIR"] = str(workspace / "tmp")
    env["TEMP"] = str(workspace / "tmp")
    env["TMP"] = str(workspace / "tmp")
    env["GIT_TERMINAL_PROMPT"] = "0"  # never prompt for credentials
    env["GIT_CONFIG_NOSYSTEM"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def ensure_workspace(investigation_id: str, revision: str) -> Path:
    """Create an isolated, disposable workspace directory."""
    safe_inv = sanitize_filename(investigation_id)
    safe_rev = sanitize_filename(revision)[:40]
    ws = settings.work_dir
    root = Path(ws).resolve()
    root.mkdir(parents=True, exist_ok=True)
    target = root / f"{safe_inv}__{safe_rev}"
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    (target / "tmp").mkdir(parents=True, exist_ok=True)
    return target


def assert_repo_untouched(repo_path: Path, expected_head: str) -> bool:
    """Verify the original repository HEAD was not moved (read-only guarantee)."""
    import git

    repo = git.Repo(str(repo_path), search_parent_directories=True)
    return repo.head.commit.hexsha == expected_head


def container_available() -> bool:
    return shutil.which("docker") is not None
