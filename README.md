# Travel Plan Publisher

[![Validate](https://github.com/xiaoxue-xu/travel-plan-publisher/actions/workflows/validate.yml/badge.svg)](https://github.com/xiaoxue-xu/travel-plan-publisher/actions/workflows/validate.yml)
[![GitHub release](https://img.shields.io/github/v/release/xiaoxue-xu/travel-plan-publisher)](https://github.com/xiaoxue-xu/travel-plan-publisher/releases)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

一个面向 Codex 的通用旅行规划 Skill：先用官方信息和优质 UGC 建立可追溯地点库，再据此规划可执行行程，并从同一份工作包生成飞书、Notion 与本地 Markdown 文档。

当前公开版本：`v3.3.0`。公开版本历史从 `v3.0.2` 开始；此前的本地开发版本不在本仓库发布。

## 这次更新

- 问“周日还能加一站吗”，先算会多花多久、要放弃什么。确认后再改行程。
- 从地点画廊比较时间、特色和导航入口。当天吃住和要做的事放右栏，路线图和分段导航放在分栏下方。
- 自驾把开车和停留分开算。和高铁方案一起比较时，各自写清行李、接驳、返程和费用。
- [旅行写法](references/traveler-writing.md)列出常见改写。比如把“视情况调整”写成“等位超过 15 分钟就去车站二楼吃面，赶 20:10 的车”。
- 已有行程可[按指定范围修订](references/revision.md)。调整前先比对手动修改，保留勾选状态与实付记录。

## 主要能力

- 地点漏斗：从调研发现池到地点收集，再到最终行程；地点库保留所有值得的“已安排 / 备选 / 推荐”地点，并说明适用情境。
- 证据可追溯：区分官方事实、授权榜单、动态商品信息与 UGC 体验；小红书证据核验原帖、亲历性、独立性、评论可用性和真实可访问链接。
- 可执行日程：综合交通、营业与预约窗口、天气、体力、住宿和一日三餐；晚餐不是默认终点，可按实际条件继续安排夜景、演出、夜宵或赶路。
- 单一事实源：使用 `work-packet v6.2`（兼容读取 `v6.0/v6.1`）驱动本地 Markdown、Notion 和飞书三端渲染。
- 多人与已订交通：分别管理旅行者、出发/返程城市和已规划或已订交通，避免把不同人的行程误判为冲突。
- 可控更新：支持整体重生或指定章节的局部更新，以语义哈希保护未授权变更的内容。
- 可选长期偏好：在用户看过草案后或首次发布前，最多一次询问是否将已识别的稳定偏好逐项加入独立私有档案；一次性条件、沉默和接受草案不会被当作长期偏好。
- 发布前后验证：包含工作包、文档结构、图片资产和 Notion 线上产物的验证工具。
- 可选数据源：支持 Redbook CLI、小红书已登录浏览器和 FlyAI 只读查询；没有这些 Provider 时可按 Skill 规则使用其他已授权来源。

完整工作流与约束见 [SKILL.md](SKILL.md)。

## 安装

### 安装最新版

将仓库克隆到 Codex Skills 目录：

```bash
git clone https://github.com/xiaoxue-xu/travel-plan-publisher.git \
  "${CODEX_HOME:-$HOME/.codex}/skills/travel-plan-publisher"
```

重新启动 Codex 后，通过 `$travel-plan-publisher` 使用。

### 安装指定历史版本

前往 [Releases](https://github.com/xiaoxue-xu/travel-plan-publisher/releases)，下载目标版本的发布包或源码归档，解压到 `travel-plan-publisher` Skill 目录，并确保 `SKILL.md` 位于该目录根部。每个公开版本使用独立、不可复写的 `vX.Y.Z` 标签和 Release；已有版本不会被后续更新覆盖。

## 运行依赖

基础校验和三端渲染仅使用 Python 标准库：

- Python `3.9–3.12`。
- 可访问所选资料来源的网络环境。
- 创建 Notion 或飞书线上文档时，需要用户自己的已授权连接或账号会话。

以下能力按需安装，不随本仓库分发：

- [高德路线图](references/route-maps.md)：无需 Key 可生成逐段导航链接。联网道路图使用自己的高德 Web 服务 Key；专属地图由已连接的高德 MCP 创建，二维码可选装 qrcode。
- [Redbook CLI](https://github.com/lucasygu/redbook) 与其要求的 Node.js 运行时，用于用户已登录会话下的小红书结构化只读回读。
- [FlyAI](https://open.fly.ai/docs) CLI 与用户自己的 API Key，用于只读查询航班、酒店和 POI/门票商品候选。
- 可控且已由用户登录的小红书浏览器会话，用于点点 AI 与原帖回读。

第三方 CLI、账号、API、内容和数据分别受其提供方的许可、服务条款和访问规则约束。

## 本地验证

仓库附带的示例工作包可用于验证安装：

```bash
python3 scripts/validate_trip_plan.py packet assets/work-packet-example.json

python3 scripts/render_trip_plan.py assets/work-packet-example.json \
  --platform local --output /tmp/travel-plan.md
python3 scripts/validate_trip_plan.py document --platform local \
  --packet assets/work-packet-example.json /tmp/travel-plan.md
```

持续集成会在 Python 3.9 和 3.12 上验证示例工作包，渲染并校验本地 Markdown、Notion 与飞书产物，同时扫描常见凭证格式。

## 隐私与安全

- 仓库不包含 FlyAI Key、小红书 Cookie、浏览器认证数据、Notion/飞书令牌或个人运行时配置。
- 真实偏好档案和 canonical 定位保存在 Skill 与 GitHub 仓库之外。只有用户明确确认的条目才会写入；敏感条目需要单独确认，拒绝保存不影响当前行程交付。
- Key 和 Cookie 只应保存在用户自己的本地私密配置或官方凭证存储中；不要把凭证粘贴到对话、工作包、日志、Issue 或 Pull Request。
- UGC 图片在发布前需要核验地点归属、下载字节和可发布范围；原帖链接用于溯源，不等于获得图片再发布许可。
- `.gitignore` 会排除常见私密配置、认证文件、日志、输出和缓存，但提交前仍应人工检查变更。

安全问题请按 [SECURITY.md](SECURITY.md) 私密报告。

## 版本与许可

- 版本记录：[CHANGELOG.md](CHANGELOG.md)
- 历史版本下载：[GitHub Releases](https://github.com/xiaoxue-xu/travel-plan-publisher/releases)
- 原创代码和文档：[MIT License](LICENSE)
- 第三方工具、商标与数据边界：[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)

MIT 许可证不自动覆盖第三方服务、UGC、商品数据、天气数据、城市代码表或第三方图片；这些内容的使用与再分发须遵守各自来源的条款和权利边界。

---

## English

Travel Plan Publisher is a general-purpose Codex skill that researches a broad candidate pool, retains every worthwhile place in an evidence-backed database, and then builds an executable itinerary from the scheduled subset. A single `work-packet v6.2` (with read compatibility for v6.0 and v6.1) can be rendered for local Markdown, Notion, and Feishu/Lark and checked with deterministic validators.

Highlights include scheduled/fallback/recommended place roles, auditable candidate evaluation, stronger Xiaohongshu evidence checks, multi-traveler transport records, controlled partial updates, weather and logistics-aware scheduling, native place and expense database schemas, local image materialization, and post-publish validation. Dinner is treated as a normal itinerary event rather than an automatic end of the day. The general profile can optionally summarize reusable preferences and ask once at a natural checkpoint whether individually confirmed items should be stored in a private external preference document for later trips.

Install the repository at `${CODEX_HOME:-$HOME/.codex}/skills/travel-plan-publisher`, restart Codex, and invoke `$travel-plan-publisher`. Python 3.9–3.12 is sufficient for the bundled renderers and validators. Redbook, FlyAI, authenticated browser access, Notion, and Feishu/Lark integrations are optional and require the user's own installation, account, authorization, and compliance with upstream terms.

Public history begins at `v3.0.2`. Download pinned versions from [GitHub Releases](https://github.com/xiaoxue-xu/travel-plan-publisher/releases); new releases do not overwrite earlier tags or artifacts. Never put API keys, cookies, tokens, or private runtime files in issues or commits. See [SECURITY.md](SECURITY.md) and [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
