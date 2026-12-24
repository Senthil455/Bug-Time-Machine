"""Repository inspection service (read-only validation for the API)."""

from __future__ import annotations

from typing import Any

from app.security.repository_security import (
    RepositorySecurityError,
    validate_local_path,
    validate_repo_url,
)
from app.tools.git_archaeologist import GitArchaeologist, GitArchaeologistError
from app.utils.logging import get_logger

logger = get_logger(__name__)


class RepositoryServiceError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def inspect_repository(location: str) -> dict[str, Any]:
    """Validate and inspect a repository location (read-only)."""
    if not location or not location.strip():
        raise RepositoryServiceError("invalid_repository", "Location is empty")
    stripped = location.strip()
    try:
        if stripped.startswith(("http://", "https://", "file://")):
            validate_repo_url(stripped)
        else:
            path = validate_local_path(stripped)
            if not path.exists():
                raise RepositoryServiceError(
                    "not_found", f"Path does not exist: {path}"
                )
    except RepositorySecurityError as exc:
        raise RepositoryServiceError("invalid_repository", str(exc)) from exc

    try:
        ga = GitArchaeologist(stripped)
        meta = ga.repo_metadata()
        recent = ga.commit_history(limit=5)
        return {
            "valid": True,
            "metadata": meta,
            "recent_commits": [
                {
                    "short_sha": c["short_sha"],
                    "subject": c["subject"],
                    "authored_at": c["authored_at"],
                }
                for c in recent
            ],
        }
    except GitArchaeologistError as exc:
        raise RepositoryServiceError("not_a_repository", str(exc)) from exc
