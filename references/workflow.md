# 完整规划操作手册

在 Skill 根目录运行命令。完整规划从简报开始；局部修订按 [修订规则](revision.md) 选读对应章节。

### 1. 读取配置

使用当前安装包的 [profile](profile.md) 和[版本](version.md)。偏好档案启用时按[偏好规则](user-preferences.md)读取已绑定的档案。

### 2. 建立旅行简报

收集出发地、目的地、日期与弹性、同行人、交通、预算、体力节奏、必去/不去、饮食、无障碍与住宿偏好。

- 需要住宿且当前请求与已确认偏好均未提及时，规划前必须向用户确认酒店集团/常旅客计划、价格、房型和区位等会改变选择的信息。
- 用户未指定输出平台时，按 profile 执行；通用版先说明飞书/Notion 阅读体验更好并请用户选择，取得选择后再创建对应外部文档。
- 缺失信息会改变路线、住宿、预算或安全性时，向用户确认；其余可透明写为假设。
- 区分本次约束与可复用偏好。当前请求优先于已保存偏好；只把用户明确表达为长期、主动要求记住或在独立决策中重复纠正的稳定规则列为待确认候选，不从沉默、接受初稿、单次选择或浏览行为推断。
- 未确认候选只保留在当前对话的临时状态，不进入工作包、旅行文档、日志或偏好档案。

### 3. 初始化 Provider 访问

按 [profile.md](profile.md) 的 `Provider 访问` 初始化本次任务。

1. 点点发现使用用户已登录的可控浏览器。先读取 [xiaohongshu-diandian.md](providers/xiaohongshu-diandian.md) 并执行 Chrome 运行时预检，然后直接打开固定入口 `https://www.xiaohongshu.com/ai_chat`，以真实检索交互确认点点可用；每轮提交一个“地点 + 单一意图”短关键词。普通网页读取仅在目标页故障诊断时作为对照。点点导航停在 `about:blank` 时，自动通过同一 Chrome 的可见地址栏打开固定入口。
2. 小红书原帖回读优先使用 Redbook CLI。先确定浏览器与 profile，引导用户在小红书网页完成登录，再执行 `redbook whoami --json --chrome-profile <profile>` 核对身份摘要；成功后使用 `search/read` 完成原帖发现与结构化回读。
3. Redbook 会话尚未建立、需要验证或结构化回读暂不可用时，按 [xiaohongshu-browser.md](providers/xiaohongshu-browser.md) 控制已登录浏览器执行只读搜索、单篇阅读和快照。当前浏览器控制能力受阻时探测另一个已授权、已登录且可控的浏览器通道；需要用户登录或验证时保存队列并记录 `blocked_user_action`。
4. 通用版探测 FlyAI CLI 与本地 Key 配置状态；需要 Key 时引导用户在本机终端完成官方配置，并用最小只读查询验收。用户本轮不配置时，记录 Provider 状态并使用其授权的其他来源继续收集机酒门票信息。
5. 个人版存在私密运行时时，由随包脚本静默读取身份摘要并向 FlyAI 子进程注入 Key；凭证、Cookie 与完整身份数据留在本机私密边界内。

### 4. 调研目的地并建立地点漏斗

读取 [research-sources.md](research-sources.md)、[planning-methodology.md](planning-methodology.md) 和 [database-schemas.md](database-schemas.md)。先读取 [xiaohongshu-diandian.md](providers/xiaohongshu-diandian.md)，基于旅行简报生成由“地点 + 单一意图”组成的多维短关键词检索矩阵，在已登录浏览器的 `https://www.xiaohongshu.com/ai_chat` 中逐个执行点点检索，保存结果快照、可追溯 claims 与召回原帖身份。再探测当前环境的小红书原帖 Provider；检测到 `redbook` 且 `whoami` 成功时，按 [xiaohongshu-redbook.md](providers/xiaohongshu-redbook.md) 将其作为首选结构化回读 Provider；否则按 [xiaohongshu-browser.md](providers/xiaohongshu-browser.md) 使用已登录浏览器回读。记录所有已探测 Provider 的契约版本、能力、时间与状态，并选择可用适配器逐篇读取原帖。

1. 从旅行简报生成目的地全景、路线时段、住宿餐饮与交通后勤等多维短关键词，以 `searches[].query` 逐个执行点点检索，并保存可回读快照、claim 与召回原帖身份；空结果或无原帖时使用 `needs_refinement` 收窄关键词。
2. 从官网、官方微信公众号与小红书调研景点、住宿、商场、美食及其他有价值地点，先形成仅供内部评估的原始发现池。
3. 当前环境存在 FlyAI 时，读取 [flyai.md](providers/flyai.md)，以只读 `search-flight`、`search-hotel` 和 `search-poi` 补充价格、库存线索、图片与预订落地页候选；profile 或用户指定万豪偏好、或本次明确需要万豪专项比较时，再使用 `search-marriott-hotel`。记录查询条件、时间、业务状态和原始快照。动态商品候选可高优先参与比价，政策事实仍以对应官方主体为准。
4. 通过 Provider 逐篇读取点点召回与直接搜索发现的小红书原帖正文，记录作者、发布时间、旅行季节、推广判断和可执行结论；收藏板、搜索页和主页用于发现候选。Provider 证据同时记录稳定笔记身份、规范化链接、抓取时间、原始快照引用与字段路径。
5. 对原始发现池做去重、可行性与证据筛选。把对用户有独立选择价值、具备可追溯信息的地点保留在可发布的地点收集；重复、证伪或明显不可行的候选及原因留在内部调研审计。以类别、地区和真实决策覆盖为收敛标准，不设人工凑数量。
6. 为每条可发布地点设置 `planning_role=scheduled|fallback|recommended`，用“安排情况”和“适用情境”让用户区分已排定、备选和值得考虑的地点。地区、分类、标签、攻略、预约和停车信息均从已核验材料生成。
7. 对已排定和备选的非纯交通地点执行分层 UGC 覆盖：core 至少 2 个独立组的亲历笔记，standard 至少 1 个独立组的亲历笔记。推荐地点至少有一条可追溯可信来源；它们展示排队、口味、现场感受等主观结论时，至少使用 1 篇合格亲历 UGC。
8. 所有可发布地点均进入精确 POI 图片处理流程：逐图确认归属与发布范围，把合格候选落地为本地资产。只有 `research.image_batch.status=complete` 才结束调研；精确搜索后仍无可用图片的地点记入 `failed_place_ids` 并保持可见空值。core 地点图片覆盖 100%，已排定与备选 core/standard 地点覆盖率至少 80%；结构化例外只留在工作包。
9. 点点出现纯页面控制或导航故障时，按适配器完成运行时预检、受支持恢复与同一 Chrome 可见地址栏降级；技术恢复期间保存研究队列，不要求用户代输关键词或复制回答。页面明确需要登录、验证码或安全认证，或所有原帖回读适配器都在等待这类账户操作时，将研究状态设为 `blocked_user_action`，请用户完成对应认证并继续官方调研。恢复访问后从已保存的研究队列继续。用户当次明确允许跳过点点时，在工作包中保留覆盖记录。
10. 在 `research.status=complete` 后，只从可发布的地点收集选择 `scheduled` 节点进入正式排线；用户改选备选或推荐地点时，重新检查动线、时间、住宿、餐饮与预算。

### 5. 建立单一事实源

按 [work-packet-schema.md](work-packet-schema.md) 建立包含 `research`、`travel_inventory`、结构化旅行者/已订交通与 `update_control` 审计的 `work-packet v6.2`。先按已确认的授权状态与交付目标将图片下载到工作包目录，形成 `asset_ref + asset + publication_rights`，再验证这一份物化后的单一事实源：

```bash
python3 scripts/materialize_image_assets.py <work-packet.json> \
  --output <materialized-work-packet.json> \
  --rights-basis <已确认授权状态> \
  --rights-note "<实际授权依据>" \
  --scope <notion|feishu|markdown>
python3 scripts/validate_trip_plan.py packet <materialized-work-packet.json>
```

多个交付目标分别追加 `--scope`。`source_url` 与原帖链接继续承担溯源；三端发布只消费经过字节校验的本地资产。完成工作包验证后进入发布。

### 6. 从地点库规划行程

按地理聚类、营业/预约窗口、天气、体力、用餐时间、住宿和返程边界排线。

- 移动事件必须表达：什么时间、从哪里出发、什么交通方式、预计什么时间到哪里、做什么。
- 原地活动可省略不适用的出发地、交通和到达时间，但必须有时间、地点和动作。
- 到店用餐写具体店名，自备餐和机上餐写实际安排；行程开始前已结束的餐次不规划、不留空占位。
- 当天时间线以真实最后事件收束；晚餐与其他用餐同为普通路线节点。结合营业、亮灯或演出时段、交通与回程、驾驶疲劳和体力，决定晚餐后安排夜景、亮灯景点、散步、演出、购物、夜宵、继续赶路或返回休息；每晚是否延伸由当日条件决定。
- 为存在明确必要性的酒店或餐厅增加备选，并同时记录触发条件与原因。
- 为真实存在的天气、交通、预约或客流风险设置带触发条件的 Plan B。
- 多人行程以 `travelers[]` 区分每位旅行者，已订航班/车次以 `transport_bookings[]` 精确关联 `traveler_ids`、出发/到达城市与时间。只有同一旅行者的时间或城市无法闭合时才判定冲突。

天气读取 [weather-rules.md](weather-rules.md)，可使用：

```bash
python3 scripts/weather_lookup.py resolve --city <城市> [--province <省份>]
python3 scripts/weather_lookup.py fetch --city <城市> --date <YYYY-MM-DD> [--province <省份>]
```

### 7. 写成固定母版

读取 [document-style.md](document-style.md) 的诗意标题规则，从已调研的目的地典故/文化/地貌与已排定的核心体验中生成候选，选出“文化或地理锚点｜本次旅程画面”的定稿。然后将文档固定为：

1. `行程规划`
2. `Tips`
3. `地点收集`
4. `check List`
5. `支出`

每日使用 70/30 双栏。左栏呈现六要素时间线和执行备注；右栏依次呈现天气、适用的住宿、餐次与当天要做。选用路线图时放在分栏下方。

### 8. 可选偏好档案检查点

profile 的偏好档案模式为 `opt_in` 且存在合格候选时，按 [user-preferences.md](user-preferences.md) 执行一次简短询问：优先在用户反馈完整草案后的自然停顿点询问；没有草案反馈环节时，在首次发布前询问。整次任务最多主动询问一次、最多展示 5 个候选。

- 将候选按 ID 分行总结，说明分类、陈述、适用范围与必要例外，让用户逐项选择。普通项可以在一个回答中批量选择，敏感项必须从“全部加入”中拆出并逐项单独确认。
- 用户拒绝、跳过或未响应时，继续当前旅行的渲染与原定发布，本任务不再询问。
- 用户确认后，偏好档案保存在 Skill 目录之外。Notion 使用原生 database，飞书使用 Base，本地使用 Markdown 与私有 JSON；多平台场景先确定一个 canonical。
- 写入前回读最新 revision，写入后再次回读并验证记录和语义哈希。首次建档只在 canonical 回读通过后使用 `preference_registry.py set` 登记指针；只有两次回读都通过才能报告已保存且下次可自动载入。偏好档案或注册表写入失败不阻止旅行主文档发布。
- `profile_managed` 模式继续使用 profile 中的配置，不自动发起外部偏好档案写入询问。

### 9. 渲染、发布与回读

按目标平台读取 [platform-publishing.md](platform-publishing.md) 和 [database-schemas.md](database-schemas.md)。从同一工作包渲染：

```bash
python3 scripts/render_trip_plan.py <work-packet.json> --platform local --output <plan.md>
python3 scripts/render_trip_plan.py <work-packet.json> --platform notion --output <notion-content.md>
python3 scripts/render_trip_plan.py <work-packet.json> --platform feishu --output <feishu-content.xml>
```

- Notion：先验证 artifact，再生成确定性发布包；页面标题、正文及地点/支出原生数据库均逐项消费该发布包，图片由本地资产创建原生文件上传。
- 飞书：每次旅行创建一个独立 Base，内含“地点收集”与“支出”两张表；图片由本地资产上传到附件字段并回读 `file_token`；稳定嵌入时使用原生 Base 引用块，链接降级时以同一 Base 的对应视图作为唯一数据入口。
- 本地 Markdown：用表格和相对本地图片实现静态、可读的语义等价展示，并交付所引用的资产目录。
- 更新已有产物时先执行 `update_control`：`full` 可更新整份行程，`partial` 只写 `allowed_sections`。`frozen_sections` 在发布前后与 `baseline_section_sha256` 比较，确认未发生语义漂移。

```bash
python3 scripts/validate_trip_plan.py document --platform notion --packet <work-packet.json> <notion-content.md>
python3 scripts/notion_publish_bundle.py <work-packet.json> \
  --artifact <notion-content.md> \
  --output <notion-publish-bundle.json>
```

发布后保存主页 fetch、两个 database fetch 与全量 query 快照，使用 `scripts/validate_notion_live.py` 回读。验证器实际读取 Notion 托管图片并比对哈希、MIME、字节数与尺寸；飞书回读附件 token 并用当前身份下载或预览。相应平台门禁退出码为 `0` 时，文档进入完成交付状态。

### 10. 验收

读取 [quality-gates.md](quality-gates.md) 并运行：

```bash
python3 scripts/validate_trip_plan.py document --platform local --packet <work-packet.json> <plan.md>
python3 scripts/validate_trip_plan.py document --platform notion --packet <work-packet.json> <notion-content.md>
python3 scripts/validate_trip_plan.py document --platform feishu --packet <work-packet.json> <feishu-content.xml>
```

Notion 线上产物再运行：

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

交付链接或路径。只补充会影响用户下一步的变化或限制，按 [旅行写法](traveler-writing.md) 通读。
