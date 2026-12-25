"""Record a real end-to-end demo of the product in a browser.

Walks the actual UI against the live API: creates an incident with the
sample repository and failing logs, starts a forensic investigation,
watches it run, then tours timeline / evidence / hypotheses / lab /
report / benchmarks. Screenshots are taken along the way for the write-up.

Usage:
    uv run --with playwright python scripts/record_demo.py

Servers must already be running:
    backend  http://localhost:8010   (API_PROXY_TARGET default is 8000)
    frontend http://localhost:5173
"""

from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://localhost:5173"
API = "http://localhost:8010/api/v1"
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "media"
VIDEO = OUT / "demo-video"
OUT.mkdir(parents=True, exist_ok=True)
VIDEO.mkdir(parents=True, exist_ok=True)

REPO = str(ROOT / "datasets" / "sample_incident" / "repo")
WORKING_SHA = "4a95035ba777e2e19929041bd614a811185fa36"
FAILING_SHA = "42b89d68143a3eae7b43878f714d5f320cdd7ab7"
LOG_FILE = (
    ROOT
    / "backend"
    / ".workspaces"
    / "artifacts"
    / "7eaea073-175d-4e3b-911d-0c78f6c3e368"
    / "app_after.log"
)


def api_get(path: str) -> dict:
    with urllib.request.urlopen(f"{API}{path}", timeout=15) as resp:
        return json.loads(resp.read().decode())


def wait_for_status(inv_id: str, timeout: float = 300.0) -> str:
    deadline = time.time() + timeout
    while time.time() < deadline:
        status = api_get(f"/investigations/{inv_id}")["status"]
        if status in {"completed", "failed", "cancelled"}:
            return status
        time.sleep(1.0)
    return "timeout"


def main() -> int:
    shots: list[str] = []

    def snap(page, name: str) -> None:
        page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
        shots.append(name)

    console_errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1440, "height": 900},
            record_video_dir=str(VIDEO),
            record_video_size={"width": 1440, "height": 900},
        )
        page = context.new_page()
        page.on(
            "console",
            lambda msg: console_errors.append(f"{msg.type}: {msg.text}")
            if msg.type == "error"
            else None,
        )

        # 1. Dashboard -----------------------------------------------------
        page.goto(BASE + "/", wait_until="networkidle", timeout=45_000)
        page.wait_for_timeout(700)
        snap(page, "01-dashboard")

        # 2. Record the incident ------------------------------------------
        page.goto(BASE + "/new", wait_until="networkidle", timeout=45_000)
        page.fill("#title", "Login returns 500 after MFA middleware deploy")
        page.fill(
            "#description",
            "Users hitting /auth/login get a 500 immediately after the "
            "MFA enforcement change shipped. Works on the previous revision, "
            "fails on the first failing revision.",
        )
        page.select_option("#severity", "sev2")
        page.fill("#repository_location", REPO)
        page.fill("#known_working_revision", WORKING_SHA)
        page.fill("#known_failing_revision", FAILING_SHA)
        if LOG_FILE.exists():
            page.set_input_files("#log_file", str(LOG_FILE))
        page.wait_for_timeout(400)
        snap(page, "02-new-incident")

        # 3. Create + land in the workspace --------------------------------
        page.click("button:has-text('Create investigation')")
        page.wait_for_url("**/investigations/**", timeout=60_000)
        page.wait_for_load_state("networkidle")
        inv_id = page.url.rstrip("/").split("/")[-1]
        page.wait_for_timeout(800)
        snap(page, "03-workspace-draft")

        # 4. Run the forensic agent ----------------------------------------
        page.click("button:has-text('Start investigation')")
        page.wait_for_timeout(3_000)
        snap(page, "04-investigation-running")

        status = wait_for_status(inv_id)
        page.wait_for_timeout(1_500)
        snap(page, "05-investigation-complete")

        # 5. Tour the workspace tabs ---------------------------------------
        for tab in ("Timeline", "Evidence", "Commits", "Hypotheses"):
            page.click(f"button[role='tab']:has-text('{tab}')")
            page.wait_for_timeout(900)
            snap(page, f"06-tab-{tab.lower()}")

        # 6. Dedicated views ------------------------------------------------
        views = [
            ("hypotheses", "07-hypothesis-explorer"),
            ("timeline", "08-time-machine-timeline"),
            ("lab", "09-reproduction-lab"),
            ("report", "10-investigation-report"),
        ]
        for route, name in views:
            page.goto(
                f"{BASE}/investigations/{inv_id}/{route}",
                wait_until="networkidle",
                timeout=45_000,
            )
            page.wait_for_timeout(900)
            snap(page, name)

        # 7. Benchmarks -----------------------------------------------------
        page.goto(BASE + "/benchmarks", wait_until="networkidle", timeout=45_000)
        page.wait_for_timeout(900)
        snap(page, "11-benchmarks")

        video_path = page.video.path() if page.video else None
        context.close()
        browser.close()

    print(f"investigation: {inv_id}  status={status}")
    print(f"screenshots: {len(shots)} -> {OUT}")
    if video_path:
        print(f"video: {video_path}")
    print(f"console errors: {len(console_errors)}")
    for err in console_errors[:10]:
        print("  ", err)

    if status != "completed":
        print("ERROR: investigation did not complete", file=sys.stderr)
        return 1
    return 1 if console_errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
