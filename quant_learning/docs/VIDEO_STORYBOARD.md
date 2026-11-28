# Video Demonstration Storyboard - QuantLab

> **Track 1: Database Application Development** - Database Systems course project
> Target runtime: **7:00** (brief allows 5-8 minutes) - Language: **English only**
> Companion deliverable to `QuantitativeTrading-report.pdf`
> Repository: `https://github.com/vampireli1900-dev/quant-learning` (branch `main`)

This document is the recording script. Every line the narrator speaks is written
out verbatim in the **Narration** blocks, so the presenter can read it directly
without re-reading the project or using another model. The companion report and
the recorded video are entirely in English; **no Chinese text may appear on
screen at any point**.

---

## 1. Coverage map (brief requirement to shot)

The course brief requires a 5-8 minute Track 1 screencast demonstrating *user
interface, query execution, data flow, and backend operations*. Each required
item is covered explicitly:

| Brief requirement | Shot(s) | What is shown | Report section |
|---|---|---|---|
| User interface | S1, S2 | 8 desktop views + mobile `/m` PWA | 4.1, 6.4 |
| Query execution | S3 | SQL console, JOIN + GROUP BY, window function, EXPLAIN QUERY PLAN | 5.4, 6.1 |
| Data flow | S4 | Ingestion to bars to features to backtest to registry to paper trading to API | 4.3 |
| Backend operations | S5, S6 | FastAPI endpoints, repository, benchmark script, schema and indexes | 4.2, 5.1-5.4, 6 |
| 5-8 min, English | S0-S7 | Timecodes sum to exactly 7:00; all on-screen text is English | - |
| Link included in report | S7, post-production | `[VIDEO_URL]` placeholder in report section 9 | 9 |

Timing budget:

| Shot | Timecode | Length | Topic |
|---|---|---:|---|
| S0 | 0:00-0:25 | 0:25 | Opening and project framing |
| S1 | 0:25-1:30 | 1:05 | User interface - desktop |
| S2 | 1:30-2:00 | 0:30 | User interface - mobile `/m` |
| S3 | 2:00-3:15 | 1:15 | Query execution |
| S4 | 3:15-4:10 | 0:55 | Data flow |
| S5 | 4:10-5:20 | 1:10 | Backend operations and evaluation |
| S6 | 5:20-6:10 | 0:50 | Database design |
| S7 | 6:10-7:00 | 0:50 | Wrap-up and deliverable links |
| | **Total** | **7:00** | |

---

## 2. Pre-flight checklist

1. **Interpreter.** Use the course environment, not the system `python`:
   `E:/Programs/miniconda/envs/aicode/python.exe`. Keep this as `$PY` below.
2. **Start the app.** Run the local demo command from section 3. Use `--no-auth`
   for a local recording; do not record the public secured deployment, a login
   form, a password field, cookies or tokens.
3. **Force English UI.** In the browser console set
   `localStorage.setItem('qp_lang', 'en')` and reload. The language detector
   otherwise follows `navigator.language`, which may be Chinese on the
   recording machine. Confirm the navigation labels are English before rolling.
4. **Live market data is optional.** If IBKR TWS / Gateway is not logged in,
   the dashboard stays on the "Connecting to market data" boot screen. For the
   recording either (a) start TWS, or (b) reuse the offline payload injector
   from `scripts/capture_screenshots.py`, which serves payloads generated from
   the real `data/quant.db` by `scripts/offline_demo_data.py`. **Never fabricate
   numbers** - every offline payload is derived from the shipped database and
   the project's own indicator, strategy and backtest modules.
5. **Screen-language rule (important).** The backend keeps Chinese column,
   strategy and account names as its data contract; they are translated to
   English only in the presentation layer, in SQL `AS` aliases, and in these
   documents. Therefore **do not show raw CLI output, raw API JSON bodies or
   backend error messages on screen** - they may contain Chinese. Show the
   rendered English UI, English SQL results, the report, `docs/DATABASE_ENGINEERING.md`,
   `docs/EVALUATION_RESULTS.md`, and the English benchmark console output.
   In the Network panel, show request URLs and HTTP status codes rather than
   response bodies.
6. **Capture settings.** 1920x1080, 30 fps, OBS / Zoom / Loom, microphone on,
   system audio off, notifications disabled, browser zoom 100%. Rehearse once
   end to end. Keep each shot within +/- 10 seconds of its timecode.
7. **B-roll fallback.** If a live step fails during recording, cut to the
   matching still in `docs/screenshots/` (listed per shot below). All eleven
   stills are already English and are committed to the repository.

---

## 3. Command cheatsheet (copy-paste, all verified against this repo)

```bash
# Use the course interpreter
PY="E:/Programs/miniconda/envs/aicode/python.exe"

# 1. Install dependencies (one time)
"$PY" -m pip install -r requirements.txt

# 2. Start the web application (local demo, no public auth)
"$PY" -m quant_platform.cli web --host 127.0.0.1 --port 8772 --no-auth
#   Desktop  http://127.0.0.1:8772/
#   Mobile   http://127.0.0.1:8772/m

# 3. Database inspection from the CLI (use sparingly on camera - see rule 5)
"$PY" -m quant_platform.cli db-stats
"$PY" -m quant_platform.cli db-query --list
"$PY" -m quant_platform.cli db-query --sql "SELECT COUNT(*) FROM features"
"$PY" -m quant_platform.cli db-ingests
"$PY" -m quant_platform.cli db-orders

# 4. Read-only API smoke test (show the URL/status on camera, not the body)
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8772/api/db/info
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8772/api/db/schema
curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8772/api/ohlc

# 5. Reproduce the evaluation evidence (English console output)
"$PY" scripts/benchmark_queries.py

# 6. Regenerate the eleven English UI screenshots
"$PY" scripts/capture_screenshots.py

# 7. Regenerate the report PDF after editing the HTML
cd docs
"/c/Program Files/Google/Chrome/Application/chrome.exe" \
  --headless=new --disable-gpu --no-sandbox --no-first-run \
  --user-data-dir="../.chrome-pdf" --no-pdf-header-footer \
  --print-to-pdf="QuantitativeTrading-report.pdf" \
  "file:///D:/pycharm_file/2026_stork/quant_learning/docs/QuantitativeTrading-report.html"
```

---

## 4. SQL snippets for shot S3

Paste these into the built-in SQL console. All column labels are English via
`AS` aliases; the underlying data contract is unchanged.

```sql
-- (a) Main demo: JOIN + GROUP BY, returns 9 rows in about 6 ms
SELECT a.symbol AS Symbol, b.bar_size AS BarSize, COUNT(*) AS Bars,
       MIN(b.ts) AS FirstBar, MAX(b.ts) AS LastBar, b.source AS Source
FROM bars b JOIN assets a ON a.id = b.asset_id
GROUP BY a.symbol, b.bar_size, b.source
ORDER BY Bars DESC;

-- (b) Window function: 5-bar moving average over a symbol partition
SELECT symbol AS Symbol, ts AS Date,
       ROUND(AVG(close) OVER (PARTITION BY symbol ORDER BY ts
         ROWS BETWEEN 4 PRECEDING AND CURRENT ROW), 2) AS MA5
FROM (SELECT a.symbol, b.ts, b.close FROM bars b
      JOIN assets a ON a.id = b.asset_id
      WHERE b.bar_size='1 day' AND a.symbol='SPY')
ORDER BY ts DESC LIMIT 10;

-- (c) EXPLAIN QUERY PLAN on the dominant indexed access path
EXPLAIN QUERY PLAN
SELECT COUNT(*), AVG(value) FROM features
WHERE feature_set_id=1 AND symbol='SPY' AND ts >= '2024-01-01';
```

Narrate the read-only guard rather than filming its rejection screen: the
console accepts only `SELECT`, `WITH`, `EXPLAIN` and `PRAGMA`, enforced by
`assert_readonly()` in `quant_platform/db/repository.py`. The guard's error
message is part of the Chinese data contract, so it must not be shown on camera.

---

## 5. Shot-by-shot storyboard

### S0 - Opening (0:00-0:25, 25 s)

**On screen.** Report cover (page 1 of `QuantitativeTrading-report.pdf`) for 8
seconds, then switch to the browser on `http://127.0.0.1:8772/` with the
terminal window visible in a corner showing the `web --no-auth` startup line.
Do not show the repository file tree yet.

**Narration (verbatim).**
> Hello, and welcome to QuantLab, a full-stack quantitative trading research
> platform built around a relational database. This is our Database Systems
> course project, Track 1: Database Application Development. We are a team of
> six undergraduate Data Science students. In this short demonstration we
> will walk through the user interface, execute live SQL queries, trace the
> data flow, and look at the backend operations and the measurements behind
> our database design.

**Fallback still.** Report cover, or `screenshots/01_dashboard_overview.png`.
**Maps to.** Opening; report sections 1 and 3.

---

### S1 - User interface, desktop (0:25-1:30, 65 s)

**On screen.** Navigate the left-hand menu in order: overview, strategy
ranking, equity curves, portfolio weights, account and positions, risk
controls, signal monitor, database. Pause ~6 s on the candlestick chart and
~8 s on the account view. Point at the KPI cards and the backtest metric grid.
Keep the mouse moving slowly; do not leave a static frame for more than 10 s.

**Narration (verbatim).**
> Let us start with the desktop dashboard. The application is running locally
> on port 8772, in English. The main view shows a candlestick chart with moving
> averages and buy and sell markers generated from our strategies, a volume
> panel, KPI cards, and a full grid of backtest metrics. The navigation gives
> eight views. Here is the strategy ranking, comparing twenty-one strategies
> across symbols by Sharpe ratio, annual return and maximum drawdown. Next,
> the equity-curve comparison and the portfolio weighting schemes. The account
> view reports net liquidation, cash, positions and their valuation, plus an
> equity history. The risk-control view compares two configurations, and the
> signal monitor shows the current watchlist. Everything you see is read from
> the SQLite database through the repository layer and the read-only REST API;
> nothing on this screen is a hard-coded figure.

**Fallback stills.** `01` through `07` in `docs/screenshots/`.
**Maps to.** User interface; report 4.1 architecture, 6.4 usability, Figures 2-3.

---

### S2 - User interface, mobile (1:30-2:00, 30 s)

**On screen.** Open a new tab at `http://127.0.0.1:8772/m`, or use device
emulation at 390x844. Show the bottom tab bar, tap "Account", scroll once.

**Narration (verbatim).**
> The same data is available on a separate mobile front end at slash m. It is
> not a shrunken desktop page: it has its own bottom-tab information
> architecture, card layout and a PWA manifest. Switching to the account tab
> shows the net-liquidation hero card, a four-cell cash breakdown and position
> cards. The desktop site redirects mobile user agents here automatically.

**Fallback stills.** `screenshots/10_mobile_overview.png`,
`screenshots/11_mobile_account.png`.
**Maps to.** User interface; report 4.1 and 6.4.

---

### S3 - Query execution (2:00-3:15, 75 s)

**On screen.** On the Database page, scroll to the SQL console. Paste snippet
4(a), click Run, hold on the result table ("9 rows returned in 6 ms"). Then
paste 4(b) and 4(c) and show the moving-average rows and the EXPLAIN plan lines.
Optionally open DevTools Network to show the `POST /api/db/query` request and
its 200 status (not the response body).

**Narration (verbatim).**
> Now the part that matters most for a database course: query execution.
> Opening the Database page shows the dialect, fourteen tables organised in
> five layers, the total row count and the database size, all generated by
> SQL. Below that is a built-in SQL console. I paste a JOIN with GROUP BY: it
> joins bars to assets, groups by symbol and bar size, and counts the bars per
> series, with English column aliases. Running it returns nine rows in about
> six milliseconds. Notice the aliases: the backend keeps Chinese column names
> as its data contract, and we translate them to English at the presentation
> layer with AS, never by changing the backend. I can also run a window
> function, a five-bar moving average over a partition, and an EXPLAIN QUERY
> PLAN on the features range query to see the search using the composite
> index. The console accepts only SELECT, WITH, EXPLAIN and PRAGMA statements,
> so the database is safe to expose.

**Fallback stills.** `screenshots/08_database_page.png`,
`screenshots/09_query_execution.png`.
**Maps to.** Query execution; report 5.4 sample queries, 6.1, Figures 4-5.

---

### S4 - Data flow (3:15-4:10, 55 s)

**On screen.** Show the data-flow diagram in report section 4.3 (or the
system architecture figure in section 4.1) and move a highlight down the chain
while speaking. Optionally flash the terminal running `db-ingests` and
`db-orders` for one second each - URL/status only, per rule 5. End on the
architecture diagram showing repository to FastAPI to dashboard.

**Narration (verbatim).**
> Let me trace the data flow. Market data arrives from Interactive Brokers,
> yfinance or CSV files. The data manager caches raw OHLCV bars and performs
> an idempotent upsert into assets and bars, keyed by a UNIQUE constraint on
> asset, bar size and timestamp, with an ingest log. Feature engineering
> writes a long-format training matrix into feature_sets and features.
> Twenty-one strategies then run through the backtest engine, producing
> experiments, runs, metrics, equity points and trades. A significance gate
> based on the Probabilistic and Deflated Sharpe Ratios promotes selected
> models into model_registry, and paper trading writes orders, position
> snapshots and account snapshots. Finally the repository exposes SQL views to
> FastAPI, which feeds this dashboard and the SQL console. Every write is
> best effort: a database failure is logged but never aborts a backtest or an
> order.

**Fallback still.** Architecture figure in the report, section 4.3.
**Maps to.** Data flow; report 4.3, 7.

---

### S5 - Backend operations and evaluation (4:10-5:20, 70 s)

**On screen.** Terminal: show `requirements.txt` briefly, the `web --no-auth`
startup line, then run `python scripts/benchmark_queries.py` and let the English
E1/E2 lines scroll. Open `results/benchmark/scalability_curve.png` and
`docs/EVALUATION_RESULTS.md`. Show the E1 table row "5.662 ms vs 56.232 ms,
x9.93" and the E2 table with 5,000,000 rows.

**Narration (verbatim).**
> For backend operations, here is the reproducibility evidence. The
> dependency manifest and the README explain how to rebuild the environment.
> Starting the FastAPI service with uvicorn exposes the read-only endpoints; the
> Network panel shows requests to the bootstrap, OHLC, database info and
> database query routes. Our benchmark script runs on a copy of the production
> database, never on the graded file. It performs an index A/B test: it drops
> every explicit index on a target table using the real names and DDL from
> sqlite_master, samples EXPLAIN QUERY PLAN and timing on a fresh connection,
> then restores the indexes and asserts the plan returns to the original. On
> the features range query the indexed path takes 5.7 milliseconds versus 56.2
> without indexes, almost a ten times difference. We also grew features from
> 370 thousand to five million rows and plotted the latency curve: the indexed
> query scales roughly linearly while the small dimension-table queries stay
> almost flat. The raw CSV files, explain plans and the curve are all in the
> repository.

**Fallback still.** `../results/benchmark/scalability_curve.png` (report Figure 6).
**Maps to.** Backend operations; report 6.1, 6.2, 6.3.

---

### S6 - Database design (5:20-6:10, 50 s)

**On screen.** Open `docs/schema.sql` and scroll the `CREATE TABLE` /
`CREATE INDEX` lines; then show the ER diagram in report section 5.1 and the
normalisation / indexing paragraphs in `docs/DATABASE_ENGINEERING.md`.

**Narration (verbatim).**
> The design behind those numbers is documented in the report and in our
> database engineering notes. Fourteen tables in five logical layers, six
> foreign keys, six UNIQUE constraints, and twenty-nine indexes: twenty-seven
> explicit ones plus two autoindexes created by UNIQUE constraints. The
> schema is in third normal form, with three deliberate, documented
> exceptions: historical snapshots in trades, a materialised audit copy in
> backtest_metrics, and the long-format features table, which trades strict
> normalisation for extensibility. Composite indexes follow the
> leftmost-prefix rule and match the real WHERE and ORDER BY clauses. The ER
> diagram, the full DDL, the normalisation argument and sample queries with
> JOIN, GROUP BY, CASE and window functions are all checked in.

**Fallback still.** ER diagram in report section 5.1.
**Maps to.** Database design; report 5.1-5.4.

---

### S7 - Wrap-up and deliverable links (6:10-7:00, 50 s)

**On screen.** Show the GitHub repository root, then section 9 of the report
("Links to Deliverables") with the `[VIDEO_URL]` placeholder visible. End on
the report cover or a plain "Thank you" slide.

**Narration (verbatim).**
> To wrap up: the source code, schema, benchmark scripts, raw measurements
> and eleven English UI screenshots are in the public GitHub repository, with
> a README that explains the structure, the dependencies and how to run
> everything. The PDF report covers all nine required sections, including
> group information and the contribution statement. Two lessons stood out
> during evaluation: SQLite can report a stale EXPLAIN plan after a DDL change
> on the same connection, and one composite index is named differently in the
> shipped database and the regenerated DDL, so our scripts discover index
> names at runtime. The recording follows this storyboard, and its link is
> placed in section nine as a placeholder until the upload is complete.
> Thank you for watching.

**Fallback still.** Report section 9 table.
**Maps to.** Links to Deliverables; report 7, 8, 9.

---

## 6. Post-recording checklist

1. Export the screencast as MP4 (H.264, 1080p, ~7 minutes) and play it once to
   confirm the narration is audible and no Chinese text is visible.
2. Upload it to a file-sharing service that is reachable for the graders, set
   the link to "anyone with the link can view", and verify the link in a
   private/incognito window. **Do not insert a fabricated or placeholder URL.**
3. Replace both `[VIDEO_URL]` occurrences in
   `docs/QuantitativeTrading-report.html` (cover block and section 9 table)
   with the real link. Also update the explanatory note in section 9 so it no
   longer says the link is a placeholder.
4. Regenerate `QuantitativeTrading-report.pdf` with command 7 in section 3,
   then re-verify: page count, no CJK characters in the extracted text, and
   embedded images intact.
5. Commit and push the final report, the storyboard and the video link.
6. Record the final link in `docs/NEW_CHAT_STARTER.md` if the project is
   handed over to another session.

---

## 7. Do / Don't

- **Do** keep every on-screen word in English, use the English UI state, and
  use SQL with English `AS` aliases.
- **Do** keep the mouse moving and hold on result tables long enough to read.
- **Do** rely on the committed screenshots as B-roll if a live step fails.
- **Don't** show raw CLI output, raw API JSON bodies, backend error messages,
  `configs/public.secret.yaml`, `.env`, cookies, tokens, passwords or any key
  material.
- **Don't** change the backend data contract, the shipped `data/quant.db`, or
  the business code for the recording. English is a presentation concern.
- **Don't** fabricate a working video URL; the report deliberately ships with
  `[VIDEO_URL]` until the real upload is complete.
