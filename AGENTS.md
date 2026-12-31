# 项目代理规则

## Agent 接手入口

- LOKEN 是静态知识站。「学习一个」发布论文索引、会议时间线与看板，`Daily Hot` 收录 AI 日报、行业动态和论文周报。Models 发布模型看板、系列谱系与技术对比。生产分支为 `main`。[GitHub 仓库](https://github.com/zyf515730395/LOKEN) · [线上站点](https://zyf515730395.github.io/LOKEN/)
- 按任务完整读取 `src/papers/AGENTS.md`、`src/milestones/AGENTS.md` 或 `content/papers/AGENTS.md`。期刊规则见 `content/papers/digests/AGENTS.md`，摘要与标注规则在 `src/papers/` 对应子目录。`ops/RUNBOOK.md` 提供主机上的启动命令、环境路径和故障恢复步骤。任务是否到期、持锁或发布，以当前 CLI、实际进程、回执和远端证据为准。
- 业务处理、主检出写入和发布串行交给「日更·LOKEN」或已有明确授权的接手者。接手前检查 `git status --short --branch`、待发布事务（`build/paper-summaries/pending-runtime-push.json`）与当前调度状态。

## 公开内容的学术术语

- 先判断原文在说什么，再决定具体写法。以上下文、论文和官方实现中可检索的名称为准，示例不限于下列词。模型名、方法名、算法组件和惯用缩写沿用原文大小写。已有自然中文的叙述用中文，不按英文词序硬译。需要解释时直接写清输入、操作或结果，不堆叠同义译名。
- 同一个词先分清角色。例如 prompt 可以是生成时的输入、指定前景的点或普通的界面提示。in the wild 用于非受控拍摄时不译成野外，涉及真实户外采集时保留地点。涉及能力或效果时说明评测条件和比较对象，不把原文的 SOTA 扩写成笼统的最先进。
- 新稿发布前按段通读，把生硬的短语重写成自然的技术表述。只有含义明确且能排除歧义的写法可以自动统一。遇到新词、同形异义或缩写冲突，回看原文后逐处判断，不推测术语或改变事实。
- 论文、模型、会议、周报和两份日报均用自然中文讲解。对学界习惯直接使用的术语保留论文中的英文或标准缩写，如 token、tokenizer、patch、Rectified Flow、Flow Matching、DiT、CFG、3DGS。中文与英文间留空格，避免同义中英重复。光流、蒸馏、微调等通用中文表达照常使用。
- 区分近似术语和一词多义，如 Rectified Flow 与 Flow Matching、光流匹配与生成模型的 Flow Matching、图像 patch 与软件补丁。编辑和构建共用 `src/shared/terminology.py` 的术语约定。只在确认语义的编辑文本中统一写法，保留来源标题、模型名、引文、链接、标签、公式与证据哈希。历史论文与周报在验证原始证据后再规范展示文字。

## 公开边界与协作约定

- 本仓仅公开学习一个与身经百战，涵盖论文、会议、期刊与模型研究。文章、旅行、美股的源文件、工具、页面、索引及任务已迁出，不得重新生成或导入。
- 私有主题历史已于2026-11-17定向改写，一次性强推例外已结束，后续遵守普通推送规则。旧检出不得通过合并或推送重新引入清理前历史；需要的公开改动须迁移到新 main。主检出的本机备份、commit-map 与验收记录见忽略的 `build/reports/history-cleanup-20261117/result.md`。
- 「日更·LOKEN」仅负责 `daily`、`models`、`conferences` 与日常维护。迁出主题的任务和回执由私有侧独立维护。
- 「AI HOT 日报与最热事件」用 `papers.ai_daily` 发布 AI 日报。「日报·影像&AIGC」用 `papers.industry` 发布行业动态。两者复用各自的原聊天结果，只允许写入本栏目当期文件。共用 `runtime.lock` 串行同步、构建、提交和推送。论文协调器、前端、构建与云端工作流不另行采集。
- neat-freak 的收尾报告、清理预览和清理结果默认使用中文；代码、命令、路径及 Git commit message 保留英文。

## 目录与内容真源

- 主题导航为可折叠的纵向二级导览；保留现有 logo、浅色/深色配色、时间线、表格及交互。公开主题仅学习一个与身经百战。
- 论文归档和会议论文列表的操作区统一右对齐。可用的 Code 链接放在「要点」左侧，展开、收起或暂无要点时保持同一列宽。
- `content/industry/YYYY-MM-DD.json` 按北京时间归档「全球影像与 AIGC 竞品日报」的公开摘要和逐条来源。分为「影像」和「AIGC」两栏，只刊登资讯。合并重复事件后，各栏按技术变化、产品影响和证据质量独立选取 Top 10，可信新增不足 10 条时按实刊登。保留历史供日历浏览，错误或撤回时更正相应期次，原始响应、工作信息与私人聊天不得入库。
- `content/ai-daily/YYYY-MM-DD.json` 按北京时间保存 LOKEN 编写的公开 AI 日报，保留各期供日历回看。要闻覆盖原刊头条、全部正文栏目和今日看点，按条目来源去重，排除快讯。热榜单独保留。只收录带来源的中文摘要，不公开接口原始响应、聊天记录或操作信息。各期链接至 AI HOT 实际引用日期的原文，来源未出当期时明示日期。撤回或更正时同步修订对应期次。
- `src/shared/periodicals.py` 负责基础期刊版式与页壳；`src/papers/digests.py` 与 `src/papers/web_export.py` 负责导出公开论文、已发布摘要及极简精编视图（`editorial-v2`）。论文日报已下线，停止生成和发布每日论文期刊，保留每日论文入库、逐篇摘要和按周分析。周报默认展示「本周总览 + 每主题 1–2 条核心走向 + 新范式速览」，全部原始趋势折叠在底部按需展开。分析真源放 `content/papers/digests/`，按 weekly 与周一日期命名；生成与渲染分离，不以标题猜贡献，不使用未公开候选。
- **LOKEN 2.5 零本地显卡、外部证据优先架构**：
  - 日常流程**不再启动本地显卡模型服务**。`src/papers/external_sources.py` 通过公开 HTTPS 接口优先复用现成结构化产物：**alphaXiv**（`/overview/{id}.md` 与 `/abs/{id}` AI Overview）、**Hugging Face**（`/api/daily_papers` 与 `/api/papers/{id}` 的 `ai_summary`、`ai_keywords`、`githubRepo`、`githubStars`、`upvotes`、`organization`）、**arXiv**（`/abs/{id}`、`/html/{id}` 回退）和 **OpenAlex**（批量查询机构）。
  - `src/papers/unified_daily.py` 将候选审核、中文要点转述与白名单技术标签合并为「准备工作包 → 单次批量 4 合 1 生成 → 原子校验应用并发布」；`src/papers/digest_writer.py` 的 `sync_recent_digests_deterministic` 直接从已发布的中文摘要确定性派生周报逐篇 `contributions`（`summary-reuse-v1`），零额外模型调用；仅在需要新生成周报 `editorial-v2` 或周报趋势时导出单个精简数据包单次完成。
- `content/papers/` 保存公开内容真源：`ledger/`（`state.json` + 月分片 `shards/*.json`）保存 arXiv/HF 游标与审核决定，`archive.json`（v2 结构化 JSON）保存公开 arXiv 归档，`summaries/` 保存月分片结构化要点（`SUMMARY_STORE_VERSION = 1`），`paper-annotations.json` 保存已验证标注，`conference-papers.json` 保存官方录用清单，`conference-library.json` 保存会议扩展文献、证据与标注，`digests/` 保存周报分析真源；`content/milestones/research/*.json` 保存已核实的系列分析，`content/milestones/trending/` 保存每日榜单，旧阅读快照只作核对。审核通过的非 arXiv HF 条目经现有 overlay 汇入页面。不再建立根目录 `data/`。
- `config/site.yaml` 管公开主题和筛选，`config/conferences.yaml` 管会议届次与官方来源，`config/milestone_models.yaml` 管模型目录。范式演进独立页已下线，保留 `config/paradigm*.yaml`、`content/papers/paradigm-observations.json` 和周报内的新范式速览。旧版精读材料从本机 `PAPER_NOTES_ROOT` 所指的 Markdown 同步到 `content/milestones/readings/` 留存。系列研究以 `content/milestones/research/` 为准，代际摘要仅在系列页展示。
- `src/papers/` 与 `src/milestones/` 保存业务逻辑、CLI 与 `papers.web_export` 静态数据编译器，`src/shared/` 保存站点语义、搜索索引与发布边界。`web/` 存放 `Monochrome Geist` 静态站点构建器与前端源码（`web/build.mjs` + `web/src/`），编译产物输出至忽略的 `dist/` 并由 GitHub Actions 部署；不再向 `main` 提交 `docs/` 生成页面。
- `ops/` 保存忽略的本机 WSL 配置与运行说明。`build/` 保存原文缓存、外部证据缓存、工作包、冷数据备份、回执与事务断点；临时计划与本地测试放 `build/reports/` 并按测试规则清理。`.git.pre-reinit-backup/` 须保留。
- `src/papers/retries.py`（`retry-v2` 休眠隔离）、`src/papers/curation.py`（`guided-review-v2`）与 `src/papers/conference_retry.py` 负责现役失败收敛；`src/papers/conferences.py` 负责配置驱动的会议时间线。
- 会议配置保留逐届官方来源和录用论文库，往届重点覆盖当年及前两年。Conferences 的 Dashboard 与各会议页共用 `config/conferences.yaml`，按举办地日期展示已公布的将来届次。下一届日期未定时单列，双年会不生成空缺届次。
- 侧栏顺序固定为 Daily Hot、Papers、Models、Conferences。Daily Hot 子项用「行业动态」「AI Daily」「论文周报」，页面、面包屑和搜索同步命名。Models 和 Conferences 首项均为 Dashboard，其余子项用英文，正文中文。模型看板与系列页共用发布日和版本数据，不再发布单独的精读页面。
- 模型目录和证据由 src/milestones/AGENTS.md 约束。现有两轮 HF 采集同步检查生成模型并留候选，晚间 daily 在共享锁内独立验证、发布每日一份 Trending 并检查系列新版本。缺失不得当作空榜，未核实的版本不得写进正式谱系。

## 运行环境与只读检查

- 生产运行主机为 Windows，业务 Python 统一在主检出的 WSL `Ubuntu-24.04` 中使用既有 Python 3.12 venv（设置 `PYTHONPATH=src`）。离线开发可用 Python 3.12 环境执行 `python -m pip install -e .`，依赖见 `pyproject.toml`。本地发布用 Node.js 检查站点 JS。GitHub Actions 采集与部署使用 `ubuntu-latest` 和 Python 3.12。
- 公网采集与外部 API 请求沿用本机代理。以下单组状态入口在仓库根目录执行：

```bash
git status --short --branch
python -m papers status
python -m papers.scheduler status
python -m milestones.maintenance status
python -m papers.conference_intake retry-status
```

## 例行调度与发布

「日更·LOKEN」的唤醒时间为北京时间 10:15、13:15、18:15、20:00。上午接续缺口和周一会议，午后处理到期模型，18:15 优先处理当日论文与周报，20:00 核验发布并按冷却时间补未完成项。云端采集在途时等待其结束再同步，避免并发写入 main。实际唤醒以保存的自动化为准，论文业务到期以 `papers.scheduler` 为准。协调器按 `daily` → `models` → `conferences` 串行处理到期项，每任务每轮最多尝试一次，无到期任务时静默退出。

| 任务 | 北京时间 | 工作入口与结果 |
| --- | --- | --- |
| AI 日报 | 每天 09:00 | 原 `ai-hot` heartbeat 先执行 `python -m papers.ai_daily status`。没有当天结果时用 aihot 技能各取一次日报和热榜，整理同一份摘要用于原聊天和页面。将摘要与原刊 `report` 一并通过 UTF-8 标准输入交给 `python -m papers.ai_daily publish`。失败时 `resume` 复用已保存的结果。详情见 `content/ai-daily/AGENTS.md`。 |
| 行业动态 | 每天 09:00 | 原「日报·影像&AIGC」heartbeat 先执行 `python -m papers.industry status`。无当期结果时按原范围检索近 24 小时，聊天和页面复用同一份「影像」「AIGC」双栏 Top 10，逐条核对来源与数量。UTF-8 JSON 交给 `python -m papers.industry publish`，续推用 `resume`。见 `content/industry/AGENTS.md`。 |
| 云端 arXiv/HF 采集 | 每天 13:30、16:00 | `.github/workflows/togos-daily.yml` 调用 `python -m papers.collector`，每个时段独立刷新，同时保存当日已校验的模型榜单候选。重叠去重、分片游标和 HTTP 429 退避随 `content/papers/ledger/` 保存，并提取 HF `ai_summary`、`ai_keywords`、`githubRepo`、`upvotes`、`organization`。 |
| 论文 `daily` | 每天 18:00 | 唯一入口 `bash ops/summary_runtime.sh daily`（默认零本地显卡模式）：先单独处理模型日榜与发布线索，再确定性同步近期周报贡献并自动发布已更新摘要，再调用 `unified_daily.prepare_batches` 复用 alphaXiv/HF/arXiv/OpenAlex 生成精简工作包；Agent 单次批量输出 JSON 后由 `bash ops/summary_runtime.sh daily --apply <json> [--editorial <json>]` 原子校验、构建验收、提交并推送。 |
| 会议 `conferences` | 每周一 10:00 | 按 `papers.proceedings` → `papers.conference_dates` → `papers.conference_intake` 刷新官方录用列表、核验身份与出版日期、准备正文与标注（含 `arxiv_id` 的会议论文优先复用 alphaXiv/HF 外部证据）。 |
| 模型 `models` | 每月 1 日和 15 日 12:00 | `python -m milestones.maintenance status` 给出应核验的系列。逐个查官方发布节点和日期，从目录与研究真源更新受影响页面及搜索索引。逐系列回执见 `build/reports/model-maintenance/`。 |

- 各业务阶段验证后独立提交、普通推送并确认远端，再用 `papers.scheduler record` 记录期次和证据（`build/reports/task-coordinator.json`）。`completed` 表示本轮范围全部完成，`partial` 需完整尝试当前合格范围并发布可验证成果；基础设施失败记 `failed`，被占用或未完待续记 `deferred`。
- 待推送事务 `build/paper-summaries/pending-runtime-push.json` 由原事务恢复，只有本地 `HEAD` 与其 SHA 一致才补推。
- 从真源运行 `python -m papers build --out dist` 编译静态站点，模型研究真源修改后与目录一起构建，旧笔记只作核验材料。`runtime.py` 在提交前先构建至忽略的 `build/web-verify/` 验收，只向 `main` 提交 `content/` 真源。发布前执行 `python -m shared.publication_scope --root dist`、`git diff --check` 和 `web/build.mjs` / `dist/assets/js/*.js` 的 `node --check`。
- `.github/workflows/deploy-pages.yml` 在 `main` 的 `content/**`（排除 `content/papers/ledger/**` 和 `content/milestones/inbox/**`）、`config/**`、`web/**`、发布导出代码或该工作流变更时触发，实时编译 `./dist` 并部署至 GitHub Pages。[部署历史](https://github.com/zyf515730395/LOKEN/actions/workflows/deploy-pages.yml)

## 修改前同步远程代码

- 每次开始修改项目文件前，必须先执行 `git pull --ff-only`，确认本地分支已同步远程最新代码。
- 用户已授权本项目常规 Git 操作：status、diff、fetch、pull --ff-only、创建/切换功能分支、按特性暂存与 commit、快进合并及普通 push，无需重复确认。权限不足时可申请工具权限后重试原常规命令。
- 修改前检查未提交改动，保留并排除与当前任务无关的文件。pull/fetch/push 失败时先自主检查权限、网络、代理、SSH、进程及远端状态并有限重试。禁止强推、reset --hard、覆盖用户改动或擅自 stash；未确认同步成功前不修改业务文件。

## 新特性测试文件仅限本地

- 可以为新特性创建和运行本地测试，但所有为测试新特性而新增或修改的测试相关文件都必须仅保留在本地，特性完成后进行删除。
- 不得暂存、提交、推送、上传这些文件，也不得将其包含在 Pull Request、补丁或任何其他发送到远程/云端的变更中。
- 测试相关文件包括但不限于：单元测试、集成测试、端到端测试、临时测试脚本、测试配置、fixture、mock、snapshot、golden file、测试数据及覆盖率产物。

## 按特性拆分本地提交

- 功能实现并验证完成后，应按相互独立的特性拆分为多笔本地 Git commit，避免把无关功能混入同一提交。
- 每笔 commit 只暂存该特性对应的源码、配置、文档或生成产物；提交前必须检查暂存区内容和 `git diff --cached --check`。

## README 保持固定

- 任何更改都不再修改 `README.md`。

## Models 日更复核

- 现有云端采集对十个生成任务按 HF trendingScore 拉取榜单，候选目录不触发部署。晚间 daily 按北京时间当期只发布一份合格快照，缺失时当日可直采。榜单独立提交，沿用发布锁与待推送事务，失败不覆盖历史。
- 每次 daily 查看输出的 `models` 与 `build/reports/model-daily/publication-<期次>.json`。review 是官方来源中新出现的条目，按系列核实日期、版本、技术证据，确认后同步目录与研究页，独立验收发布。首次观察建立基线，未披露的细节留空。feed_errors 或 ranking=deferred 须在复核时重试，勿把榜单缺失写成当期成功。次日不可倒填昨日排行。
- 20:00 复核时若缺榜且仍在当日，重跑已有 daily 准备入口。若仅发现源缺项，用 python -m milestones.watch 重查，读失败项并按官网核对。半月模型任务仍需逐系列深度验证，两类回执独立。
