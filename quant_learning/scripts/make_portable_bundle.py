#!/usr/bin/env python
"""Build portable ZIP bundles of the quant-learning project.

Two bundles are produced in the output directory (default: the parent of the
git repository root, so the archives never become untracked files inside it):

  * PUBLIC  - source + docs + course deliverables, NO database, NO secrets.
              Safe to share, publish, or hand to another AI coding tool.
  * PRIVATE - the same plus a WAL-checkpointed copy of data/quant.db, so the
              app runs offline on another machine. Contains real account,
              position and order snapshots. DO NOT PUBLISH OR SHARE BLINDLY.

The file list comes from `git ls-files`, so anything excluded by .gitignore
(keys, caches, logs, runtime state, large regenerable result files, the
database itself) can never leak into a bundle by accident.

Usage:
    python scripts/make_portable_bundle.py
    python scripts/make_portable_bundle.py --out D:/some/folder
"""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import subprocess
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PREFIX = "quant-learning"
PUBLIC_NAME = "quant-learning-portable-PUBLIC.zip"
PRIVATE_NAME = "quant-learning-portable-PRIVATE-DO-NOT-SHARE.zip"

SENSITIVE_NAMES = {"public.secret.yaml", ".env", ".caddy-token"}
SENSITIVE_SUFFIXES = {".key", ".pem", ".p12", ".pfx"}


def default_out() -> Path:
    """Write next to, never inside, the git repo (keeps bundles untracked)."""
    top = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], cwd=ROOT,
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    return Path(top).parent


def is_runtime_state(rel: Path) -> bool:
    """Paper-trading state holds account / position / order fields - never ship it."""
    return rel.name == "state.json" and rel.parts[:2] == ("results", "paper")


def tracked_files() -> list[Path]:
    raw = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True
    ).stdout
    out = []
    for chunk in raw.split(b"\0"):
        if not chunk:
            continue
        rel = Path(chunk.decode("utf-8"))
        if (ROOT / rel).is_file() and not is_runtime_state(rel):
            out.append(rel)
    return sorted(out, key=lambda p: p.as_posix())


def checkpoint_db(tmp: Path) -> Path:
    """Copy the DB aside and fold the WAL into it; never touch the original."""
    src = ROOT / "data" / "quant.db"
    wal = ROOT / "data" / "quant.db-wal"
    if not src.is_file():
        raise SystemExit("data/quant.db not found - cannot build the PRIVATE bundle")
    dst = tmp / "quant.db"
    shutil.copy2(src, dst)
    if wal.is_file() and wal.stat().st_size > 0:
        shutil.copy2(wal, tmp / "quant.db-wal")
        con = sqlite3.connect(str(dst))
        try:
            con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            con.close()
        for extra in ("quant.db-wal", "quant.db-shm"):
            p = tmp / extra
            if p.exists():
                p.unlink()
    return dst


def portable_readme(private: bool) -> str:
    kind = "PRIVATE (contains the database)" if private else "PUBLIC (source only)"
    db_line = (
        "- `data/quant.db` is included and has been WAL-checkpointed, so the "
        "application can run offline immediately.\n"
        if private
        else "- `data/quant.db` is NOT included. See "
        "`data/HOW-TO-GET-THE-DATABASE.md`.\n"
    )
    warning = (
        "> **WARNING - PRIVATE BUNDLE.** This archive contains real account, "
        "position and order snapshots from `data/quant.db`. Keep it on your own "
        "or a trusted machine. Do not publish it, do not attach it to a public "
        "repository, and do not send it to people you would not share that data "
        "with. Use the PUBLIC bundle for sharing.\n"
        if private
        else "> This archive contains no database and no credentials. It is safe "
        "to share, publish, or hand to Claude Code / another AI tool.\n"
    )
    return f"""# QuantLab - portable bundle ({kind})

{warning}
## What is inside

- Full application source (`quant_platform/`, top-level modules, `scripts/`)
- Course deliverables: `docs/QuantitativeTrading-report.pdf`, its HTML source,
  `docs/VIDEO_STORYBOARD.md`, 11 English UI screenshots, `docs/DATABASE_ENGINEERING.md`,
  `docs/EVALUATION_RESULTS.md`, `docs/schema.sql`, `results/benchmark/`
- `README.md` (section 11 has the English structure / dependencies / how-to-run),
  `requirements.txt`, `CLAUDE.md` for Claude Code, non-secret configs, `deploy/`
{db_line}
- Deliberately excluded: `.git/`, `__pycache__/`, `logs/`, `data_cache/`,
  regenerable `results/**` runtime files, all `results/paper/**/state.json`
  (paper-trading runtime state with account / position / order fields),
  `configs/public.secret.yaml`, `.env`, `*.key` / `*.pem`, and all `*.db`
  files except the one explicitly added above. The file list is taken from
  `git ls-files`, so ignored files cannot slip in.

## Quick start

1. Unzip. You will get a single `quant-learning/` folder.
2. Use Python 3.10+ (this project was developed with conda / miniconda).
   The path `E:/Programs/miniconda/envs/aicode/python.exe` in `CLAUDE.md`
   is specific to the original Windows machine - use your own interpreter.
3. Install and run:

```bash
python -m pip install -r requirements.txt
python -m quant_platform.cli web --host 127.0.0.1 --port 8772 --no-auth
# Desktop: http://127.0.0.1:8772/     Mobile: http://127.0.0.1:8772/m
```

4. If IBKR TWS / Gateway is not logged in, the dashboard stays on the
   "Connecting to market data" boot screen. This is expected; see
   `scripts/offline_demo_data.py` and `scripts/capture_screenshots.py`.

## For Claude Code / other AI tools

`CLAUDE.md` in the repository root is the project memory and is read
automatically. It documents the Chinese data contract, the English-only
deliverables, the read-only SQL guard, the benchmark pitfalls, and the
remaining human-only tasks. Read it before changing anything.

## Reproduce the evidence

```bash
python scripts/benchmark_queries.py     # E1 index A/B + E2 up to 5M feature rows
python scripts/capture_screenshots.py   # regenerate the English UI screenshots
python scripts/make_portable_bundle.py  # rebuild these two archives
```

## Deliverable status

The report PDF and the 7-minute English video storyboard are finished.
The live screencast, the English voice-over, the upload, and replacing the
two `[VIDEO_URL]` placeholders in `docs/QuantitativeTrading-report.html`
are still human tasks - see `docs/VIDEO_STORYBOARD.md` section 6.
"""


def db_howto() -> str:
    return """# Where is the database?

`data/quant.db` (about 75 MB, SQLite) is intentionally NOT in this PUBLIC
bundle. It is excluded by `.gitignore` because it is a binary file that can be
rebuilt, and because it holds account, position and order snapshots that
should not be distributed.

Choose one of these:

1. **Copy it from the original machine** - place `data/quant.db` (and, if
   present, `data/quant.db-wal`) into this `data/` folder. A PRIVATE bundle
   produced by `scripts/make_portable_bundle.py` already contains a clean,
   WAL-checkpointed copy.
2. **Rebuild it** - `python -m quant_platform.cli db-init` creates all 14
   tables and 29 indexes from the ORM; then `db-import` loads CSV /
   yfinance / IBKR cached data. `docs/schema.sql` is the complete DDL.
3. **Do not need it** - if you only want to read the code, the schema, the
   report, the screenshots or the benchmark results, no database is required.

Note: without a database the web UI will stay on the "Connecting to market
data" boot screen, and `scripts/offline_demo_data.py` also needs the real
database to build its offline payload. Get a database first if you want to
run or screenshot the UI.
"""


def build(private: bool, out_dir: Path, files: list[Path], db_copy: Path | None) -> Path:
    name = PRIVATE_NAME if private else PUBLIC_NAME
    path = out_dir / name
    if path.exists():
        path.unlink()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for rel in files:
            z.write(ROOT / rel, f"{PREFIX}/{rel.as_posix()}")
        if private:
            assert db_copy is not None
            z.write(db_copy, f"{PREFIX}/data/quant.db")
        else:
            z.writestr(f"{PREFIX}/data/HOW-TO-GET-THE-DATABASE.md", db_howto())
        z.writestr(f"{PREFIX}/PORTABLE_README.md", portable_readme(private))
    return path


def verify(path: Path, private: bool) -> tuple[int, int]:
    """Return (file count, compressed size); raise on any leak or corruption."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        bad = [
            n for n in names
            if Path(n).name in SENSITIVE_NAMES
            or Path(n).suffix.lower() in SENSITIVE_SUFFIXES
            or "__pycache__" in n
            or "/.git/" in n
        ]
        if bad:
            raise RuntimeError(f"sensitive / ignored files leaked into {path.name}: {bad}")
        if any(n.startswith(f"{PREFIX}/results/paper/") and n.endswith("state.json")
               for n in names):
            raise RuntimeError("paper-trading runtime state leaked into bundle")
        dbs = [n for n in names if n.endswith(".db")]
        if private and not any(n.endswith("data/quant.db") for n in dbs):
            raise RuntimeError("PRIVATE bundle is missing data/quant.db")
        if not private and dbs:
            raise RuntimeError(f"PUBLIC bundle must not contain a database: {dbs}")
        corrupt = z.testzip()
        if corrupt:
            raise RuntimeError(f"CRC failure in {path.name}: {corrupt}")
    return len(names), path.stat().st_size


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=None,
                    help="output directory (default: parent of the git repo root, "
                         "which keeps the archives outside the repository)")
    args = ap.parse_args()
    out_dir = (args.out or default_out()).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    files = tracked_files()
    if not files:
        raise SystemExit("git ls-files returned nothing - are you inside the repo?")
    print(f"tracked files: {len(files)}")

    with tempfile.TemporaryDirectory(prefix="qp-bundle-") as td:
        db_copy = checkpoint_db(Path(td))
        print(f"checkpointed DB: {db_copy.stat().st_size / 1024 / 1024:.1f} MB")
        for private in (False, True):
            path = build(private, out_dir, files, db_copy)
            count, size = verify(path, private)
            label = "PRIVATE" if private else "PUBLIC  "
            print(f"{label}  {path.name}: {count} files, "
                  f"{size / 1024 / 1024:.1f} MB, verified OK")


if __name__ == "__main__":
    main()
