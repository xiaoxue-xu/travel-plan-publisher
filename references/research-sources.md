# 调研来源与证据规则

## 1. 默认来源范围

默认使用：

1. 官方网站：景区、政府、文旅局、交通运营方、酒店/集团、商场或商户官网。
2. 官方微信公众号：预约、活动、节假日安排和临时通知。
3. 小红书优质 UGC：真实体验、标签、拍摄、停车、排队、点单、穿搭和避坑。
4. 飞猪 FlyAI：机票、酒店、景点门票等可预订商品的实时候选、价格、商品图片与跳转链接。

其他 OTA、点评站、榜单或额外渠道由用户授权后使用，并记录 `user_authorized_source=true` 与实际渠道。美团必吃榜、高德榜单等主要承担候选发现；保留榜单名、年份/版本、城市和精确门店，再用官方或亲历 UGC 核实计划中实际使用的信息。

使用 FlyAI 前读取 [FlyAI 只读实时商品 Provider](providers/flyai.md)。已配置时，每次查询保留结构化入参、带时区查询时间、CLI/业务状态和原始 stdout/stderr 快照；当前不可用时记录状态，并使用用户当次授权的替代来源继续调研。所有路径只查询，不预订、不付款。

## 2. 事实与体验

- 用官方信息建立营业时间、价格、预约、政策、交通、安全和酒店权益的执行基线。
- 用近期高质量 UGC 交叉核验事实；仅由 UGC 支撑的易变事实使用相应置信度，并加入临行复核项。
- 用小红书自然体验笔记判断排队、动线、服务、拍摄、口味、穿搭与现场感受。
- 榜单与热度可用于扩展原始发现池，不单独证明口味、排队、服务或“值得去”等体验结论。连锁品牌按具体门店匹配，榜单版本或年份无法确认时只作低置信发现线索。
- 用 FlyAI 连接的飞猪商品库核验规划时点的机酒门票候选、动态价格与可预订链接；商品结果的查询时间、入参和业务状态进入动态库存审计。
- 官方与 UGC 冲突时，同时保留执行基线和现场风险提示。
- FlyAI 商品结果在机酒门票候选、价格和可预订性范围内使用高优先级；开放政策、预约规则、景区公告、酒店会员权益与安全要求继续以对应官方主体为执行基线。
- FlyAI 的 `jumpUrl` / `detailUrl` 是预订落地页，不代表已预订。正式 `FLYAI_API_KEY` 可用于推广者身份识别与系统自动归因；酒店和度假类记录 `commission_eligibility=provider_reported`，交通类为 `not_supported`，无法判定品类时为 `unknown`。不得承诺某笔订单必然获得佣金或具体金额，收益以控制台已归因记录为准。

## 3. 小红书 UGC 调研契约

### 3.1 点点短关键词前置发现

正式搜索原帖前，读取 [xiaohongshu-diandian.md](providers/xiaohongshu-diandian.md)，以目的地城市或独立游览区域建立 `scopes[]`，再从旅行简报生成目的地全景和路线时段等关键发现维度的单主题短关键词；点点已经给出住宿、餐饮、停车或情境线索时，为有信息价值的主题增加独立短词，不为填满矩阵伪造会话。通过当前已授权适配器执行点点检索，保存 `searches[].query`、`searches[].topic`、`searches[].location_terms`、会话状态、私有快照与 `answer_claims[]`。关键词使用“地点 + 意图”短语，例如 `贵州自驾游`、`贵阳旅游攻略`、`贵州美食`、`小七孔停车` 和 `黄果树门票攻略`。

点点检索结果承担 discovery/synthesis 作用。页面暴露稳定单篇链接时，将其保存为 `recalled_notes`，claim 以 `recalled_note_ids` 引用；页面只提供聚合回答和综合数量时，保持 `recalled_notes=[]`，根据回答生成待查证 claim，再用 Redbook 在同 scope/topic 内搜索并逐篇回读原帖，claim 以 `corroborating_note_ids` 引用这些后续原帖的 `read_audit.source_note_id`。后续回读在 evidence 的 `read_audit` 中使用 `rechecked_at + recheck_receipt_ref` 保存可核验回执。Redbook 直搜结果保持在后续佐证链，不写入点点 `recalled_notes`。

每个目的地 scope 至少保留一条点点目的地全景 claim 链，并保留跨城或总体路线的 route claim 链。链路可为“claim → 直接召回原帖”，也可为“聚合 claim → 后续 Redbook 佐证原帖”，最终都进入逐篇正文 evidence 与 scope 内保留 POI application。食物、住宿、停车等主题的完整性由合格原帖 evidence/application 验证，可来自点点链或 Redbook 直接调研。`scheduled / fallback` POI 按 core 2 个独立组、standard 1 个独立组完成亲历原帖覆盖；其他保留地点按其可见结论完成分层证据。

空结果或无可回读原帖的会话记为 `needs_refinement`，以 `refinement_reason` 记录收窄方向，并不完成对应检索。同一必需检索两次定向优化后仍无原帖时，进入 `blocked_user_action` 或请用户当次明确覆盖。`reported_synthesis_note_count` 仅记录平台声明的综合样本数，不进入 UGC 配额。

每个点点 session 保存自己的 `answer_snapshot_ref`，文件名与 `session.id` 一致。交付包中的每个引用都能相对工作包目录解析为存在且非空的私有快照；不同 session 具有独立引用和独立内容。

点点检索需要用户完成登录、验证或会话恢复时，使用第 4 节 `blocked_user_action` 流程。用户在当次请求明确要求跳过时，记录 `status=user_overridden` 与结构化覆盖理由。

### 3.2 原帖 Provider 选择与映射

小红书调研先探测当前环境中已授权、可回读的 Provider。通用版先引导用户在浏览器完成登录，再用 Redbook `whoami --json --chrome-profile <profile>` 获取非敏感身份摘要；检测成功时，按 [xiaohongshu-redbook.md](providers/xiaohongshu-redbook.md) 将其作为首选结构化 Provider，由 `search` / `board` 建立发现池，再以 `read` 取得单篇正文并完成证据记录。Redbook 启动失败时，允许定位其安装所用的 Node >=22 运行时，并在当前任务范围内修复 launcher 或 PATH；重跑 `whoami` 成功后再启用。结构化读取尚不可用时，按 [xiaohongshu-browser.md](providers/xiaohongshu-browser.md) 控制已登录浏览器执行只读回读。将每个探测结果写入 `research.original_note_access.providers[]`，并在 `selected_provider` 选择一个 `available` 适配器。

将 Provider 返回值映射为证据字段：`note_id -> read_audit.source_note_id`、去除 query / fragment 的笔记链接 -> `read_audit.canonical_url`、当前可打开的原帖链接 -> `presentation_url`、访问实测时间/范围 -> `access_verified_at + access_scope`、初次回读时间 -> `read_audit.fetched_at`、原始私有快照 -> `read_audit.raw_snapshot_ref`、实际提取字段 -> `read_audit.field_paths`。`canonical_url` 与 `source_note_id` 只承担稳定身份和去重；面向读者的链接使用发布前在对应平台/会话实测通过的 `presentation_url`。单篇原帖使用 `origin_kind=original_note`；搜索页、收藏板和主页使用 `origin_kind=discovery_surface`。每个已注册 Provider 都提供等价的身份、回读时间、原始快照与字段来源信息。直接召回模式中，证据身份与点点快照及 `recalled_notes[]` 一致；聚合模式中，`corroborating_note_ids[]` 与后续 Redbook evidence 的 `read_audit.source_note_id` 一致，`rechecked_at` 严格晚于点点 `searched_at`，`recheck_receipt_ref` 指向当次回读回执。

`read_audit.raw_snapshot_ref` 是交付证据而非占位字符串。交付验证从工作包所在目录解析该相对路径，并要求快照文件存在、非空且不逃出工作包目录。聚合链的 `recheck_receipt_ref` 使用 `research/xhs/<job>/rechecks/<receipt>.json`，交付时同样存在且非空；回执的 provider、adapter version、回读时间和唯一 note ID 与 evidence 一致，作者与 `publisher` 一致，标题与作者也出现在原帖快照中。小红书图片证据使用可检索的 JSON/Markdown/HTML 原帖快照，使 `source_image_id` 可与快照中的 `image_list.file_id` 核对。

`research.original_note_access.providers[]` 记录已注册适配器、契约版本、`read + snapshot` 能力、探测时间和当前状态。当前共享契约支持 `xiaohongshu-redbook / 0.8.1` 与 `xiaohongshu-browser / browser-session-v1`。每篇原帖的 `read_audit.provider + adapter_version` 必须存在于该探测清单，并使用 `access_status=available` 记录回读当时的可用状态。

所有已探测原帖 Provider 均为 `unavailable` 且需要用户在浏览器内完成访问操作时，沿用第 4 节的 `blocked_user_action` 流程，并继续官方调研。

以“已读取正文的单篇小红书笔记”为有效计数单位。每篇笔记记录：

| 字段 | 要求 |
|---|---|
| `publisher` | 独立作者名称 |
| `presentation_url` | 发布前在目标访问范围实测可打开的单篇正文链接 |
| `access_verified_at` | 面向读者链接的最近实测时间 |
| `access_scope` | 实测时的访问范围，例如当前已登录浏览器会话 |
| `published_at` | 笔记发布时间 |
| `checked_at` | 本次核验日期 |
| `trip_period` | 作者旅行时段或季节 |
| `page_type` | 单篇正文为 `note` |
| `origin_kind` | 单篇原帖为 `original_note`，发现页为 `discovery_surface` |
| `body_read` | 已读取正文时为 `true` |
| `content_nature` | `natural_experience` 或 `promotional` |
| `usage` | 支撑规划为 `support`，发现候选为 `discovery` |
| `ugc_status` | `single_report` / `corroborated` / `promotional` |
| `experience_basis` | `firsthand` / `pre_trip_list` / `aggregation` / `repost` / `unknown`；体验配额只统计 `firsthand` |
| `independence_group` | 同一旅行、素材或转载链的近重复笔记共用同一组 ID |
| `comment_status` | `available_empty` / `available_nonempty` / `unavailable`，区分真实 0 条与读取不可用 |
| `comment_count` | 已确认为空时是 0，已确认有评论时是正整数，不可用时为 `null` |
| `read_audit` | 已注册 Provider 完成逐篇回读的身份、时间、快照与字段路径 |

收藏板、搜索页与用户主页承担地点发现入口，记录为 `page_type=collection|search|profile` 与 `usage=discovery`。推广内容同样承担候选发现作用。以 `usage=support` 的自然体验单篇笔记组成规划证据配额。

对每个 `scheduled`、非纯交通地点执行以下覆盖要求：

- `research_tier=core`：至少 2 篇、来自至少 2 个 `independence_group` 的合格亲历笔记。
- `research_tier=standard`：至少 1 篇、来自至少 1 个 `independence_group` 的合格亲历笔记。
- `research_tier=transport_only`：用于车站、机场、高速入口等纯交通节点；严格 UGC 覆盖率以 `scheduled` core/standard 地点为分母。

为每个合格结论建立 `research.applications[]` 记录，把笔记应用到 `tag`、`guide`、`parking`、`selection`、`timing`、`meal`、`lodging` 或 `image`。直接原帖的应用类型不能唯一表达主题时，使用 `research_topic` 明确 `overview|route|lodging|food|parking|ticket|scenario`；与点点 claim 共用时与该 claim topic 一致。每个 `scheduled / fallback` core/standard 地点至少拥有一条研究应用，形成“笔记 → 结论 → 地点 → 规划”的闭环。`recommended` 展示主观体验时同样建立至少一条亲历 UGC 应用。

体验型决策记录 `experience_based=true` 和 `place_ids`，并引用至少一篇与这些地点相交的合格小红书笔记。

## 4. 访问受阻状态

点点检索访问受阻，或 `original_note_access` 中所有原帖 Provider 均为 `unavailable` 时：

1. 将 `research.status` 设为 `blocked_user_action`。
2. 在 `blocked_user_action` 中记录平台、阻塞原因和希望用户完成的动作。
3. 向用户请求协助，同时继续官网与官方微信公众号调研。
4. 用户完成操作后读取单篇笔记正文，补齐研究应用，将状态更新为 `complete`。
5. 从 `research.status=complete` 开始正式排线和发布。

遵守平台登录、验证与访问控制是必要的真实性边界。

## 5. 图片

- 图片候选来自官方、合格 UGC 或 FlyAI 返回的飞猪商品图片，并绑定 `claim_type=image` 的来源证据。
- core 地点配置至少 1 张可发布图片，覆盖率为 100%。
- 所有 `scheduled` core/standard 地点的图片覆盖率达到 80% 以上。
- 地点收集中的每条记录都进入精确 POI 图片流程。暂无合适图片时，可见图片留空，并在 `research.image_exceptions` 记录原因与已检查来源链接。
- 用 `research.image_batch` 记录全库处理进度。已找到合格资产的地点进入 `verified_place_ids`；已完成搜索与校验但无可用图片的地点进入 `failed_place_ids`。两者均代表流程已执行，只有 `status=complete` 才结束调研。
- 每个地点选择 1–3 张能确认地点一致、具备信息价值且可稳定使用的图片。
- FlyAI 图片保留商品结果 ID、商品名、城市、查询时间和原始字段路径；它是地点图片来源之一，与官方及 UGC 图片共同进入候选池。
- 图片覆盖率只统计通过来源类型、来源 URL、原始快照、POI 指向与跨地点去重门禁的图片。`matched_place_name` 和 `visual_review` 是复核记录，与可验证来源链共同使用。

### 5.1 自动检查

图片进入候选池时自动检查：

1. 来源证据是已逐篇回读的单篇原帖或官方页面，`source_note_id`、`canonical_url`、作者、核验时间与原始快照可追溯。
2. 小红书图片保留 `note_id + file_id + 原始序号`、宽高和实际 URL 字段路径；同篇笔记内按 `file_id` 去重，跨笔记不以 CDN URL 判重。
3. 图片候选具有非空的当前可访问地址；依 Provider 的字段优先级选择地址，地址失效时重新回读来源页。该地址仅用于溯源和资产落地。
4. 笔记标题、正文或标签明确命中目标 POI 及使用情境；沿途路线、合集和多地点笔记标记为 `multi_poi_review_required`，不自动把整组图片归给任一地点。
5. 图片尺寸足以支持目标文档展示；图片数量、横竖比例和 live photo 状态可用于版式选择，不用于判断地点归属。
6. 证据 `claim` 明确包含目标地点主键名称。官方图使用 `official + website/wechat`；小红书 CDN 图使用 `xiaohongshu_ugc`；FlyAI 图使用精确匹配的库存结果。图片 CDN 与来源类型保持一致。
7. 泛路线图、地区环境图、“同一区域”上下文图和其他 POI 的图片保留为调研参考，不作为目标 POI 图片，也不进入覆盖率。
8. 相同 `source_image_id`、`asset_ref` 或规范化 `source_url` 默认只关联一个地点。酒店与酒店内部餐厅确实共用同一物理空间时，两条图片使用同一 `shared_space_evidence_id`，并由 official/fact 证据明确记录双方 `place_refs`、`relationship=hotel_internal_venue` 与 `image_depicts=shared_physical_space`。

### 5.2 人工与视觉检查

每一张计划发布的图片都执行视觉复核，并记录 `accepted / rejected / uncertain` 与简短原因：

- 确认画面主体与目标 POI 一致；地图标注、店招、建筑特征、景区标识或正文中的逐图说明可以增强确认。
- 人像占主画面、清晰可辨的未成年人、车牌、票据二维码、联系方式或其他敏感信息进入人工选择；适合时改选无人物远景或获得明确处理授权。
- 拼图、攻略长图、截图和带大面积文字的封面只有在每个子图均可归属、信息可读且适合目标版式时使用；普通地点美图优先选择单张原始照片。
- 沿途多 POI、城市合集、住宿房型合集和餐饮多菜品笔记逐张确定归属。正文只说明整条路线时，不推断某张图对应具体地点。
- 封面标题与目标 POI 一致仍需检查画面；装饰封面、自拍、交通截图、广告图或与正文无关的首图不进入地点画廊。
- 核验图片是否存在明显水印、二次转载、商业素材或推广标记。无法确认原始发布者与图片来源关系时，转用官方或其他可追溯来源。

### 5.3 使用权与交付

原帖可访问不等于取得图片再发布授权。记录作者、原帖链接与图片归属，遵守来源平台的访问与转载规则。交付平台需要实际上传或长期展示时，优先使用官方明确可用素材、用户自有素材或获得授权的图片。用户明确要求用于自己的私人文档时，可记录 `user_directed_private_use` 及对应目标平台；该状态不扩展为公开转载授权。

通过视觉与授权复核的 official、UGC 和 FlyAI 候选统一进入资产落地流水线：

1. 从 `source_url` 实际下载图片，跟随重定向后仍执行公网地址校验。
2. 从文件字节识别 PNG/JPEG/GIF/WebP，计算 SHA-256、字节数和宽高，不以 HTTP `Content-Type` 代替文件内容验证。
3. 使用哈希命名写入工作包目录内的 `assets/places/<place-id>/`，回写 `asset_ref + asset + publication_rights`。
4. `source_url` 和原帖 evidence URL 继续承担溯源；Notion、飞书和 Markdown 发布器仅消费已核验的本地 `asset_ref`。

```bash
python3 scripts/materialize_image_assets.py <work-packet.json> \
  --output <materialized-work-packet.json> \
  --rights-basis <user_owned|licensed|provider_permitted|user_directed_private_use> \
  --rights-note "<实际授权依据>" \
  --scope notion --scope feishu --scope markdown
```

小红书 CDN 地址常带时效性和防盗链限制，因此溯源地址与可发布资产明确分层。授权或归属不足的图片保留为调研参考，并通过 `research.image_exceptions` 说明未发布原因。

## 6. 证据记录

每条证据至少包含：

| 字段 | 含义 |
|---|---|
| `claim` | 被支撑的事实、体验结论或图片归属 |
| `claim_type` | `fact` / `experience` / `image` |
| `source_type` | `official` / `ugc` / `commercial_inventory` |
| `channel` | `website` / `wechat` / `xiaohongshu` / `flyai` |
| `publisher` | 发布主体或作者 |
| `url` | 可追溯链接 |
| `published_at` | 发布时间 |
| `checked_at` | 核验日期 |
| `confidence` | `high` / `medium` / `low` |

最终交付同时报告：已读单篇笔记数、合格亲历笔记数、独立组数、推广排除数、`scheduled` 地点 UGC 覆盖率、保留地点数与角色分布、图片覆盖率和待用户协助项。

FlyAI 的商品、价格、库存线索、图片和跳转链接写入 `travel_inventory`，保留查询时间、原始字段路径与私有 Provider 快照。图片归属等需进入可发布证据链的 claim 使用 `source_type=commercial_inventory` 与 `channel=flyai`，并在用户准备预订时复核易变字段。

## 从用户给的笔记继续找

把用户分享的原帖作为首批种子，保留完整分享链接及访问参数。记录作者、标题、实际游玩日期与发帖时间；提取门店、地点、交通和体验后，再用地点名配“近期实拍”“排队”“踩雷”等短词查相反意见，阅读评论并区分作者和评论者。争议按季节、客流、人群拆开，说明哪些条件会改变决定。评论和转载沿用原素材的独立组。

输出来源用“作者｜标题”链接到实际打开过的分享地址，完整保留 xsec_token、xsec_source 等原始参数。链接失效先刷新；仅有内部去重地址时写作者和标题便于重搜。榜单只在用户授权或 profile 明确允许时用于发现和比对，仍需查官网、官方公众号与高质量原帖。
