"""Render the article cover art (and OG image) from designed HTML to PNG.

The AI image service is unavailable, so the cover is built as deterministic
markup — a "rewind dial" over a commit timeline — and screenshotted with
Playwright. No external fonts or network needed.

Usage:
    uv run --with playwright python scripts/make_cover.py
"""

from __future__ import annotations

from pathlib import Path

from playwright.sync_api import sync_playwright

OUT = Path(__file__).resolve().parent.parent / "docs" / "media"
OUT.mkdir(parents=True, exist_ok=True)

HTML = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<style>
  * { margin: 0; padding: 0; box-sizing: border-box; }
  html, body { width: 1600px; height: 900px; }
  body {
    position: relative;
    overflow: hidden;
    background:
      radial-gradient(1100px 700px at 78% 42%, rgba(14,165,233,.20), transparent 62%),
      radial-gradient(760px 560px at 12% 88%, rgba(56,189,248,.13), transparent 65%),
      linear-gradient(135deg, #070b14 0%, #0b1220 45%, #0e1729 100%);
    font-family: "Segoe UI", Arial, sans-serif;
    color: #e2e8f0;
  }
  /* faint engineering grid */
  .grid {
    position: absolute; inset: 0;
    background-image:
      linear-gradient(rgba(148,163,184,.055) 1px, transparent 1px),
      linear-gradient(90deg, rgba(148,163,184,.055) 1px, transparent 1px);
    background-size: 48px 48px;
    mask-image: radial-gradient(120% 100% at 50% 50%, #000 35%, transparent 92%);
  }
  .glowline {
    position: absolute; left: 0; right: 0; top: 0; height: 3px;
    background: linear-gradient(90deg, transparent, #38bdf8 35%, #818cf8 65%, transparent);
    opacity: .8;
  }

  /* commit timeline running down the right side */
  .timeline { position: absolute; right: 300px; top: 90px; bottom: 90px; width: 4px; z-index: 5;
    background: linear-gradient(180deg, transparent, rgba(56,189,248,.55), rgba(129,140,248,.45), transparent); }
  .node { position: absolute; right: 292px; width: 20px; height: 20px; border-radius: 50%;
    background: #0b1220; border: 3px solid #38bdf8; box-shadow: 0 0 18px rgba(56,189,248,.75); }
  .node.bad { border-color: #f43f5e; box-shadow: 0 0 22px rgba(244,63,94,.85); }
  .node span { position: absolute; left: 34px; top: -6px; font: 600 15px/1.4 Consolas, monospace;
    color: #94a3b8; white-space: nowrap; letter-spacing: .06em; z-index: 6;
    background: rgba(8,12,20,.94); border: 1px solid rgba(148,163,184,.24);
    padding: 4px 10px; border-radius: 7px; box-shadow: 0 6px 18px rgba(0,0,0,.45); }
  .node.bad span { color: #fda4af; border-color: rgba(244,63,94,.4); }

  /* rewind dial */
  .dial { position: absolute; right: 130px; top: 50%; transform: translateY(-50%);
    width: 420px; height: 420px; border-radius: 50%;
    background: conic-gradient(from 200deg, rgba(56,189,248,.28), rgba(129,140,248,.18), rgba(15,23,42,.9) 60%);
    border: 1px solid rgba(148,163,184,.28);
    box-shadow: 0 0 90px rgba(56,189,248,.28), inset 0 0 60px rgba(0,0,0,.55);
    display: flex; align-items: center; justify-content: center;
  }
  .dial::before { content: ""; position: absolute; inset: 44px; border-radius: 50%;
    border: 1px dashed rgba(148,163,184,.35); }
  .dial::after { content: ""; position: absolute; inset: 96px; border-radius: 50%;
    background: radial-gradient(circle at 35% 30%, #1e293b, #0b1220 70%);
    border: 1px solid rgba(148,163,184,.25); box-shadow: inset 0 0 40px rgba(0,0,0,.7); }
  .needle { position: absolute; z-index: 3; width: 6px; height: 150px; border-radius: 4px;
    background: linear-gradient(180deg, #f43f5e, rgba(244,63,94,0));
    transform-origin: 50% 100%; transform: rotate(-132deg); top: 62px;
    box-shadow: 0 0 16px rgba(244,63,94,.8); }
  .dialglyph { position: absolute; z-index: 4; font: 700 86px/1 Consolas, monospace; color: #e2e8f0;
    text-shadow: 0 0 34px rgba(56,189,248,.7); letter-spacing: -.06em; }

  .content { position: absolute; left: 96px; top: 150px; width: 900px; }
  .kicker { font: 700 21px/1 Consolas, monospace; letter-spacing: .34em; color: #38bdf8; text-transform: uppercase; }
  h1 { margin-top: 26px; font-size: 118px; line-height: .92; font-weight: 800; letter-spacing: -.035em;
       color: #f8fafc; text-transform: uppercase; }
  h1 em { font-style: normal; background: linear-gradient(95deg, #38bdf8, #818cf8 60%, #f43f5e);
    -webkit-background-clip: text; background-clip: text; color: transparent; }
  .rule { margin-top: 34px; width: 132px; height: 5px; border-radius: 4px;
    background: linear-gradient(90deg, #38bdf8, rgba(56,189,248,0)); }
  .sub { margin-top: 28px; font-size: 33px; line-height: 1.36; color: #94a3b8; font-weight: 500; max-width: 820px; }
  .sub b { color: #e2e8f0; font-weight: 700; }
  .tags { position: absolute; left: 96px; bottom: 84px; display: flex; gap: 14px; }
  .tag { font: 700 17px/1 Consolas, monospace; letter-spacing: .14em; text-transform: uppercase;
    padding: 13px 20px; border-radius: 999px; border: 1px solid rgba(148,163,184,.35);
    color: #cbd5e1; background: rgba(15,23,42,.6); }
  .tag.hot { border-color: rgba(244,63,94,.55); color: #fda4af; background: rgba(30,10,18,.55); }
  .corner { position: absolute; right: 60px; bottom: 54px; font: 600 16px/1.5 Consolas, monospace;
    color: #475569; text-align: right; letter-spacing: .1em; }
</style>
</head>
<body>
  <div class="grid"></div>
  <div class="glowline"></div>

  <div class="timeline">
    <div class="node" style="top:2%"><span>4a95035 · known working</span></div>
    <div class="node" style="top:26%"><span>7c1f0ab · refactor</span></div>
    <div class="node bad" style="top:52%"><span>42b89d68 · first failing</span></div>
    <div class="node" style="top:78%"><span>69f80d41 · HEAD</span></div>
  </div>

  <div class="dial">
    <div class="needle"></div>
    <div class="dialglyph">&#8634;</div>
  </div>

  <div class="content">
    <div class="kicker">Autonomous failure forensics</div>
    <h1>Bug Time<br><em>Machine</em></h1>
    <div class="rule"></div>
    <p class="sub">An agent that <b>rewinds the repository</b>, correlates logs with commits, and ranks the
      suspects &mdash; with every model call, tool call and token traced in <b>Sentry</b>.</p>
  </div>

  <div class="tags">
    <div class="tag">LangGraph</div>
    <div class="tag">FastAPI</div>
    <div class="tag">Sentry Agent Tracing</div>
    <div class="tag hot">#sentrychallenge</div>
  </div>

  <div class="corner">genuine traces &middot; real tokens &middot; no fabricated evidence</div>
</body>
</html>
"""


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1600, "height": 900}, device_scale_factor=1)
        page.set_content(HTML, wait_until="load")
        page.wait_for_timeout(300)
        page.screenshot(path=str(OUT / "cover.png"))
        browser.close()

    print(f"cover -> {OUT / 'cover.png'}")


if __name__ == "__main__":
    main()
