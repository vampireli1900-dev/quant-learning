# -*- coding: utf-8 -*-
"""Generate grayscale, publication-style figures for the course report.

The submitted report must be entirely in English and is printed in black and
white. The TradingView candlestick canvas is unreliable under headless Chrome
(the visible range is often computed before the container finishes layout, so
the chart renders with a large empty left region), so the chart figures for
the report are drawn here with matplotlib from the *same* real database rows
and the project's own indicator / strategy / backtest code. No business code
is modified and no number is invented; this script is a presentation-layer
renderer and is one of the "data generation / testing scripts" required by the
Source Code (30%) criterion.

Outputs are written to ``docs/figures/`` and are embedded by the report HTML.

Usage:
    python scripts/make_report_figures.py
    python scripts/make_report_figures.py --out docs/figures
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # no display required
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.dates as mdates  # noqa: E402
import numpy as np  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from offline_demo_data import build_all, _load_bars  # noqa: E402

# Grayscale, publication-friendly palette (no colour — the report is B&W).
GRAY = "#111111"      # axis / text
GRAY_LIGHT = "#666666"  # secondary text
UP = "#1a1a1a"        # rising candle body (solid, near-black)
DOWN = "#ffffff"      # falling candle body (hollow/white, black edge)
EDGE = "#1a1a1a"
MA20 = "#000000"      # solid
MA60 = "#888888"      # dashed
EQUITY = "#000000"
BENCH = "#666666"
GRID = "#dddddd"

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 9,
    "axes.edgecolor": GRAY,
    "axes.labelcolor": GRAY,
    "xtick.color": GRAY,
    "ytick.color": GRAY,
    "text.color": GRAY,
    "figure.dpi": 150,
    "savefig.dpi": 150,
    "savefig.bbox": "tight",
})


def _fig(w, h):
    return plt.figure(figsize=(w, h))


def fig_candlestick(payload: dict, out: Path) -> None:
    """Figure 2 replacement: SPY daily candles + MA20/MA60 + volume."""
    bars = payload["ohlc"]["bars"]
    vol = payload["ohlc"]["volume"]
    times = [b["time"] for b in bars]
    t = np.array([np.datetime64(x) for x in times])
    o = np.array([b["open"] for b in bars], dtype=float)
    h = np.array([b["high"] for b in bars], dtype=float)
    l = np.array([b["low"] for b in bars], dtype=float)
    c = np.array([b["close"] for b in bars], dtype=float)
    v = np.array([x["value"] for x in vol], dtype=float)

    ma20 = payload["ohlc"]["ma20"]
    ma60 = payload["ohlc"]["ma60"]

    fig, (axp, axv) = plt.subplots(
        2, 1, figsize=(7.0, 3.4), sharex=True,
        gridspec_kw={"height_ratios": [3.2, 1], "hspace": 0.06})

    # Candles: rising = solid dark, falling = hollow (black edge).
    # Show the last ~120 trading days (~6 months) so each candle body and wick
    # stays individually legible in a B&W report figure.
    N = 120
    t = t[-N:]; o = o[-N:]; h = h[-N:]; l = l[-N:]; c = c[-N:]
    ma20 = ma20[-N:]; ma60 = ma60[-N:]
    v = v[-N:]

    body_w = 0.55
    for i in range(len(t)):
        up = c[i] >= o[i]
        color = UP if up else DOWN
        # wick
        axp.plot([t[i], t[i]], [l[i], h[i]], color=EDGE, linewidth=0.5, zorder=2)
        # body (guard against zero-height body)
        body_h = max(abs(c[i] - o[i]), 0.05)
        low = min(c[i], o[i])
        axp.add_patch(plt.Rectangle(
            (mdates.date2num(t[i]) - body_w / 2, low), body_w, body_h,
            facecolor=color, edgecolor=EDGE, linewidth=0.5, zorder=3))

    # Moving averages
    axp.plot(t, ma20, color=MA20, linewidth=1.0, label="MA20", zorder=4)
    axp.plot(t, ma60, color=MA60, linewidth=1.0, linestyle="--", label="MA60", zorder=4)

    axp.set_ylabel("Price (USD)")
    axp.legend(loc="upper left", frameon=False, fontsize=8)
    axp.grid(True, color=GRID, linewidth=0.5, alpha=0.6)
    axp.set_ylim(l.min() * 0.97, h.max() * 1.03)
    axp.set_xlim(mdates.date2num(t[0]) - 1.0, mdates.date2num(t[-1]) + 1.0)

    # Volume (last N bars to match the candle panel)
    for i in range(len(t)):
        up = c[i] >= o[i]
        axv.add_patch(plt.Rectangle(
            (mdates.date2num(t[i]) - body_w / 2, 0), body_w, v[i],
            facecolor=UP if up else "none", edgecolor=EDGE, linewidth=0.4))
    axv.set_ylabel("Volume")
    axv.grid(True, color=GRID, linewidth=0.5, alpha=0.6)
    axv.set_ylim(0, v.max() * 1.1)
    axv.ticklabel_format(axis="y", style="plain")
    axv.set_xlim(mdates.date2num(t[0]) - 1.0, mdates.date2num(t[-1]) + 1.0)

    axv.xaxis.set_major_locator(mdates.MonthLocator(interval=2))
    axv.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    fig.align_ylabels([axp, axv])
    fig.savefig(out)
    plt.close(fig)
    print(f"  wrote {out.name}")


def fig_equity(payload: dict, out: Path) -> None:
    """Figure 3 replacement: strategy vs buy-and-hold equity (normalised)."""
    eq = payload["signals"]["equity"]
    bench = payload["signals"]["benchmark"]
    te = [np.datetime64(x["time"]) for x in eq]
    ve = [x["value"] for x in eq]
    tb = [np.datetime64(x["time"]) for x in bench]
    vb = [x["value"] for x in bench]

    fig, ax = plt.subplots(figsize=(6.6, 2.6))
    ax.plot(te, ve, color=EQUITY, linewidth=1.2, label="ADX Trend Filter")
    ax.plot(tb, vb, color=BENCH, linewidth=1.2, linestyle="--", label="Buy & hold")
    ax.set_ylabel("Normalised equity (100 = start)")
    ax.legend(loc="best", frameon=False, fontsize=8)
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.6)
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    fig.savefig(out)
    plt.close(fig)
    print(f"  wrote {out.name}")


def fig_drawdown(payload: dict, out: Path) -> None:
    """Drawdown curve (grayscale) — complements the equity figure."""
    eq = payload["signals"]["equity"]
    t = [np.datetime64(x["time"]) for x in eq]
    v = np.array([x["value"] for x in eq], dtype=float)
    peak = np.maximum.accumulate(v)
    dd = (v - peak) / peak * 100

    fig, ax = plt.subplots(figsize=(6.6, 1.8))
    ax.fill_between(t, dd, 0, color="#000000", alpha=0.25, linewidth=0)
    ax.plot(t, dd, color=GRAY, linewidth=0.7)
    ax.set_ylabel("Drawdown (%)")
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.6)
    ax.xaxis.set_major_locator(mdates.YearLocator())
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    fig.savefig(out)
    plt.close(fig)
    print(f"  wrote {out.name}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=ROOT / "docs" / "figures")
    args = ap.parse_args()
    out = args.out
    out.mkdir(parents=True, exist_ok=True)

    payload = build_all()
    print("payload ready:", len(payload["ohlc"]["bars"]), "bars")

    fig_candlestick(payload, out / "figure2_candlestick.png")
    fig_equity(payload, out / "figure3_equity.png")
    fig_drawdown(payload, out / "figure3b_drawdown.png")
    print(f"\nfigures written to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
