"""Security: repository location validation and SSRF guards."""

from __future__ import annotations

import pytest

from app.security.repository_security import (
    RepositorySecurityError,
    validate_local_path,
    validate_repo_url,
    validate_revision,
)


def test_validate_local_path_accepts_real_path(sample_repo):
    resolved = validate_local_path(str(sample_repo))
    assert resolved.exists()
    assert resolved.is_absolute()


def test_validate_local_path_rejects_control_chars():
    with pytest.raises(RepositorySecurityError):
        validate_local_path("path\x00with-null")
    with pytest.raises(RepositorySecurityError):
        validate_local_path("   ")


def test_validate_repo_url_blocks_disallowed_schemes():
    for url in ("ftp://example.com/repo.git", "javascript:alert(1)", "ssh://host/repo"):
        with pytest.raises(RepositorySecurityError):
            validate_repo_url(url)


def test_validate_repo_url_blocks_remote_by_default():
    """Remote URLs are disabled unless explicitly enabled."""
    with pytest.raises(RepositorySecurityError, match="disabled"):
        validate_repo_url("https://github.com/acme/repo.git")


def test_validate_repo_url_blocks_private_hosts(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "allow_remote_git_urls", True)
    for url in (
        "https://127.0.0.1/repo.git",
        "https://169.254.169.254/latest/meta-data",
        "https://localhost/repo.git",
    ):
        with pytest.raises(RepositorySecurityError, match="private"):
            validate_repo_url(url)


def test_validate_repo_url_blocks_embedded_credentials(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "allow_remote_git_urls", True)
    with pytest.raises(RepositorySecurityError, match="Credentials"):
        validate_repo_url("https://user:pass@example.com/repo.git")


def test_validate_revision_blocks_option_injection():
    assert validate_revision("4a95035ba777") == "4a95035ba777"
    with pytest.raises(RepositorySecurityError):
        validate_revision("--upload-pack=touch /tmp/pwned")
    with pytest.raises(RepositorySecurityError):
        validate_revision("HEAD; rm -rf /")
    with pytest.raises(RepositorySecurityError):
        validate_revision("v1..v2")  # ranges not allowed
    with pytest.raises(RepositorySecurityError):
        validate_revision("")
