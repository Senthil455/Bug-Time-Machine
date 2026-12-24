"""UI verification: load every route against the live API and capture issues.

Usage:
    uv run --with playwright python scripts/ui_verify.py
Servers must already be running:
    backend  http://localhost:8000
    frontend http://localhost:5173
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://localhost:5173"
OUT = Path(__file__).resolve().parent / "ui_shots"
OUT.mkdir(exist_ok=True)

INVESTIGATION = sys.argv[1] if len(sys.argv) > 1 else "0c3bcf37-cf7a-4522-b12c-a8dacc270311"

ROUTES = [
    ("dashboard", "/"),
    ("new-investigation", "/new"),
    ("benchmarks", "/benchmarks"),
    ("workspace", f"/investigations/{INVESTIGATION}"),
    ("timeline", f"/investigations/{INVESTIGATION}/timeline"),
    ("hypotheses", f"/investigations/{INVESTIGATION}/hypotheses"),
    ("lab", f"/investigations/{INVESTIGATION}/lab"),
    ("report", f"/investigations/{INVESTIGATION}/report"),
    ("not-found", "/definitely-missing"),
]

console_errors: list[str] = []
failed_requests: list[str] = []

with sync_playwright() as p:
    browser = p.chromium.launch(headless=True)
    page = browser.new_page(viewport={"width": 1440, "height": 900})

    page.on(
        "console",
        lambda msg: console_errors.append(f"{msg.type}: {msg.text}")
        if msg.type == "error"
        else None,
    )
    page.on(
        "requestfailed",
        lambda req: failed_requests.append(f"{req.method} {req.url} :: {req.failure}")
        # SSE streams are intentionally aborted when the page navigates away.
        if not (req.url.endswith("/events") and "ERR_ABORTED" in (req.failure or ""))
        else None,
    )

    for name, route in ROUTES:
        page.goto(BASE + route, wait_until="networkidle", timeout=30_000)
        page.wait_for_timeout(400)
        page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
        body = page.inner_text("body")
        # Crude error detectors: framework crash text or empty page.
        crashed = "Unhandled" in body or "Minified React error" in body
        print(
            f"{name:20s} {route:55s} chars={len(body):6d} "
            f"{'CRASHED' if crashed else 'ok'}"
        )

    browser.close()

print(f"\nscreenshots -> {OUT}")
print(f"console errors: {len(console_errors)}")
for e in console_errors[:10]:
    print("  ", e)
print(f"failed requests: {len(failed_requests)}")
for r in failed_requests[:10]:
    print("  ", r)

sys.exit(1 if console_errors or failed_requests else 0)
