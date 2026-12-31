# 论文要点模块规则

- 依照根目录术语约定，结合摘要、方法和作者用词选定名称，示例仅作参考。方法与操作分开表述，不能把同一缩写的不同展开式混用。对直译后语义含糊的内容，写清模型实际做了什么。
- 所有原始 HTML、外部证据缓存、批量工作包、状态和报告只能写入已忽略的 `build/paper-summaries/`（特别是 `external-cache/` 与 `unified-batches/`）。
- 公开要点真源通过 `papers.summaries.store.save_summaries` 写入 `content/papers/summaries/YYYY-MM.json`（`SUMMARY_STORE_VERSION = 1`）。不得修改论文筛选决定、历史元数据或手写生成静态页面。
- **外部证据优先与零本地显卡策略**：
  - arXiv 与带 `arxiv_id` 的会议论文优先通过 `papers.external_sources` 按瀑布流复用免费外部产物：**HF `/api/papers/{id}`**（`ai_summary`、`ai_keywords`、`githubRepo`、`organization`）→ **alphaXiv**（`/overview/{id}.md` 优先，其次 `/abs/{id}` AI Overview，必须校验标题/canonical 身份一致）→ **arXiv `/abs/{id}` 与 `/html/{id}`** 引言回退。
  - 日常要点生成不再启动本地显卡模型服务；由 `papers.unified_daily` 准备精简证据包，在单次批量响应中同时输出中文 `one_sentence`、`problem`、`contributions` 与白名单标注并严格校验落盘。
- 禁止在公共字段（`one_sentence`、`problem`、`contributions`）中输出 ASCII 双引号 `"`、反斜杠 `\` 或尖括号 `<` `>`；缺证据时明确标明或保留待补，不得仅凭标题捏造细节。
- `hf-<24 hex>` 非 arXiv 记录不写入 `content/papers/summaries/*.json`，仅保留在候选账本并通过 overlay 展示。
- 仅在显式需要本地正文兜底（如无外部摘要的纯会议 PDF）时使用 `acquisition.py`（固定 `https://arxiv.org/html/<id>` 与 `/pdf/<id>.pdf`，严格身份与版本校验）或 `conference_sources.py`。
- 所有临时测试和 mock 仅放 `build/`，验证后删除，不得提交。原文与已核验缓存保留。
