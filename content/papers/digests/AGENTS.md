# 论文期刊分析

- 按全站术语约定写作。比较不同论文时先核对概念是否相同，保留作者的专名，沿用读者熟悉的学术写法。先说比较条件和差异，避免把英文句法和排名修饰词照搬到中文。
- 仅 `weekly-YYYY-MM-DD.json` 为公开分析真源（周报日期为周一），只使用本期公开论文及已发布摘要；生成与渲染分离，不以标题猜贡献。
- **确定性复用已发布摘要**：
  - `papers.digest_writer.sync_recent_digests_deterministic` 直接从 `content/papers/summaries/` 与 `conference-library.json` 中已发布的中文结构化要点确定性派生逐篇 `contributions`（`problem-contribution-v2` / `summary-reuse-v1`），按证据哈希复用并校验，**不发起逐篇重复模型调用**。
  - `official-abstracts.json` 仅在缺少结构化摘要时保存经核验的官方摘要原文及哈希，供校验与补全使用。
- **精编视图与周报趋势**：
  - `editorial-v2` 在已有逐篇 `contributions` 之上为周报补充 `lead`、精选 `trends`、`paradigms`。
  - 停止生成、回填与发布论文日报，历史每日分片已移除。每日入库和单篇论文要点继续保留。周报仅展示主题技术趋势、路线比较、局限与引用，不渲染逐篇列表。
  - 通过 `digest_writer.prepare_digest_packet` 导出缺失/过期期次的紧凑数据包，单次批量生成后经 `apply_digest_packet` 严格校验（`validate_analysis`、`validate_weekly_editorial`）写入。
- 原始响应、数据包与报告仅存 `build/reports/digests/`，不进入公共提交。
