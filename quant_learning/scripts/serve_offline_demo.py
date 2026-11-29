#!/usr/bin/env python
"""Run the full QuantLab UI with real data, WITHOUT IBKR TWS / Gateway.

The five read-only endpoints that normally wait for a live market connection
are served from payloads built out of data/quant.db by
scripts/offline_demo_data.py. Everything else still hits the real application:
the SQL console, all /api/db/* routes, static assets and the mobile /m page
work against the shipped SQLite database.

Usage:
    python scripts/serve_offline_demo.py
    python scripts/serve_offline_demo.py --host 0.0.0.0 --port 8772
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
for p in (str(ROOT), str(SCRIPTS)):
    if p not in sys.path:
        sys.path.insert(0, p)

from fastapi.responses import JSONResponse  # noqa: E402
from quant_platform.web import server  # noqa: E402
from offline_demo_data import build_all  # noqa: E402

# Order matters: /api/account/board must be matched before /api/account.
ROUTES = (
    ("/api/ohlc", "ohlc"),
    ("/api/signals", "signals"),
    ("/api/account/board", "board"),
    ("/api/account", "account"),
    ("/api/watchlist", "watchlist"),
)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="127.0.0.1",
                    help="bind address (use 0.0.0.0 to show it on the LAN)")
    ap.add_argument("--port", type=int, default=8772)
    args = ap.parse_args()

    print("Building offline demo payloads from data/quant.db ...", flush=True)
    payload = build_all()
    print(
        "  bars=%d  signals=%d  history_points=%s  watchlist_rows=%d"
        % (
            len(payload["ohlc"]["bars"]),
            len(payload["signals"]["markers"]),
            payload["board"].get("history", {}).get("points", "?"),
            len(payload["watchlist"]["rows"]),
        ),
        flush=True,
    )

    @server.app.middleware("http")
    async def offline_demo(request, call_next):
        path = request.url.path
        for prefix, key in ROUTES:
            if path.startswith(prefix):
                return JSONResponse(payload[key])
        return await call_next(request)

    print("Offline demo ready (no TWS required):", flush=True)
    print("  Desktop : http://%s:%d/" % (args.host, args.port), flush=True)
    print("  Mobile  : http://%s:%d/m" % (args.host, args.port), flush=True)
    print("  SQL console and /api/db/* query the real data/quant.db", flush=True)
    print("  Press Ctrl+C to stop.", flush=True)
    server.run_server(host=args.host, port=args.port, public=False)


if __name__ == "__main__":
    main()
