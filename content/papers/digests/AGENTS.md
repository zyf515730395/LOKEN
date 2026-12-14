# 论文期刊分析

- `daily-YYYY-MM-DD.json`、`weekly-YYYY-MM-DD.json` 为公开分析真源（周报日期为周一），只使用本期公开论文及已发布摘要；生成与渲染分离，不以标题猜贡献。
- **确定性复用已发布摘要**：
  - `papers.digest_writer.sync_recent_digests_deterministic` 直接从 `content/papers/summaries/` 与 `conference-library.json` 中已发布的中文结构化要点确定性派生逐篇 `contributions`（`problem-contribution-v2` / `summary-reuse-v1`），按证据哈希复用并校验，**不发起逐篇重复模型调用**。
  - `official-abstracts.json` 仅在缺少结构化摘要时保存经核验的官方摘要原文及哈希，供校验与补全使用。
- **精编视图与周报趋势**：
  - `editorial-v2` 在已有逐篇 `contributions` 之上为日报补充 `hero`、`takeaways`、精选 `sections`、单行 `briefs`，为周报补充 `lead`、精选 `trends`、`paradigms`。
  - 日报仅纳入独立进入 arXiv/HF 公开归档的论文（排除仅存在于 `conf-*` 的条目），且仅展示逐篇表与精编流；周报仅展示主题技术趋势、路线比较、局限与引用，不渲染逐篇列表。
  - 通过 `digest_writer.prepare_digest_packet` 导出缺失/过期期次的紧凑数据包，单次批量生成后经 `apply_digest_packet` 严格校验（`validate_analysis`、`validate_daily_editorial`、`validate_weekly_editorial`）写入。
- 原始响应、数据包与报告仅存 `build/reports/digests/`，不进入公共提交。
