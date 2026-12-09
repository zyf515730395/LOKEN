# 项目代理规则

## Agent 接手入口

- LOKEN 是静态知识站。「学习一个」发布论文索引、会议时间线与看板、日报、周报和模型范式。「身经百战」发布模型系列及技术精读。生产分支为 `main`。[GitHub 仓库](https://github.com/zyf515730395/LOKEN) · [线上站点](https://zyf515730395.github.io/LOKEN/)
- 按任务完整读取 `src/papers/AGENTS.md`、`src/milestones/AGENTS.md` 或 `content/papers/AGENTS.md`。期刊规则见 `content/papers/digests/AGENTS.md`，摘要与标注规则在 `src/papers/` 对应子目录。`ops/RUNBOOK.md` 提供主机上的启动命令、环境路径和故障恢复步骤。任务是否到期、持锁或发布，以当前 CLI、实际进程、回执和远端证据为准。
- 可在独立检出中并行做代码、只读诊断和离线验证。业务推理、主检出写入和发布串行交给 `automation-3` 或已有明确授权的接手者。接手前检查 `git status --short --branch`、业务进程、实际持锁者、暂停门和待发布事务。有在途所有者时保留其检查点，待其发布并释放锁后续跑。涉及接力时交接任务期次、当前阶段、证据路径和已核验的 SHA。

## 公开边界与协作约定

- 本仓仅公开学习一个与身经百战：论文、会议、模型精读与范式。文章、旅行、美股的源文件、工具、页面、索引及任务已迁出，不得重新生成或导入。
- 私有主题历史已于2026-11-17定向改写，一次性强推例外已结束，后续遵守普通推送规则。旧检出不得通过合并或推送重新引入清理前历史；需要的公开改动须迁移到新 main。主检出的本机备份、commit-map、验收及平台缓存未清除项见忽略的 build/reports/history-cleanup-20261117/result.md；原业务回执保留旧 SHA，通过映射对照，不伪造完成。GitHub 旧对象清除与分支历史改写分别验收。
- `automation-3` 仅负责 `daily`、`models`、`conferences` 与已授权的历史队列。迁出主题的任务和回执由私有侧独立维护。

- neat-freak 的收尾报告、清理预览和清理结果默认使用中文；代码、命令、路径及 Git commit message 保留英文。

## 目录与内容真源

- 主题导航改为可折叠的纵向二级导览；保留现有 logo、浅色/深色配色与旧页面正文、时间线、表格及交互。正文同级主题副标题暂时隐藏，源文案保留。公开主题仅学习一个与身经百战。
- `src/shared/periodicals.py` 负责基础期刊版式与页壳；`src/papers/digests.py` 与 `src/papers/web_export.py` 负责导出公开论文、已发布摘要及极简精编视图（`editorial-v2`）。日报采用单栏报纸流默认展示「1 条头条 + 今日看点 + 每主题 1–2 篇精选 + 单行快讯」，当日全部完整收录默认折叠在底部可检索归档中；周报默认展示「本周总览 + 每主题 1–2 条核心走向（附边界与可点引用）+ 新范式速览」，全部原始趋势默认折叠在底部按需展开。分析真源放 `content/papers/digests/`，按 daily/weekly 与期首日期命名；生成与渲染分离，新增分析必须覆盖本期全部可见论文，缺证据明确标注，不以标题猜贡献，不使用未公开候选。跨论文综合仅用于周报与全站头条提炼，事实与推断明确区分。
- 论文期刊每篇使用本地模型独立生成一句话“问题＋贡献”，按论文ID、证据哈希、提示词版本缓存，在主题表、日报和周报间复用；在此之上由 `Qwen4-35B-A3B` 零浪费复用逐篇缓存生成 `editorial-v2`（可用 `python -m papers.digest_writer --upgrade-editorial` 升级历史期次）。缺已发布摘要时可使用经现有采集器核验身份的官方摘要，保存来源与内容哈希，不能仅凭标题生成。
- 期刊采用上下布局：上方左侧为标题、右侧为月历选择器，下方左侧为独立滚动正文、右侧为目录；移动端按同一阅读顺序收纳。

- `content/papers/` 保存公开内容真源：`ledger/`（含 `state.json` 与 `shards/*.json` 按月分片账本）保存 arXiv/HF 游标、审核决定与隔离状态，`archive.json`（v2 结构化 JSON）保存公开 arXiv 归档，`summaries/` 保存按月分片的论文结构化要点（`SUMMARY_STORE_VERSION = 1`），`paper-annotations.json` 保存已验证标注，`conference-papers.json` 保存官方录用清单，`conference-library.json` 保存会议扩展文献、证据与标注，`digests/` 保存日报与周报分析真源；`content/milestones/readings/*.json` 保存模型精读公开快照。审核通过的非 arXiv HF 条目经现有 overlay 汇入页面。不再建立根目录 `data/`。
- `config/site.yaml` 管公开主题和筛选，`config/conferences.yaml` 管会议届次与官方来源，`config/milestone_models.yaml` 管模型目录，`config/paradigm*.yaml` 与 `content/papers/paradigm-observations.json` 支撑范式。模型精读使用本机 `PAPER_NOTES_ROOT` 所指的 Markdown 真源并同步到 `content/milestones/readings/`。
- `src/papers/` 与 `src/milestones/` 保存业务逻辑、CLI 与 `papers.web_export` 静态数据编译器，`src/shared/` 保存站点语义、搜索索引、回环推理客户端与发布边界。根目录不保留业务脚本。`web/` 存放 `Monochrome Geist` 静态站点构建器与前端源码（`web/build.mjs` + `web/src/`），编译产物输出至忽略的 `dist/` 并由 GitHub Actions 部署；不再向 `main` 提交 `docs/` 生成页面。
- `ops/` 保存忽略的本机 WSL 配置、模型服务配置（`model-runtime.json`）与运行说明。`build/paper-summaries/`、`build/conferences/`、`build/reports/`、`build/archive-cold/` 保存原文、模型响应、缓存、冷数据备份、回执与事务断点，远程新检出须向已有主检出核对这些状态。把临时计划和本地验收放到 `build/reports/` 并按本文件的测试规则清理。原文、Markdown、缓存、断点和 `.git.pre-reinit-backup/` 须保留。
- 已退役的历史回填、全量复核与离线批处理脚本（`hf_backfill`、`weekly_backfill`、`recheck`、`papers.batch`、`summaries.offline`、`summaries.publisher`）已从源码移除（需追溯时查阅 Git 历史）；`src/papers/retries.py`（`retry-v2` 休眠隔离）、`src/papers/curation.py`（`guided-review-v2`）与 `src/papers/conference_retry.py` 负责现役失败收敛；`src/papers/conferences.py` 负责配置驱动的会议时间线。
- 会议配置保留逐届官方来源和录用论文库，默认展示当前年及前两年；双年会只记录实际举办届次。
- 模型系列按官方主要发布节点组织，技术精读沿用本地 Markdown 真源及现有发布器；缺少披露的技术字段统一显示 `/`，不得猜测或用商业许可替代技术局限。

## 运行环境与只读检查

- 生产运行主机为 Windows，业务 Python 统一在主检出的 WSL `Ubuntu-24.04` 中使用既有 Python 3.12 venv，设置 `PYTHONPATH=src` 或使用已安装的项目包。离线开发可用 Python 3.12 环境执行 `python -m pip install -e .`，依赖见 `pyproject.toml`。本地发布用 Node.js 检查站点 JS。GitHub Actions 采集使用 `ubuntu-latest` 和 Python 3.12。
- 主机按 `src/papers/model_runtime.py`（及忽略的 `ops/model-runtime.json`）优先使用按需启动的原生 `miniforge3` + SGLang 服务 `sglang-paper.service`（`PaperReader-Qwen4-35B-A3B`，使用 `--ple-offload-embedding` 将约 20B FP8 PLE/Engram 表卸载至主机内存，需在 Windows `.wslconfig` 配置 `memory=48GB`），并保留 `vllm-paper.service`（`PaperReader-Qwen3.8`）作为兼容回退，仅绑定 `http://127.0.0.1:8000/v1`。用已安装 unit、loopback 健康检查和实时 GPU 空闲量确认就绪。公网采集沿用本机代理，模型请求直连 loopback。
- 共享推理调用必须从同一 WSL 环境发出。忽略的 `ops/inference-runtime.json` 将 `budget_directory`、`runtime_lock`、`daily_request_lock` 三个绝对 WSL 路径指向既有 `build/inference-budget/state.json` 所在目录和共享锁。配置或原状态缺失时停止推理，新检出不得自建空预算，本机路径与凭据留在本地。
- 论文和私有侧共用现有模型锁与推理时间账本。累计推理墙钟 7200 秒后停止领取，完成在途请求，再休息 600 秒。并发时间合并计时，重启保留预算。故障让行时保存缓存与事务，禁止删除锁或终止其他所有者的进程。
- 以下状态入口在主 WSL 检出根目录执行，使用已激活的项目 venv 和 `PYTHONPATH=src`。

```bash
git status --short --branch
python -m papers.scheduler status
python -m papers.routine_priority
python -m milestones.maintenance status
python -m papers.conference_intake retry-status
```

## 例行调度与发布

唯一启用的本地 Codex heartbeat 为 `automation-3`，唤醒时间为北京时间 08:00、10:00、12:00、16:00、18:00。实际唤醒以保存的自动化为准，业务到期以 `papers.scheduler` 为准。协调器按 `daily` → `models` → `conferences` 串行处理到期项，每任务每轮最多尝试一次。恢复后只补最近未完成一期。无到期任务且无可执行的已授权历史工作时静默退出。

| 任务 | 北京时间 | 工作入口与结果 |
| --- | --- | --- |
| 云端 arXiv/HF 采集 | 每天 08:00、12:00、16:00 | `.github/workflows/togos-daily.yml` 调用 `python -m papers.collector`，每个时段独立刷新。重叠去重、分片游标和 HTTP 429 退避随 `content/papers/arxiv-candidates.json` 保存，失败运行也可提交有效检查点。协调器另核验运行报告及远端祖先，保存在 `build/reports/collection-receipt.json` 及其绑定证据。 |
| 论文 `daily` | 每天 18:00 | 唯一入口 `bash ops/summary_runtime.sh daily`。先复核候选、尝试当期全部符合条件的 arXiv 摘要与标注、维护近期日报和周报，再构建并核验独立发布。论文锁、阶段和待推送事务见 `build/paper-summaries/`。 |
| 会议积压 | 工作日 `daily` 完成 arXiv 阶段后 | 复用同一入口，断点为 `build/paper-summaries/conference-backlog-state.json`。每片最多 120 分钟，下一期 18:00 arXiv 到期时也停止领取。完成当前论文后验证、发布检查点并释放锁。周末保留断点。 |
| 会议 `conferences` | 每周一 10:00 | 按 `papers.proceedings` → `papers.conference_dates` → `papers.conference_intake` 依次刷新官方录用列表、核验身份与出版日期、处理正文和标注。本轮最多尝试 20 篇正文，队列分类和退避见 `build/conferences/intake/`。 |
| 模型 `models` | 每月 1 日和 15 日 12:00 | `python -m milestones.maintenance status` 给出应核验的系列。逐个查官方发布节点和日期，从目录与本机 Markdown 真源更新受影响页面及搜索索引。逐系列回执见 `build/reports/model-maintenance/`，独立于会议积压。 |

- 各业务阶段验证后独立提交、普通推送并确认远端，再用 `papers.scheduler record` 记录期次和证据。`build/reports/task-coordinator.json` 是业务回执。`completed` 表示本轮范围全部完成，`partial` 需完整尝试当前合格范围并已发布可验证成果和保留缺口。基础设施失败记 `failed`，占用或时间片耗尽且合格工作仍未尝试记 `deferred`。失败项按现有退避重试，会议周检无需为清空积压重复抓取录用列表。
- 待推送与业务回执分别核对。`build/paper-summaries/pending-runtime-push.json` 由原事务恢复，只有本地 `HEAD` 与其 SHA 一致才补推。模型阶段另查 `build/reports/model-maintenance/pending-publication*.json`，会议阶段查看对应期次的回执和原日志。保留未知提交和失败证据，避免带入其他 agent 的改动。
- 从真源运行 `python -m papers build --out dist`（内部串行执行 `papers.web_export.export_web` 与 `node web/build.mjs --out dist`）编译并构建站点，模型使用 `python -m milestones publish --family <slug>` 同步精读快照。完整和增量构建均只接受公开范围；`runtime.py` 在提交前先将完整产物构建到忽略的 `build/web-verify/` 验收，只向 `main` 提交 `content/` 真源。发布前执行 `python -m shared.publication_scope --root dist`、`git diff --check` 和 `web/build.mjs` / `dist/assets/js/*.js` 的 `node --check`。
- `.github/workflows/deploy-pages.yml` 在 `main` 的 `content/**`（排除 `content/papers/ledger/**`）、`config/**`、`web/**`、发布导出代码或该部署工作流变更时触发，也支持手动运行。它从真源实时运行 `export-web` 与 `web/build.mjs` 编译至 `./dist`、复查公开边界和 JS 语法，并部署 `./dist` 到 GitHub Pages。仅更新候选账本 `content/papers/ledger/**` 或根规则的提交不触发 Pages 发布。[部署历史](https://github.com/zyf515730395/LOKEN/actions/workflows/deploy-pages.yml)

## 历史队列与恢复

- 例行任务先行。`python -m papers.routine_priority` 独立核验最近到期的 `completed` 或合格 `partial` 回执、最近采集时段的完整尝试及其证据哈希、暂停门和待发布事务。`due=[]` 或 `retry_at` 不能代替准入。
- LOKEN 2.0 已移除一次性历史回填、离线发布、全量复核与 `papers.batch` 旧脚本；2024–2026 历史周报、HF 历史审核与 Super Resolution 专项均已验收归档（`build/` 原文缓存、冷备份与历史验收报告全部保留，需要追溯源码时查看 Git 历史）。
- 历史周报仍允许对明确材料/输出失败保留 `skipped_papers` 与 `skipped_trend` 缺口；2026-09-28、2026-09-07、2026-06-08 三周共 7 篇已获准保留缺口，重开需另有用户授权。
- 日常 `papers.scheduler` 维护、待推送恢复（`build/paper-summaries/pending-runtime-push.json`）与共有 `7200s / 600s` 推理预算控制保持生效。

## 2026-12-07 交接快照

以下状态核对于北京时间 23 时。接手时用上文状态入口、实时回执和 Actions 重查。

| 范围 | 核对结果 |
| --- | --- |
| Pages | `6fd7cf1` 的 `Deploy LOKEN` 已成功。线上日报、周报、会议、模型和范式入口可访问，线上 12 月 7 日日报 JSON 与该提交产物一致。[部署运行](https://github.com/zyf515730395/LOKEN/actions/runs/47798134197) |
| 云端采集 | 08:00 和 12:00 留有失败及已发布的检查点。16:00 用现有 Actions 补跑通过，独立核验 `9d26fdb`，最新时段回执为 `completed`。[采集运行](https://github.com/zyf515730395/LOKEN/actions/runs/47786627823) |
| 论文 `daily` | 12 月 7 日为 `partial`，成果已发布至 `6fd7cf1`。本轮复核 319 篇，316 篇仍待处理，期刊贡献 425/425 就绪。当天会议积压片后回执仍有 448 项，续跑看实时队列和退避。 |
| 会议周检 | 12 月 7 日为 `partial`，已核验发布至 `f41b442`。36 届中有 2 个官方来源缺口，新增核验 6 个出版日期，36 项日期仍待核对。本轮正文 20/20 已尝试，1 项验证成功。 |
| 模型半月检 | 12 月 1 日为 `completed`。12 个系列均核验，GPT 新增 2 个发布节点，产物在 `2ca3704`。下期 12 月 15 日 12:00。 |
| 历史周报 | 已审计的 2024、2025、2026 年回填批次均为 `completed_with_gaps`，分别处理 53、53、42 周，各批次余量为 0。跨年周按各批次计。2022、2023 年在公开配置中排除。验收见 `build/reports/digests/historical-completion-audit-20261026.json`，后续周报由例行 `daily` 维护。 |
| HF 历史 | 2024–2025 原审已完成尝试。11 月 29 日验证格式修复关闭，190 个授权目标中重新复核 189 个（132 接纳、57 拒绝），其余 1 个已通过会议身份去重。`2410.11795` 保留实质待定。验收见 `build/reports/coordinator-20261129-1116/hf-repair-closeout.json`。 |
| Super Resolution | 11 月 30 日 HF、会议两阶段分别在 `7d3fa35`、`ccedf68` 核验发布，`build/reports/topic-history-priority.json` 已关闭。12 月 7 日复核的公开专题页和搜索记录中，待核实出版日期项为 0。 |
| 主机运行态 | `papers.scheduler status` 无到期项，`papers.routine_priority` 通过。查询时两个 systemd 服务均为已安装、按需运行的 inactive 状态，未见业务进程或在途推理锁。 |

## 修改前同步远程代码

- 每次开始修改项目文件前，必须先执行 `git pull --ff-only`，确认本地分支已同步远程最新代码。
- 用户已授权本项目常规 Git 操作：status、diff、fetch、pull --ff-only、创建/切换功能分支、按特性暂存与 commit、快进合并及普通 push，无需重复确认。权限不足时可申请工具权限后重试原常规命令。
- 修改前检查未提交改动，保留并排除与当前任务无关的文件。pull/fetch/push 失败时先自主检查权限、网络、代理、SSH、进程及远端状态，采用有超时的重试或已有 WSL 环境恢复；不能仅因首次失败就等待用户。真实冲突、无法无损整合的分叉或需破坏性操作时保留现场并说明。禁止强推、reset --hard、覆盖用户改动或擅自 stash；未确认同步成功前不修改业务文件。

## 新特性测试文件仅限本地

- 可以为新特性创建和运行本地测试，但所有为测试新特性而新增或修改的测试相关文件都必须仅保留在本地，特性完成后进行删除
- 不得暂存、提交、推送、上传这些文件，也不得将其包含在 Pull Request、补丁或任何其他发送到远程/云端的变更中。
- 测试相关文件包括但不限于：单元测试、集成测试、端到端测试、临时测试脚本、测试配置、fixture、mock、snapshot、golden file、测试数据及覆盖率产物。

## 按特性拆分本地提交

- 功能实现并验证完成后，应按相互独立的特性拆分为多笔本地 Git commit，避免把无关功能混入同一提交。
- 每笔 commit 只暂存该特性对应的源码、配置、文档或生成产物；提交前必须检查暂存区内容和 `git diff --cached --check`。

## README 保持固定

- 任何更改都不再修改 `README.md`。
