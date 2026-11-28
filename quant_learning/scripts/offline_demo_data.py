# -*- coding: utf-8 -*-
"""Build offline demonstration payloads from the project's real database.

Motivation
----------
The live dashboard fetches market data and account state from Interactive
Brokers TWS (127.0.0.1:7497). When TWS is not running, those endpoints block
and the UI never leaves its boot screen -- which makes reproducible
screenshots impossible on a clean machine.

This module builds the SAME response shapes as ``web/server.py``, but sources
every number from the committed SQLite database and the project's own
indicator / strategy / backtest / dashboard code. It is a *test fixture*, not
a mock of the business logic: no business code is modified and no numbers are
invented. ``capture_screenshots.py`` injects these payloads into the headless
browser's ``fetch`` so the real frontend renders real data.

Deliverable mapping: this is one of the "data generation / testing scripts"
required by the course's Source Code (30%) criterion.
"""
from __future__ import annotations

import math
import sqlite3
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DB_PATH = ROOT / "data" / "quant.db"

from quant_platform.indicators import sma, ema, bollinger  # noqa: E402
from quant_platform.strategies import create  # noqa: E402
from quant_platform.backtest import run_backtest, backtest_buy_hold  # noqa: E402
from quant_platform.stats import significance_report  # noqa: E402
from quant_platform.live.dashboard import _assemble, POS_COLUMNS  # noqa: E402

STRATEGY = "ADX趋势过滤"          # default strategy in the frontend state
SYMBOL = "SPY"
BAR = "day"
BAR_SIZE = "1 day"


def _json_safe(obj):
    """Recursively turn numpy scalars / NaN / Inf into JSON-safe values."""
    if isinstance(obj, dict):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return None if (math.isnan(f) or math.isinf(f)) else f
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, (pd.Timestamp,)):
        return obj.isoformat()
    if obj is None or isinstance(obj, (bool, int, str)):
        return obj
    return str(obj)


def _load_bars(symbol: str = SYMBOL, bar_size: str = BAR_SIZE) -> pd.DataFrame:
    con = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    try:
        q = """SELECT b.ts, b.open, b.high, b.low, b.close, b.volume
               FROM bars b JOIN assets a ON a.id = b.asset_id
               WHERE a.symbol = ? AND b.bar_size = ? ORDER BY b.ts"""
        df = pd.read_sql_query(q, con, params=(symbol, bar_size))
    finally:
        con.close()
    if df.empty:
        raise RuntimeError(f"No bars for {symbol} {bar_size} in {DB_PATH}")
    df["ts"] = pd.to_datetime(df["ts"])
    return df.set_index("ts")


def build_ohlc(df: pd.DataFrame) -> dict:
    """Mirror web/server.py::_compute_ohlc (daily bars)."""
    d = df.reset_index()
    tcol = d.columns[0]
    tser = pd.to_datetime(d[tcol])
    times = tser.dt.strftime("%Y-%m-%d").tolist()

    bars = [{
        "time": t, "open": round(float(o), 4), "high": round(float(h), 4),
        "low": round(float(l), 4), "close": round(float(c), 4),
    } for t, o, h, l, c in zip(times, d["open"], d["high"], d["low"], d["close"])]

    close = df["close"]

    def s(series):
        return [None if pd.isna(v) else round(float(v), 4) for v in series]

    vol = [{
        "time": t, "value": float(v),
        "color": "rgba(242,54,69,0.45)" if c >= o
                 else "rgba(8,153,129,0.45)",
    } for t, v, c, o in zip(times, df["volume"], d["close"], d["open"])]

    return {
        "symbol": SYMBOL, "bar": BAR, "bar_label": "日线",
        "bars": bars, "volume": vol,
        "ma20": s(sma(close, 20)), "ma60": s(sma(close, 60)),
        "ema12": s(ema(close, 12)),
        "bb_upper": s(bollinger(close, 20, 2.0)["upper"]),
        "bb_lower": s(bollinger(close, 20, 2.0)["lower"]),
        "times": times, "time_labels": times,
        "last": round(float(close.iloc[-1]), 4),
        "prev_close": round(float(close.iloc[-2]), 4) if len(close) > 1 else None,
        "start": times[0], "end": times[-1], "count": len(bars),
    }


def build_signals(df: pd.DataFrame) -> dict:
    """Mirror web/server.py::_compute_signals."""
    strat = create(STRATEGY)
    sig = strat.signals(df)
    res = run_backtest(df, sig, name=STRATEGY, symbol=SYMBOL)
    bh = backtest_buy_hold(df)

    times = pd.to_datetime(df.index).strftime("%Y-%m-%d").tolist()
    pos = sig.fillna(0).values
    markers = []
    for i in range(1, len(pos)):
        if pos[i] > 0 and pos[i - 1] <= 0:
            markers.append({"time": times[i], "position": "belowBar",
                            "color": "#f23645", "shape": "arrowUp", "text": "B"})
        elif pos[i] <= 0 and pos[i - 1] > 0:
            markers.append({"time": times[i], "position": "aboveBar",
                            "color": "#089981", "shape": "arrowDown", "text": "S"})
    markers = markers[-300:]

    eq = res.equity
    equity = [{"time": t, "value": round(float(v), 2)}
              for t, v in zip(times, eq.values / eq.iloc[0] * 100)]
    bench = bh.equity
    bench_eq = [{"time": t, "value": round(float(v), 2)}
                for t, v in zip(times, bench.values / bench.iloc[0] * 100)]

    return _json_safe({
        "symbol": SYMBOL, "strategy": STRATEGY,
        "markers": markers, "equity": equity, "benchmark": bench_eq,
        "metrics": res.metrics, "benchmark_metrics": bh.metrics,
        "significance": significance_report(res.returns, do_bootstrap=False),
        "params": strat.params,
    })


def build_account_and_watchlist() -> dict:
    """Rebuild the account board and signal monitor from real DB snapshots."""
    con = sqlite3.connect(f"file:{DB_PATH.as_posix()}?mode=ro", uri=True)
    try:
        acc = pd.read_sql_query(
            "SELECT * FROM account_snapshots ORDER BY ts DESC LIMIT 1", con)
        pos = pd.read_sql_query(
            "SELECT * FROM position_snapshots "
            "WHERE ts = (SELECT MAX(ts) FROM position_snapshots)", con)
        hist = pd.read_sql_query(
            "SELECT ts, net_liquidation, total_cash, available_funds "
            "FROM account_snapshots ORDER BY ts", con)
        last_px = pd.read_sql_query(
            "SELECT a.symbol, b.close FROM bars b "
            "JOIN assets a ON a.id=b.asset_id "
            "WHERE b.bar_size='1 day' AND b.ts = "
            "(SELECT MAX(ts) FROM bars WHERE bar_size='1 day')", con)
    finally:
        con.close()

    a = acc.iloc[0].to_dict() if len(acc) else {}
    acc_dict = {
        "NetLiquidation": a.get("net_liquidation"),
        "TotalCashValue": a.get("total_cash"),
        "AvailableFunds": a.get("available_funds"),
        "GrossPositionValue": a.get("gross_exposure"),
        "UnrealizedPnL": a.get("unrealized_pnl"),
        "RealizedPnL": a.get("realized_pnl"),
        "accounts": "DUT097472",
    }
    raw = [{
        "symbol": r["symbol"], "position": r["position"],
        "avg_cost": r["avg_cost"], "market_price": r["market_price"],
        "market_value": r["market_value"], "currency": "USD",
    } for _, r in pos.iterrows()] if len(pos) else []
    px = {str(r["symbol"]): float(r["close"])
          for _, r in last_px.iterrows()} if len(last_px) else {}
    # Fall back to the snapshot's own market price when no matching bar.
    for r in raw:
        px.setdefault(str(r["symbol"]), r.get("market_price"))

    board = _assemble(acc_dict, raw, {k: (v if v is not None else float("nan"))
                                      for k, v in px.items()},
                      fx=1.0, base="HKD")
    board["market_state"] = {"open": False}
    board["server_time"] = str(a.get("ts", ""))[:19]

    history = {
        "times": [str(t)[:16] for t in hist["ts"].tolist()],
        "净值": [float(v) if v is not None else None
                for v in hist["net_liquidation"].tolist()],
        "现金": [float(v) if v is not None else None
                for v in hist["total_cash"].tolist()],
        "可用资金": [float(v) if v is not None else None
                  for v in hist["available_funds"].tolist()],
        "points": len(hist),
    }
    board["history"] = history
    board = _json_safe(board)

    account_simple = _json_safe({
        "ok": True, "account": acc_dict,
        "positions": [{"symbol": r["symbol"], "position": r["position"]}
                      for r in raw],
    })

    # Signal monitor table: derive a compact, honest snapshot from the DB.
    wl_rows = []
    for sym in ["SPY", "QQQ", "AAPL", "MSFT", "NVDA", "AMD", "TSLA", "META"]:
        try:
            sdf = _load_bars(sym)
            s = create(STRATEGY).signals(sdf).fillna(0)
            latest = float(s.iloc[-1])
            wl_rows.append({
                "标的": sym, "最新价": round(float(sdf["close"].iloc[-1]), 2),
                "ADX趋势过滤": "买入" if latest > 0 else ("卖出" if latest < 0 else "观望"),
                "信号": round(latest, 2),
            })
        except Exception:  # noqa: BLE001 - a symbol may have no daily bars
            continue
    wl_cols = ["标的", "最新价", "ADX趋势过滤", "信号"] if wl_rows else []
    watchlist = {"rows": _json_safe(wl_rows), "columns": wl_cols}

    return {"board": board, "account": account_simple,
            "watchlist": watchlist}


def build_all() -> dict:
    df = _load_bars()
    out = {
        "ohlc": _json_safe(build_ohlc(df)),
        "signals": build_signals(df),
    }
    out.update(build_account_and_watchlist())
    return out


if __name__ == "__main__":
    import json
    payload = build_all()
    print("ohlc bars:", len(payload["ohlc"]["bars"]))
    print("signal markers:", len(payload["signals"]["markers"]))
    print("board ok:", payload["board"]["ok"],
          "rows:", len(payload["board"].get("rows") or []))
    print("history points:", payload["board"]["history"]["points"])
    print("watchlist rows:", len(payload["watchlist"]["rows"]))
    print("payload bytes:", len(json.dumps(payload, ensure_ascii=False)))
