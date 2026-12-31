# AI 日报

- 用户指定的历史补编按原刊日期归档。优先复用原聊天已经写好的公开要闻、当时的热榜快照和时间，只提取可核实的新闻及链接。没有快照时依据当期原文逐条独立撰写简要导读，保留真实原文地址，`time: null`、`hot: []` 表示无历史热榜，不以实时榜或主观排序补位。原刊明确无重大要闻时保留 `daily_url`，`daily` 为空。与采集失败区分。
- 往期补编只处理已到期的日期。用户要求补齐已有期次时，逐期核对原刊并修订 `daily`，保留实际采集时间、原刊地址和热榜快照。不得冒用当日任务或把原始响应和私人对话提交到仓库。

- 新闻标题和摘要遵循全站学术术语约定，直接写 token、tokenizer、MoE、Rectified Flow 等常用原词或缩写。产品原名、引用及原刊链接保持原样。
- 每个北京时间自然日一份 `YYYY-MM-DD.json`。保留已发布期次供日历回看。与论文日报、周报的分析真源独立。
- `date` 为本期北京时间日期，`time` 为实际采集时分（24 小时制 `HH:MM`）。`daily_url` 为引用期次的 AI HOT 规范地址 `https://aihot.news/daily/YYYY-MM-DD`。当天尚未出刊时填实际可见日期，保留原日期，不能编造当天原文。
- `daily`、`hot` 均为数组，每项只含纯文本 `title`、`summary` 和 AI HOT 返回的 `url`。热点依原热度顺序选取。重合事件只写能核实的新增事实、实际影响或具体争议。查询时间只放在期次的 `time`。标题和摘要不写榜单收录或刷新时间、截稿后又有报道、仍在热榜等凑字说明，不用「最新进展为某时」代替事件。保留新闻本身的发生、生效、开放或截止时间。若校验提示有采集套话，用同一次资料改写对应条目，保留次序、证据和链接。只发布独立撰写的中文摘要，遵守 [AI HOT 公开使用规则](https://aihot.news/terms)。
- 要闻覆盖 AI HOT 头条、所有非快讯栏目和今日看点，不限篇数。用 `report.lead.title` 定位头条并置顶，其余按 `sections[].items` 原序，再补 `highlights` 独有条目。使用各条 `links.aihot` 去重，只有无单独来源时才用当期原文。排除 `flashes`、快讯栏目及已下架条目。不可因热榜已有同一事件而省略要闻。
- 单栏不可用时传空数组，日报不可用时 `daily_url` 填 `null`。两栏均失败时保留最近有效期次。不得写入接口原文、私人聊天、操作记录或未核实信息。
- 每日 09:00 仅由原 `ai-hot` 任务采集。WSL 中从项目根目录设置 `PYTHONPATH=src`，执行 `python -m papers.ai_daily status`。仅 `missing` 需要新查询。分别请求一次 `https://aihot.news/api/v1/dailies/latest` 和热榜。将 `{"issue": <上述公开摘要>, "report": <同一次日报响应中的 report 对象>}` 作为 UTF-8 JSON 输入 `python -m papers.ai_daily publish`。日报不可用时 `report` 与 `daily_url` 同为 `null`。入口先在内存中核对期次和要闻链接，缺漏、顺序错误或混入快讯时用同一份资料修正。只有 `issue` 用于聊天、断点及发布。断点保存在忽略的 `build/reports/ai-daily/YYYY-MM-DD.json`，推送确认后移除。当日已有结果时用 `python -m papers.ai_daily resume` 核验或续推，避免重复请求。
