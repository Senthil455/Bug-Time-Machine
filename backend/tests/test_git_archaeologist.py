"""Module 1 — Git Archaeologist: read-only history inspection."""

from __future__ import annotations

from datetime import datetime

import git
import pytest

from app.tools.git_archaeologist import (
    GitArchaeologist,
    GitArchaeologistError,
    extract_symbols_from_diff,
)


@pytest.fixture
def archaeologist(sample_repo):
    return GitArchaeologist(sample_repo, use_cache=False)


def test_repo_metadata(archaeologist, ground_truth):
    meta = archaeologist.repo_metadata()
    assert meta["head_sha"] == ground_truth["commit_shas"]["c6_version_bump"]
    assert meta["commit_count"] == 6
    assert meta["is_bare"] is False
    assert meta["current_branch"]


def test_commit_history_ordered_and_complete(archaeologist, ground_truth):
    history = archaeologist.commit_history(limit=100)
    assert len(history) == 6
    shas = [c["sha"] for c in history]
    assert ground_truth["commit_shas"]["c1_initial"] in shas
    assert ground_truth["expected_suspect_sha"] in shas
    for c in history:
        assert c["short_sha"] == c["sha"][:12]
        assert c["subject"]


def test_commit_diff_contains_regression_change(archaeologist, ground_truth):
    diff = archaeologist.commit_diff(ground_truth["expected_suspect_sha"])
    assert "middleware.py" in diff["raw_diff"]
    assert any("middleware.py" in f["path"] for f in diff["files"])


def test_file_history_finds_middleware(archaeologist, ground_truth):
    history = archaeologist.file_history("acme_auth/middleware.py")
    shas = [c["sha"] for c in history]
    assert ground_truth["expected_suspect_sha"] in shas


def test_last_commit_before(archaeologist):
    moment = datetime(2030, 1, 1)
    commit = archaeologist.last_commit_before(moment)
    assert commit is not None
    # Newest commit before a far-future date is HEAD.
    assert commit["sha"] == archaeologist.repo_metadata()["head_sha"]


def test_commits_between_boundaries(archaeologist, ground_truth):
    between = archaeologist.commits_between(
        ground_truth["last_known_working_sha"], ground_truth["first_failing_sha"]
    )
    shas = [c["sha"] for c in between]
    assert ground_truth["expected_suspect_sha"] in shas


def test_operations_are_read_only(sample_repo, ground_truth):
    """Every archaeologist operation must leave HEAD and the worktree intact."""
    before = git.Repo(str(sample_repo)).head.commit.hexsha
    ga = GitArchaeologist(sample_repo, use_cache=False)
    ga.repo_metadata()
    ga.commit_history()
    ga.commit_diff(ground_truth["expected_suspect_sha"])
    ga.file_history("acme_auth/middleware.py")
    ga.show_file_at("acme_auth/middleware.py", ground_truth["last_known_working_sha"])
    repo = git.Repo(str(sample_repo))
    assert repo.head.commit.hexsha == before
    assert not repo.is_dirty(untracked_files=True)


def test_invalid_repo_raises():
    with pytest.raises(GitArchaeologistError):
        GitArchaeologist("C:\\definitely\\not\\a\\repo").repo_metadata()


def test_extract_symbols_from_diff():
    diff = """
--- a/acme_auth/middleware.py
+++ b/acme_auth/middleware.py
@@ -10,6 +10,7 @@ def authenticate_request(user):
+def enforce_mfa_policy(user):
+    return user
+class PolicyEngine:
"""
    symbols = extract_symbols_from_diff(diff)
    assert "enforce_mfa_policy" in symbols["functions"]
    assert "PolicyEngine" in symbols["classes"]
