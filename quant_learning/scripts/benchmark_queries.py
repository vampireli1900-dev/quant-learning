# -*- coding: utf-8 -*-
"""Query-efficiency and scalability benchmark for the course report.

Two experiments, both run on a COPY of the production database:

  E1  Index effectiveness: for four representative queries, capture
      EXPLAIN QUERY PLAN and measure median latency with all indexes present
      and with a chosen index dropped. Never modifies data/quant.db.
  E2  Scalability: grow `features` from ~370k to 1M / 2M / 5M rows with
      synthetic (but structurally faithful) rows, then re-run the same query
      set and record latency and file size, producing a scalability curve.

Deliverable mapping: "scripts for data generation or testing" (Source Code
30%) and "query efficiency / scalability" (Evaluation and Results, Report 50%).

Usage:
    python scripts/benchmark_queries.py                 # full E1 + E2
    python scripts/benchmark_queries.py --max-rows 1000000  # quick run
    python scripts/benchmark_queries.py --skip-scale       # E1 only

Outputs (all reproducible, committed as evidence):
    results/benchmark/e1_index_effect.csv
    results/benchmark/e1_explain_plans.txt
    results/benchmark/e2_scalability.csv
    results/benchmark/scalability_curve.png
    docs/EVALUATION_RESULTS.md
"""
from __future__ import annotations

import argparse
import csv
import os
import shutil
import sqlite3
import statistics
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_DB = ROOT / "data" / "quant.db"
WORK_DB = ROOT / "data" / "bench_quant.db"       # gitignored, never the prod DB
OUT_DIR = ROOT / "results" / "benchmark"
DOC_PATH = ROOT / "docs" / "EVALUATION_RESULTS.md"

# (label, SQL, table whose index family is disabled for the "no-index" arm)
# The exact index name is discovered at runtime from sqlite_master, because
# docs/schema.sql and the shipped database use slightly different names
# (e.g. ix_bars_series_ts in the DDL vs ix_bars_asset_size_ts in the DB).
QUERIES = [
    ("Q1 inventory JOIN+GROUP BY",
     "SELECT a.symbol, b.bar_size, COUNT(*) AS n, MIN(b.ts), MAX(b.ts) "
     "FROM bars b JOIN assets a ON a.id=b.asset_id "
     "GROUP BY a.symbol, b.bar_size ORDER BY n DESC",
     "bars"),
    ("Q2 strategy leaderboard JOIN+GROUP BY",
     "SELECT r.strategy, COUNT(*) AS n, AVG(m.sharpe) AS avg_sharpe "
     "FROM backtest_runs r JOIN backtest_metrics m ON m.run_id=r.id "
     "WHERE m.sharpe IS NOT NULL GROUP BY r.strategy ORDER BY avg_sharpe DESC",
     "backtest_metrics"),
    ("Q3 features filtered range (indexed path)",
     "SELECT COUNT(*), AVG(value) FROM features "
     "WHERE feature_set_id=1 AND symbol='SPY' AND ts >= '2024-01-01'",
     "features"),
    ("Q4 window function: running peak",
     "SELECT symbol, ts, MAX(close) OVER (PARTITION BY symbol ORDER BY ts "
     "ROWS UNBOUNDED PRECEDING) AS peak "
     "FROM (SELECT a.symbol, b.ts, b.close FROM bars b "
     "JOIN assets a ON a.id=b.asset_id "
     "WHERE b.bar_size='1 day' AND a.symbol='AAPL') ORDER BY ts DESC LIMIT 50",
     "bars"),
]


def connect(path: Path) -> sqlite3.Connection:
    con = sqlite3.connect(str(path))
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=8000")
    return con


def timed(con: sqlite3.Connection, sql: str, repeats: int = 5) -> float:
    """Median wall time in ms; warm the cache once, then time `repeats` runs."""
    con.execute(sql).fetchall()
    samples = []
    for _ in range(repeats):
        t0 = time.perf_counter()
        con.execute(sql).fetchall()
        samples.append((time.perf_counter() - t0) * 1000.0)
    return round(statistics.median(samples), 3)


def explain(con: sqlite3.Connection, sql: str) -> str:
    rows = con.execute("EXPLAIN QUERY PLAN " + sql).fetchall()
    return "\n".join(" | ".join(str(c) for c in r) for r in rows)


def row_count(con: sqlite3.Connection, table: str) -> int:
    return con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def size_mb(path: Path) -> float:
    return round(path.stat().st_size / 1048576.0, 2)


# ---------------------------------------------------------------------------
# E1: index effectiveness
# ---------------------------------------------------------------------------
def table_index_ddls(con: sqlite3.Connection, table: str) -> list[tuple[str, str]]:
    """(index_name, original CREATE statement) for every explicit index on
    `table`. Read from the live database, never from docs/schema.sql."""
    rows = con.execute(
        "SELECT name, sql FROM sqlite_master "
        "WHERE type='index' AND tbl_name=? AND sql IS NOT NULL "
        "ORDER BY name", (table,)).fetchall()
    return [(r[0], r[1]) for r in rows]


def run_e1(con: sqlite3.Connection) -> tuple[list[dict], list[str]]:
    """Index A/B. IMPORTANT: SQLite caches prepared statements per connection.
    After a DROP INDEX, the SAME connection still reports the old EXPLAIN
    QUERY PLAN text even though execution is genuinely slower. We therefore
    take every EXPLAIN/timing sample on a FRESH connection to the same file,
    which forces a real re-prepare against the current schema."""
    records: list[dict] = []
    plans: list[str] = []
    for label, sql, table in QUERIES:
        ddls = table_index_ddls(con, table)
        idx_names = ", ".join(n for n, _ in ddls) or "(none)"

        def sample() -> tuple[str, float]:
            c = connect(WORK_DB)
            try:
                return explain(c, sql), timed(c, sql)
            finally:
                c.close()

        plan_with, t_with = sample()

        # Drop ALL explicit indexes on the target table. UNIQUE-constraint
        # autoindexes cannot be dropped and remain (documented honestly).
        for name, _ in ddls:
            con.execute(f"DROP INDEX IF EXISTS {name}")
        con.commit()
        remaining = con.execute(
            "SELECT COUNT(*) FROM sqlite_master WHERE type='index' "
            "AND tbl_name=? AND sql IS NOT NULL", (table,)).fetchone()[0]
        if remaining:
            raise RuntimeError(f"DROP INDEX failed for {table}: "
                               f"{remaining} index(es) still present")

        plan_without, t_without = sample()
        changed = "CHANGED" if plan_with != plan_without else "UNCHANGED"

        # Restore from the ORIGINAL DDL, then verify the plan returns.
        for _, ddl in ddls:
            con.execute(ddl)
        con.commit()
        plan_restored, _ = sample()
        assert plan_restored == plan_with, \
            f"index restoration changed the plan for {label}"

        plans.append(
            f"--- {label} ---\ntable: {table}\ndropped: {idx_names}\n"
            f"plan comparison: {changed}\n"
            f"NOTE: each arm sampled on a fresh connection to bypass SQLite's "
            f"prepared-statement cache.\n"
            f"[WITH indexes]\n{plan_with}\n"
            f"[WITHOUT indexes]\n{plan_without}\n"
            f"[RESTORED]\n{plan_restored}\n")

        speedup = round(t_without / t_with, 2) if t_with else 0.0
        records.append({
            "query": label, "table": table, "indexes_dropped": idx_names,
            "plan_changed": changed,
            "ms_with_index": t_with, "ms_without_index": t_without,
            "speedup_x": speedup,
        })
        print(f"  E1 {label}: {t_with} ms -> {t_without} ms "
              f"(x{speedup}, plan {changed})")
    return records, plans


# ---------------------------------------------------------------------------
# E2: scalability — synthetic feature rows
# ---------------------------------------------------------------------------
FEATURE_NAMES = [
    "ret_1", "ret_5", "ma_5", "ma_20", "rsi_14", "atr_14",
    "vol_20", "vol_chg", "bb_pct", "macd", "adx_14", "obv",
]


def grow_features(con: sqlite3.Connection, target: int, batch: int = 50_000) -> int:
    """Append structurally faithful synthetic rows until `features` has
    `target` rows. Uses deterministic arithmetic (no external RNG dependency)
    and a single transaction per batch for reproducible timing."""
    cur = row_count(con, "features")
    if cur >= target:
        return cur
    fs_id = con.execute("SELECT MIN(id) FROM feature_sets").fetchone()[0] or 1
    symbols = ["SPY", "QQQ", "AAPL", "MSFT", "NVDA", "AMD", "TSLA", "META"]
    # Spread synthetic timestamps over the same 2021-2026 window as the real
    # bars, so the range predicate in Q3 actually exercises the index instead
    # of trivially excluding every generated row.
    day0 = datetime(2021, 1, 1)
    dates = [(day0 + timedelta(days=d)).strftime("%Y-%m-%d 00:00:00.000000")
             for d in range(1801)]
    max_id = con.execute("SELECT MAX(id) FROM features").fetchone()[0] or 0
    n = 0
    while cur + n < target:
        take = min(batch, target - (cur + n))
        rows = []
        for i in range(take):
            k = max_id + n + i + 1
            rows.append((
                fs_id,
                symbols[k % len(symbols)],
                dates[(k // len(FEATURE_NAMES)) % len(dates)],
                FEATURE_NAMES[k % len(FEATURE_NAMES)],
                ((k % 1000) - 500) / 1000.0,
            ))
        con.executemany(
            "INSERT INTO features (feature_set_id, symbol, ts, feature, value) "
            "VALUES (?,?,?,?,?)", rows)
        con.commit()
        n += take
        print(f"    +{n:,} rows (total ~{cur + n:,})", flush=True)
    return row_count(con, "features")


def run_e2(con: sqlite3.Connection, targets: list[int]) -> list[dict]:
    records = []
    base = row_count(con, "features")
    for target in [base] + [t for t in targets if t > base]:
        if target > base:
            grow_features(con, target)
        actual = row_count(con, "features")
        con.execute("ANALYZE")
        entry = {"features_rows": actual, "db_size_mb": size_mb(WORK_DB)}
        for label, sql, _ in QUERIES:
            entry[label] = timed(con, sql, repeats=3)
        records.append(entry)
        print(f"  E2 rows={actual:,} size={entry['db_size_mb']} MB "
              f"Q3={entry[QUERIES[2][0]]} ms", flush=True)
    return records


def write_csv(path: Path, rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def plot_curve(rows: list[dict], path: Path) -> bool:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        return False
    xs = [r["features_rows"] for r in rows]
    series = [
        ("Q1 inventory JOIN+GROUP BY", "Q1 inventory JOIN+GROUP BY"),
        ("Q2 strategy leaderboard JOIN+GROUP BY", "Q2 strategy leaderboard JOIN+GROUP BY"),
        ("Q3 features filtered range (indexed path)", "Q3 features filtered range (indexed path)"),
        ("Q4 window function: running peak", "Q4 window function: running peak"),
    ]
    fig, ax = plt.subplots(figsize=(7.0, 3.2), dpi=150)
    markers = ["o", "s", "^", "D"]
    # Grayscale palette + distinct line styles so the figure reproduces cleanly
    # in the black-and-white printed report (no colour dependence).
    grays = ["#000000", "#666666", "#000000", "#999999"]
    linestyles = ["-", "-", "-", "--"]
    for (label, key), m, gc, ls in zip(series, markers, grays, linestyles):
        ax.plot(xs, [r[key] for r in rows], marker=m, linewidth=1.6,
                color=gc, linestyle=ls, markersize=5,
                markeredgecolor="#000000", markerfacecolor="none" if gc != "#000000" else "#000000",
                label=label.split(":")[0] if ":" in label else label)
    ax.set_xlabel("features rows")
    ax.set_ylabel("median query latency (ms)")
    ax.set_title("QuantLab query latency vs. features table size")
    ax.grid(alpha=0.3, linestyle="--")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return True


def write_report(e1: list[dict], e2: list[dict], plans: list[str]) -> None:
    lines = [
        "# Evaluation and Results — reproducibility log",
        "",
        "> Generated by `scripts/benchmark_queries.py`. All numbers below are",
        "> measured on a **copy** of the production database "
        "(`data/bench_quant.db`); `data/quant.db` is never modified.",
        "> Re-run: `python scripts/benchmark_queries.py`.",
        "",
        "## E1 — Index effectiveness (EXPLAIN QUERY PLAN + timing)",
        "",
        "Median of 5 runs after one warm-up, SQLite on the same machine.",
        "",
        "| Query | Target table | Plan changed | With indexes (ms) | Without indexes (ms) | Speed-up |",
        "|---|---|---|---:|---:|---:|",
    ]
    for r in e1:
        lines.append(f"| {r['query']} | `{r['table']}` | "
                     f"{r['plan_changed']} | "
                     f"{r['ms_with_index']} | {r['ms_without_index']} | "
                     f"×{r['speedup_x']} |")
    lines += [
        "",
        "Method: all explicit indexes on the query's target table are dropped "
        "using their **real names and original DDL from `sqlite_master`**, then "
        "restored; the EXPLAIN plan after restoration is asserted identical to "
        "the original. Each arm is sampled on a **fresh connection**, because "
        "SQLite caches prepared statements per connection and would otherwise "
        "report a stale EXPLAIN plan after a DDL change (a pitfall we hit and "
        "fixed — see *Challenges and Lessons Learned*). An `UNCHANGED` plan is "
        "reported honestly: SQLite can still satisfy a join through a "
        "UNIQUE-constraint autoindex, which cannot be dropped, or a small "
        "table may be cheaper to scan than to index. Only `CHANGED` rows "
        "support a speed-up claim.",
        "",
        "Full `EXPLAIN QUERY PLAN` output for both arms plus the restored arm: "
        "`results/benchmark/e1_explain_plans.txt`.",
        "",
        "## E2 — Scalability (features rows vs. latency)",
        "",
        "| features rows | DB size (MB) | Q1 (ms) | Q2 (ms) | Q3 (ms) | Q4 (ms) |",
        "|---:|---:|---:|---:|---:|---:|",
    ]
    for r in e2:
        lines.append(
            f"| {r['features_rows']:,} | {r['db_size_mb']} | "
            f"{r[QUERIES[0][0]]} | {r[QUERIES[1][0]]} | "
            f"{r[QUERIES[2][0]]} | {r[QUERIES[3][0]]} |")
    lines += [
        "",
        "Curve: `results/benchmark/scalability_curve.png`.",
        "",
        "## Notes for the report",
        "",
        "- Q1/Q2 touch small dimension tables, so their cost is dominated by",
        "  JOIN + GROUP BY and stays nearly flat as `features` grows.",
        "- Q3 is the indexed path on the largest table; its plan should show",
        "  `SEARCH ... USING INDEX ix_features_set_symbol_ts` rather than",
        "  `SCAN features`. This is the main scalability claim.",
        "- Q4 is a window function over a single symbol's daily bars; SQLite",
        "  materialises the subquery once and sorts, so it is insensitive to",
        "  `features` size but sensitive to the bars index.",
        "- Writes are best-effort: a DB failure is logged and never aborts a",
        "  backtest or order (`DB_ENABLED` in `db/repository.py`). WAL mode +",
        "  `busy_timeout=8000` allow the 10-second dashboard refresh to read",
        "  concurrently with snapshot writes.",
        "",
    ]
    DOC_PATH.write_text("\n".join(lines), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-rows", type=int, default=5_000_000)
    ap.add_argument("--targets", default="1000000,2000000,5000000")
    ap.add_argument("--skip-scale", action="store_true")
    ap.add_argument("--keep-db", action="store_true",
                    help="keep data/bench_quant.db after the run")
    args = ap.parse_args()

    if not SRC_DB.exists():
        sys.exit(f"Source database not found: {SRC_DB}")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SRC_DB, WORK_DB)
    print(f"working copy: {WORK_DB} ({size_mb(WORK_DB)} MB)")

    con = connect(WORK_DB)
    try:
        e1, plans = run_e1(con)
        write_csv(OUT_DIR / "e1_index_effect.csv", e1)
        (OUT_DIR / "e1_explain_plans.txt").write_text(
            "\n".join(plans), encoding="utf-8")

        if args.skip_scale:
            e2 = [{"features_rows": row_count(con, "features"),
                   "db_size_mb": size_mb(WORK_DB),
                   **{q[0]: timed(con, q[1], repeats=3) for q in QUERIES}}]
        else:
            targets = [int(t) for t in args.targets.split(",")
                       if int(t) <= args.max_rows]
            e2 = run_e2(con, targets)
        write_csv(OUT_DIR / "e2_scalability.csv", e2)
        plotted = plot_curve(e2, OUT_DIR / "scalability_curve.png")
        write_report(e1, e2, plans)
        print(f"curve plotted: {plotted}")
        print(f"wrote {DOC_PATH}")
    finally:
        con.close()
        if not args.keep_db:
            for suffix in ("", "-wal", "-shm"):
                p = Path(str(WORK_DB) + suffix)
                if p.exists():
                    p.unlink()
            print("removed working copy (production DB untouched)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
