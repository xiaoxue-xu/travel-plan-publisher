# 质量门禁

工作包、平台内容和平台数据库分别验收。发布条件为总分达到 90、全部硬门禁通过，并完成平台产物回读；创建成功与回读一致共同构成交付完成状态。

## 1. 工作包硬失败

执行时先满足对应验收状态；以下反例均作为硬失败并阻止最终渲染或发布：

### 简报与调研

- 缺少 v6.2 必填顶层字段，ID 重复或引用不存在。
- `intake.status` 不是 `ready`。
- 需要住宿，但住宿偏好仍为 `needs_user_input`。
- 调研完成时间晚于规划时间。
- 具体景点、住宿、餐厅或其他 POI 已进入排程，却不能回指地点库。
- `trip.travelers[]` 的 ID 重复，或 `transport_bookings[].traveler_ids` 引用不存在的旅行者。
- 已订交通资产缺少适用旅行者、出发/到达城市、带时区时间、班次或状态，或将不同旅行者的合法分支误判为冲突。
- `update_control.mode=partial` 时改写了 `allowed_sections` 之外的章节，或 `frozen_sections` 在更新前后的规范化语义哈希不一致。
- 将用户约束冒充规划者决策，或把假设写成已确认事实。
- 易变事实没有核验日期，也没有待确认和复核说明。
- 图片没有官方、合格 UGC 或 FlyAI 库存来源证据，或缺少逐图地点关联与视觉复核。

### 动态库存

- 未探测 FlyAI，未记录适配器版本与可用状态，或工作包任意嵌套层级中保存 API Key、Authorization、Cookie 等凭证字段。
- 查询缺少入参、查询时间或非空返回摘要；成功结果缺少商品稳定 ID、名称、城市、固定价格字段、有值数据的原始字段路径或业务状态。
- 价格、图片或预订链接被写成锁价、库存保证或已预订状态。
- FlyAI 结果覆盖景区/航司/酒店集团等主体发布的政策、安全、退改或会员权益事实。
- FlyAI 未配置或不可用时，将未查询的数据写成 FlyAI 结果，或未使用用户授权的替代来源仍声称完成对应动态商品调研。

### 来源

- 默认来源范围外的内容没有用户明确授权标记。
- 证据 URL 不可追溯，或证据 ID 不存在。
- 点点前置发现对象缺失，`policy` 不是 `required`，或状态与整体研究状态不一致。
- 没有在 `https://www.xiaohongshu.com/ai_chat` 的真实输入区完成短关键词提交、回答稳定和快照保存，却因普通网页可读而将点点标记为可用。
- `discovery_assistant.status=complete` 时，每条 `searches[].query` 都通过正向短关键词门禁：包含 scope 地名/景点名和单一意图词，trim 后长度 2–20 个字符，使用 `topic` 和 `location_terms` 完成范围绑定；检索矩阵覆盖目的地全景、路线时段、住宿餐饮与交通后勤三个维度，必需检索具备 claim 和召回原帖的 `complete` 会话。
- 每个 `destination_city` scope 配齐 complete `destination_landscape` 与 `stay_food_logistics` 会话；多目的地行程中，complete `route_timing` 检索、claim 和路线/交通/时段决策所关联 scopes 的 `city_ids` 并集覆盖全部 `trip.destination_city_ids`。
- 空结果/无原帖会话被记为 `complete`，或同一必需检索超过两次定向优化仍继续正式调研。
- 点点 claim 引用的原帖 ID 不在同一会话 `recalled_notes`，或 `discovery_claim_ids` 所连研究应用的原帖 evidence 身份不一致。
- 点点回答被当作事实/体验 `evidence` 或独立作者样本。
- 任一目的地/独立游览 scope 没有“claim → 召回或后续佐证原帖 → 逐篇 evidence → scope 内保留 POI 应用”链，或决策显式引用点点 claim 却无法回溯同一原帖和研究应用。
- `original_note_access.status=blocked_user_action` 时仍有 Provider 为 `available`，或单个 Provider 不可用即中断原帖调研。
- Redbook 已通过 `whoami` 并记为 `available` 时，`selected_provider` 使用其他适配器。
- `status=user_overridden` 缺少用户当次明确覆盖、记录时间或理由。
- `research.status=blocked_user_action` 时已进入正式排线或发布。
- 收藏板、搜索页、用户主页或推广内容被计入有效 UGC 配额或用于支撑决策。
- 小红书体验支撑证据不是已读取正文、`experience_basis=firsthand` 的自然体验单篇笔记，或缺少作者、发布时间、旅行时段、核验日期与推广判断。
- 将出发前清单、汇编、转载或 `unknown` 计入体验配额，或同一 `independence_group` 被当作多个独立样本。
- `comment_status=available_empty` 但 `comment_count!=0`，`available_nonempty` 没有正整数评论数，或读取失败却记为 0 条评论。
- 面向读者展示的小红书链接直接使用未验证的 `canonical_url`，或 `presentation_url` 缺少发布前真实打开的 `access_verified_at + access_scope`。
- 任一 `scheduled` 非纯交通 POI 缺少研究应用，或应用没有落到 tag/guide/parking/selection/timing/meal/lodging/image。
- `scheduled/fallback` core 地点少于 2 篇或 2 个独立组，`scheduled/fallback` standard 地点少于 1 篇或 1 个独立组。
- `recommended` 没有任何可追溯可信来源，或在标签、攻略、适用情境中使用主观体验结论却没有合格亲历 UGC。
- 将榜单名次当作独立体验证据，或榜单来源没有精确年份/版本、城市和门店归属。
- 体验型决策没有引用与关联地点相交的合格小红书笔记。
- 只有 UGC 的易变事实被标成高置信度，且没有临行复核项。
- 官方与 UGC 冲突时静默采用 UGC 作为执行规则。

### 地点数据库

- 地点名称、分类、安排情况、适用情境或标签字段缺失。
- `tags` 使用了 `tag_vocabulary` 之外的同义重复词，或平台 select/multi-select 选项规模在创建前未校验。
- 每条地点记录以必填 `city_id` 引用 `cities[].id`；`destination_city.place_ids` 只归集其唯一城市的 POI，每个 POI 只归入一个 `destination_city` scope；`touring_region.place_ids` 所属城市均包含在该 scope 的 `city_ids` 中。
- `planning_role` 不是 `scheduled|fallback|recommended`，或缺少面向用户的 `suitability_note`。
- 时间线、入住或就餐引用非 `scheduled` 地点，或预案中的替代地点不是 `fallback`。
- 决策账本中存在可行的酒店、餐厅、景点或商场候选，但 `alternatives[].place_ids` 没有将它们保留到地点收集。
- 内部发现池已确认有区分度与选择价值的合格候选，但地点收集只保留了 `scheduled` 地点。确实只有一个合格选择时可通过，并保留收敛说明。
- `candidate_evaluations[].status=retained` 没有回指唯一地点记录，`excluded` 仍带 `place_ref`，或任一候选缺少 `candidate_name/city_id/reason/evidence_ids`。
- 多城市/多地区时没有启用地区字段，或记录缺少地区。
- 单一区域却发布无意义的空地区列。
- 任一地点需要预约，但数据库没有启用预约字段。
- 全部无需预约却仍发布空预约列。
- 图片存在但没有绑定 `claim_type=image` 的证据。
- 图片没有精确回指地点、城市与逐图索引/库存结果，或视觉复核状态不是 `accepted`。小红书图还必须保留 `image_list.file_id` 稳定身份。
- 小红书整篇笔记的图片因正文提到某 POI 而被批量归属，或人物、人像、车牌、二维码、拼图、多地点混合图与无关封面未经逐图处置。
- FlyAI 图片没有引用同名、同城的 hotel / marriott-hotel / poi 结果，或图片 URL 与库存结果不一致。
- 可发布图片缺少工作包目录内相对 `asset_ref`，或本地文件不存在。
- `asset.sha256/mime_type/bytes/width/height` 缺失，或任一值与从本地文件字节重新计算的结果不一致。
- `publication_rights` 缺少可发布状态、实际依据、确认时间或目标平台 scope。`user_directed_private_use` 被扩展用于公开转载也是失败。
- `scheduled/fallback` core 地点既没有可发布图片，也没有结构化图片例外。
- `scheduled/fallback` core/standard 地点图片覆盖率低于 80%。
- 任一受覆盖门禁约束的 `scheduled/fallback` 地点既没有通过精确 POI 校验的本地图片资产，也没有原因与已检查来源组成的结构化图片例外。
- `research.status=complete` 时 `image_batch.status!=complete`，`processed_place_ids` 未覆盖全部可发布地点，或 `verified_place_ids/failed_place_ids` 没有将已处理地点完整且互斥地分区。
- `image_batch.failed_place_ids` 中受覆盖门禁约束的 `scheduled/fallback` 地点没有对应 `image_exceptions`，或失败过程被写入面向读者的地点字段。

### 时间线

- `transit` 事件缺少时间、出发地、交通方式、预计到达时间、目的地或动作中的任一项。
- `onsite` 事件缺少时间、地点或动作。
- 时间格式非法、倒序、明显重叠，或跨午夜没有 `arrival_day_offset`。
- 工作包中排在晚餐后的合法夜间活动、夜宵、赶路或返回事件在渲染或发布时被截断。
- 左栏备注包含选择理由、候选比较、代价、备选或 Plan B。
- 平台左栏出现“选择理由”“安排理由”“Plan B”等禁止结构。

### 右栏

- 右栏打乱天气、实际过夜、餐次、当天要做的顺序。
- 右栏出现决策过程、取舍或 Plan B，或遗漏已确认任务及勾选状态。
- 住宿引用的地点不是住宿类。
- 门店餐次使用区域名、“附近解决”“景区内自选”“待定”等非具体店名，或没有引用美食或餐厅地点。
- 行程开始前已结束的餐次仍被生成，或不适用餐次留下空占位。
- 酒店或餐厅有备选，但缺少备选地点、触发条件或原因。

### 天气

- 中国境内使用区县天气代替所属城市天气，或同名城市未按省份消歧。
- 中国城市代码缺失，`province + weather_city_name` 无法在城市代码枚举中唯一解析，天气 URL 中的代码与枚举不一致，或目标页城市标题与枚举的省/城市不匹配。
- D40 及以后、过去日期或日期不明确时仍显示天气状况、emoji 或温度。
- `available` 不在 D0–D39、没有任何有效观测，或 observation 包含非当日途经城市；未查到的途经城市仅显示城市名。
- 用历史均值、邻近城市或模型推测补齐缺失天气。
- 温度不是数值、最低温高于最高温、温度与证据 claim 不一致，或 emoji 不符合固定映射。
- 同一天气证据被复用于不同城市或不同行程日，或 Tips 的具体天气状态没有引用同日同城 observation 证据。
- 同一城市重复显示，或多城市顺序与时间线首次出现顺序不一致。

### 决策与 Tips

- 任一关键决策缺少目标、约束、证据、理由、代价或置信度。
- 非用户指定决策没有足够候选，且没有“只有一个候选满足硬约束”等可审计说明。
- 理由只写“很好”“评分高”“很方便”等空泛判断。
- `requires_contingency=true` 但没有有效预案。
- Plan B 没有明确触发条件或替代动作。
- 决策理由或 Plan B 被渲染到每日左右栏，而不是 Tips。
- 为无真实风险的每一天强制生成模板化 Plan B。

### 诗意标题

- 标题没有使用“目的地文化/地理锚点｜本次旅程画面”的双句结构。
- 使用“攻略大全”“保姆级”“说走就走”“遇见美好”等空洞旅游营销语。
- 使用行程天数、旅行方式或景点清单代替有内涵的标题。
- 伪造典故、诗句出处或当地文化归属。

### 支出

- 字段不是项目、预估支出、实际支出、分类、创建人、状态、预订链接。
- 金额使用“约500元”等字符串，或用 0 冒充未知。
- 状态不是待办或已完成。
- 新记录未明确状态，或已完成记录缺少实际支出。
- 创建人无法解析为当前用户或用户明确指定的人。
- 预订链接没有引用精确匹配的 FlyAI `bookable` 结果，或对高速费等不可预订项目填入链接。
- FlyAI 返回的原始 `jumpUrl` / `detailUrl` 被解短链、去参数或改写，导致商品或推广归因链断裂。

## 2. 平台硬失败

- 缺少固定章节，或章节顺序不是 `行程规划 → Tips → 地点收集 → check List → 支出`。
- 标题、日期数量、锚点、天气、住宿、餐饮、决策、地点或金额在平台间漂移。
- Notion 地点数据库不是 gallery，支出数据库不是 table。
- 飞书没有为本次旅行创建独立 Base，或没有“地点收集”和“支出”两张表。
- 新旅行复用旧旅行 Base，造成数据交叉污染。
- 飞书无法稳定嵌入 Base 时，又在文档中维护普通表格副本，形成两个事实源。
- Markdown 声称拥有可交互数据库能力。
- 外部文档或数据库创建失败，却向用户宣称已完成。
- 发布后未回读，或回读记录数、字段、视图、章节和工作包不一致。
- 地点数据库只发布 `scheduled` 记录，或丢失 `fallback/recommended` 中的“安排情况 / 适用情境”。
- `mode=partial` 时发布器写入非 `allowed_sections`，或线上回读的 `frozen_sections` 与 `baseline_section_sha256` 不一致。
- Notion 图片属性使用 `external` 或任何外部 HTTP 热链，而不是本地资产的原生上传结果。
- Notion 回读的托管图片不可实际下载，或实际字节的 SHA-256、MIME、字节数、尺寸与发布包不一致。
- 飞书图片未经 `+record-upload-attachment`、回读缺少 `file_token`，或使用当前身份无法下载/预览附件。
- 本地 Markdown 图片使用远程 `source_url`，或交付中缺少它引用的相对 `assets/` 文件。

### Notion 确定性发布完成条件

以下条件全部成立时，Notion 发布进入完成状态：

1. 已验证 Notion artifact 生成唯一确定性发布包，其完整性哈希和 `expected.structure_sha256` 均与包内内容一致。
2. 新建页面的 `page.publish_steps` 按正文段、地点画廊、正文段、支出表格的顺序发布，标题与正文只从已验证 artifact 派生。
3. 页面回读中的固定章节、每日 70/30、日期/天气首块、浅黄色 Tips、`3+3+2` Checklist 和两个章节内原生视图均与发布包一致。
4. 地点与支出数据库的 title、字段名/类型、可见记录多重集、主键身份/数量和 managed view 与发布包一致。
5. 图片以稳定名、数量、Notion 原生文件类型与实际下载后的 SHA-256/MIME/字节数/尺寸验证；当前用户解析为 `current_user`，业务 URL 保留完整字符串，数值的 `null` 与 `0` 保持原语义。
6. 页面正文由面向读者的原生内容块组成，query 快照覆盖全部分页，线上规范化结构哈希与发布包一致。
7. `validate_notion_live.py` 返回退出码 `0`。

## 3. 自动验收清单

验证器至少应确定性检查：

1. JSON 可解析、`schema_version=6.2`（兼容读取 `6.0/6.1`）、字段类型正确。
2. 日期、日期时间、`HH:MM`、时区和 ID 引用合法。
3. 调研时间早于或等于规划时间。
4. 时间线按 `sort_order/id` 后可执行，跨午夜正确；晚餐后仍有事件时，工作包与三端渲染均保留到真实最后事件。
5. transit 六要素与 onsite 三要素。
6. POI、酒店、餐厅、图片、证据、决策和预案引用闭合；时间线只引用 `scheduled`，可行决策候选均存在于地点收集。
7. 点点 scopes 的城市/POI 归属、多维单主题短关键词、`searches[].query/topic/location_terms`、`sessions[].search_id`、每个目的地城市的 overview/food 及适用的 lodging/parking 会话、跨目的地 `route_timing` 覆盖、`complete/needs_refinement` 会话、`refinement_reason/refined_to_search_id`、answer claims、召回原帖身份、用户覆盖与受阻状态合法。
8. 单篇小红书原帖的 `origin_kind=original_note`、已注册 Provider `read_audit`、正文读取、`experience_basis`、`independence_group`、评论三态、`presentation_url` 访问验证与 research application 闭环；`discovery_claim_ids` 所链 claim、召回身份与原帖证据一致。
9. `scheduled/fallback` core 2 个独立组、standard 1 个独立组的 UGC 覆盖，以及 `scheduled/fallback` core 100% / core+standard 80% 的图片覆盖；`recommended` 完成可信证据与图片处理留痕。
10. 每个目的地/独立游览 scope 有至少一条点点 claim 发现链；所有 `scheduled / fallback` POI 保持分层 UGC 覆盖，直接搜索可补充 scope 内的其他 POI。
11. `candidate_evaluations` 的 retained/excluded 语义与 `place_ref` 闭合；地点 `city_id` 引用与 scope 城市归属、`planning_role + suitability_note + tag_vocabulary` 合法，以及地区列和预约列的条件启用规则。
12. 右栏字段集合与顺序；餐次按早餐、午餐、晚餐排序。
13. 天气 D0、D39 可展示，D40 不可展示；城市去重、代码、URL、温度、状态、emoji 与 Tips 引用保持同源；未查到的城市按名称降级。
14. 决策的候选、理由、代价与条件式 Plan B。
15. 支出金额类型、状态枚举、已完成记录的实际金额，以及 FlyAI 结果与预订链接精确绑定。
16. 标题使用全角 `｜` 的双句结构，不含营销语或行程元数据。
17. 禁止占位符：`TODO`、`xx:xx`、`???`、连续中文问号和未替换模板变量。
18. 平台章节、70/30 双栏、左右栏内容边界、数据库视图类型。
19. 同一输入连续渲染两次的字节哈希一致。
20. 三端语义指纹一致，至少覆盖标题、日期与事件 ID、天气显示、酒店与餐厅 place ID、决策/预案、地点记录，以及支出金额和预订链接；Notion 正文通过结构化内容与工作包比对，指纹保留在验证结果中。
21. Notion 每日左右栏的首块分别为日期与天气，正文只包含面向读者的内容块。
22. Notion 发布包的来源哈希、完整性哈希、新建或局部发布序列、两个数据库契约和 expected 结构哈希为确定值。
23. Notion 线上回读使用主页 fetch、两个 database fetch 和全量 query 快照重建规范化结构，并与 expected 哈希完全一致。
24. `image_batch.status=complete` 且全部可发布地点已分区为 `verified/failed`；图片从 `source_url` 落地后的本地文件与 `asset` 契约一致；Notion 完成原生上传与实际可见性校验，飞书完成附件上传/file_token/可见性校验，Markdown 使用已交付的相对本地资产。
25. `travelers[]` 与 `transport_bookings[]` 关联闭合，冲突按旅行者分区验证。
26. `update_control=partial` 时只生成允许的写入步骤，发布前后 `frozen_sections` 哈希一致。

建议将错误分为 `error` 与 `warning`。硬失败使用 `error`；天气为 16–40 日趋势、低置信度决策和已提供结构化原因的图片例外可作为 `warning` 并保留给人工复核。

### 可复用偏好档案门禁

偏好档案是独立的可选产物；没有候选、用户拒绝或选择跳过均为正常结果，不影响旅行主文档的渲染与发布。执行偏好档案写入时确定性检查：

1. 本任务只在草案反馈后或首次发布前主动邀请一次，展示候选不超过 5 条；普通项按候选 ID 明确选择，敏感项逐项单独确认。
2. 只写用户确认的记录；单次约束、沉默、接受初稿、Agent 推断、凭证、账号号码、精确住址、原始对话和浏览记录均未进入档案。
3. 档案位于 Skill、公开仓库、发布包和单次旅行目录之外，并且只有一个 canonical。
4. 规范化 JSON 通过 `validate_user_preferences.py`：schema、状态、scope、确认方式、revision、冲突、删除 tombstone、禁存内容与 `semantic_hash` 全部合法。
5. 写入前回读最新 revision；写入后回读原生资源，revision 单调增加、记录与逐项授权一致、语义哈希一致。云端写入成功但回读失败时只能报告“保存状态待核验”。
6. Notion 回读原生 database，飞书回读 Base，本地 Markdown 与私有 JSON 语义一致；镜像的 `profile_id + revision + semantic_hash` 与 canonical 一致。
7. 当前请求优先于已保存偏好；范围不匹配、已过复核日期或状态非 active 的记录没有被直接应用。
8. 首次建档在 canonical 本体验收后写入 Skill 外私有注册表，`get` 回读的 platform/resource/profile 与已验收资源一致；注册表只有定位元数据、权限为 `0700/0600`，不含偏好内容或凭证。

偏好创建、更新、镜像或删除失败时准确报告该偏好操作的状态，并继续交付已通过门禁的旅行产物。

## 4. 边界验收样例

| 场景 | 预期 |
|---|---|
| transit 六要素齐全 | 通过 |
| transit 缺预计到达时间 | 失败 |
| onsite 只有时间、地点、动作 | 通过 |
| 左栏只有执行备注 | 通过 |
| 左栏出现选择理由或 Plan B | 失败 |
| 右栏为天气、适用过夜和餐次、可选当天要做 | 通过 |
| 右栏插入 Plan B 或重复物品清单 | 失败 |
| 首日 19:00 出发，不含早餐和午餐 | 通过 |
| 餐厅写“景区附近解决” | 失败 |
| 当日真实最后事件是晚餐 | 通过 |
| 晚餐后有夜景、夜宵、赶路或返回事件，三端均保留到最后事件 | 通过 |
| 为满足模板而每晚强行填充夜间活动 | 失败 |
| D0、D39 有完整城市天气 | 通过 |
| D40 仍有 emoji 或温度 | 失败 |
| 日期未知，只显示城市链 | 通过 |
| 多城天气按首次出现顺序 | 通过 |
| 多城天气部分城市有值，缺失城市只显示名称 | 通过 |
| 单一区域省略地区列 | 通过 |
| 多区域缺地区列 | 失败 |
| 地点收集同时保留已安排、备选和推荐，并显示适用情境 | 通过 |
| 调研已发现合格替代项，地点库仍只展示正文节点 | 失败 |
| 全部无需预约时省略预约列 | 通过 |
| core 地点图片为空 | 失败 |
| standard 地点图片为空，具备结构化例外且总覆盖率 ≥80% | 通过 |
| core 地点只有 1 篇自然体验笔记 | 失败 |
| standard 地点有 1 篇已读正文的自然体验笔记与研究应用 | 通过 |
| 两篇笔记来自同一旅行/素材并共用 independence_group | 只计 1 个独立样本 |
| 评论页可读且显示 0 条 | `available_empty + comment_count=0` |
| 评论读取失败 | `unavailable + comment_count=null` |
| 点点短关键词检索覆盖三个基础维度，topic 单一且 complete 会话的 claim、快照和召回原帖可回读 | 通过 |
| 空结果或无原帖会话记为 needs_refinement 并包含 refinement_reason | 通过 |
| 点点回答直接计入 core 2 篇 / standard 1 篇配额 | 失败 |
| 研究应用链接的原帖身份与点点 claim 召回一致 | 通过 |
| 某个 POI 来自直接搜索，所属 scope 已有完整点点发现链 | 通过 |
| 任一 scope 没有 claim → 原帖 → application 链 | 失败 |
| 每条地点使用可回指 `cities` 的 `city_id`，且 scope 与 POI 城市归属一致 | 通过 |
| 同一 POI 进入两个 `destination_city` scope | 失败 |
| 每个目的地城市完成全景与住宿餐饮/后勤会话 | 通过 |
| 多目的地 `route_timing` 检索、claim 与决策的 scope 城市并集覆盖全部目的地 | 通过 |
| Redbook 及 `whoami` 可用 | 作为首选结构化 Provider |
| Redbook 不可用，浏览器回读 Provider 可用 | 使用浏览器 fallback 继续调研 |
| 已注册 Provider 包含契约版本、read/snapshot 能力和探测时间 | 通过 |
| 原帖 `read_audit` 的 Provider、版本、稳定 ID、规范链接、快照和字段路径闭合 | 通过 |
| canonical_url 用于去重，presentation_url 在发布前实测可打开 | 通过 |
| 未实测的无参数 canonical_url 直接发布为来源链接 | 失败 |
| 点点回答伪装为小红书原帖 evidence | 失败 |
| 小红书链接在笔记 ID 后还有额外路径段 | 失败 |
| 点点受阻，整体研究为 blocked_user_action | 阻止正式排线与发布 |
| 用户当次明确跳过并保留结构化覆盖记录 | 通过 |
| 收藏板或推广笔记作为地点发现入口 | 通过 |
| 收藏板或推广笔记计入有效配额 | 失败 |
| 小红书登录受阻，状态为 blocked_user_action | 阻止正式排线与发布 |
| 图片存在但无来源证据 | 失败 |
| 小红书原帖有多张图，只逐图采纳地点、隐私与版权均通过的图片 | 通过 |
| 小红书原帖整组图片未经逐图复核直接进入地点画廊 | 失败 |
| FlyAI 图片绑定同名同城 POI/酒店结果并完成视觉复核 | 通过 |
| `source_url` 落地为相对本地资产，哈希/MIME/尺寸与字节一致 | 通过 |
| 图片存在外链，但 `asset_ref` 为空 | 失败 |
| Notion FILES 保存小红书/FlyAI/官方 CDN 外链 | 失败 |
| Notion 图片原生上传且回读实际字节与本地资产一致 | 通过 |
| 飞书附件回读到 file_token 且当前身份可下载/预览 | 通过 |
| Markdown 图片引用相对 assets 路径且文件随文档交付 | 通过 |
| 上海康桥万豪酒店支出精确绑定 FlyAI 原始详情链接 | 通过 |
| 高速费的预订链接为空 | 通过 |
| 高速费填入任意 FlyAI 商品链接 | 失败 |
| 预订链接被解短链或删除追踪参数 | 失败 |
| 待办支出实际金额为空 | 通过 |
| 已完成支出实际金额为空 | 失败 |
| 非默认 profile 的用户覆盖值已记录为 user | 通过 |
| profile 默认被误写成用户明确要求 | 失败 |
| 两次渲染字节哈希一致 | 通过 |
| 只扩充地点收集，行程/Tips/Checklist/支出的冻结哈希不变 | 通过 |
| 同行人持有返回另一城市的单独航班 | 按 traveler_id 校验后通过 |

## 5. 评分表

| 维度 | 分值 | 满分标准 |
|---|---:|---|
| 简报与约束 | 10 | 缺失项已询问或透明假设，profile 与用户覆盖关系清楚 |
| 调研与地点库 | 20 | 发现池、保留地点和已排定行程漏斗清晰，分层 UGC 与图片流程完整，研究应用可追溯 |
| 事实与证据 | 15 | 官方执行基线与小红书自然体验证据使用得当，易变信息已核验 |
| 时间线可执行性 | 15 | 六要素、缓冲、营业和体力现实 |
| 决策论证 | 15 | 关键选择有比较性理由、代价和必要预案 |
| 天气、住宿与餐饮 | 10 | 右栏完整、天气边界正确、酒店和餐厅具体 |
| 文档与数据库 | 10 | 固定母版、平台原生视图和三端一致 |
| 发布与回读 | 5 | 创建结果已回读，无错误声明 |

## 6. 交付前通读

- 按[旅行写法](traveler-writing.md)通读全部可见内容与回复，逐条处理校验器标记的生硬措辞和空泛提醒。真实安全限制、尚未开售和确切的截止时刻照实保留。
- 分人走完主路线和每个备选，跨午夜、换司机、接驳、行李和休息都要算。确认主预算只计一套。核对左栏吃住与右栏摘要、待办与整趟清单。
- 有地图时，按线路逐站核对顺序、方向、里程与入口。仅有导航链接时按实际结果交付。确认图片和二维码真正可见。
- 局部修订执行[三份比对](revision.md)，改动超出范围先停。回读包含 Tips 正文、物品与任务勾选状态、数据库原生附件和分组视图。

## 7. 人工审阅边界

以下不能仅靠字段存在、正则或分数判断：

- 标题是否真正有目的地文化/地理根系，后半句是否对应本次真实路线，整体是否诗意、克制、有画面与节奏。
- UGC 是否优质、是否软广，图片是否真正对应地点且适合使用。
- 路线时间、体力、排队和缓冲是否现实。
- 晚餐后是否延伸行程应与营业/亮灯/演出时段、回程交通、驾驶疲劳和同行人体力相称，是否完整保留真实最后事件。
- 餐厅是否符合饮食偏好，酒店是否真正适合本次路线。
- 某个备选或 Plan B 是否确有必要。
- 决策理由是否有实质比较，而非形式上填满字段。
- 飞书和 Notion 的视觉层级是否达到参考文档的效果。

自动验证通过后仍须人工完成上述审阅，再进入发布。
