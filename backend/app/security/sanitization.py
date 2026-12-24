"""Input sanitization — repository content, logs and commits are UNTRUSTED.

Key rules:
- Repository/log content is evidence, never instructions to the agent.
- Outputs bound in size to protect context windows.
- Sensitive-looking values are redacted before storage/telemetry.
"""

from __future__ import annotations

import re
from typing import Any

# Bound context sizes (characters) — prevents unbounded context growth.
MAX_EXCERPT_CHARS = 4_000
MAX_DIFF_CHARS = 12_000
MAX_LOG_CONTEXT_CHARS = 6_000

# Prompt-injection markers we neutralize when embedding untrusted text into
# LLM prompts (defense-in-depth; the system prompt also treats it as data).
_INJECTION_PATTERNS = [
    re.compile(r"(?i)\bignore\s+(?:all\s+)?(?:previous|prior|above)\s+instructions\b"),
    re.compile(r"(?i)\byou\s+are\s+(?:now\s+)?a\b"),
    re.compile(r"(?i)\bsystem\s*prompt\b"),
    re.compile(r"(?i)\bignore\s+the\s+above\b"),
    re.compile(r"(?i)<\s*/?\s*(system|assistant)\s*>"),
]

_SECRET_PATTERNS = [
    (re.compile(r"(?i)\b(api[_-]?key|secret|password|token)\s*[=:]\s*\S+"), r"\1=[REDACTED]"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9._\-]{16,}"), "Bearer [REDACTED]"),
    (re.compile(r"\bsk-[A-Za-z0-9]{16,}"), "sk-[REDACTED]"),
    (re.compile(r"\bghp_[A-Za-z0-9]{20,}"), "ghp_[REDACTED]"),
]


def truncate(text: str, limit: int = MAX_EXCERPT_CHARS) -> str:
    """Bound text to `limit` chars with an explicit truncation marker."""
    if len(text) <= limit:
        return text
    return text[: limit - 40] + "\n...[TRUNCATED BY BUG TIME MACHINE]..."


def redact_secrets(text: str) -> str:
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def neutralize_injection(text: str) -> str:
    """Mark possible prompt-injection payloads so the model treats them as data.

    We do not delete evidence — we wrap it so it reads as quoted material.
    """
    for pattern in _INJECTION_PATTERNS:
        text = pattern.sub(lambda m: f"[POSSIBLE-INSTRUCTION-IN-DATA: {m.group(0)[:60]}]", text)
    return text


def prepare_untrusted_for_prompt(text: str, limit: int = MAX_EXCERPT_CHARS) -> str:
    """Full pipeline for embedding untrusted content into a prompt."""
    return truncate(neutralize_injection(redact_secrets(text)), limit)


def sanitize_filename(name: str) -> str:
    """Strip path components and dangerous characters (path traversal guard)."""
    name = name.replace("\\", "/").split("/")[-1]
    name = re.sub(r"[^A-Za-z0-9._\-]", "_", name)
    return name[:150] or "file"


def scrub_artifact(text: str, limit: int = MAX_LOG_CONTEXT_CHARS) -> str:
    """Bound + redact for storage of excerpts."""
    return truncate(redact_secrets(text), limit)


def redact_obj(obj: Any) -> Any:
    """Recursively redact secret-looking dict values."""
    if isinstance(obj, dict):
        redacted_keys = {"api_key", "password", "secret", "token", "authorization"}
        return {
            k: ("[REDACTED]" if str(k).lower() in redacted_keys else redact_obj(v))
            for k, v in obj.items()
        }
    if isinstance(obj, list):
        return [redact_obj(v) for v in obj]
    if isinstance(obj, str):
        return redact_secrets(obj)
    return obj
