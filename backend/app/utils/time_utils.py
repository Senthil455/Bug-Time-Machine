"""Time helpers — everything normalized to timezone-aware UTC."""

from __future__ import annotations

from datetime import UTC, datetime

# Common log timestamp formats seen in the wild.
_FORMATS = (
    "%Y-%m-%dT%H:%M:%S.%f%z",
    "%Y-%m-%dT%H:%M:%S%z",
    "%Y-%m-%d %H:%M:%S,%f",
    "%Y-%m-%d %H:%M:%S.%f",
    "%Y-%m-%d %H:%M:%S",
    "%d/%b/%Y:%H:%M:%S %z",  # common access log format
    "%b %d %H:%M:%S",        # syslog (no year — handled specially)
)


def to_utc(dt: datetime) -> datetime:
    """Return an aware UTC datetime; naive values are assumed to be UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def parse_timestamp(value: str) -> datetime | None:
    """Parse a timestamp string from logs into aware UTC, or None."""
    value = value.strip()
    if not value:
        return None
    # Normalize trailing 'Z'
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    try:
        return to_utc(datetime.fromisoformat(value))
    except ValueError:
        pass
    for fmt in _FORMATS:
        try:
            parsed = datetime.strptime(value, fmt)
            return to_utc(parsed)
        except ValueError:
            continue
    # Syslog style without a year: attach the current year.
    try:
        parsed = datetime.strptime(value, "%b %d %H:%M:%S")
        parsed = parsed.replace(year=datetime.now(UTC).year)
        return to_utc(parsed)
    except ValueError:
        return None


def ensure_aware(dt: datetime | None) -> datetime | None:
    return to_utc(dt) if dt else None
