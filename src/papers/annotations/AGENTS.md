# 论文分类模块规则

- 本目录负责配置驱动的论文导航 `topics`、技术 `tags`、`paper`/`survey` 类型与有证据的 `institutions` 提取，不负责候选筛选决定或要点正文生成。
- 公开分类真源固定为 `content/papers/paper-annotations.json`（`CATALOG_VERSION = 2`），写入前必须通过 `annotation_from_value` 与 `filter_annotation_for_topics` 严格校验并原子替换。
- 标签名称、顺序、维度和判定说明只来自 `config/site.yaml`；代码不得硬编码可选标签。每个主题必须配置至少三个非空技术维度；除明确配置的 `subtopic` 检索子类外，任务类型、应用领域或对象类型不得作为细节标签；每篇论文只能选择当前归档主题维度并集中的标签，最多 5 个技术标签、每个维度最多 2 个。
- **Survey 规则**：`paper_type=survey` 时技术标签一律为空，允许保留有明确证据且未被排除的 `subtopic` 检索子类（不计入技术标签限额）。
- **单次融合与零 LLM 机构提取**：
  - 日常标注通过 `papers.unified_daily` 与中文要点在单次批量推理中一并完成并校验落盘，不再对每篇论文单独发送冗长的全量词表提示词。
  - `institutions` 优先从外部真源（OpenAlex `authorships.institutions`、HF `organization`）或 HTML 署名元数据确定性提取；无法核验时保留空列表（界面显示 `-`），严禁根据作者姓名猜测。
- 会议记录的标注保存在 `content/papers/conference-library.json` 的 `annotation` 字段中，沿用相同维度白名单与上限并保持已审核 `topics` 固定；会议 ID 不得写入 `paper-annotations.json`。
- 单篇失败与其余论文隔离；原始输入、响应与缓存只能写入已忽略的 `build/`。所有临时测试仅放 `build/`，验证后删除且不得提交。
