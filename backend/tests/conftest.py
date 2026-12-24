"""Shared pytest fixtures.

The environment is configured BEFORE any app module is imported so that
tests never touch the development database or workspace directories.
"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pytest

# --- test environment (must run before app imports) --------------------------
_TEST_ROOT = Path(tempfile.mkdtemp(prefix="btm_test_"))
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_TEST_ROOT / 'test.db'}"
os.environ["WORK_DIR"] = str(_TEST_ROOT / "work")
os.environ["AUTH_ENABLED"] = "false"
os.environ["LLM_PROVIDER"] = "mock"
os.environ["REDIS_URL"] = ""
os.environ["ENVIRONMENT"] = "test"

REPO_ROOT = Path(__file__).resolve().parents[2]
DATASET = REPO_ROOT / "datasets" / "sample_incident"
SAMPLE_REPO = DATASET / "repo"
LOGS = DATASET / "logs"


def _ensure_sample_repo() -> None:
    """Build the sample repository on demand (deterministic: same SHAs)."""
    if SAMPLE_REPO.exists():
        return
    import subprocess
    import sys

    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "datasets" / "build_sample_incident.py")],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            "sample dataset build failed "
            f"(exit {proc.returncode}):\n{proc.stdout}\n{proc.stderr}"
        )


_ensure_sample_repo()


@pytest.fixture(scope="session")
def ground_truth() -> dict:
    import json

    return json.loads((DATASET / "ground_truth.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="session")
def sample_repo() -> Path:
    assert SAMPLE_REPO.exists(), "sample dataset missing — run datasets/build_sample_incident.py"
    return SAMPLE_REPO


@pytest.fixture(scope="session")
def after_log() -> Path:
    return LOGS / "app_after.log"


@pytest.fixture(scope="session")
def before_log() -> Path:
    return LOGS / "app_before.log"


@pytest.fixture(scope="session")
def sample_incident() -> dict:
    import json

    return json.loads((DATASET / "incident.json").read_text(encoding="utf-8"))


@pytest.fixture
async def api_client():
    """httpx AsyncClient wired to the FastAPI app via ASGI."""
    import httpx

    from app.database.session import dispose_db, init_db

    await init_db()
    from app.main import app

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
    await dispose_db()


@pytest.fixture
async def clean_db():
    """Delete all rows between API tests (tables are created by init_db)."""
    from sqlalchemy import delete

    from app.database.session import get_session_factory
    from app.models import (
        AgentExecution,
        BenchmarkRun,
        CommitRecord,
        Evidence,
        Hypothesis,
        Incident,
        Investigation,
        InvestigationEvent,
        ReproductionExperiment,
    )

    async with get_session_factory()() as session:
        for model in (
            ReproductionExperiment,
            Evidence,
            CommitRecord,
            Hypothesis,
            InvestigationEvent,
            AgentExecution,
            Investigation,
            Incident,
            BenchmarkRun,
        ):
            await session.execute(delete(model))
        await session.commit()
