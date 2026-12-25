"""Send the Sentry onboarding verification error.

Uses the application's own error-reporting pipeline (init_sentry +
capture_exception with before_send scrubbing) — the same helpers the
investigator calls when an investigation fails — so the event carries a
real Python stack trace through real code.

Usage (SENTRY_DSN must be set in the environment):
    uv run python scripts/send_verification_error.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app.tracing.sentry import capture_exception, init_sentry  # noqa: E402


def main() -> None:
    init_sentry()
    try:
        raise RuntimeError(
            "Sentry onboarding verification: deliberate test error from "
            "Bug Time Machine (safe to ignore — sent during SDK setup)"
        )
    except RuntimeError as exc:
        capture_exception(
            exc,
            {"investigation_id": "onboarding-verification", "stage": "verify_sdk"},
        )
        print("verification error sent")


if __name__ == "__main__":
    main()
