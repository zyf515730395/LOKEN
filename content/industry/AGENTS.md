# 行业动态

- `YYYY-MM-DD.json` 按北京时间保存「全球影像与 AIGC 竞品日报」的公开结果。每天 09:00 由原「日报·影像&AIGC」任务检索一次，原聊天和站点使用同一份内容。保留已发布期次供日历回看，发现更正或撤回时只修订相应期次。
- `date` 为期次日期，`time` 为近 24 小时统计窗口的北京时间截止时分（`HH:MM`）。`lead` 包含纯文本 `title` 和 `summary`，是从当期事件提炼的产品观察。推断、建议和事实分开写。
- `events` 按影像及 AIGC 领域的技术变化、产品影响和证据质量排序，不推测流量或销量。每项只含 `title`、`summary`、`source`（公开来源名称）与 `url`（可直达报道或原始公告的 HTTPS 链接）。同一事件合并，注明预览、正式发布或媒体报道，避免把旧消息写成新发布。检索成功但确无可信新增时用空数组及 `lead: null`。检索失败时保留上期。
- 在项目 WSL 环境执行 `python -m papers.industry status`。仅 `missing` 需要新检索。以 UTF-8 JSON 经标准输入执行 `python -m papers.industry publish`。状态为 `saved` 或 `archived` 时执行 `python -m papers.industry resume`，不重复搜集。断点放在忽略的 `build/reports/industry/YYYY-MM-DD.json`，推送确认后自动移除。不得发布原始抓取、私人对话、内部项目资料或执行记录。
