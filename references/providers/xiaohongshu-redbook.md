# 小红书 Redbook Provider

将 `@lucasygu/redbook` 作为小红书结构化原帖 Provider。环境检测到可用 CLI 且 `whoami` 成功后，优先使用它完成关键词搜索与单篇正文回读；浏览器 Provider 始终作为同能力的备用路径。本文契约已用 v0.8.1 的真实只读调用验证，升级版本后重新执行一次 `whoami → search → read` 冒烟测试。

## 1. 启用与运行时

先定位安装目录、launcher 与实际 Node 运行时，确认 Node 主版本至少为 22，再执行：

```bash
redbook whoami --chrome-profile <profile> --json
```

launcher 若绑定到较旧的系统 Node，则用安装目录对应的 Node >=22 直接运行 CLI 入口，或在当前任务环境修正 PATH。`whoami` 成功后，将 `xiaohongshu-redbook` 标记为 `available`；CLI、登录态或读取能力暂不可用时，继续探测 `xiaohongshu-browser`，选择任一可用 Provider 完成原帖回读。

Redbook CLI 是身份确认与结构化原帖通道，认证由已登录浏览器会话提供。通用版按以下顺序建立访问：

1. 确定用户准备使用的浏览器与 profile，优先询问并确认 Chrome profile。
2. 引导用户在对应浏览器中打开小红书网页并完成登录。
3. 执行 `redbook whoami --json --chrome-profile <profile>`；成功后仅记录昵称、`user_id`、`red_id`、平台、浏览器 profile 与检查时间组成的身份摘要。
4. 需要把当前已登录会话保存给 Redbook 复用时，在用户确认后执行 `redbook auth export --cookie-source chrome --chrome-profile <profile> --json`，并将生成的凭证文件保留在本地私密边界。

个人版可从安装实例的 `private/runtime-profile.json` 读取预期身份摘要与浏览器 profile，再用实时 `whoami` 做一致性核对。日志和工作包记录 Provider 状态、命令时间、退出码与非敏感审计字段；浏览器 Cookie、`--cookie-string`、私密运行时文件和环境变量凭证始终留在认证边界内。

旅行调研使用以下只读能力：

| 命令 | 用途 |
|---|---|
| `whoami --json` | 检查登录态与 Provider 可用性 |
| `search <keyword> --json` | 发现候选单篇笔记 |
| `read <webUrl> --json` | 读取单篇正文、作者、图片和互动信息 |
| `comments <webUrl> --json` | 补充有限的现场讨论 |
| `user <profileUrl> --json` | 核验作者资料 |
| `user-posts <profileUrl> --json` | 了解作者相关内容 |
| `board <boardUrl> --json` | 从收藏专辑发现候选 |

研究队列只调用以上只读命令。账号写入、互动、内容发布与凭证管理能力保持在本 Provider 流程之外。

## 2. 搜索契约

所有机器可读调用带 `--json`。CLI 可能把平台提示写入 stderr；适配器从 stdout 解析 JSON，并分别保存 stdout、stderr 与退出码。

实测 `search` 顶层返回：

```text
{has_more, items[]}
```

`items[]` 同时可能包含普通笔记和热词建议。候选池仅保留 `model_type == "note"` 的记录：

```text
note item:
  id
  model_type
  note_card.display_title
  note_card.user.{user_id, nickname|nick_name, avatar}
  note_card.interact_info.{liked_count, collected_count, comment_count, shared_count,
                           liked, collected}
  note_card.cover.{width, height}?
  note_card.image_list[].{width, height}?
  note_card.corner_tag_info[].{type, text}?
  note_card.type?
  webUrl
  xsec_token?
```

`model_type == "hot_query"` 的记录专门提供后续搜索关键词建议，从 `hot_query.queries[].search_word` 生成更聚焦的查询。地点证据、原帖配额和研究应用统一接收 `model_type == "note"` 且已完成 `read` 的记录。

将保留记录归一为：

```text
xhs.search(query, sort, type, page)
  -> hits[{note_id, web_url, title, author:{id?, nickname?}, note_type?,
           metrics?, cover_dimensions?, image_dimensions[]?,
           displayed_publish_time?, fetched_at, raw_snapshot_ref}]
```

搜索卡片中的发布时间来自可选的 `corner_tag_info[type=publish_time].text`，可能是完整日期、月日或相对时间，只作为发现阶段的展示值。需要精确发布时间时，以 `read.time` 为准并按毫秒时间戳解析。

## 3. 单篇回读契约

对候选笔记使用同次搜索返回的新鲜 `webUrl` 调用 `read`。实测单篇结果可提供以下字段：

```text
note_id
title
desc
type
user.{user_id, nickname, avatar}
interact_info.{liked_count, collected_count, comment_count, share_count,
               liked, collected, followed, relation}?
image_list[].{file_id, width, height, url?, url_pre?, url_default?, info_list[]}?
tag_list[].{id, name, type}?
at_user_list[]?
time?
last_update_time?
ip_location?
share_info?
webUrl
```

适配器归一为：

```text
xhs.read(web_url)
  -> note[{note_id, canonical_url, presentation_url, title, body, author,
           images[], published_at?, updated_at?, metrics?, tags?, ip_location?,
           fetched_at, access_verified_at?, access_scope?, raw_snapshot_ref, field_paths}]

xhs.comments(web_url, max_pages<=3)
  -> {comment_status, comment_count?, comments[{author, body, likes?, published_at?,
       fetched_at, raw_snapshot_ref, field_paths}]}
```

字段映射以实际响应为准：`desc → body`，`user → author`，`time → published_at`，`last_update_time → updated_at`。发布时间与图片都是可选增强字段；正文、原帖 ID 和作者构成单篇 UGC 回读的核心字段。

真实单篇图片回读中，`image_list[].url` 可能为空，而 `url_pre`、`url_default` 与 `info_list[]` 可同时提供不同场景的临时图片地址。图片适配器按以下顺序处理：

1. 记录 `file_id`、原始序号、宽高、`live_photo` 与所有实际字段路径。
2. 从非空 `url`、`url_default`、`url_pre`、`info_list[image_scene=WB_DFT].url`、`info_list[image_scene=WB_PRV].url` 中选择当前可访问候选，并保留其来源字段。
3. 将 `file_id + note_id` 作为笔记内图片身份；临时 CDN URL 只承担本次核验与素材获取，不作为永久归属依据。
4. 以正文、标题和标签确认笔记主题，再逐图进行 POI 归属与可发布性复核。结构化字段能够证明“这张图属于该篇笔记”，不能单独证明“图中主体就是目标 POI”。

图片字段缺失、链接失效或视觉归属不明确时，保留正文证据并继续寻找可发布图片来源。

用 `note_id` 生成 `https://www.xiaohongshu.com/explore/<note_id>` 作为 `canonical_url`，并以 `note_id + canonical_url` 去重。`canonical_url` 只承担稳定身份，不默认它在当前会话可打开。含当次 `xsec_token` 的新鲜 `webUrl` 用于回读和候选 `presentation_url`；发布前在目标访问范围实际打开，成功后记录 `access_verified_at + access_scope`。链接过期时通过搜索重新获取当前可用的 `webUrl`；发布时仍无可用访问链接时，文档保留标题、作者和笔记身份作为来源标签，不输出失效可点链接。`search`、`board` 与 `hot_query` 承担发现，正式规划证据来自正文已读取的 `read` 结果。

### 评论状态

`comments` 读取使用三态语义：

- `available_empty`：原帖或评论接口确认可读，当时评论数为 0，`comment_count=0`。
- `available_nonempty`：确认有评论，保留当时显示的 `comment_count` 与已读样本。
- `unavailable`：页面、权限、发页或接口无法支持结论，`comment_count=null`。

评论是附加现场线索，不是每篇笔记进入 UGC 配额的必备条件。只有实测得到 `available_empty` 时才表达“0 条评论”。

### 亲历性与独立性

每篇原帖根据正文记录 `experience_basis=firsthand|pre_trip_list|aggregation|repost|unknown`。只有 `firsthand`、自然体验且已读正文的单篇原帖可支撑体验结论配额。同一次旅行、同一组素材、转载或明显近重复内容共用一个 `independence_group`；配额按独立组计数，不只按作者昵称计数。

## 4. 节流、断路与 Provider 切换

单篇详情使用一条在途研究队列。读取超过 5 篇时采用 steady 节奏：每篇间隔 `20 秒 ± 50%`，每日软上限 200 篇；`comments` 最多 3 页并计入读取预算。每项完成后立即保存私有快照与队列状态。

出现首个 `NeedVerify`、captcha、空 `{}`、session expired 或 IP `300012` 时，保存当前进度并触发断路。优先探测浏览器 Provider：浏览器回读可用时继续当前只读研究；全部原帖 Provider 均需用户操作时，将 `research.status` 设为 `blocked_user_action` 并请求用户在浏览器完成相应动作。

| Provider 状态 | `blocked_user_action.reason` | 请求动作 |
|---|---|---|
| 无会话 / `whoami` 失败 | `login_required` | 在浏览器登录小红书并确认 |
| 会话过期 | `session_expired` | 在浏览器刷新会话并确认 |
| `NeedVerify` / captcha | `verification_required` | 在浏览器完成验证并确认 |
| `300012` | `rate_limited` | 等待访问恢复或恢复网络后确认 |
| 空 `{}` / token 失效 | `xsec_expired` | 重新搜索取得新鲜笔记链接并确认恢复 |

## 5. 证据落库

为每篇支撑规划的笔记建立一个 evidence 记录，设置 `origin_kind=original_note`，并在统一 `read_audit` 中写入：Provider、契约版本、回读时的可用状态、`source_note_id`、`canonical_url`、`fetched_at`、原始快照引用与字段路径。证据本体保留作者、正文阅读状态、自然体验判断、`experience_basis`、`independence_group`、评论状态、发布前实测的 `presentation_url`、具体应用以及实际存在的发布时间、图片和互动字段。

将原始 JSON 快照存入工作包私有目录，例如 `research/xhs/<job>/results/<id>.json`。文档展示归纳结论、实测可用的原帖访问链接与必要图片归属；稳定笔记身份保留在工作包。地点 UGC 配额和 `research.applications` 按共享 [调研来源规则](../research-sources.md) 执行。
