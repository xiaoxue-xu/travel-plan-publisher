# 平台路由与发布规范

将同一个已验收的 `work-packet v6.2` 作为所有平台发布的唯一事实源。

## 1. 输出路由

用户在当前请求中明确指定的平台始终优先；“全部/三端”表示飞书、Notion 和本地 Markdown。

### 按 profile 路由

- 先读取 profile 的 `delivery.when_platform_unspecified`。
- 值为 `ask` 时，说明 `delivery.recommend_platforms` 中平台的数据库、画廊和分栏体验，请用户选择，并在取得选择后创建对应外部文档。
- 值为 `create_defaults` 时，创建 `delivery.default_targets` 中列出的平台产物。
- 目标平台不可用时，引导用户连接该平台或改用 `delivery.fallback_target`，并准确区分已创建的云文档与可复制内容。
- 创建 Notion 时，使用 profile 的 `delivery.notion.parent_path` 与 `parent_page_id` 定位父页面；配置为空时先请用户指定父页面。
- 创建本地 Markdown 时，使用 profile 的 `delivery.local_markdown.default_root`；配置为空时请用户指定位置或使用当前工作区内明确报告的路径。
- profile 已提供父页面 ID 时，创建前仍须搜索并回读父页面，确认路径、父级关系和同名页面，再执行创建或经用户确认的更新。

### 共同规则

- 用户要求草案或明确选择对话预览时，在对话中提供预览。
- 同名云文档已存在时，先询问“更新现有内容”还是“创建副本”，再执行用户选择。
- 任一平台失败时保留已成功产物，准确报告失败原因和下一步。

## 2. 跨平台正文结构

章节顺序固定为：`行程规划`、`Tips`、`地点收集`、`check List`、`支出`。

- 每日卡整体使用 70/30 双栏。左栏首行是浅黄色 `MM.DD`，右栏首行是浅蓝色天气或城市链，两个首行位于双栏内并垂直对齐。
- 左栏在日期下方呈现六要素时间线及执行备注：时间、出发地、交通方式、预计到达时间、目的地、动作；根据事件省略不适用要素。
- 右栏首行直接显示天气字符串，随后使用普通段落显示 `入住：{{酒店名}}`，再逐行显示适用餐次、可选“当天要做”和原生勾选框。无过夜安排时省略入住段。每日分栏结束后显示路线图，再列分段导航。
- 选择理由、比较、代价和 Plan B 统一进入 `Tips`。`Tips` 使用一个包含标题和全部子章节的浅黄色容器。
- 天气数据按规则形成规划时快照：来源提供天气状态时按固定映射显示 emoji，来源仅提供温度时显示温度，超出查询范围或日期待定时显示城市链。
- `check List` 固定使用三行 `3+3+2` 分栏和原生 checkbox，分栏前可加一句分组说明。
- `地点收集` 展示所有经调研保留的 `scheduled|fallback|recommended` 地点，并通过“安排情况”和“适用情境”区分用途；原始发现池与排除理由只留在内部审计。
- Notion 正文仅由面向读者的内容块和原生数据库组成；发布定位使用固定章节与结构，语义指纹保留在工作包与验证结果中。

## 3. Notion

### 确定性发布包

Notion 正式发布以通过文档验证的 Notion artifact 和同一工作包生成唯一发布包：

```bash
python3 scripts/materialize_image_assets.py <work-packet.json> \
  --output <materialized-work-packet.json> \
  --rights-basis <已确认授权状态> \
  --rights-note "<实际授权依据>" --scope notion
python3 scripts/validate_trip_plan.py document --platform notion --packet <materialized-work-packet.json> <notion-content.md>
python3 scripts/notion_publish_bundle.py <materialized-work-packet.json> \
  --artifact <notion-content.md> \
  --output <notion-publish-bundle.json>
```

发布包固定输出：

- `page.title`：从已验证 artifact 的唯一一级标题提取。
- `page.body`：从已验证 artifact 提取的读者正文，以 `行程规划` 开始。
- `source.asset_base=work_packet_directory`：发布器从工作包所在目录解析所有图片 `asset_ref`。
- `page.publish_steps`：新建时按“正文至地点标题 → 地点画廊 → check List 至支出标题 → 支出表格”排列的四步发布序列。
- `databases.places/expenses`：原生数据库的 schema、select 选项、可见 records 和 managed views。
- `expected.structure_sha256`：页面块结构、可见数据库字段/记录和 managed views 的规范化哈希。

发布调用逐步消费 `page.publish_steps`，数据库只使用发布包内的 schema、records 和 views。运行时 page/database/data-source/view/record ID 与 Notion 托管的签名媒体 URL 由发布日志承载；完整业务 URL、数值中的 `null/0` 和图片 `asset_ref/SHA-256/MIME/尺寸` 参与语义比对。工作包的 `source_url` 仅作溯源，不会成为数据库 FILES 值。

局部修订按[修订规则](revision.md)匹配原页面、块和行，执行差异，不调用新建流程。签名媒体地址过期时重新 fetch 取当前地址，原生图片按内容哈希比对。

### 新建顺序

1. 读取 `notion://docs/enhanced-markdown-spec` 和 `notion://docs/view-dsl-spec`。
2. 生成并验证确定性发布包。
3. 用 `page.title` 创建旅行主页空壳。
4. 用 `databases.places` 创建独立地点数据库；为每个图片 `asset_ref` 发起 Notion 原生文件上传，再将上传结果写入 FILES 属性。完成 schema 与记录后创建 `地点画廊` gallery；存在图片时使用 `COVER "图片"`。
5. 用 `databases.expenses` 创建独立支出数据库和 `支出表格` table，将创建人解析为当前连接用户。
6. 按 `page.publish_steps` 的四个操作依次写入两段正文和两个 managed inline view。
7. 保存主页 `notion.fetch` 文本、两个数据库 fetch 快照和覆盖全部分页的 query 快照。query 回读中的图片需要是 Notion-hosted `file/file_upload`，并包含当前可读的托管 URL。
8. 运行线上回读硬门禁；验证器对每个托管 URL 实际下载，从字节重新计算哈希、MIME、字节数和尺寸。全部与发布包一致且退出码为 `0` 时，Notion 发布进入完成状态。

```bash
python3 scripts/validate_notion_live.py \
  --bundle <notion-publish-bundle.json> \
  --page-fetch <page-fetch.md-or-json> \
  --places-fetch <places-fetch.json> \
  --places-query <places-query.json> \
  --expenses-fetch <expenses-fetch.json> \
  --expenses-query <expenses-query.json> \
  --self-fetch <self-fetch.json> \
  --output <notion-live-validation.json>
```

`page-fetch` 使用原始文本，或包含该文本的 JSON wrapper。database fetch 快照提供 title、schema/properties、managed views 和可追溯 ID；query 快照提供全量 `results/records` 及 `has_more=false`。

### 数据写入

- 地点主键使用 `TITLE`，图片使用 `FILES`；图片字段仅接收由本地 `asset_ref` 创建的 Notion 原生上传结果。上传能力不可用时，保留已落地资产并报告发布未完成。
- 地点视图必须是原生 gallery；支出视图必须是原生 table。
- `创建人` 使用当前连接用户的真实 ID；解析暂未完成时留空并报告。
- `状态` 创建时默认为“待办”；“已完成”记录必须填写实际支出。
- `预订链接` 使用 URL 字段；仅写入与支出项目精确匹配的 FlyAI 原始跳转链接，并保留完整追踪参数。
- 图片、预约和地区字段按 schema 的动态省略规则处理。
- 地点库的“安排情况”使用 SELECT，“适用情境”使用 RICH_TEXT；全部保留地点进入 gallery，不以是否排入正文过滤。
- 创建标签选项前使用 `tag_vocabulary` 完成同义词归一，并检查目标 Notion workspace 的当前选项容量。

## 4. 飞书

### 每次旅行独立 Base

1. 每次旅行新建一个独立 Base，名称与旅行标题关联，并在本次文档中链接该 Base。
2. 同一 Base 内创建“地点收集”和“支出”两张表。
3. “地点收集”创建 gallery 视图；“支出”创建 grid 视图。
4. 先创建全部 select/multi-select 选项，再写记录；附件通过 `lark-cli base +record-upload-attachment --base-token <base-token> --table-id <table-id> --record-id <record-id> --field-id <图片字段ID> --file <本地资产路径> --as user` 写入，多张图重复 `--file`。
5. 地点表为所有保留记录写入“安排情况”和“适用情境”，同义标签在创建选项前归一。
6. `创建人` 使用当前用户槽位或已解析的真实用户 ID；解析暂未完成时留空并报告。
7. 回读 Base、两张表、字段、视图和记录，附件需要回读非空 `file_token`，并用当前身份实际下载/预览验证可见性，再发布文档中的资源入口。

### 文档中的 Base

- 当前工具链通过原生 Base 引用块的创建与回读验证后，将两个对应视图嵌入“地点收集”和“支出”章节。
- 原生嵌入能力待验证时，在两个章节分别放同一 Base 的对应视图链接：地点画廊链接、支出表格链接。
- 链接降级继续以该 Base 为唯一数据库事实源，保持字段、记录与视图的一致性。
- 发布说明聚焦 API 可控制的字段、顺序、视图类型与内容；列宽、行高和卡片尺寸以平台实际渲染为准。

飞书文档正文使用 70/30 `<grid>`，将日期和天气色块分别放在两栏的第一个块；Tips 使用整体浅黄色 callout；Checklist 使用三个 grid 和原生 `<checkbox>`。长文可分段写入；创建后用 v2 文档能力回读。

## 5. 本地 Markdown

- Markdown 作为云数据库的语义等价展示，用静态表格和图片链接承载可读信息。
- 每日卡使用 HTML 语义表格和 `70%/30%` 列宽，首行使用浅黄/浅蓝色块；Tips 使用浅黄色 HTML section；Checklist 使用三行 `3+3+2` HTML 表格和 checkbox。阅读器忽略 CSS 时，内容仍以表格顺序清晰呈现。
- 地点库使用 Markdown 表格，并展示所有保留地点的“安排情况”和“适用情境”；图片列使用工作包目录内 `asset_ref` 的相对 Markdown 图片语法，必要时在表格后按地点展开图片。交付包含 Markdown 文件与它引用的 `assets/` 目录。
- 支出使用七列 Markdown 表格；创建人写已知姓名，无法解析时写“当前用户”，无可预订结果时预订链接单元格留空。
- 在“地点收集”和“支出”处各写一句简短降级说明；正文使用平台无关的 Markdown 与 HTML 语义结构。
- 创建后重新读取文件，检查章节顺序、表格列数、链接与占位符。

## 6. 发布后验收

比较所有已创建平台：

- 标题、日期、时间线、天气城市链、住宿和适用餐次一致；日期/天气色块在每日双栏首行对齐。
- Tips 的标题和全部内容位于同一浅黄色容器，Checklist 为三行 `3+3+2`。
- Tips 集中呈现理由和 Plan B，并保持各平台语义一致。
- 地点与支出数据库字段、记录和状态一致。
- 图片原始来源、本地资产哈希/MIME/尺寸、授权范围、核验日期、假设和待确认项一致。云端图片的回读类型为原生附件且实际可见。
- 模板占位符、问号餐厅、空链接和伪造数据库均为硬失败。

### 局部更新

路线图按发布包的 page.map_uploads 在对应位置上传原生图片，替换本地路径；飞书同时回读图片 token。专属地图优先用可扫的二维码，原生 URI 在客户端验证成功再用；保留逐段 HTTPS 链接。额外画廊标签使用原库同一数据源，回读名称、类型、筛选与封面。平台缺少折叠时用小标题和段落列备选。

参见[局部修订](revision.md)。更新已发布文档时先解析 `update_control`。`mode=partial` 只生成和执行 `allowed_sections` 对应的发布步骤；例如只扩充地点收集时，只更新地点数据库及它的原生视图。更新前回读 `frozen_sections`并计算 `baseline_section_sha256`，更新后再回读比较；标题、正文、Tips、Checklist 或支出等冻结内容语义一致时，局部更新才算完成。

## 7. 可复用偏好档案

偏好档案是旅行成品之外的独立私有资源，按 [user-preferences.md](user-preferences.md) 管理。只有 `opt_in` 模式、存在合格候选且用户逐项同意时才创建或更新；用户拒绝、跳过、未响应或保存失败均不阻止本节之前的旅行发布流程。

- 一个档案只选择一个 canonical；多平台镜像需要用户明确选择，并以同一 `profile_id + revision + semantic_hash` 回读验收。
- Notion 使用独立私有页面和原生 database；飞书使用独立 Base；本地使用私有 JSON canonical 与同目录 Markdown 可读视图。所有资源位于 Skill、公开仓库、发布包和单次旅行目录之外。
- 写入前回读最新 revision，写入后回读原生资源并导出规范化 JSON，运行 `python3 scripts/validate_user_preferences.py validate <travel-preferences.json> --pretty`。只有验证退出码为 `0` 时才能报告保存完成。
- 首次创建 canonical 时，在上述回读通过后运行 `python3 scripts/preference_registry.py set --platform <platform> --resource-id <resource-id> --profile-id <profile-id> [--display-url <url>]`，再用 `get` 回读指针。注册表不保存偏好内容或凭证。
- 旅行文档无需嵌入偏好数据库；决策理由只呈现对本次选择必要且非敏感的偏好影响。
