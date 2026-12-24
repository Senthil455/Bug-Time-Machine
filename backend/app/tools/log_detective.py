"""MODULE 2 — LOG DETECTIVE.

Streaming log analysis with bounded memory. Supports plain text, Python
tracebacks, JS exceptions, JSON structured logs, and generic server logs.

Key capabilities:
- timestamp normalization (aware UTC)
- log-level classification
- exception/stack-trace extraction
- error fingerprinting (stable hashes for dedup)
- earliest-error identification & frequency analysis
- correlation/request ID extraction
- noise reduction
- bounded context retrieval (never ships whole files to the LLM)
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from app.security.sanitization import MAX_LOG_CONTEXT_CHARS, scrub_artifact
from app.utils.logging import get_logger
from app.utils.time_utils import parse_timestamp

logger = get_logger(__name__)

# --- patterns ---------------------------------------------------------------

_PY_TRACEBACK_START = re.compile(r"^Traceback \(most recent call last\):")
_PY_FRAME = re.compile(
    r'^\s+File "(?P<file>[^"]+)", line (?P<line>\d+), in (?P<func>\S+)'
)
_PY_EXC_LINE = re.compile(
    r"^(?P<exc>[A-Za-z_][\w.]*(?:Error|Exception|Warning|Exit|Interrupt))(?::\s*(?P<msg>.*))?$"
)
_JS_STACK = re.compile(
    r"(?P<name>[\w.$]+)\s*\((?P<file>[^)]*?):(?P<line>\d+):(?P<col>\d+)\)"
)
_JS_ERROR_LINE = re.compile(
    r"^(?:Uncaught\s+)?(?P<exc>(?:TypeError|ReferenceError|SyntaxError|RangeError|"
    r"Error|EvalError|URIError|AggregateError)):\s*(?P<msg>.*)$"
)
_LOG_LEVEL = re.compile(
    r"\b(TRACE|DEBUG|INFO|NOTICE|WARNING|WARN|ERROR|CRITICAL|FATAL|SEVERE)\b", re.IGNORECASE
)
_TIMESTAMP_RE = re.compile(
    r"(?P<ts>\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)"
)
_SYSLOG_TS = re.compile(r"(?P<ts>[A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})")
_ACCESSLOG_TS = re.compile(r"\[(?P<ts>\d{2}/[A-Za-z]{3}/\d{4}:\d{2}:\d{2}:\d{2}\s+[+-]\d{4})\]")
_CORRELATION_ID = re.compile(
    r"\b(?:request[_-]?id|correlation[_-]?id|trace[_-]?id|req[_-]?id|X-Request-Id)"
    r"\s*[=:]\s*([A-Za-z0-9\-_]{6,64})",
    re.IGNORECASE,
)
_HTTP_STATUS = re.compile(r"\b(?:status|returned|HTTP/[\d.]+)\D{0,4}(?P<code>\d{3})\b")
# Inline exception repr inside a message: "KeyError('mfa_enrolled')" / "ValueError: bad"
_INLINE_EXC = re.compile(
    r"\b(?P<exc>[A-Za-z_][\w.]*(?:Error|Exception))\s*(?:\((?P<args>[^)]{0,200})\)|:\s*(?P<msg2>.{0,200}))?"
)

_LEVEL_NORMALIZE = {
    "WARN": "WARNING",
    "FATAL": "CRITICAL",
    "SEVERE": "CRITICAL",
    "NOTICE": "INFO",
}


@dataclass
class LogEvent:
    index: int
    line_no: int
    raw: str
    timestamp: datetime | None = None
    level: str | None = None
    message: str = ""
    source: str = ""
    correlation_id: str | None = None
    exception_type: str | None = None
    exception_message: str | None = None
    stack_frames: list[dict[str, Any]] = field(default_factory=list)
    fingerprint: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "line_no": self.line_no,
            "raw": scrub_artifact(self.raw, 1_000),
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
            "level": self.level,
            "message": self.message[:2_000],
            "source": self.source,
            "correlation_id": self.correlation_id,
            "exception_type": self.exception_type,
            "exception_message": self.exception_message,
            "stack_frames": self.stack_frames[:20],
            "fingerprint": self.fingerprint,
        }


def _normalize_level(value: str | None) -> str | None:
    if not value:
        return None
    level = value.upper()
    return _LEVEL_NORMALIZE.get(level, level)


def _fingerprint(event: LogEvent) -> str:
    """Stable error fingerprint: exception type + top frame + normalized message.

    Numeric IDs, UUIDs, hex, paths-with-numbers are masked so the same error
    across requests hashes identically.
    """
    parts = [event.exception_type or "UNKNOWN"]
    if event.stack_frames:
        top = event.stack_frames[0]
        parts.append(f"{top.get('file', '?')}:{top.get('func', '?')}")
    msg = (event.exception_message or event.message or "").lower()
    msg = re.sub(r"0x[0-9a-f]+", "<hex>", msg)
    msg = re.sub(r"\b[0-9a-f]{8}-[0-9a-f-]{27}\b", "<uuid>", msg)
    msg = re.sub(r"\b\d+\b", "<n>", msg)
    msg = re.sub(r"\s+", " ", msg)[:200]
    parts.append(msg)
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


class LogDetective:
    """Streaming log analyzer with bounded memory.

    Large files are consumed line-by-line; only aggregates and bounded
    excerpts are retained.
    """

    MAX_RETAINED_EVENTS = 2_000
    MAX_ERRORS = 500

    def __init__(self) -> None:
        self.events: list[LogEvent] = []
        self.error_events: list[LogEvent] = []
        self.fingerprints: Counter[str] = Counter()
        self.levels: Counter[str] = Counter()
        self.correlation_ids: Counter[str] = Counter()
        self._line_no = 0
        self._index = 0
        self._pending_traceback: list[str] = []
        self._pending_tb_start_line = 0
        self._last_traceback: tuple[int, str] | None = None

    # -- streaming ingestion ------------------------------------------------
    def ingest_stream(self, lines: Iterator[str]) -> None:
        for line in lines:
            self._line_no += 1
            self._ingest_line(line.rstrip("\n"))

    def ingest_file(self, path: str | Path, *, max_bytes: int = 50 * 1024 * 1024) -> None:
        """Stream a log file with a hard size bound (defense against zip bombs)."""
        p = Path(path)
        size = p.stat().st_size
        if size > max_bytes:
            logger.warning("log_file_truncated_at_bytes", extra={"event": "log_truncate"})
        with p.open("r", encoding="utf-8", errors="replace") as fh:
            consumed = 0
            for line in fh:
                consumed += len(line.encode("utf-8", errors="replace"))
                if consumed > max_bytes:
                    break
                self._line_no += 1
                self._ingest_line(line.rstrip("\n"))

    def ingest_text(self, text: str) -> None:
        self.ingest_stream(iter(text.splitlines()))

    def _ingest_line(self, line: str) -> None:
        if not line.strip():
            return

        # Multi-line Python traceback collection.
        if self._pending_traceback:
            self._pending_traceback.append(line)
            if len(self._pending_traceback) > 60 or _PY_EXC_LINE.match(line.strip()):
                self._flush_traceback()
            return
        if _PY_TRACEBACK_START.match(line):
            self._pending_traceback = [line]
            self._pending_tb_start_line = self._line_no
            return

        event = self._parse_line(line)
        self._record(event)

    def _parse_line(self, line: str) -> LogEvent:
        event = LogEvent(index=self._index, line_no=self._line_no, raw=line, message=line)

        for rx in (_TIMESTAMP_RE, _ACCESSLOG_TS, _SYSLOG_TS):
            m = rx.search(line)
            if m:
                event.timestamp = parse_timestamp(m.group("ts"))
                if event.timestamp:
                    break

        m = _LOG_LEVEL.search(line)
        if m:
            event.level = _normalize_level(m.group(1))

        m = _CORRELATION_ID.search(line)
        if m:
            event.correlation_id = m.group(1)

        # JSON structured logs
        stripped = line.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            try:
                data = json.loads(stripped)
                if isinstance(data, dict):
                    event.message = str(
                        data.get("message") or data.get("msg") or data.get("log") or line
                    )[:4_000]
                    event.level = _normalize_level(
                        str(data.get("level") or data.get("severity") or event.level)
                    ) if (data.get("level") or data.get("severity") or event.level) else event.level
                    ts_val = data.get("timestamp") or data.get("time") or data.get("ts")
                    if isinstance(ts_val, (int, float)):
                        event.timestamp = datetime.fromtimestamp(ts_val, tz=None)
                        from app.utils.time_utils import to_utc

                        event.timestamp = to_utc(event.timestamp)
                    elif isinstance(ts_val, str):
                        event.timestamp = parse_timestamp(ts_val)
                        _ids = (
                            data.get("request_id")
                            or data.get("correlation_id")
                            or data.get("trace_id")
                        )
                        if _ids and not event.correlation_id:
                            event.correlation_id = str(_ids)
                    # Exception object in JSON logs
                    exc = data.get("exception") or data.get("exc")
                    if isinstance(exc, dict):
                        event.exception_type = str(exc.get("type") or exc.get("name") or "") or None
                        event.exception_message = (
                            str(exc.get("message") or exc.get("value") or "")[:1_000] or None
                        )
                    elif isinstance(exc, str):
                        first = exc.splitlines()[0] if exc else ""
                        event.exception_type = first.split(":")[0].strip() or None
                        event.exception_message = scrub_artifact(exc, 1_000)
            except (json.JSONDecodeError, TypeError, ValueError):
                pass

        # JS error line
        if event.exception_type is None:
            m = _JS_ERROR_LINE.match(stripped)
            if m:
                event.exception_type = m.group("exc")
                event.exception_message = m.group("msg")[:1_000]
                event.level = event.level or "ERROR"
                for sm in _JS_STACK.finditer(stripped):
                    event.stack_frames.append(
                        {
                            "file": sm.group("file"),
                            "line": int(sm.group("line")),
                            "func": sm.group("name"),
                        }
                    )

        # Python exception line (e.g. "ValueError: bad input")
        if event.exception_type is None:
            m = _PY_EXC_LINE.match(stripped)
            if m and event.level in {"ERROR", "CRITICAL", None}:
                event.exception_type = m.group("exc")
                event.exception_message = (m.group("msg") or "")[:1_000] or None
                event.level = event.level or "ERROR"

        # Inline exception repr in a message line:
        # "login failed: KeyError('mfa_enrolled')"
        if event.exception_type is None:
            m = _INLINE_EXC.search(line)
            if m:
                event.exception_type = m.group("exc")
                event.exception_message = (m.group("args") or m.group("msg2") or "")[:1_000] or None

        m = _HTTP_STATUS.search(line)
        if m and event.level is None and int(m.group("code")) >= 500:
            event.level = "ERROR"

        if not event.message:
            event.message = line[:4_000]
        event.fingerprint = _fingerprint(event)
        return event

    def _flush_traceback(self) -> None:
        tb = self._pending_traceback
        self._pending_traceback = []
        if not tb:
            return
        event = LogEvent(
            index=self._index,
            line_no=self._pending_tb_start_line,
            raw="\n".join(tb[:40]),
            level="ERROR",
            message=tb[0],
        )
        frames: list[dict[str, Any]] = []
        for line in tb:
            m = _PY_FRAME.match(line)
            if m:
                frames.append(
                    {"file": m.group("file"), "line": int(m.group("line")), "func": m.group("func")}
                )
        event.stack_frames = frames
        # Last line is the exception.
        for line in reversed(tb):
            m = _PY_EXC_LINE.match(line.strip())
            if m:
                event.exception_type = m.group("exc")
                event.exception_message = (m.group("msg") or "")[:1_000] or None
                break
        # The traceback usually follows a one-line "operation failed" log entry
        # that carries the original timestamp and correlation id. Inherit them
        # (same event, never a new timestamp) and unify fingerprints so the
        # line entry and its traceback deduplicate to one error group.
        for prev in reversed(self.events[-3:]):
            if (
                prev.level in {"ERROR", "CRITICAL", "FATAL"}
                and prev.line_no >= self._pending_tb_start_line - 3
            ):
                if event.timestamp is None and prev.timestamp is not None:
                    event.timestamp = prev.timestamp
                if event.correlation_id is None and prev.correlation_id:
                    event.correlation_id = prev.correlation_id
                break
        event.fingerprint = _fingerprint(event)
        for prev in reversed(self.events[-3:]):
            if (
                prev.level in {"ERROR", "CRITICAL", "FATAL"}
                and prev.line_no >= self._pending_tb_start_line - 3
            ):
                if prev.fingerprint != event.fingerprint and prev in self.error_events:
                    self.fingerprints[prev.fingerprint] = max(
                        0, self.fingerprints.get(prev.fingerprint, 1) - 1
                    )
                    self.fingerprints[event.fingerprint] += 1
                    prev.fingerprint = event.fingerprint
                if not prev.stack_frames:
                    prev.stack_frames = event.stack_frames
                break
        self._last_traceback = (self._line_no, event.fingerprint)
        self._record(event)

    def _record(self, event: LogEvent) -> None:
        self._index += 1
        if event.level:
            self.levels[event.level] += 1
        if event.correlation_id:
            self.correlation_ids[event.correlation_id] += 1

        is_error = event.level in {"ERROR", "CRITICAL", "FATAL"} or bool(event.exception_type)
        if is_error:
            # A plain "HTTP 500" line immediately after a traceback describes
            # the same failure — adopt its fingerprint for deduplication.
            if (
                not event.stack_frames
                and not event.exception_type
                and self._last_traceback is not None
                and event.line_no - self._last_traceback[0] <= 2
            ):
                self.fingerprints[event.fingerprint] = max(
                    0, self.fingerprints.get(event.fingerprint, 1) - 1
                )
                event.fingerprint = self._last_traceback[1]
            self.fingerprints[event.fingerprint] += 1
            if len(self.error_events) < self.MAX_ERRORS:
                self.error_events.append(event)

        if len(self.events) < self.MAX_RETAINED_EVENTS:
            self.events.append(event)
        elif is_error and len(self.error_events) <= self.MAX_ERRORS:
            pass  # errors retained separately above

    # -- analysis -----------------------------------------------------------
    def earliest_error(self) -> LogEvent | None:
        errors = [e for e in self.error_events if e.timestamp]
        if errors:
            return min(errors, key=lambda e: e.timestamp)  # type: ignore[arg-type]
        return self.error_events[0] if self.error_events else None

    def first_failure_window(self) -> tuple[datetime | None, datetime | None]:
        """(first_error_ts, last_error_ts) — None when timestamps are absent."""
        stamps = [e.timestamp for e in self.error_events if e.timestamp]
        if not stamps:
            return None, None
        return min(stamps), max(stamps)

    def error_summary(self) -> dict[str, Any]:
        """Aggregated, LLM-safe summary of errors (bounded size)."""
        groups: dict[str, dict[str, Any]] = {}
        for e in self.error_events:
            g = groups.setdefault(
                e.fingerprint,
                {
                    "fingerprint": e.fingerprint,
                    "exception_type": e.exception_type,
                    "top_frame": e.stack_frames[0] if e.stack_frames else None,
                    "count": 0,
                    "first_seen": None,
                    "last_seen": None,
                    "sample_message": scrub_artifact(
                        e.exception_message or e.message, 600
                    ),
                    "correlation_ids": set(),
                },
            )
            g["count"] += 1
            if e.timestamp:
                iso = e.timestamp.isoformat()
                if g["first_seen"] is None or iso < g["first_seen"]:
                    g["first_seen"] = iso
                if g["last_seen"] is None or iso > g["last_seen"]:
                    g["last_seen"] = iso
            if e.correlation_id and len(g["correlation_ids"]) < 5:
                g["correlation_ids"].add(e.correlation_id)

        out = []
        for g in sorted(groups.values(), key=lambda x: (-x["count"], x["first_seen"] or "")):
            g["correlation_ids"] = sorted(g["correlation_ids"])
            out.append(g)

        earliest = self.earliest_error()
        first_ts, last_ts = self.first_failure_window()
        return {
            "total_lines": self._line_no,
            "total_events": self._index,
            "level_counts": dict(self.levels),
            "error_count": len(self.error_events),
            "distinct_error_fingerprints": len(groups),
            "earliest_error": earliest.to_dict() if earliest else None,
            "failure_window": {
                "first_error_at": first_ts.isoformat() if first_ts else None,
                "last_error_at": last_ts.isoformat() if last_ts else None,
            },
            "error_groups": out[:20],
        }

    def context_around(
        self, line_no: int, before: int = 8, after: int = 8, max_chars: int = MAX_LOG_CONTEXT_CHARS
    ) -> str:
        """Bounded raw context around a line — for targeted evidence excerpts."""
        lines = [e.raw for e in self.events if abs(e.line_no - line_no) <= before + after]
        if not lines:
            return ""
        return scrub_artifact("\n".join(lines), max_chars)

    def context_for_fingerprint(
        self, fingerprint: str, max_chars: int = MAX_LOG_CONTEXT_CHARS
    ) -> str:
        matches = [e.raw for e in self.error_events if e.fingerprint == fingerprint][:12]
        return scrub_artifact("\n".join(matches), max_chars)

    def relevant_lines(
        self, keywords: list[str], *, max_lines: int = 40, max_chars: int = MAX_LOG_CONTEXT_CHARS
    ) -> str:
        """Retrieve only log lines matching relevant keywords (context retrieval)."""
        if not keywords:
            return ""
        lowered = [k.lower() for k in keywords if k]
        picked: list[str] = []
        for e in self.events:
            hay = (e.raw + " " + (e.exception_message or "")).lower()
            if any(k in hay for k in lowered):
                picked.append(f"L{e.line_no}: {e.raw}")
                if len(picked) >= max_lines:
                    break
        return scrub_artifact("\n".join(picked), max_chars)

    def to_evidence_dict(self) -> dict[str, Any]:
        """Compact dict suitable for persistence as evidence."""
        summary = self.error_summary()
        summary["retained_events"] = [e.to_dict() for e in self.error_events[:50]]
        return summary
