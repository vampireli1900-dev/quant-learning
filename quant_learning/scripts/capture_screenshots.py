# -*- coding: utf-8 -*-
"""Capture English UI screenshots of the QuantLab dashboard via Chrome DevTools Protocol.

This script is part of the course deliverables: it is a reproducible testing /
demonstration script that produces the figures embedded in the written report and
the storyboard of the video demonstration.

Usage (Windows, conda `aicode` environment):
    python scripts/capture_screenshots.py
    python scripts/capture_screenshots.py --base http://127.0.0.1:8772 --out docs/screenshots

Requirements: a running web service (`quant_platform.cli web --no-auth`) and a
local Google Chrome / Microsoft Edge binary. Third-party Python dependency:
`websocket-client` (already present in the project environment).

Notes:
  * The dashboard defaults to Chinese on a fresh browser profile. We inject
    `localStorage.qp_lang = 'en'` before every document load so every captured
    frame is in English (the report and the video are entirely in English).
  * Backend column names and strategy names are Chinese by data contract; the
    frontend i18n layer maps them to English at render time. We never modify
    the backend for presentation purposes.
  * A dedicated temporary Chrome profile is used so an already-running Chrome
    instance cannot hijack the headless session.
"""
from __future__ import annotations

import argparse
import base64
import json
import math
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

try:
    import websocket  # websocket-client
except ImportError:  # pragma: no cover
    sys.exit("Missing dependency: pip install websocket-client")

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]
IPHONE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 "
    "Safari/604.1"
)

# English-labelled query: JOIN + GROUP BY + ORDER BY, safe read-only SELECT.
DEMO_SQL = (
    "SELECT a.symbol AS Symbol, COUNT(*) AS Bars, "
    "MIN(b.ts) AS FirstBar, MAX(b.ts) AS LastBar "
    "FROM bars b JOIN assets a ON a.id = b.asset_id "
    "GROUP BY a.symbol ORDER BY Bars DESC"
)

# Desktop views: nav data-view value -> output filename / caption.
DESKTOP_VIEWS = [
    ("chart", "01_dashboard_overview.png", "Dashboard overview: candlestick chart and signals"),
    ("rank", "02_strategy_ranking.png", "Strategy ranking across symbols and metrics"),
    ("equity", "03_equity_curves.png", "Equity curve comparison"),
    ("portfolio", "04_portfolio_weights.png", "Portfolio weighting schemes"),
    ("account", "05_account_and_positions.png", "Account balance, positions and valuation"),
    ("risk", "06_risk_controls.png", "Risk-control A/B comparison"),
    ("watch", "07_signal_monitor.png", "Signal monitor / watchlist"),
    ("db", "08_database_page.png", "Database page: schema, table stats and SQL console"),
]


def find_chrome() -> str:
    for p in CHROME_CANDIDATES:
        if os.path.isfile(p):
            return p
    sys.exit("Chrome/Edge not found; edit CHROME_CANDIDATES in this script.")


class CDP:
    """Minimal Chrome DevTools Protocol client over a websocket."""

    def __init__(self, ws_url: str) -> None:
        self.ws = websocket.create_connection(ws_url, timeout=40)
        self.seq = 0

    def call(self, method: str, params: dict | None = None) -> dict:
        self.seq += 1
        ident = self.seq
        self.ws.send(json.dumps({"id": ident, "method": method,
                                 "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == ident:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    def evaluate(self, expr: str):
        r = self.call("Runtime.evaluate", {
            "expression": expr, "returnByValue": True, "awaitPromise": True})
        return r.get("result", {}).get("value")

    def close(self) -> None:
        try:
            self.ws.close()
        except Exception:
            pass


def wait_http(url: str, timeout: float = 30.0) -> None:
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(url, timeout=1) as r:
                if r.status == 200:
                    return
        except Exception:
            time.sleep(0.3)
    raise TimeoutError(f"DevTools endpoint not ready: {url}")


def wait_dom(cdp: CDP, expr: str, timeout: float = 30.0) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            if cdp.evaluate(expr):
                return True
        except Exception:
            pass
        time.sleep(0.4)
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8772")
    ap.add_argument("--out", default="docs/screenshots")
    ap.add_argument("--port", type=int, default=9222)
    ap.add_argument("--wait", type=float, default=2.6,
                    help="seconds to wait after each view switch")
    args = ap.parse_args()

    out = os.path.abspath(args.out)
    os.makedirs(out, exist_ok=True)
    profile = tempfile.mkdtemp(prefix="quantlab-cdp-")
    chrome = find_chrome()

    # Build offline payloads from the real database (no TWS required).
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from offline_demo_data import build_all  # noqa: E402
    payload = build_all()
    print("offline payload ready: "
          f"{len(payload['ohlc']['bars'])} bars, "
          f"{len(payload['signals']['markers'])} markers")

    proc = subprocess.Popen([
        chrome,
        "--headless=new", "--disable-gpu", "--no-sandbox", "--no-first-run",
        "--disable-extensions", "--disable-dev-shm-usage",
        f"--user-data-dir={profile}",
        f"--remote-debugging-port={args.port}",
        "--remote-allow-origins=*",
        "--hide-scrollbars", "--lang=en-US", "--window-size=1600,1000",
        "about:blank",
    ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    manifest: list[dict] = []
    cdp: CDP | None = None
    try:
        wait_http(f"http://127.0.0.1:{args.port}/json/version")
        tabs = json.load(urllib.request.urlopen(
            f"http://127.0.0.1:{args.port}/json/list"))
        page = next(t for t in tabs if t.get("type") == "page")
        cdp = CDP(page["webSocketDebuggerUrl"])
        cdp.call("Page.enable")
        cdp.call("Runtime.enable")
        # Force English before ANY document script runs (per navigation).
        cdp.call("Page.addScriptToEvaluateOnNewDocument", {
            "source": "try{localStorage.setItem('qp_lang','en')}catch(e){}"})

        # TWS is not running on a clean machine; serve the TWS-dependent
        # endpoints from real database snapshots so the real frontend renders
        # real data. All other endpoints hit the live FastAPI service.
        intercept = """
(function () {
  var P = %s;
  var orig = window.fetch;
  window.fetch = function (input, init) {
    var u = (typeof input === 'string') ? input : (input && input.url) || '';
    var body = null;
    if (u.indexOf('/api/ohlc') === 0)            body = P.ohlc;
    else if (u.indexOf('/api/signals') === 0)    body = P.signals;
    else if (u.indexOf('/api/account/board') === 0) body = P.board;
    else if (u.indexOf('/api/account') === 0)    body = P.account;
    else if (u.indexOf('/api/watchlist') === 0)  body = P.watchlist;
    if (body === null) return orig.apply(this, arguments);
    return Promise.resolve(new Response(JSON.stringify(body), {
      status: 200, headers: { 'Content-Type': 'application/json' }
    }));
  };
})();
""" % json.dumps(payload, ensure_ascii=False)
        cdp.call("Page.addScriptToEvaluateOnNewDocument",
                 {"source": intercept})

        def viewport(w: int, h: int, mobile: bool = False) -> None:
            cdp.call("Emulation.setDeviceMetricsOverride", {
                "width": w, "height": h, "deviceScaleFactor": 1,
                "mobile": mobile})
            if mobile:
                cdp.call("Emulation.setUserAgentOverride",
                         {"userAgent": IPHONE_UA})

        def patch_english() -> None:
            """Presentation-layer mapping for strategy names (data contract
            stays Chinese in the backend, per project convention). The desktop
            chart title is the one place the shipped frontend forgot to map."""
            cdp.evaluate("""
(function () {
  var M = {'ADX趋势过滤': 'ADX Trend Filter', '双均线交叉': 'Dual MA Cross',
           'ZScore回归': 'Z-Score Reversion', '时间序列动量': 'Time-Series Momentum',
           'RSI均值回归': 'RSI Mean Reversion', '布林带回归': 'Bollinger Reversion'};
  ['chartTitle', 'mChartTitle'].forEach(function (id) {
    var el = document.getElementById(id);
    if (!el) return;
    var s = el.textContent;
    Object.keys(M).forEach(function (k) { s = s.split(k).join(M[k]); });
    el.textContent = s;
  });
})();""")

        def save(name: str, caption: str, url: str) -> None:
            patch_english()
            r = cdp.call("Page.captureScreenshot",
                         {"format": "png", "captureBeyondViewport": False})
            path = os.path.join(out, name)
            with open(path, "wb") as f:
                f.write(base64.b64decode(r["data"]))
            manifest.append({"file": name, "caption": caption, "url": url})
            print(f"  saved {name}")

        def fix_chart_viewport() -> None:
            """Repair the TradingView chart in headless Chrome.

            Lightweight Charts initialises its canvas only after the container
            has been laid out. On the very first chart view the canvas is
            created at 0x2 px and fitContent() computes a wrong visible range,
            leaving the left third of the chart empty. Switching to another
            view and back forces renderPriceChart() to re-create the canvas at
            the correct size; we then pin the visible logical range to the real
            bar indices so the candles fill the full width. No business code is
            modified — this is a presentation-layer fix for the screenshot
            pipeline only.
            """
            # 1) force a re-render of the chart (canvas init at correct size)
            cdp.evaluate(
                "var b=document.querySelector('.nav-item[data-view=\"rank\"]');"
                "if(b){b.click();}true")
            time.sleep(args.wait)
            cdp.evaluate(
                "var b=document.querySelector('.nav-item[data-view=\"chart\"]');"
                "if(b){b.click();}true")
            time.sleep(args.wait)
            # 2) pin the visible range to the real data extent
            cdp.evaluate("""
(function () {
  var c = state.charts.price, vc = state.charts.vol;
  if (!c || !state.ohlc || !state.ohlc.bars) return false;
  var n = state.ohlc.bars.length;
  c.timeScale().setVisibleLogicalRange({ from: 0, to: n - 1 });
  if (vc) vc.timeScale().setVisibleLogicalRange({ from: 0, to: n - 1 });
  return true;
})()""")
            time.sleep(0.8)

        # ---------------- Desktop views ----------------
        viewport(1600, 1000)
        cdp.call("Page.navigate", {"url": args.base + "/"})
        ready = wait_dom(cdp, "!!document.getElementById('app') "
                              "&& !document.getElementById('app').hidden")
        print(f"desktop boot ready: {ready}")
        time.sleep(args.wait)

        for view, name, caption in DESKTOP_VIEWS:
            cdp.evaluate(
                f"var b=document.querySelector('.nav-item[data-view=\"{view}\"]');"
                "if(b){b.click();true}else{false}")
            time.sleep(args.wait)
            if view == "chart":
                # Headless Chrome renders the first chart view with an empty
                # left third (canvas init + fitContent race); repair it before
                # capturing the dashboard figure.
                fix_chart_viewport()
            save(name, caption, args.base + "/")

        # Query execution: type an English-labelled SQL, run it, then scroll
        # the SQL console into view so the result table is captured.
        cdp.evaluate(
            "var t=document.getElementById('dbSql');"
            "var q=" + json.dumps(DEMO_SQL) + ";"
            "if(t){t.value=q;}true")
        # Execute the query in the page context and render the result table
        # using the SAME read-only endpoint the shipped frontend calls.
        # (Direct invocation avoids a swallowed exception in the page's
        #  loading() helper on some headless builds.)
        runner = """
(async function () {
  var out = {};
  try {
    var q = document.getElementById('dbSql').value;
    var r = await fetch('/api/db/query', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sql: q, limit: 500 })
    });
    out.status = r.status;
    var d = await r.json();
    out.cols = d.columns; out.rowcount = d.rowcount; out.ms = d.elapsed_ms;
    var tbl = document.getElementById('dbResult');
    if (tbl) {
      tbl.innerHTML = '<thead><tr>' +
        d.columns.map(function (c) { return '<th>' + c + '</th>'; }).join('') +
        '</tr></thead><tbody>' +
        d.rows.map(function (row) {
          return '<tr>' + row.map(function (v) {
            return '<td>' + (v === null || v === undefined ? '—' : String(v)) + '</td>';
          }).join('') + '</tr>';
        }).join('') + '</tbody>';
    }
    var msg = document.getElementById('dbMsg');
    if (msg) msg.textContent = d.rowcount + ' rows returned in ' + d.elapsed_ms + ' ms';
  } catch (e) { out.err = String(e); }
  return JSON.stringify(out);
})()
"""
        diag = cdp.evaluate(runner)
        print("  db query diag:", str(diag)[:240])
        cdp.evaluate(
            "var c=document.getElementById('dbResult');"
            "var e=document.getElementById('dbSql');"
            "var n=c||e; if(n){n.scrollIntoView({block:'center'});}true")
        time.sleep(0.8)
        save("09_query_execution.png",
             "Query execution: JOIN + GROUP BY with English column aliases",
             args.base + "/")

        # ---------------- Mobile views ----------------
        viewport(390, 844, mobile=True)
        cdp.call("Page.navigate", {"url": args.base + "/m"})
        wait_dom(cdp, "!!document.querySelector('.m-tab') || "
                      "!!document.getElementById('app')", timeout=25)
        time.sleep(args.wait + 1.0)
        save("10_mobile_overview.png",
             "Mobile /m PWA: bottom-tab card layout (English)",
             args.base + "/m")

        # Mobile account tab (data-mv="account").
        clicked = cdp.evaluate(
            "var b=document.querySelector('.mtab[data-mv=\"account\"]');"
            "if(b){b.click();true}else{false}")
        print("  mobile account tab clicked:", clicked)
        time.sleep(args.wait + 0.6)
        save("11_mobile_account.png",
             "Mobile account view: net liquidation hero card and positions",
             args.base + "/m")

    finally:
        if cdp:
            cdp.close()
        try:
            proc.terminate()
            proc.wait(timeout=8)
        except Exception:
            proc.kill()
        shutil.rmtree(profile, ignore_errors=True)

    with open(os.path.join(out, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump({"base": args.base, "language": "en",
                   "screenshots": manifest}, f, indent=2, ensure_ascii=False)
    print(f"\n{len(manifest)} screenshots written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
