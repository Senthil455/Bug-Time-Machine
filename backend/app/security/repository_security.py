"""Repository access security: path validation, URL validation, SSRF guards.

All repository locations (paths, URLs) are untrusted input.
"""

from __future__ import annotations

import ipaddress
import re
from pathlib import Path
from urllib.parse import urlparse

from app.config import settings


class RepositorySecurityError(Exception):
    """Raised when a repository location fails a security check."""


_SAFE_PATH_RE = re.compile(r"^[A-Za-z0-9_\-./\\: ~]+$")


def validate_local_path(path_str: str) -> Path:
    """Validate a local repository path.

    Rejects control characters and resolves to an absolute path. The path
    must exist and contain a `.git` directory (checked by the caller with
    a clearer message; here we only do syntax/safety validation).
    """
    if not path_str or not path_str.strip():
        raise RepositorySecurityError("Repository path is empty")
    path_str = path_str.strip()
    if "\x00" in path_str:
        raise RepositorySecurityError("Repository path contains null bytes")
    if not _SAFE_PATH_RE.match(path_str):
        raise RepositorySecurityError("Repository path contains unsupported characters")
    resolved = Path(path_str).expanduser().resolve()
    return resolved


def _is_private_host(host: str) -> bool:
    """True if host is an IP literal in a private/loopback/link-local range,
    or resolves to one (SSRF guard)."""
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved
    except ValueError:
        pass
    # Hostname: block obvious internal names.
    if host.lower() in {"localhost", "localhost.localdomain"}:
        return True
    # Best-effort DNS resolution check.
    import socket

    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return True  # unresolvable => treat as unsafe
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local:
                return True
        except ValueError:
            continue
    return False


def validate_repo_url(url: str) -> str:
    """Validate a remote repository URL against SSRF and scheme rules."""
    if not url or not url.strip():
        raise RepositorySecurityError("Repository URL is empty")
    url = url.strip()
    if "\x00" in url or "\n" in url or "\r" in url:
        raise RepositorySecurityError("Repository URL contains illegal characters")

    allowed = {s.strip().lower() for s in settings.allowed_repo_schemes.split(",")}
    parsed = urlparse(url)

    if parsed.scheme == "file":
        # file:// URLs are treated as local paths.
        return validate_local_path(parsed.path).as_posix()

    if parsed.scheme not in allowed or parsed.scheme == "file":
        raise RepositorySecurityError(
            f"URL scheme '{parsed.scheme or '(none)'}' not allowed; permitted: {sorted(allowed)}"
        )

    if parsed.scheme in {"http", "https"}:
        if not settings.allow_remote_git_urls:
            raise RepositorySecurityError(
                "Remote repository URLs are disabled (set ALLOW_REMOTE_GIT_URLS=true to enable)"
            )
        if not parsed.hostname:
            raise RepositorySecurityError("Repository URL has no hostname")
        if _is_private_host(parsed.hostname):
            raise RepositorySecurityError(
                "Repository URL resolves to a private/loopback address (SSRF protection)"
            )
        if parsed.username or parsed.password:
            raise RepositorySecurityError("Credentials embedded in repository URL are not allowed")

    return url


def validate_revision(rev: str) -> str:
    """Validate a git revision string (prevents option injection into git)."""
    if not rev or not rev.strip():
        raise RepositorySecurityError("Revision is empty")
    rev = rev.strip()
    if rev.startswith("-"):
        raise RepositorySecurityError("Revision may not start with '-'")
    if not re.fullmatch(r"[A-Za-z0-9._/\-]+", rev):
        raise RepositorySecurityError("Revision contains unsupported characters")
    if ".." in rev:
        raise RepositorySecurityError("Revision ranges are not allowed")
    return rev
