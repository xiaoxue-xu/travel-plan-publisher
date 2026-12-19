# 地点库与支出库

## 1. 数据组织

- 每次旅行创建独立数据资源，不复用旧旅行的地点库或支出库。
- Notion：在旅行页下创建两个数据库，地点库使用 gallery，支出库使用 table。
- 飞书：创建一个 Base，内含“地点收集”和“支出”两张表；前者使用 gallery，后者使用 grid。
- Markdown：使用确定性表格和工作包内相对图片资产做语义等价降级。

## 2. 地点收集字段

| 字段 | 条件 | Notion | 飞书 Base | 内容 |
|---|---|---|---|---|
| 地点 | 必选 | TITLE | 主字段 text | 具体地点名，主键 |
| 地区 | 多城市/多地区时 | SELECT | select（单选） | 区分不同城市或地区 |
| 分类 | 必选 | SELECT | select（单选） | 景点、住宿、商场、美食等，允许动态扩展 |
| 安排情况 | 必选 | SELECT | select（单选） | 由 `planning_role` 映射为已安排、备选、推荐 |
| 标签 | 必选 | MULTI_SELECT | select（多选） | 客观指标与主观体验特征 |
| 推荐程度 | 按需 | SELECT | select（单选） | recommendation：优先体验、值得考虑、顺路体验 |
| 适合时段 | 按需 | RICH_TEXT | text | best_time：亮灯后、开园首小时等 |
| 建议耗时 | 按需 | RICH_TEXT | text | suggested_duration：如 1–2 小时 |
| 核心体验 | 按需 | RICH_TEXT | text | core_experience：一句写出值得来的原因 |
| 导航 | 按需 | URL | url | navigation_url：核对入口的 HTTPS 导航链接 |
| 适用情境 | 必选 | RICH_TEXT | text | 说明该地点适合的需求、时段或触发条件 |
| 备注/攻略 | 可空 | RICH_TEXT | text | 游玩、点单、入口等注意事项，可附来源链接 |
| 预约情况 | 任一地点需预约时全库创建 | RICH_TEXT | text | 买票、入园、时段和操作方式 |
| 停车建议 | 必选但值可空 | RICH_TEXT | text | 停车场、入口、充电或替代方案 |
| 图片 | 值可空 | FILES | attachment | 1–3 张逐图确认地点关联且适合发布的官方、合格 UGC 或 FlyAI 商品图 |

只有一个城市/地区时省略“地区”字段。所有地点都无需预约时省略“预约情况”字段。地点收集展示漏斗中全部保留地点，不只展示已排入正文的地点。

按需列有值时才创建。地点多时设 `places_database.group_views=true`，保留全部地点画廊，增加按安排情况和实际分类筛选的同库视图。卡片优先露出图、名称、推荐程度和时段，详细攻略放入地点详情。推荐程度与是否排入行程分开判断。

### 角色与语义

| `planning_role` | 可见值 | 含义 |
|---|---|---|
| `scheduled` | 已安排 | 已进入正文时间线、入住或就餐安排 |
| `fallback` | 备选 | 在明确条件触发时替代当前安排 |
| `recommended` | 推荐 | 本次未排入，但对用户仍有独立选择价值 |

`适用情境` 用正向、面向选择的表达，例如“适合雨天半日室内行程”或“适合晚到且次日早出”。原始候选的排除原因只保留在内部调研审计。

### 标签词表

每次旅行从实际材料建立一份受控词表，区分“可直接核验的客观指标”和“需要 UGC 支撑的主观体验”。同义表达归并为一个标准标签，标签只承担快速画像，复杂攻略写入“备注/攻略”。发布前同时检查本次词表规模、平台可用选项数和每条记录的标签数，在保留语义的前提下优先复用现有规范词。

### 内部字段

工作包可额外保留 `id`、`sort_order`、`evidence_ids`、兼容读取的 `selected` 和图片来源绑定。这些是调研与验证字段，默认不发布为用户可见列。`planning_role` 和 `suitability_note` 分别映射到“安排情况”和“适用情境”。

图片绑定保留 `source_kind`、`place_ref`、`matched_place_name`、`matched_city`、`visual_review`。小红书图再保留 `source_image_index + source_image_id(file_id)`；FlyAI 图再保留 `inventory_result_ref`。地点收集的每条记录都经过精确 POI 图片搜索与匹配流程；逐图复核为 `accepted`、授权范围包含目标平台、且 `asset_ref + asset` 与本地文件一致的图片进入可见“图片”字段。无合格图片时留空，检查过程保留在工作包。`source_url` 仅用于溯源和重新获取。

## 3. 支出字段

| 字段 | Notion | 飞书 Base | 规则 |
|---|---|---|---|
| 项目 | TITLE | 主字段 text | 如“上海丽思卡尔顿 2N”“门票 x5” |
| 预估支出 | NUMBER | number | 无法预估时留空，不填 0 |
| 实际支出 | NUMBER | number | 支付后填写；已完成时必填 |
| 分类 | SELECT | select（单选） | 参考交通、住宿、餐饮、门票/活动、购物、其他，可扩展 |
| 创建人 | PEOPLE | user | 发布时解析为当前平台用户 |
| 状态 | SELECT | select（单选） | 选项只有待办、已完成；创建默认待办 |
| 预订链接 | URL | url | 支出项目与 FlyAI 可预订结果精确匹配时，写入原样 `jumpUrl` / `detailUrl`；无匹配或不可预订项目留空 |

金额必须使用数值并单独保留币种，不在 NUMBER 中写“约 500 元”字符串。

工作包内部使用 `inventory_result_ref + product_ref + product_name` 校验预订链接与消费项目完全一致。不可预订项目和无精确匹配项目的四个绑定字段都使用 `null`。

## 4. Notion 发布

1. 创建旅行主页。
2. 创建地点 database，按动态规则生成 schema。
3. 创建 gallery view，使用 `COVER "图片"` 显示卡片封面，图片全空时可省略 COVER。
4. 为每个 `asset_ref` 执行 Notion 原生文件上传，图片属性引用上传结果，并保留哈希命名的稳定文件名。
5. 批量创建地点记录，回读检查数量、主键、文件类型与图片数量；对 Notion 托管 URL 实际 GET，重新计算哈希、MIME、字节数和尺寸后与发布包比对。
5. 创建支出 database 和 table view，写入记录并回读。

Notion 页面顺序要求通过分段发布实现：先发布至“地点收集”标题，追加地点画廊，再追加 check List 和“支出”标题，最后追加支出表。

## 5. 飞书发布

1. 每次创建独立 Base，名称与旅行标题关联。
2. 创建“地点收集”作为首张表，再创建“支出”表。
3. 先创建 select/multi-select 的全部选项，再写入记录。
4. 图片使用附件专用上传命令，不将附件伪装成普通文本 CellValue。对每条记录使用：`lark-cli base +record-upload-attachment --base-token <base-token> --table-id <table-id> --record-id <record-id> --field-id <图片字段ID> --file <asset_ref 解析后的本地路径> --as user`；多张图可重复 `--file`。
5. 创建 gallery/grid 视图后回读字段、记录和视图。附件回读需要得到非空 `file_token`，并通过当前身份的下载/预览能力验证可见性；可见性结果与本地资产哈希记入发布日志。
6. 无法稳定嵌入文档时，文档在“地点收集”和“支出”处链接同一 Base 的对应视图；不再复制普通表格。

实际执行时先读当前 `lark-base` 的字段、记录、附件与视图参考，以当前 CLI schema 为准，不在本 Skill 写死可能变动的命令 JSON。

## 6. Markdown 降级

- 地点：使用规定字段表格；图片列使用 `![caption](assets/...)` 引用工作包内的相对本地资产，必要时在表格后按地点展开图片。交付 Markdown 时连同其引用的 `assets/` 目录一起交付。
- 支出：使用七列表格；创建人写“当前用户”或用户明确姓名，预订链接无值时保持空单元格。
- 明确提示 Markdown 不是可交互数据库，不伪造视图功能。
