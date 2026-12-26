"""Capture Sentry UI screenshots from a Chrome instance running with CDP.

Chrome 136+ refuses --remote-debugging-port on the default profile, so it is
started with a separate user-data-dir:

    chrome.exe --user-data-dir=%LOCALAPPDATA%\\Temp\\opencode\\chrome-cdp ^
              --remote-debugging-port=9222 https://sentry.io/

The window itself stays small, so the page is rendered at a fixed 1600x1000
through an Emulation.setDeviceMetricsOverride instead of resizing the window.

Usage:
    uv run --with playwright python scripts/sentry_shots.py
"""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import sync_playwright

CDP = "http://127.0.0.1:9222"
OUT = Path(__file__).resolve().parent.parent / "docs" / "media"
OUT.mkdir(parents=True, exist_ok=True)

TRACE = "5fdaf0ff7a544086aac20a5d6a7ed5ec"
TRACE_URL = f"https://student-7qi.sentry.io/explore/traces/trace/{TRACE}/"

SHOTS: list[tuple[str, str, str | None]] = [
    # (file name, url, optional text of a tab to click after load)
    ("sentry-01-trace-waterfall", TRACE_URL, "Waterfall"),
    ("sentry-02-trace-agent-activity", TRACE_URL, "Agent Activity"),
    ("sentry-03-issue-stack-trace", "https://student-7qi.sentry.io/issues/7917476901/", None),
    ("sentry-04-ai-agents-overview", "https://student-7qi.sentry.io/dashboard/11240347/", None),
    ("sentry-05-ai-model-details", "https://student-7qi.sentry.io/dashboard/11240342/", None),
    ("sentry-06-ai-tool-details", "https://student-7qi.sentry.io/dashboard/11240343/", None),
]


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.connect_over_cdp(CDP)
        context = browser.contexts[0]
        page = context.pages[0] if context.pages else context.new_page()

        # Render the page at a usable size regardless of the OS window size.
        cdp = context.new_cdp_session(page)
        cdp.send(
            "Emulation.setDeviceMetricsOverride",
            {"width": 1600, "height": 1000, "deviceScaleFactor": 1, "mobile": False},
        )

        page.goto("https://student-7qi.sentry.io/", wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(5_000)
        print("landing:", page.url)
        if "/auth/login/" in page.url:
            print("NOT LOGGED IN")
            return 2

        def tidy() -> None:
            """Close the Seer side panel and any modal that covers the page."""
            try:
                closers = page.locator("button[aria-label]")
                labels = closers.evaluate_all(
                    """els => els.map(e => {
                        const r = e.getBoundingClientRect();
                        return [e.getAttribute('aria-label') || '', r.x, r.y, r.width];
                    })"""
                )
                width = page.evaluate("() => innerWidth")
                for i, (label, x, y, w) in enumerate(labels):
                    # Only the panel chrome on the right-hand side, never page controls.
                    if x > width * 0.6 and any(
                        k in label.lower() for k in ("close", "dismiss", "hide")
                    ):
                        btn = closers.nth(i)
                        if btn.is_visible():
                            btn.click(timeout=3_000)
                            page.wait_for_timeout(900)
                            break
            except Exception:  # noqa: BLE001
                pass
            for _ in range(3):
                page.keyboard.press("Escape")
                page.wait_for_timeout(600)

        for name, url, tab in SHOTS:
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=60_000)
                page.wait_for_timeout(9_000)
                tidy()
                if tab:
                    target = page.get_by_role("tab", name=tab)
                    if target.count():
                        target.first.click()
                        page.wait_for_timeout(6_000)
                        tidy()
                    else:
                        print(f"  tab '{tab}' not found")
                page.wait_for_timeout(1_500)
                header = page.locator("h1, h2").first
                try:
                    header.wait_for(state="visible", timeout=25_000)
                    page.wait_for_timeout(2_500)
                except Exception:  # noqa: BLE001
                    pass
                head_txt = header.inner_text()[:70].replace("\n", " ") if header.count() else "?"
                body = page.inner_text("body")[:200].replace("\n", " | ")
                bad = "page not found" in body.lower() or "/auth/login/" in page.url
                page.screenshot(path=str(OUT / f"{name}.png"))
                print(f"{name}: header='{head_txt}' bad={bad} url={page.url}")
            except Exception as exc:  # noqa: BLE001 - report and continue
                print(f"{name}: FAILED {exc}")

        # Leave the user's Chrome running; only the CDP connection closes.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
