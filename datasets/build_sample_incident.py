"""Build the synthetic sample incident repository + logs + ground truth.

Deterministic: fixed commit dates and content produce identical commit SHAs
on every run, so ground truth is stable across machines.

Scenario (ACME Auth):
  - A login endpoint works correctly.
  - A later commit ("Add MFA policy enforcement...") modifies auth middleware
    and introduces an invalid assumption: it reads user["mfa_enrolled"],
    a field that legacy user records do not contain.
  - Login then raises KeyError -> the view returns HTTP 500.
  - Several unrelated commits exist so the correlation engine must NOT
    simply pick the most recent commits.

Output layout:
  datasets/sample_incident/
    repo/                     (generated git repository, git-ignored)
    logs/app_before.log       (successful logins, before regression)
    logs/app_after.log        (error tracebacks, after regression)
    ground_truth.json         (expected investigation answers)
    incident.json             (incident description to submit)

Usage:
    python datasets/build_sample_incident.py
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
SAMPLE = HERE / "sample_incident"
REPO = SAMPLE / "repo"
LOGS = SAMPLE / "logs"

# Fixed base date so commit SHAs are deterministic.
BASE = datetime(2026, 2, 1, 9, 0, 0, tzinfo=UTC)


def git(*args: str, cwd: Path, env: dict | None = None) -> str:
    merged = {
        "GIT_AUTHOR_NAME": "ACME Dev",
        "GIT_AUTHOR_EMAIL": "dev@acme.example",
        "GIT_COMMITTER_NAME": "ACME Dev",
        "GIT_COMMITTER_EMAIL": "dev@acme.example",
        **(env or {}),
    }
    result = subprocess.run(
        ["git", *args],
        cwd=cwd,
        env={**merged, "PATH": __import__("os").environ["PATH"], "HOME": str(cwd)},
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.strip()


def write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def commit(cwd: Path, message: str, at: datetime) -> str:
    git("add", "-A", cwd=cwd)
    date = at.strftime("%Y-%m-%dT%H:%M:%S+00:00")
    git(
        "commit",
        "-m",
        message,
        cwd=cwd,
        env={"GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date},
    )
    return git("rev-parse", "HEAD", cwd=cwd)


# ---------------------------------------------------------------------------
# Repository content
# ---------------------------------------------------------------------------

SERVER_PY = '''"""Minimal stdlib HTTP server exposing the login endpoint."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, HTTPServer

from acme_auth.middleware import authenticate_request
from acme_auth.users import get_user_by_email, verify_password

SERVER_VERSION = "acme-auth/1.0"


class LoginHandler(BaseHTTPRequestHandler):
    server_version = SERVER_VERSION

    def do_POST(self) -> None:  # noqa: N802 (stdlib naming)
        if self.path != "/api/login":
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length) or b"{}")
        try:
            user = get_user_by_email(body.get("email", ""))
            if not verify_password(body.get("password", ""), user):
                self._json(401, {"error": "invalid_credentials"})
                return
            token = authenticate_request(user)
            self._json(200, {"token": token, "user_id": user["id"]})
        except Exception as exc:  # noqa: BLE001 - boundary
            # Logged by the caller; the endpoint surfaces an opaque 500.
            self.log_error("login failed: %r", exc)
            self._json(500, {"error": "internal_server_error"})

    def _json(self, status: int, payload: dict) -> None:
        raw = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


def main(port: int = 8080) -> None:
    HTTPServer(("127.0.0.1", port), LoginHandler).serve_forever()


if __name__ == "__main__":
    main()
'''

MIDDLEWARE_ORIGINAL = '''"""Authentication middleware — issues session tokens."""

from __future__ import annotations

import hashlib
import time

from acme_auth.users import User


def authenticate_request(user: User) -> str:
    """Validate the user and issue a session token."""
    if not user.get("is_active", True):
        raise PermissionError("account disabled")
    return issue_token(user)


def issue_token(user: User) -> str:
    seed = f"{user['id']}:{time.time()}"
    return hashlib.sha256(seed.encode()).hexdigest()
'''

# The regression: assumes every user record carries mfa_enrolled.
MIDDLEWARE_REGRESSION = '''"""Authentication middleware — issues session tokens."""

from __future__ import annotations

import hashlib
import time

from acme_auth.users import User


def authenticate_request(user: User) -> str:
    """Validate the user and issue a session token."""
    if not user.get("is_active", True):
        raise PermissionError("account disabled")
    enforce_mfa_policy(user)
    return issue_token(user)


def enforce_mfa_policy(user: User) -> str:
    """Require MFA enrollment for all accounts (SEC-482)."""
    if not user["mfa_enrolled"]:
        return "pending_enrollment"
    return "enrolled"


def issue_token(user: User) -> str:
    seed = f"{user['id']}:{time.time()}"
    return hashlib.sha256(seed.encode()).hexdigest()
'''

USERS_PY = '''"""User store (in-memory, seeded with legacy records)."""

from __future__ import annotations

import hashlib
from typing import Any, TypedDict

User = dict[str, Any]


class _User(TypedDict, total=False):
    id: str
    email: str
    password_hash: str
    is_active: bool


# Legacy records created before the MFA rollout: no "mfa_enrolled" key.
_USERS: list[User] = [
    {
        "id": "u-1001",
        "email": "alice@acme.example",
        "password_hash": hashlib.sha256(b"alice-pass-2024").hexdigest(),
        "is_active": True,
    },
    {
        "id": "u-1002",
        "email": "bob@acme.example",
        "password_hash": hashlib.sha256(b"bob-pass-2024").hexdigest(),
        "is_active": True,
    },
]


def get_user_by_email(email: str) -> User | None:
    for user in _USERS:
        if user["email"] == email:
            return user
    return None


def verify_password(password: str, user: User | None) -> bool:
    if not user:
        return False
    return user["password_hash"] == hashlib.sha256(password.encode()).hexdigest()
'''

VIEWS_PY = '''"""Health and info views."""

from __future__ import annotations

from acme_auth.server import SERVER_VERSION


def health() -> dict[str, str]:
    return {"status": "ok", "version": SERVER_VERSION}
'''

RATE_LIMITER_PY = '''"""Token-bucket rate limiter (unrelated feature)."""

from __future__ import annotations

import time


class TokenBucket:
    def __init__(self, rate: float = 10.0, capacity: float = 20.0) -> None:
        self.rate = rate
        self.capacity = capacity
        self.tokens = capacity
        self.updated = time.monotonic()

    def allow(self, n: float = 1.0) -> bool:
        now = time.monotonic()
        self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
        self.updated = now
        if self.tokens >= n:
            self.tokens -= n
            return True
        return False
'''

TEST_LOGIN_PY = '''"""Regression tests for the login endpoint."""

from __future__ import annotations

import pytest

from acme_auth.middleware import authenticate_request
from acme_auth.users import get_user_by_email, verify_password


def test_valid_legacy_user_login() -> None:
    user = get_user_by_email("alice@acme.example")
    assert user is not None
    assert verify_password("alice-pass-2024", user)
    token = authenticate_request(user)
    assert isinstance(token, str) and len(token) == 64


def test_unknown_user_rejected() -> None:
    user = get_user_by_email("nobody@acme.example")
    assert user is None
    assert not verify_password("x", user)


def test_inactive_user_blocked() -> None:
    user = {"id": "u-9", "email": "x@y", "is_active": False, "password_hash": "h"}
    with pytest.raises(PermissionError):
        authenticate_request(user)
'''

TEST_RATE_LIMITER_PY = '''"""Tests for the unrelated rate limiter."""

from __future__ import annotations

from acme_auth.rate_limiter import TokenBucket


def test_bucket_allows_initial_tokens() -> None:
    bucket = TokenBucket(rate=100.0, capacity=5.0)
    assert bucket.allow() is True


def test_bucket_exhaustion() -> None:
    bucket = TokenBucket(rate=0.0, capacity=1.0)
    assert bucket.allow() is True
    assert bucket.allow() is False
'''

INIT_PY = '''"""ACME Auth — sample application for Bug Time Machine."""

__version__ = "1.0.0"
'''

README_MD = '''# ACME Auth

Sample authentication service used as the Bug Time Machine incident dataset.

- `POST /api/login` — issues a session token for valid credentials.
- Standard library only; no external dependencies.
'''


def build_repo() -> dict[str, str]:
    if REPO.exists():
        shutil.rmtree(REPO)
    REPO.mkdir(parents=True)

    git("init", "-b", "main", cwd=REPO)
    git("config", "commit.gpgsign", "false", cwd=REPO)

    shas: dict[str, str] = {}

    # --- c1: initial working application --------------------------------
    write(REPO / "acme_auth/__init__.py", INIT_PY)
    write(REPO / "acme_auth/users.py", USERS_PY)
    write(REPO / "acme_auth/middleware.py", MIDDLEWARE_ORIGINAL)
    write(REPO / "acme_auth/views.py", VIEWS_PY)
    write(REPO / "acme_auth/server.py", SERVER_PY)
    write(REPO / "tests/test_login.py", TEST_LOGIN_PY)
    write(REPO / "README.md", README_MD)
    shas["c1_initial"] = commit(REPO, "Initial ACME auth service with login endpoint", BASE)

    # --- c2: unrelated docs ---------------------------------------------
    write(REPO / "docs/ARCHITECTURE.md", "# Architecture\n\nLogin flow overview.\n")
    shas["c2_docs"] = commit(
        REPO, "Add architecture notes", BASE + timedelta(days=1, hours=2)
    )

    # --- c3: unrelated feature (rate limiter) ---------------------------
    write(REPO / "acme_auth/rate_limiter.py", RATE_LIMITER_PY)
    write(REPO / "tests/test_rate_limiter.py", TEST_RATE_LIMITER_PY)
    shas["c3_rate_limiter"] = commit(
        REPO, "Add token-bucket rate limiter for API gateway", BASE + timedelta(days=2, hours=5)
    )

    # --- c4: unrelated refactor of views (does not touch middleware) ----
    write(
        REPO / "acme_auth/views.py",
        VIEWS_PY.replace(
            'def health() -> dict[str, str]:',
            'def health() -> dict[str, str]:  # used by load balancer probes',
        ),
    )
    shas["c4_views_refactor"] = commit(
        REPO, "Clarify health view intent for load balancer probes",
        BASE + timedelta(days=3, hours=1),
    )

    # --- c5: THE REGRESSION ---------------------------------------------
    write(REPO / "acme_auth/middleware.py", MIDDLEWARE_REGRESSION)
    shas["c5_mfa_regression"] = commit(
        REPO,
        "Require MFA enrollment in auth middleware (SEC-482)",
        BASE + timedelta(days=4, hours=3),
    )

    # --- c6: unrelated version bump (most recent — must NOT be blamed) --
    write(REPO / "acme_auth/__init__.py", INIT_PY.replace('1.0.0', '1.0.1'))
    shas["c6_version_bump"] = commit(
        REPO, "Bump package version to 1.0.1", BASE + timedelta(days=4, hours=6)
    )

    return shas


# ---------------------------------------------------------------------------
# Logs (timestamps derived from commit dates so the story is consistent)
# ---------------------------------------------------------------------------

def build_logs(shas: dict[str, str]) -> dict[str, str]:
    LOGS.mkdir(parents=True, exist_ok=True)
    t_ok = BASE + timedelta(days=3, hours=4)     # after c4, before regression
    t_bad = BASE + timedelta(days=4, hours=5)    # after regression

    def iso(dt: datetime) -> str:
        return dt.strftime("%Y-%m-%d %H:%M:%S")

    before_lines = [
        f"{iso(t_ok)} INFO acme_auth.server: GET /health 200",
        f"{iso(t_ok + timedelta(seconds=12))} INFO acme_auth.server: POST /api/login 200 user_id=u-1001 request_id=req-7f3a91",
        f"{iso(t_ok + timedelta(seconds=40))} INFO acme_auth.server: POST /api/login 200 user_id=u-1002 request_id=req-7f3aa2",
        f"{iso(t_ok + timedelta(minutes=3))} INFO acme_auth.server: GET /health 200",
        f"{iso(t_ok + timedelta(minutes=9))} INFO acme_auth.server: POST /api/login 200 user_id=u-1001 request_id=req-7f3b14",
        f"{iso(t_ok + timedelta(minutes=15))} INFO acme_auth.middleware: token issued user_id=u-1002",
        f"{iso(t_ok + timedelta(minutes=21))} INFO acme_auth.server: POST /api/login 401 user_id=unknown request_id=req-7f3c05",
        f"{iso(t_ok + timedelta(minutes=30))} INFO acme_auth.server: GET /health 200",
    ]
    (LOGS / "app_before.log").write_text("\n".join(before_lines) + "\n", encoding="utf-8")

    tb = (
        "Traceback (most recent call last):\n"
        '  File "acme_auth/server.py", line 24, in do_POST\n'
        "    token = authenticate_request(user)\n"
        '             ^^^^^^^^^^^^^^^^^^^^^^^^^^\n'
        '  File "acme_auth/middleware.py", line 16, in authenticate_request\n'
        "    enforce_mfa_policy(user)\n"
        '    ^^^^^^^^^^^^^^^^^^^^^^^^\n'
        '  File "acme_auth/middleware.py", line 20, in enforce_mfa_policy\n'
        '    if not user["mfa_enrolled"]:\n'
        "        ~~~~~~^^^^^^^^^^^^^^^^\n"
        "KeyError: 'mfa_enrolled'"
    )
    after_lines = [
        f"{iso(t_bad)} INFO acme_auth.server: GET /health 200",
        f"{iso(t_bad + timedelta(seconds=8))} ERROR acme_auth.server: login failed: KeyError('mfa_enrolled') request_id=req-81d001",
        tb,
        f"{iso(t_bad + timedelta(seconds=9))} ERROR acme_auth.server: POST /api/login 500 request_id=req-81d001",
        f"{iso(t_bad + timedelta(seconds=31))} ERROR acme_auth.server: login failed: KeyError('mfa_enrolled') request_id=req-81d00f",
        tb,
        f"{iso(t_bad + timedelta(seconds=32))} ERROR acme_auth.server: POST /api/login 500 request_id=req-81d00f",
        f"{iso(t_bad + timedelta(minutes=2))} ERROR acme_auth.server: login failed: KeyError('mfa_enrolled') request_id=req-81d1a2",
        tb,
        f"{iso(t_bad + timedelta(minutes=2, seconds=1))} ERROR acme_auth.server: POST /api/login 500 request_id=req-81d1a2",
        f"{iso(t_bad + timedelta(minutes=6))} INFO acme_auth.server: GET /health 200",
        f'{iso(t_bad + timedelta(minutes=7))} WARNING acme_auth.server: elevated 5xx rate detected',
    ]
    (LOGS / "app_after.log").write_text("\n".join(after_lines) + "\n", encoding="utf-8")
    return {"before": str(LOGS / "app_before.log"), "after": str(LOGS / "app_after.log")}


def rmtree_retry(path: Path, attempts: int = 6) -> bool:
    """Windows-safe recursive delete.

    Freshly created git objects can be transiently locked (antivirus /
    indexer), so clear read-only bits and retry before giving up.
    """
    for attempt in range(attempts):
        try:
            shutil.rmtree(path)
            return True
        except FileNotFoundError:
            return True
        except OSError:
            for root, _dirs, files in os.walk(path, topdown=False):
                for name in files:
                    try:
                        os.chmod(os.path.join(root, name), stat.S_IWRITE)
                    except OSError:
                        pass
            time.sleep(0.25 * (attempt + 1))
    return not path.exists()


def main() -> int:
    shas = build_repo()
    logs = build_logs(shas)

    # Verify the regression by running the tests against both revisions.
    def run_tests(rev: str) -> int:
        tmp = SAMPLE / f".verify_{rev[:7]}"
        if tmp.exists():
            rmtree_retry(tmp)
        subprocess.run(
            ["git", "clone", "--quiet", str(REPO), str(tmp)],
            check=True,
            capture_output=True,
        )
        subprocess.run(["git", "checkout", "--quiet", rev], cwd=tmp, check=True, capture_output=True)
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "tests/"],
            cwd=tmp,
            capture_output=True,
            text=True,
            check=False,  # return code is the verification signal
        )
        rmtree_retry(tmp)
        return proc.returncode

    before_rc = run_tests(shas["c1_initial"])
    after_rc = run_tests(shas["c5_mfa_regression"])
    if before_rc != 0:
        print("ERROR: tests pass at c1 but should (pre-regression)", file=sys.stderr)
        return 1
    if after_rc == 0:
        print("ERROR: regression not reproduced at c5", file=sys.stderr)
        return 1

    ground_truth = {
        "scenario": "acme_auth_mfa_regression",
        "last_known_working_sha": shas["c1_initial"],
        "first_failing_sha": shas["c5_mfa_regression"],
        "expected_suspect_sha": shas["c5_mfa_regression"],
        "expected_suspect_file": "acme_auth/middleware.py",
        "expected_suspect_function": "enforce_mfa_policy",
        "expected_exception": "KeyError",
        "expected_exception_message": "mfa_enrolled",
        "expected_endpoint": "POST /api/login -> HTTP 500",
        "unrelated_commits": [
            shas["c2_docs"],
            shas["c3_rate_limiter"],
            shas["c4_views_refactor"],
            shas["c6_version_bump"],
        ],
        "commit_shas": shas,
        "log_files": logs,
        "verification": {
            "tests_pass_at_last_known_working": True,
            "tests_fail_at_first_failing": True,
        },
    }
    write(SAMPLE / "ground_truth.json", json.dumps(ground_truth, indent=2) + "\n")

    incident = {
        "title": "Login endpoint returns HTTP 500 after MFA rollout",
        "description": (
            "Since this morning, POST /api/login returns HTTP 500 for all valid "
            "credentials. Yesterday the same requests returned 200 with a session "
            "token. Health checks pass. No infrastructure changes were made."
        ),
        "severity": "sev2",
        "reporter": "oncall@acme.example",
        "repository_location": str(REPO),
        "known_working_revision": shas["c4_views_refactor"],
        "known_failing_revision": shas["c6_version_bump"],
        "log_files": {"after": logs["after"], "before": logs["before"]},
    }
    write(SAMPLE / "incident.json", json.dumps(incident, indent=2) + "\n")

    print(f"Sample incident built at {SAMPLE}")
    print(f"  last known working: {shas['c1_initial'][:12]}")
    print(f"  regression:         {shas['c5_mfa_regression'][:12]}")
    print("  verification:       tests pass before, fail after — OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
