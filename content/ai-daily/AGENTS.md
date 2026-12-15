# AI 日报

- 每个北京时间自然日一份 `YYYY-MM-DD.json`。保留已发布期次供日历回看。与论文日报、周报的分析真源独立。
- `date` 为本期北京时间日期，`time` 为实际采集时分（24 小时制 `HH:MM`）。`daily_url` 为引用期次的 AI HOT 规范地址 `https://aihot.news/daily/YYYY-MM-DD`。当天尚未出刊时填实际可见日期，保留原日期，不能编造当天原文。
- `daily`、`hot` 均为数组，每项只含纯文本 `title`、`summary` 和 AI HOT 返回的 `url`。日报首条作头条，热点依原热度顺序选取，重合事件写新进展。逐条保留来源，日报无单独链接时可引用本期原文。只发布独立撰写的中文摘要，遵守 [AI HOT 公开使用规则](https://aihot.news/terms)。
- 单栏不可用时传空数组，日报不可用时 `daily_url` 填 `null`。两栏均失败时保留最近有效期次。不得写入接口原文、私人聊天、操作记录或未核实信息。
- 每日 09:00 仅由原 `ai-hot` 任务采集。WSL 中从项目根目录设置 `PYTHONPATH=src`，执行 `python -m papers.ai_daily status`。仅 `missing` 需要新查询。将同一份摘要作为 UTF-8 JSON 输入 `python -m papers.ai_daily publish` 并用于聊天。断点保存在忽略的 `build/reports/ai-daily/YYYY-MM-DD.json`，推送确认后移除。当日已有结果时用 `python -m papers.ai_daily resume` 核验或续推，避免重复请求。
