#!/usr/bin/env python
"""Build portable ZIP bundles of the quant-learning project.

Three bundles are produced in the output directory (default: the parent of the
git repository root, so the archives never become untracked files inside it):

  * PUBLIC  - source + docs + course deliverables, NO database, NO secrets.
              Safe to share, publish, or hand to another AI coding tool.
  * PRIVATE - the same plus a WAL-checkpointed copy of data/quant.db, so the
              app runs offline on another machine. Contains real account,
              position and order snapshots.
  * DEMO    - ALL data: quant.db + data_cache/ + the entire results/ tree
              (equity curves, pickles, experiment reports, orders, paper state),
              plus a one-click offline demo launcher that needs no IBKR TWS.
              This is the bundle to send to teammates who must demonstrate
              the data, the features, and take screenshots.

The base file list comes from `git ls-files`, so anything excluded by
.gitignore (keys, logs, caches) can never leak in by accident. The DEMO bundle
then explicitly adds the data directories back, minus credentials and logs.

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

MODES = ("public", "private", "demo")
NAMES = {
    "public": "quant-learning-portable-PUBLIC.zip",
    "private": "quant-learning-portable-PRIVATE-DO-NOT-SHARE.zip",
    "demo": "quant-learning-DEMO-ALL-DATA.zip",
}

SENSITIVE_NAMES = {"public.secret.yaml", ".env", ".caddy-token"}
SENSITIVE_SUFFIXES = {".key", ".pem", ".p12", ".pfx"}

START_BAT = """@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo ==========================================================
echo  QuantLab offline demo - full data, no IBKR TWS required
echo ==========================================================
where python >nul 2>nul
if errorlevel 1 (
  echo [ERROR] Python not found in PATH.
  echo Edit this file and replace "python" with your interpreter path,
  echo for example: E:\\Programs\\miniconda\\envs\\aicode\\python.exe
  pause
  exit /b 1
)
echo Starting. After "Offline demo ready" appears, open:
echo   Desktop: http://127.0.0.1:8772/
echo   Mobile : http://127.0.0.1:8772/m
echo Press Ctrl+C to stop.
echo.
python scripts\\serve_offline_demo.py --port 8772
pause
"""

START_SH = """#!/usr/bin/env bash
cd "$(dirname "$0")" || exit 1
echo "QuantLab offline demo - http://127.0.0.1:8772/  (mobile: /m)"
echo "Press Ctrl+C to stop."
python3 scripts/serve_offline_demo.py --port 8772
"""

DEMO_README = """# QuantLab 全数据演示包（发给组员做展示用）

> 这个包带**全部数据**：`data/quant.db`（约 75 MB，14 表 / 29 索引）、
> `data_cache/`（IBKR 行情缓存 CSV）、`results/` 全部实验结果（净值曲线、
> pkl、6 份实验报告、订单 CSV、模拟盘状态）、课程报告 PDF、视频分镜、
> 11 张全英文截图、实测证据。
>
> **隐私提示**：包内含真实账户净值 / 持仓 / 委托快照，只发给可信组员，
> 不要公开发布或上传到公开仓库。
> **未包含**：`configs/public.secret.yaml`（会话密钥 / 口令哈希）、
> `logs/`（访问审计日志）、`.git/`（在线仓库已有）。本包用本地 `--no-auth`
> 演示模式，不需要密钥文件；包内 `configs/public.yaml` 已自动改为
> `enabled: false`，与原仓库的公网部署配置区分开，启动日志不会出现
> 「未设置口令」的警告。

## 一、一键启动（不需要 IBKR TWS、不需要联网）

1. 准备 Python 3.10+，在解压出的 `quant-learning/` 目录执行：
   `python -m pip install -r requirements.txt`
2. Windows 双击 `START-DEMO.bat`；Mac / Linux 执行 `bash START-DEMO.sh`；
   任意平台也可直接 `python scripts/serve_offline_demo.py`
3. 等控制台打印 `Offline demo ready`，浏览器打开：
   - 桌面 <http://127.0.0.1:8772/>
   - 移动 <http://127.0.0.1:8772/m>
4. 局域网 / 手机 / 投影展示：
   `python scripts/serve_offline_demo.py --host 0.0.0.0 --port 8772`，
   然后用本机 IP 访问，手机走 `/m`

启动器把 5 个原本要等待 TWS 连接的接口（OHLC、signals、account、
account/board、watchlist）改为返回**由真实 `quant.db` 生成**的离线数据；
其余接口全部走原服务，包括 **SQL console 和所有 `/api/db/*`**，查的仍是
真实数据库。因此不用登录 TWS 也能看到数据和功能，可以直接现场操作、
截图、录屏。界面默认英文；若显示中文，在浏览器控制台执行
`localStorage.setItem('qp_lang','en')` 后刷新。

## 二、展示什么

| 目的 | 位置 / 操作 |
|---|---|
| 展示数据 | 桌面「数据库」页：14 表 5 层、行数、74.77 MB；SQL console 跑示例查询；`docs/DATABASE_ENGINEERING.md` 有 ER 图 / 3NF 论证 / 索引策略 |
| 展示功能 | 左侧 8 个视图（K 线+信号、策略排名、净值曲线、组合权重、账户持仓、风控 A/B、信号监控、数据库页）；移动 `/m` 底部 Tab；SQL console 只读守卫 |
| 展示截图 | `docs/screenshots/` 11 张全英文 PNG + `manifest.json`，可直接放进 PPT / 视频；`docs/VIDEO_STORYBOARD.md` 是 7 分钟英文分镜与逐镜旁白 |
| 展示实测 | `docs/EVALUATION_RESULTS.md`、`results/benchmark/`（E1 索引 A/B、E2 到 500 万行曲线）、`scripts/benchmark_queries.py` 可复跑 |
| 交付报告 | `docs/QuantitativeTrading-report.pdf`（15 页全英文）+ HTML 源 |

SQL console 里可直接粘贴（英文列名用 `AS` 别名，后端中文数据契约不变）：

```sql
SELECT a.symbol AS Symbol, b.bar_size AS BarSize, COUNT(*) AS Bars,
       MIN(b.ts) AS FirstBar, MAX(b.ts) AS LastBar
FROM bars b JOIN assets a ON a.id = b.asset_id
GROUP BY a.symbol, b.bar_size
ORDER BY Bars DESC;
```

## 三、数据都在哪

- `data/quant.db` — SQLite 主库（WAL 已 checkpoint，单文件可直接用）
- `data_cache/ibkr/` — 原始行情 CSV 缓存
- `results/main_compare/`、`walkforward_validation/`、`enhanced/` 等 —
  实验明细、净值曲线、回测报告、pkl
- `results/paper/` — 模拟盘订单与状态（含账户字段）
- `results/benchmark/` — 课程实测证据

## 四、注意事项

- 交给老师的报告与视频必须**全英文**；界面、截图、SQL 别名都已是英文。
- 后端列名 / 策略名保持中文是数据契约，不要为了展示去改后端。
- 报告里的视频链接仍是 `[VIDEO_URL]` 占位，录完上传后回填并重新导出 PDF。
- 重新打包：`python scripts/make_portable_bundle.py`（会同时重建三个包）。
- Claude Code 打开项目会自动读取根目录 `CLAUDE.md`。
"""


def default_out() -> Path:
    """Write next to, never inside, the git repo (keeps bundles untracked)."""
    top = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], cwd=ROOT,
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    return Path(top).parent


def is_runtime_state(rel: Path) -> bool:
    """Paper-trading state holds account fields - keep it out of PUBLIC/PRIVATE."""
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


def extra_data_files(tracked: list[Path]) -> list[Path]:
    """Every file under data_cache/ and results/ that git does not track."""
    seen = {p.as_posix() for p in tracked}
    out = []
    for sub in ("data_cache", "results"):
        base = ROOT / sub
        if not base.is_dir():
            continue
        for p in base.rglob("*"):
            if not p.is_file() or "__pycache__" in p.parts:
                continue
            rel = p.relative_to(ROOT)
            key = rel.as_posix()
            if key not in seen:
                out.append(rel)
                seen.add(key)
    return sorted(out, key=lambda p: p.as_posix())


def checkpoint_db(tmp: Path) -> Path:
    """Copy the DB aside and fold the WAL into it; never touch the original."""
    src = ROOT / "data" / "quant.db"
    wal = ROOT / "data" / "quant.db-wal"
    if not src.is_file():
        raise SystemExit("data/quant.db not found - cannot build data bundles")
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


def portable_readme(mode: str) -> str:
    if mode == "demo":
        return DEMO_README
    private = mode == "private"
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
        "or a trusted machine. If teammates must demonstrate the UI, prefer the "
        "DEMO bundle, which also includes a one-click offline launcher.\n"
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
  files except the one explicitly added above. The base list comes from
  `git ls-files`, so ignored files cannot slip in. The DEMO bundle is the one
  that deliberately adds the full data directories back.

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

4. Without IBKR TWS / Gateway the dashboard stays on the "Connecting to market
   data" boot screen. To run a full offline demo without TWS, use the DEMO
   bundle and its `START-DEMO.bat` / `scripts/serve_offline_demo.py`.

## For Claude Code / other AI tools

`CLAUDE.md` in the repository root is the project memory and is read
automatically. It documents the Chinese data contract, the English-only
deliverables, the read-only SQL guard, the benchmark pitfalls, and the
remaining human-only tasks. Read it before changing anything.

## Reproduce the evidence

```bash
python scripts/benchmark_queries.py     # E1 index A/B + E2 up to 5M feature rows
python scripts/capture_screenshots.py   # regenerate the English UI screenshots
python scripts/make_portable_bundle.py  # rebuild all three archives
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
   present, `data/quant.db-wal`) into this `data/` folder. A PRIVATE or DEMO
   bundle produced by `scripts/make_portable_bundle.py` already contains a
   clean, WAL-checkpointed copy.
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


def demo_public_yaml() -> str:
    """Local no-auth config for the DEMO bundle (credentials are not shipped)."""
    text = (ROOT / "configs" / "public.yaml").read_text(encoding="utf-8")
    if "  enabled: true" not in text:
        raise RuntimeError("cannot patch configs/public.yaml for the DEMO bundle")
    return (
        "# Patched by scripts/make_portable_bundle.py for the offline DEMO bundle.\n"
        "# Local no-auth mode: credentials are deliberately not shipped.\n"
        + text.replace("  enabled: true", "  enabled: false", 1)
    )


def build(mode: str, out_dir: Path, files: list[Path], db_copy: Path,
          extras: list[Path]) -> Path:
    path = out_dir / NAMES[mode]
    if path.exists():
        path.unlink()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for rel in files:
            arc = f"{PREFIX}/{rel.as_posix()}"
            if mode == "demo" and rel.as_posix() == "configs/public.yaml":
                z.writestr(arc, demo_public_yaml())
            else:
                z.write(ROOT / rel, arc)
        if mode in ("private", "demo"):
            z.write(db_copy, f"{PREFIX}/data/quant.db")
        if mode == "public":
            z.writestr(f"{PREFIX}/data/HOW-TO-GET-THE-DATABASE.md", db_howto())
        if mode == "demo":
            for rel in extras:
                z.write(ROOT / rel, f"{PREFIX}/{rel.as_posix()}")
            z.writestr(f"{PREFIX}/START-DEMO.bat", START_BAT)
            z.writestr(f"{PREFIX}/START-DEMO.sh", START_SH)
        z.writestr(f"{PREFIX}/PORTABLE_README.md", portable_readme(mode))
    return path


def verify(path: Path, mode: str) -> tuple[int, int]:
    """Return (file count, compressed size); raise on any leak or corruption."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        bad = [
            n for n in names
            if Path(n).name in SENSITIVE_NAMES
            or Path(n).suffix.lower() in SENSITIVE_SUFFIXES
            or "__pycache__" in n
            or "/.git/" in n
            or "/logs/" in n
        ]
        if bad:
            raise RuntimeError(f"sensitive / ignored files leaked into {path.name}: {bad}")
        dbs = [n for n in names if n.endswith(".db")]
        if mode in ("private", "demo") and not any(n.endswith("data/quant.db") for n in dbs):
            raise RuntimeError(f"{mode} bundle is missing data/quant.db")
        if mode == "public" and dbs:
            raise RuntimeError(f"PUBLIC bundle must not contain a database: {dbs}")
        if mode != "demo" and any(
            n.startswith(f"{PREFIX}/results/paper/") and n.endswith("state.json")
            for n in names
        ):
            raise RuntimeError("paper-trading runtime state leaked into bundle")
        if mode == "demo":
            for needed in ("START-DEMO.bat", "START-DEMO.sh",
                           "scripts/serve_offline_demo.py", "data/quant.db",
                           "PORTABLE_README.md"):
                if not any(n.endswith(needed) for n in names):
                    raise RuntimeError(f"DEMO bundle missing {needed}")
            if not any(n.startswith(f"{PREFIX}/data_cache/") for n in names):
                raise RuntimeError("DEMO bundle missing data_cache/")
            if not any(n.endswith(".pkl") for n in names):
                raise RuntimeError("DEMO bundle missing results pickles")
            cfg = z.read(f"{PREFIX}/configs/public.yaml").decode("utf-8")
            if "enabled: false" not in cfg or "enabled: true" in cfg:
                raise RuntimeError("DEMO public.yaml was not patched to no-auth mode")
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
    extras = extra_data_files(files)
    print(f"tracked files: {len(files)}   extra data files: {len(extras)}")

    with tempfile.TemporaryDirectory(prefix="qp-bundle-") as td:
        db_copy = checkpoint_db(Path(td))
        print(f"checkpointed DB: {db_copy.stat().st_size / 1024 / 1024:.1f} MB")
        for mode in MODES:
            path = build(mode, out_dir, files, db_copy, extras)
            count, size = verify(path, mode)
            print(f"{mode.upper():8s} {path.name}: {count} files, "
                  f"{size / 1024 / 1024:.1f} MB, verified OK")


if __name__ == "__main__":
    main()
