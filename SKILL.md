---
name: travel-plan-publisher
description: Research destinations, build evidence-backed place and expense databases, plan executable itineraries, and publish structured travel documents for Feishu/Lark, Notion, or local Markdown. Use for trips, holidays, road trips, multi-city routes, destination research, travel inspiration, itinerary feasibility, route maps, alternative transport, pre-trip checks, itinerary revisions, travel databases, and travel-document publishing. Ask for missing accommodation preferences before planning and keep output choices user-neutral.
---

# Travel Plan Publisher v3.3.0

先判断用户现在要做什么，再决定需要多少调研、是否写文档。阅读 [版本](references/version.md)、[配置](references/profile.md) 与 [旅行写法](references/traveler-writing.md)。本次明确要求优先；默认设置取自当前 profile。

## 先选任务

- 找灵感：给几个差异明显的去处，比较当季能看到什么、花多少时间和钱、适合谁。
- “还能不能加一站”：算清往返、游玩和需要放弃的安排，推荐取舍，等用户决定再改原计划。
- 完整规划：依照[操作手册](references/workflow.md)完成下方流程。
- 替换、补地点或补图片：按[局部修订](references/revision.md)只改指定范围。核对受影响的时间、餐饮、支出、图片和地图。
- 临行复查：用户提出时复核可能改变行程的项目，答复变化和应对办法。天气按本次查询取值。

## 完整规划

1. **把已知条件用足。** 确认起止、同行人的分合、已订交通、必去体验和预算。需要住宿且偏好未知时，合并询问酒店集团、会员和住宿需求。偏好模式为 `opt_in` 时先读[偏好档案](references/user-preferences.md)，运行 `python3 scripts/preference_registry.py status`；只读已绑定且适用的偏好，新增逐项征求同意。
2. **先调研再排线。** 按[来源](references/research-sources.md)先用[点点](references/providers/xiaohongshu-diandian.md)在 https://www.xiaohongshu.com/ai_chat 逐个搜短关键词，再用 [Redbook CLI](references/providers/xiaohongshu-redbook.md) 阅读原帖，[已登录浏览器](references/providers/xiaohongshu-browser.md)兜底。对照官网、官方公众号和用户授权来源。点点停在 `about:blank` 时用同一 Chrome 的可见地址栏重开，技术故障不要求用户代输关键词或复制回答。需要登录或验证时保存进度并请用户操作。[FlyAI](references/providers/flyai.md) 辅助查机酒票、图片和可预订链接。
3. **保留值得选的地方。** 从发现池建立[地点库](references/database-schemas.md)，保留已安排、备选、推荐，再从中选点。按[场景](references/scenes.md)判断最佳时段和核心体验还剩多少，结合[规划方法](references/planning-methodology.md)、[天气](references/weather-rules.md)决定取舍。
4. **把每条路线走一遍。** 用[工作包](references/work-packet-schema.md)记录地点、来源、时间、预算与决策。多人、跨天、长途、自驾或多套方案读[行程与选项](references/itinerary-options.md)。需要地图时读[路线图](references/route-maps.md)，按当日实际停靠顺序生成。
5. **写给一起出发的人。** 旅程确定后再取诗意标题。按[母版](references/document-style.md)写行程规划、Tips、地点收集、check List、支出。每日 70/30 左右首行分别是日期和天气，左栏写动作，右栏写吃住和当天要做。Tips 用本次具体得失解释重要选择。让同行人读完知道下一步去哪儿、做什么。
6. **按授权交付。** 从同一工作包生成目标平台文档，按[发布说明](references/platform-publishing.md)和[验收清单](references/quality-gates.md)验证正文、数据库、附件和勾选状态。命令见操作手册第 9、10 节。交付时先给链接，说明实际变化和仍需用户决定的事。
