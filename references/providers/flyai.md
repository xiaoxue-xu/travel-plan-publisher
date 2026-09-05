# FlyAI 只读实时商品 Provider

将 FlyAI 作为飞猪 OTA 实时商品候选 Provider，用于航班、普通酒店、万豪酒店和景点/门票的价格、库存线索、图片与预订落地页发现。契约版本为 `flyai-cli-v1`；当前已验证 CLI 为 `@fly-ai/flyai-cli 1.0.16`。它提供高优先级的动态商品候选，不替代景区、交通运营方、酒店集团或政府渠道发布的政策事实。

## 1. 来源定位与优先级

官方说明 FlyAI 可访问飞猪的官方目录和动态库存，并提供可预订结果；场景化搜索覆盖酒店、航班、POI 与本地服务。由此将它用于以下动态字段：

- 当前可售航班、航段、时刻、舱位与报价候选。
- 酒店、万豪酒店、房价、区位、评分、图片与详情页候选。
- POI、门票商品、图片与预订落地页候选。

来源优先级按 claim 类型区分：

1. 安全、证件、开放时间、预约规则、退改政策、酒店会员权益等政策事实：对应官方主体优先。
2. 当前 OTA 商品、价格、可售线索与落地页：FlyAI 实时结果为高优先级候选，并记录查询时间。
3. 排队、体验、动线、口味和现场感受：合格小红书原帖优先。

FlyAI 与官方政策冲突时，不用 OTA 商品描述覆盖官方规则。官方 FAQ 明确说明实时库存类商品价格波动较大，部分响应可能没有价格，应通过返回的 `jumpUrl` 查看飞猪详情页最新报价。因此所有金额都是“查询时快照”，不是锁价、库存承诺或预订结果。

官方依据：

- [FlyAI 首页：飞猪官方目录与动态库存](https://open.fly.ai/)
- [FlyAI 文档概览：酒店、航班、POI 搜索范围](https://open.fly.ai/docs)
- [FlyAI FAQ：动态价格与 jumpUrl 临场复核](https://open.fly.ai/docs/faq)

## 2. 能力探测与只读边界

先运行 `flyai --help`，再完整读取目标子命令的当前 skill reference，并以本机 `<command> --help` 复核真实参数；CLI 与文档不一致时以本机可执行版本为调用边界，记录差异，不猜测参数。只使用：

| 能力 | CLI | 必需的主要输入 | 典型输出 |
|---|---|---|---|
| 航班 | `search-flight` | 出发地；通常补目的地、出发日期 | 航段、起降时间、航班号、价格、`jumpUrl` |
| 普通酒店 | `search-hotel` | 目的地；需要比较价格时补入住/退房日 | 名称、地址、价格、图片、`detailUrl` |
| 万豪酒店 | `search-marriott-hotel` | 目的地；需要比较价格时补入住/退房日 | 万豪体系酒店、价格、图片、`detailUrl` |
| POI/门票 | `search-poi` | 城市；可补关键词/分类/等级 | POI、门票信息、图片、`jumpUrl` |

本 Provider 只搜索、读取和保存私有查询快照。不得调用预订、下单、支付、领券、登录代办或其他交易动作；不得把返回链接的存在写成“已预订”。用户点击落地页后的价格、库存、退改和支付条件必须在飞猪页面重新确认。

随 Skill 打包的 `scripts/flyai_lookup.py` 提供上述四类查询的只读规范化入口。它只探测已经安装的 CLI，不内嵌 FlyAI 依赖或 Key；优先使用 CLI 同目录或本机已安装的 Node.js 22+ 直接执行入口，避免 launcher 绑定旧 Node。调用始终使用参数数组，不经过 shell。

```bash
python3 scripts/flyai_lookup.py flight --origin 北京 --destination 上海 --dep-date 2026-10-15
python3 scripts/flyai_lookup.py hotel --dest-name 杭州 --check-in-date 2026-10-15 --check-out-date 2026-10-16
python3 scripts/flyai_lookup.py marriott-hotel --dest-name 上海 --check-in-date 2026-10-15 --check-out-date 2026-10-16
python3 scripts/flyai_lookup.py poi --city-name 敦煌 --keyword 莫高窟
python3 scripts/flyai_lookup.py --output-format work-packet-query --query-id TIQ001 hotel --dest-name 杭州 --check-in-date 2026-10-15 --check-out-date 2026-10-16
```

脚本 stdout 只输出规范化 JSON；不会输出原始响应、完整 stderr、环境变量、Key 或 Authorization。需要保存原始 stdout/stderr 作为私有审计时，应由受控的上层调用器分别捕获 FlyAI CLI 输出，并按第 3 节执行脱敏和访问控制；规范化脚本本身不复制凭证边界外的数据。

`--output-format work-packet-query --query-id <ID>` 可直接输出 work-packet v6.2 的单条 `travel_inventory.queries[]` 记录：查询入参保留适配器 snake_case 以便重放，结果记录 ID 按 `<query-id>:R001` 生成并在多次查询间保持全局唯一，Provider `stable_id` 单独保留。

## 3. 认证、存储与推广归因边界

FlyAI 官方快速开始要求从 Console 获取正式 API Key，并用以下命令配置；官方只承诺更高调用额度与更稳定服务：

```bash
flyai config set FLYAI_API_KEY "your-key"
```

通用版先以只返回 `configured / unconfigured` 的方式探测本地配置状态。尚未配置时，引导用户在 FlyAI Console 取得自己的 Key，并在其本机终端执行上述官方命令；配置完成后运行一条最小只读查询，确认 CLI、Node 运行时与认证链可用。Key 在本地终端输入，无需发送到对话中。

配置了个人私密运行时的 profile 从安装实例 `private/runtime-profile.json` 静默读取 Key，并只向当前 FlyAI 查询子进程注入 `FLYAI_API_KEY`。私密运行时权限固定为 `0600`，升级时由安装器迁移到新实例，构建包、构建清单和备份均不携带该文件。

FlyAI 当前未配置、无可用 Key 或查询链暂不可用时，记录 Provider 状态与原因，继续使用官网、官方微信公众号、合格小红书 UGC，以及用户当次授权的其他机酒门票来源。此时 FlyAI 专属价格、商品图片、推广落地页与支出预订链接保持空值。

已安装 CLI 1.0.16 的本地静态检查显示：隐藏的 `config set` 将本地设置写入 `~/.flyai/config.json`，请求链路把所选授权值放入 HTTP Authorization；同时另带 `x-ff-ctx` 用于风控、滥用检测和客户端环境一致性校验。密钥、完整 Authorization、配置文件内容和完整调试请求头不得进入工作包、日志或交付文档。不要用 `config get`、打印环境变量或未脱敏的 debug 输出探测密钥。

正式 API Key 同时承担推广者身份识别与自动归因入口。FlyAI 官方推广者指南给出的流程是：完成推广者入驻并在 Skill 中配置正式 API Key，用户购买 Skill 推荐商品后，系统自动完成佣金归因；未配置正式 Key 的体验模式不支持推广者身份识别。Key 仍是私密凭证，不得分发、写入工作包或随预订链接公开。

佣金资格按品类记录，不把自动归因能力写成单笔收益保证：

- 酒店和度假类商品：`commission_eligibility=provider_reported`。官方表述为目前大部分此类商品支持分佣，具体订单仍以支付、归因、交易完成和控制台收益记录为准。
- 航班、火车等交通类商品：`commission_eligibility=not_supported`。官方明确交通类暂不参与分佣。
- POI/景点门票或返回品类无法可靠判定时：`commission_eligibility=unknown`；除非商品或控制台明确归入支持的度假类，不自行推断。
- 体验模式或无法确认使用正式 Key 时，记录 `promotion_identity_status=unavailable|unknown`，不得声称已完成推广者识别。

预订链接可由配置正式 Key 的查询链路返回并参与系统归因，但不得承诺点击即有佣金、每笔订单必得佣金或具体佣金金额。最终以 FlyAI 控制台的已归因订单与收益状态为准。

官方依据：

- [FlyAI 快速开始：API Key 用于额度与稳定性](https://open.fly.ai/docs/quickstart)
- [FlyAI 推广者指南：正式 Key 身份识别、自动归因与分佣品类](https://flyai.open.fliggy.com/docs/partner)
- [飞猪推广平台：推广位、取链与推广订单接口](https://open.alitrip.com/docs/api.htm?apiId=69994)
- [飞猪推广订单：佣金金额、状态与跟踪字段](https://open.alitrip.com/docs/api.htm?apiId=63469)

## 4. 统一只读契约

每次查询把 stdout 与 stderr 分开保存，不改写原始单行 JSON，并在同一私有查询目录记录：

```text
flyai.search(kind, input)
  -> audit{
       provider: "flyai",
       contract_version: "flyai-cli-v1",
       cli_version,
       command,
       structured_input,
       queried_at,
       finished_at,
       exit_code,
       stdout_snapshot_ref,
       stderr_snapshot_ref,
       json_parse_status,
       business_status,
       business_message,
       item_count,
       system_message?,
       promotion_identity_status: "available|unavailable|unknown",
       commission_eligibility: "provider_reported|not_supported|unknown"
     }
  -> items[]
```

成功必须同时满足：退出码为 0、stdout 是有效 JSON、`status == 0`、`message == "success"`、`data.itemList` 是数组。无结果与调用失败分开记录；`systemMessage` 允许为空。不要只凭退出码判定数据可用。

### 4.1 规范化字段

所有映射以实际存在的字段路径为准，并保留原始路径：

| 规范字段 | 航班 | 普通/万豪酒店 | POI/门票 |
|---|---|---|---|
| `name` | 航司 + 航班号或行程摘要 | `name` | `name` |
| `stable_id` | 航班号 + 出发时间组合 | `shId` / `shid` 或可追溯派生 ID | `id` 或可追溯派生 ID |
| `city` | 到达城市 | 查询入参 `dest_name` | 查询入参 `city_name` |
| `price` | `ticketPrice` 或实际价格字段 | `price` | `ticketInfo.price` 或实际价格字段 |
| `image_url` | 实际非空图片字段 | `mainPic` | `mainPic` 或实际非空图片字段 |
| `booking_url` | `jumpUrl` | `detailUrl` | `jumpUrl` |
| `schedule` | `journeys[].segments[]` | 入住/退房查询条件 | `ticketInfo.priceDate` 等实际日期字段 |
| `queried_at` | 本次带时区查询时间 | 本次带时区查询时间 | 本次带时区查询时间 |

价格缺失时保留 `null`，记录 `price_status=detail_page_required`，不得补零、猜价或沿用旧价格。图片仅在 URL 实际返回、地点一致且发布方式允许时作为候选；其权属与可发布性仍按图片证据规则核验。`jumpUrl` / `detailUrl` 原样保存为预订落地页，不解短链、不改写追踪参数；按查询身份与商品品类记录佣金资格，不承诺单笔佣金。

打包适配器的 `items[]` 与 work-packet v6.2 结果同形：包含 `id/provider/kind/stable_id/name/city/status/price/image_url/booking_url/raw_field_paths`。`price` 固定保留 `raw/amount/currency/unit`；Provider 未返回稳定 ID 时，用类型、名称与城市生成带 `derived:` 前缀的可审计 ID，并在 `raw_field_paths.stable_id` 标明派生口径。航班名称和稳定身份由多字段组合时保留路径数组；POI 只返回详情链且没有明确票务商品信号时标为 `informational`。

## 5. 规划应用

1. 先用用户已确认的日期、城市、人数/房晚和核心偏好构造最小结构化查询。
2. 对进入候选池的商品记录查询条件、查询时间、金额原文、货币/计价单位、链接和原始字段路径。
3. 价格或库存影响关键决策时，在用户准备预订时重新查询，并把旧结果标记为历史快照；不为所有行程统一安排临行刷新。
4. 将 FlyAI 用于候选发现、实时比价和落地页跳转；开放政策、预约规则、退改、会员权益仍回到对应官方来源核验。
5. FlyAI 是共享默认的 OTA 动态库存源。商品、价格、可售线索、图片和跳转链接写入 `travel_inventory`；图片归属等需进入可追溯证据链的 claim 使用 `source_type=commercial_inventory` 与 `channel=flyai`。其他 OTA 仍依当次用户授权接入。

## 6. 已知动态性与字段漂移

- CLI、skill reference 和服务响应可能独立升级；每次任务记录 CLI 版本并复核帮助。
- 价格、库存、排序、短链和图片 URL 会变化，链接可失效。
- 响应字段可能与文档示例漂移，例如价格字段或 POI 图片字段改变；适配器必须按真实响应映射并保留字段路径。
- 万豪专用搜索提供万豪体系候选，但品牌字段可能缺失；不能仅凭空 `brandName` 否定结果，也不能只凭名称推断会员权益。
- FlyAI 的“可预订结果”是查询时商品能力描述，不构成成功预订或履约保证。
- 推广归因能力来自正式 API Key 与推广者资格，但单笔佣金仍受商品品类、订单支付、归因和交易状态影响；仅以控制台记录确认收益。
