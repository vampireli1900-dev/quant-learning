# CLAUDE.md - QuantLab 项目记忆

> 本文件放在仓库根目录，Claude Code 打开项目时会自动读取。
> 团队工作语言：简体中文。**提交给老师的报告 PDF 与演示视频必须全英文。**
> 最后更新：2026-11-29

## 0. 这是什么

量化交易全栈系统 `quant-learning`，用于「数据库系统」课程大作业
**Track 1: Database Application Development**。评分 = 源码 30% / 视频 20% / 报告 50%。
业务代码已开发完成，当前阶段是课程交付物规范化与收尾，**达标即可，不做过度打磨**。
课程要求原文（唯一依据，逐字存档）：`docs/COURSE_REQUIREMENTS.md`。
小组 6 人，本科专业统一 Data Science，姓名格式 `Chenwei YU` 等，不改用中文实名。

## 1. 环境与启动

```bash
# 本机 Python（Windows）；换机器时改成自己的解释器，别用 PATH 里缺依赖的 python
PY="E:/Programs/miniconda/envs/aicode/python.exe"
"$PY" -m pip install -r requirements.txt

# 本地演示（无公网鉴权）
"$PY" -m quant_platform.cli web --host 127.0.0.1 --port 8772 --no-auth
#   桌面 http://127.0.0.1:8772/    移动 http://127.0.0.1:8772/m
#   公网部署用 --public，口令在 configs/public.secret.yaml（不随包分发、不提交）
```

## 2. 目录速览

| 路径 | 内容 |
|---|---|
| `quant_platform/` | 主体包：`db/`（session / repository / schema）、`web/`（FastAPI + 静态资源 + `/m`）、`data/`、`strategies/`、`backtest/`、`stats/`、`live/` |
| `docs/` | 课程交付物：报告 HTML/PDF、ER 与数据库工程文档、实测结果、分镜脚本、11 张英文截图、DDL、部署文档 |
| `scripts/` | 造数 / 压测 / 截图 / 离线演示数据 / 打包脚本 |
| `configs/` | 实验与公网配置（**除** `public.secret.yaml`） |
| `deploy/` | Tailscale + Caddy 部署脚本 |
| `results/benchmark/` | E1/E2 实测 CSV、EXPLAIN 文本、scalability 曲线 |
| `data/quant.db` | SQLite 生产库，**未被 git 跟踪**，含账户快照，不公开分发 |
| `README.md` | 第八节数据库系统 + 第十一节英文交付说明（structure / dependencies / how to run） |

## 3. 铁律（改动前先读）

1. **后端返回的列名 / 策略名 / 账户字段名一律中文，是数据契约，绝不为展示改后端。**
   需要英文时只在前端展示层映射、SQL `AS` 别名、报告与分镜脚本中处理。
2. 改 `quant_platform/web/static/` 下任何静态资源，**必须同步升 `index.html` 里的 `?v=` 版本号**，否则浏览器缓存不生效。
3. 数据库写入一律旁路：`DB_ENABLED` gate + best-effort 写入，**DB 故障只记日志，绝不阻断回测或下单**。
4. 不重写业务代码、不更换数据库、不引入新 DBMS；`QP_DATABASE_URL` 仅用于可选方言切换，课程交付固定 SQLite。
5. 报告与视频全英文；报告文件名固定 `QuantitativeTrading-report.pdf`（不带组号前缀）。
6. 报告里的视频链接保留 `[VIDEO_URL]` 占位，**不要编造链接、不要默认 Google Drive**。
7. 密钥 / 口令 / 会话配置绝不提交：`configs/public.secret.yaml`、`.env`、`*.key/pem`、`data/*.db`、`.caddy-token` 均已在 `.gitignore` 中。
8. **每完成一个可独立运行的阶段就 `git commit` + `push`，并说明改了什么。**
9. `results/paper/ops/state.json` 是运行时状态，历次阶段提交都刻意不暂存。

## 4. 数据库

- SQLite `data/quant.db`（约 75 MB）：**14 张表 / 29 个索引 = 27 explicit + 2 个 UNIQUE 自动索引**；`features` 369,670 行、`bars` 16,596 行。
- 完整 DDL：`docs/schema.sql`；ER 图、3NF 论证、索引策略、Q1-Q6 样例查询：`docs/DATABASE_ENGINEERING.md`。
- 3NF 的三个有意例外：`trades` 历史快照冗余、`backtest_metrics` 物化审计副本、`features` 长表 / EAV 扩展性取舍。
- `quant_platform/db/session.py` 每连接设置 `journal_mode=WAL`、`busy_timeout=8000`、`foreign_keys=ON`、`synchronous=NORMAL`。
- `quant_platform/db/repository.py` 的 `assert_readonly()` 是只读 SQL 守卫：仅允许 `SELECT / WITH / EXPLAIN / PRAGMA`。
- 无库 / 换机时：`db-init` 建表 → `db-import` 导入 CSV 缓存可重建；或从 PRIVATE 便携包取 `quant.db`。

## 5. 已完成的课程交付物

| 评分项 | 证据 |
|---|---|
| 源码 30% | 全部源码 + `docs/schema.sql` + `requirements.txt` + README 英文交付节 + `scripts/` 造数 / 压测 / 截图 + 在线 GitHub 仓库 |
| 视频 20% | `docs/VIDEO_STORYBOARD.md`（7:00 英文分镜 + 逐镜旁白 + 命令清单）；**真实录屏与英文旁白仍需真人完成** |
| 报告 50% | `docs/QuantitativeTrading-report.pdf`（15 页，全英文，9 个要求章节齐全）；源 `docs/QuantitativeTrading-report.html` |
| 实测 | `docs/EVALUATION_RESULTS.md`、`results/benchmark/`、`scripts/benchmark_queries.py` |
| 截图 | `docs/screenshots/`（11 张英文 UI + `manifest.json`） |

提交历史按阶段推进，用 `git log --oneline` 查看，不要硬编码 commit 号。

## 6. 实测与复现（踩过的坑，别重犯）

```bash
"$PY" scripts/benchmark_queries.py    # 在 data/bench_quant.db 副本上跑，绝不改生产库
"$PY" scripts/capture_screenshots.py  # Chrome CDP 重新生成英文截图
```

- E1 索引 A/B：`features` 范围查询带索引 5.662 ms vs 无索引 56.232 ms（**×9.93**）。Q1/Q2/Q4 的 `plan CHANGED` 但耗时几乎不变，如实记录，不要编造加速结论。
- E2 可扩展性：`features` 369,670 → 1M → 2M → 5M 行，Q3 5.5 → 407.5 ms 近似线性，见 `results/benchmark/scalability_curve.png`。
- **坑 1**：SQLite 同一 connection 在 `DROP INDEX` 后 `EXPLAIN` 仍返回旧计划（prepared-statement cache）。E1 每个 arm 必须用 **fresh connection** 采样。
- **坑 2**：`docs/schema.sql` 里 `ix_bars_series_ts` 与实库 `ix_bars_asset_size_ts` 命名漂移（列顺序相同）。压测脚本从 `sqlite_master` 动态读真实 DDL，不要硬编码索引名。
- **坑 3**：E2 合成数据时间戳要铺满 2021-2026，否则 Q3 的 `ts >= '2024-01-01'` 会把合成行全排除，曲线失真。

## 7. TWS / 离线演示

IBKR TWS 未登录时后台反复重连，前端 `boot()` 会卡在 "Connecting to market data..."。
`scripts/offline_demo_data.py` 从**真实 `quant.db`** 与项目自身指标 / 策略 / 回测模块生成与后端同形状的 payload；
`scripts/capture_screenshots.py` 通过 `Page.addScriptToEvaluateOnNewDocument` 拦截 `window.fetch` 注入，**不改业务代码、不伪造数据**。
截图脚本还会注入 `localStorage.qp_lang='en'` 并在展示层把中文策略名映射为英文。

## 8. 报告与视频收尾

```bash
# 报告 HTML → PDF（Chrome headless，无需额外依赖）
cd docs
"/c/Program Files/Google/Chrome/Application/chrome.exe" \
  --headless=new --disable-gpu --no-sandbox --no-first-run \
  --user-data-dir="../.chrome-pdf" --no-pdf-header-footer \
  --print-to-pdf="QuantitativeTrading-report.pdf" \
  "file:///D:/pycharm_file/2026_stork/quant_learning/docs/QuantitativeTrading-report.html"
# 换机器时把 chrome.exe 路径和 file:/// 绝对路径换成实际值
```

PDF 用 `pdfplumber` 校验：页数、CJK 字符数 = 0、图片嵌入、SVG 文本可提取。

**仍需真人 / 用户账号完成**：照 `docs/VIDEO_STORYBOARD.md` 录 5-8 分钟英文动态录屏 + 英文人声旁白，
上传到可达的文件共享服务，把 HTML 里两处 `[VIDEO_URL]` 换成真实链接并改掉第 9 节 placeholder 说明，
重新导出并校验 PDF，最后再 commit + push。

## 9. 便携包

`python scripts/make_portable_bundle.py` 生成两个 zip（内容取自 `git ls-files`，密钥与缓存进不来）：

- `quant-learning-portable-PUBLIC.zip`：纯源码 + 文档 + 交付物，**不含数据库**，可公开 / 发给别人 / 交给 Claude Code。
- `quant-learning-portable-PRIVATE-DO-NOT-SHARE.zip`：额外含 checkpoint 后的 `data/quant.db`，可离线直接运行，**含真实账户 / 持仓 / 委托快照，仅供本人或可信设备**。

## 10. 边界

- 未完成：真人录屏、上传、回填 `[VIDEO_URL]`、最终一次提交。
- 不要动 `results/paper/ops/state.json` 等运行时状态。
- 不要改 `docs/COURSE_REQUIREMENTS.md` 正文（逐字存档，末尾 `...technical excellenc` 是原样保留的截断）。
