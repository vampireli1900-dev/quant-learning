# Database Engineering Notes

> Track 1 · Database Application Development — companion document for the
> report section *Database Design*. All statements below are verifiable against
> `docs/schema.sql` and `data/quant.db`. Written in English so it can be reused
> verbatim in the final report.

---

## 1. Entity–relationship diagram

```mermaid
erDiagram
    ASSETS ||--o{ BARS : "asset_id"
    FEATURE_SETS ||--o{ FEATURES : "feature_set_id"
    EXPERIMENTS ||--o{ BACKTEST_RUNS : "experiment_id"
    BACKTEST_RUNS ||--o| BACKTEST_METRICS : "run_id"
    BACKTEST_RUNS ||--o{ EQUITY_POINTS : "run_id"
    BACKTEST_RUNS ||--o{ TRADES : "run_id"

    ASSETS {
        INTEGER id PK
        VARCHAR symbol UK "business key"
        VARCHAR name
        VARCHAR sec_type
        VARCHAR exchange
        VARCHAR currency
        DATETIME created_at
    }
    BARS {
        INTEGER id PK
        INTEGER asset_id FK
        VARCHAR bar_size
        DATETIME ts "UNIQUE(asset_id,bar_size,ts)"
        FLOAT open
        FLOAT high
        FLOAT low
        FLOAT close
        FLOAT volume
        VARCHAR source
        DATETIME ingested_at
    }
    INGEST_LOG {
        INTEGER id PK
        VARCHAR source
        VARCHAR symbol
        VARCHAR bar_size
        VARCHAR status
        INTEGER rows
        FLOAT duration_ms
        DATETIME started_at
        DATETIME finished_at
    }
    FEATURE_SETS {
        INTEGER id PK
        VARCHAR name UK
        JSON symbols
        JSON feature_names
        VARCHAR label
        INTEGER n_rows
        INTEGER n_features
        FLOAT train_ratio
    }
    FEATURES {
        INTEGER id PK
        INTEGER feature_set_id FK
        VARCHAR symbol "joined to ASSETS.symbol"
        DATETIME ts
        VARCHAR feature
        FLOAT value
    }
    EXPERIMENTS {
        INTEGER id PK
        VARCHAR name UK
        INTEGER n_symbols
        INTEGER n_strategies
        FLOAT initial_capital
        FLOAT commission_rate
        FLOAT slippage_rate
        JSON config_json
        JSON summary_json
    }
    BACKTEST_RUNS {
        INTEGER id PK
        INTEGER experiment_id FK
        VARCHAR strategy
        VARCHAR symbol
        JSON params_json "UNIQUE(experiment_id,strategy,symbol)"
    }
    BACKTEST_METRICS {
        INTEGER id PK
        INTEGER run_id FK
        FLOAT sharpe
        FLOAT dsr
        FLOAT psr
        FLOAT max_drawdown
        JSON metrics_json
    }
    EQUITY_POINTS {
        INTEGER id PK
        INTEGER run_id FK
        DATETIME ts
        FLOAT equity
    }
    TRADES {
        INTEGER id PK
        INTEGER run_id FK
        VARCHAR symbol
        VARCHAR strategy
        FLOAT ret
        DATETIME entry_ts
        DATETIME exit_ts
    }
    MODEL_REGISTRY {
        INTEGER id PK
        VARCHAR strategy
        VARCHAR symbol
        BOOLEAN selected
        FLOAT psr
        FLOAT dsr
    }
    ORDERS {
        INTEGER id PK
        DATETIME ts
        VARCHAR account
        VARCHAR symbol
        VARCHAR action
        FLOAT qty
        VARCHAR status
        JSON payload_json
    }
    POSITION_SNAPSHOTS {
        INTEGER id PK
        DATETIME ts
        VARCHAR account
        VARCHAR symbol
        FLOAT position
        FLOAT market_value
    }
    ACCOUNT_SNAPSHOTS {
        INTEGER id PK
        DATETIME ts
        VARCHAR account
        FLOAT net_liquidation
        FLOAT total_cash
        FLOAT unrealized_pnl
        FLOAT realized_pnl
    }
```

**Cardinality notes.** One asset has many bars; one experiment has many runs;
one run has exactly one metrics row, many equity points and many trades.
`assets.id → features.symbol` and `backtest_runs.id → trades.symbol/strategy`
are **business-key joins, not declared foreign keys** — the ER diagram above
marks only the six declared FK constraints. `INGEST_LOG`, `MODEL_REGISTRY`,
`ORDERS`, `POSITION_SNAPSHOTS` and `ACCOUNT_SNAPSHOTS` are independent
append-only fact tables (audit / live operations).

**Five logical layers** (used throughout the report and the UI "Database" page):

| Layer | Tables | Purpose |
|---|---|---|
| Market data | `assets`, `bars`, `ingest_log` | Raw OHLCV ingested from IBKR / yfinance, with per-call audit |
| Feature sets | `feature_sets`, `features` | Long-format ML training matrix |
| Experiments | `experiments`, `backtest_runs`, `backtest_metrics`, `equity_points`, `trades` | One backtest = (experiment, strategy, symbol) |
| Model registry | `model_registry` | Models that passed PSR/DSR significance gates |
| Live operations | `orders`, `position_snapshots`, `account_snapshots` | Paper/live orders and periodic account snapshots |

---

## 2. Schema design and integrity constraints

`docs/schema.sql` is the authoritative DDL, generated from the SQLAlchemy ORM
(`quant_platform/db/schema.py`) via `python -m quant_platform.cli db-dump`. It
is dialect-neutral and can rebuild the whole structure on an empty database.

| Mechanism | Count / detail |
|---|---|
| Tables | 14 |
| Primary keys | 14 (surrogate `INTEGER id` on every table) |
| Declared foreign keys | 6 (`bars`, `features`, `backtest_runs`, `backtest_metrics`, `equity_points`, `trades`), all `ON DELETE CASCADE` |
| UNIQUE constraints | 6 (4 named unique indexes + 2 table-level composite UNIQUE) |
| Explicit `CREATE INDEX` | 27 |
| Implicit indexes from UNIQUE | 2 (`sqlite_autoindex_bars_1`, `sqlite_autoindex_backtest_runs_1`) |
| **Total indexes** | **29** |

Notable constraints:

- `UNIQUE (asset_id, bar_size, ts)` on `bars` makes ingestion **idempotent** —
  re-running a data pull updates instead of duplicating.
- `UNIQUE (experiment_id, strategy, symbol)` on `backtest_runs` makes every
  experiment reproducible and prevents double-counted results.
- `UNIQUE (run_id)` on `backtest_metrics` enforces a strict 1:1 relationship.
- Foreign keys are **enforced at runtime**: `quant_platform/db/session.py`
  executes `PRAGMA foreign_keys=ON` on every new SQLite connection (SQLite
  defaults to OFF). It also sets `journal_mode=WAL`, `busy_timeout=8000` and
  `synchronous=NORMAL`, so readers never block on writers during the 10-second
  dashboard refresh.
- All writes go through the repository layer (`db/repository.py`) inside a
  single transaction, with NaN/Inf cleaning and dialect-specific upsert
  (`ON CONFLICT DO UPDATE` for SQLite/PostgreSQL, `ON DUPLICATE KEY` for MySQL).
- Writes are **best-effort / side-channel**: `DB_ENABLED` gates all persistence
  and a database failure is logged but never aborts a backtest or an order.
  This is an availability trade-off discussed in *Challenges and Lessons Learned*.

---

## 3. Normalization level

**Claim: the schema is in Third Normal Form (3NF), with three deliberate,
documented exceptions.**

3NF requires: (a) 1NF — atomic values, no repeating groups; (b) 2NF — no
partial dependency on a composite key; (c) 3NF — no transitive dependency of a
non-key attribute on the primary key.

- **1NF.** Every column is scalar and typed. The `*_json` columns store whole
  JSON documents as single values, not repeating groups inside a row.
- **2NF.** Every table uses a single-column surrogate PK, so partial
  dependencies cannot arise. Composite UNIQUE constraints are *alternate keys*
  used for idempotency, not primary keys.
- **3NF.** All descriptive attributes depend on the key of their own table:
  `assets.symbol/name/currency` → `assets.id`; `bars.OHLCV/ts/source` →
  `bars.id`; `experiments.config/summary` → `experiments.id`; order and snapshot
  attributes → their own row id.

### Documented exceptions

| # | Location | Why it is not strict 3NF | Justification |
|---|---|---|---|
| 1 | `trades.symbol`, `trades.strategy` repeat attributes reachable via `trades.run_id → backtest_runs` | Transitive dependency | **Immutable historical snapshot.** A trade must remain interpretable even if its parent run is re-parameterised or purged; the columns are also nullable for imported/manual trades that have no run. Denormalising here removes a JOIN from the hottest analytical query. |
| 2 | `backtest_metrics` keeps 22 typed columns **and** `metrics_json` | Redundant storage of the same measures | **Materialised audit copy.** The typed columns serve indexed SQL predicates (`WHERE dsr > 0.95`); the JSON blob is the untouched engine output used to prove reproducibility. Both are written atomically in one transaction, so no update anomaly can occur — rows are insert-only. |
| 3 | `features` is a long/EAV table `(feature_set_id, symbol, ts, feature) → value`; `feature_sets.symbols` and `feature_names` are JSON lists | Repeating-group-like shape | **Extensibility.** The feature space changes with every experiment (21 strategies × technical indicators × ML features). A wide table would require a DDL migration per new feature. The long format keeps the schema stable, at the cost of more rows — which is exactly what the scalability experiment measures. |

None of these exceptions introduce update anomalies, because all three tables
are **append-only** and are written once by a single repository method.

---

## 4. Indexing strategy

All indexes are declared in `docs/schema.sql`. Composite indexes follow the
**leftmost-prefix** rule and are ordered to match the actual `WHERE` + `ORDER BY`
of the application queries.

| Table | Index | Columns | Serves |
|---|---|---|---|
| `assets` | `ix_assets_symbol` (U) | `symbol` | symbol lookup / join |
| `bars` | autoindex (U) | `asset_id, bar_size, ts` | idempotent upsert + time-range scan |
| `bars` | `ix_bars_series_ts` | `asset_id, bar_size, ts` | covering index for series reads |
| `bars` | `ix_bars_ts` | `ts` | cross-asset time filters |

> **Naming note (verified against the shipped database).** The shipped
> `data/quant.db` was created by an earlier revision of the ORM and names the
> composite bars index `ix_bars_asset_size_ts`; the current ORM
> (`db/schema.py`) and the regenerated DDL (`docs/schema.sql`) call the same
> index `ix_bars_series_ts`. Only the *name* differs — the column list
> `(asset_id, bar_size, ts)` and all query plans are identical. A fresh
> `db-init` produces the current name. The benchmark script therefore reads
> index names and their original DDL from `sqlite_master` at runtime instead of
> hard-coding names from the DDL file. This discrepancy is also reported in
> *Challenges and Lessons Learned* as a schema-evolution lesson.
| `ingest_log` | `ix_ingest_log_symbol` | `symbol` | per-symbol ingest audit |
| `feature_sets` | `ix_feature_sets_name` (U) | `name` | training-set lookup |
| `features` | `ix_features_set_symbol_ts` | `feature_set_id, symbol, ts` | **primary scalability path** |
| `features` | `ix_features_set_name` | `feature_set_id, feature` | feature-pivot / GROUP BY |
| `features` | `ix_features_feature`, `_symbol`, `_ts` | single columns | ad-hoc filters |
| `experiments` | `ix_experiments_name` (U) | `name` | idempotent experiment |
| `backtest_runs` | autoindex (U) | `experiment_id, strategy, symbol` | 1-row-per-run guarantee |
| `backtest_runs` | `ix_backtest_runs_strategy`, `_symbol` | single columns | ranking GROUP BY |
| `backtest_metrics` | `ix_backtest_metrics_run_id` (U) | `run_id` | 1:1 join |
| `equity_points` | `ix_equity_run_ts` | `run_id, ts` | ordered equity curve |
| `trades` | `ix_trades_run_entry`, `ix_trades_symbol` | `run_id, entry_ts` / `symbol` | trade drill-down |
| `model_registry` | `ix_model_registry_strategy` | `strategy` | promoted-model filter |
| `orders` | `ix_orders_ts`, `_ts_symbol`, `_symbol`, `_round_id` | time / batch | order history |
| `position_snapshots` | `ix_pos_ts_account`, `_symbol`, `_ts` | time / account / symbol | position history |
| `account_snapshots` | `ix_account_snapshots_ts`, `_account` | time / account | equity curve |

Design trade-offs:

- **`features` carries five indexes** because it is the largest table
  (369,670 rows in the shipped database, up to 5,000,000 in the scalability
  experiment). Each additional index speeds a read class but slows bulk
  insertion — quantified by `scripts/benchmark_queries.py`.
- **Composite indexes are covering** for the most frequent access pattern:
  `ix_features_set_symbol_ts` satisfies `WHERE feature_set_id=? AND symbol=?`
  plus an `ORDER BY ts` without a sort.
- **WAL mode** plus `busy_timeout` gives concurrent read/write without a
  separate DBMS, while `foreign_keys=ON` keeps referential integrity.
- **No full-text or hash indexes** are needed: all predicates are equality or
  range on typed columns.

---

## 5. Sample queries

Nine queries are built into the product (`quant_platform/db/repository.py::
example_queries()`, exposed by `python -m quant_platform.cli db-query --list`
and by the "Database" page of the web UI). They cover JOIN, GROUP BY, CASE,
filtering and ordering. The four window-function queries below extend that set
for the report; **all were executed against `data/quant.db` and verified**.

> Data-contract note: strategy names and column labels returned by the backend
> are Chinese by design. The frontend `i18n.js` maps them to English at render
> time; the backend is never changed for presentation purposes. The queries
> below use `AS` aliases to produce English column headers directly.

### Q1 — JOIN + GROUP BY: data inventory (built-in example #1)

```sql
SELECT a.symbol AS Symbol, b.bar_size AS BarSize, COUNT(*) AS Bars,
       MIN(b.ts) AS FirstBar, MAX(b.ts) AS LastBar, b.source AS Source
FROM bars b JOIN assets a ON a.id = b.asset_id
GROUP BY a.symbol, b.bar_size, b.source
ORDER BY Bars DESC;
```

### Q2 — JOIN + GROUP BY: strategy leaderboard (built-in example #2)

```sql
SELECT r.strategy AS Strategy, COUNT(*) AS Symbols,
       ROUND(AVG(m.sharpe), 3) AS AvgSharpe,
       ROUND(AVG(m.annual_return), 4) AS AvgAnnualReturn,
       ROUND(AVG(m.max_drawdown), 4) AS AvgMaxDrawdown
FROM backtest_runs r JOIN backtest_metrics m ON m.run_id = r.id
WHERE m.sharpe IS NOT NULL
GROUP BY r.strategy
ORDER BY AvgSharpe DESC;
```

### Q3 — Window function: rolling 5-bar moving average

```sql
SELECT symbol AS Symbol, ts AS Date,
       ROUND(AVG(close) OVER (
         PARTITION BY symbol ORDER BY ts
         ROWS BETWEEN 4 PRECEDING AND CURRENT ROW), 2) AS MA5
FROM (SELECT a.symbol, b.ts, b.close
      FROM bars b JOIN assets a ON a.id = b.asset_id
      WHERE b.bar_size = '1 day' AND a.symbol = 'SPY')
ORDER BY ts DESC LIMIT 10;
-- verified: SPY 2026-10-21 -> 767.99
```

### Q4 — Window function: rank runs inside each strategy

```sql
SELECT strategy AS Strategy, symbol AS Symbol,
       ROUND(sharpe, 3) AS Sharpe,
       RANK() OVER (PARTITION BY strategy ORDER BY sharpe DESC) AS RankInStrategy
FROM (SELECT r.strategy, r.symbol, m.sharpe
      FROM backtest_runs r JOIN backtest_metrics m ON m.run_id = r.id
      WHERE m.sharpe IS NOT NULL)
ORDER BY strategy, RankInStrategy;
-- verified: ADX Trend Filter / QQQ -> rank 1 (Sharpe 0.702)
```

### Q5 — Window function: top-2 trades per symbol

```sql
SELECT symbol AS Symbol, ret AS TradeReturn, rn AS Rank
FROM (SELECT symbol, ret,
             ROW_NUMBER() OVER (PARTITION BY symbol ORDER BY ret DESC) AS rn
      FROM trades WHERE ret IS NOT NULL)
WHERE rn <= 2
ORDER BY symbol, rn;
```

### Q6 — Window function: running peak (drawdown basis)

```sql
SELECT symbol AS Symbol, ts AS Date,
       MAX(close) OVER (PARTITION BY symbol ORDER BY ts
                        ROWS UNBOUNDED PRECEDING) AS RunningPeak
FROM (SELECT a.symbol, b.ts, b.close
      FROM bars b JOIN assets a ON a.id = b.asset_id
      WHERE b.bar_size = '1 day' AND a.symbol = 'AAPL')
ORDER BY ts DESC LIMIT 10;
```

### Query execution path

```
CLI `db-query` / Web "SQL Console"
      -> repository.assert_readonly()   (only SELECT / WITH / EXPLAIN / PRAGMA)
      -> SQLAlchemy text() on the engine
      -> SQLite (or PostgreSQL/MySQL via QP_DATABASE_URL)
      -> {"columns": [...], "rows": [...], "rowcount": n, "elapsed_ms": t}
      -> JSON table in the UI (or stdout in the CLI)
```

The read-only guard rejects any statement not starting with SELECT / WITH /
EXPLAIN / PRAGMA, and the web layer can disable custom SQL entirely via
`configs/public.yaml: disable_sql_query`. This is both a security control and a
guarantee that the demonstration never mutates the graded dataset.

---

## 6. Reproducing the check

```bash
# Rebuild the structure on an empty database
python -m quant_platform.cli db-dump          # -> docs/schema.sql
python -m quant_platform.cli db-init          # idempotent create
python -m quant_platform.cli db-stats         # row counts per table
python -m quant_platform.cli db-query --list  # 9 built-in sample queries
python -m quant_platform.cli db-query --example 2
python -m quant_platform.cli db-query --sql "SELECT COUNT(*) FROM bars"

# Engineering experiments (see docs/EVALUATION_RESULTS.md)
python scripts/benchmark_queries.py --help
```
