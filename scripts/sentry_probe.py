"""Open Sentry in a persistent browser profile and report login state.

Usage:
    uv run --with playwright python scripts/sentry_probe.py [url]

The profile lives outside the repo so the session survives between runs.
Run headed (default) so a human can complete the Sentry login once.
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

PROFILE = Path.home() / ".btm-sentry-profile"
SHOT = Path(__file__).resolve().parent / "ui_shots" / "sentry-probe.png"
SHOT.parent.mkdir(parents=True, exist_ok=True)

URL = sys.argv[1] if len(sys.argv) > 1 else "https://sentry.io/"

with sync_playwright() as p:
    context = p.chromium.launch_persistent_context(
        str(PROFILE),
        headless=False,
        viewport={"width": 1600, "height": 1000},
        args=["--start-maximized"],
    )
    page = context.pages[0] if context.pages else context.new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(8_000)
    print("URL:", page.url)
    print("TITLE:", page.title())
    page.screenshot(path=str(SHOT))
    print("shot:", SHOT)
    # Keep the browser open for manual login if needed.
    wait_s = 0
    for arg in sys.argv:
        if arg.startswith("--wait="):
            wait_s = int(arg.split("=", 1)[1])
    if wait_s:
        print(f"waiting {wait_s}s for manual login…")
        page.wait_for_timeout(wait_s * 1000)
        print("URL after wait:", page.url)
        page.screenshot(path=str(SHOT))
    context.close()
