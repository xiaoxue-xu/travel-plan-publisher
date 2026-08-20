# 城市级天气规则

## 1. 规划时快照

天气信息是行程规划当次的快照。工作包记录查询日期、行程日期、来源、温度和来源已明确给出的天气状态，渲染器据此生成文档内容。

规划当次快照完成天气信息闭环。`tips.recheck_items` 用于预订、票务、营业或权益等可执行复核，规划阶段不创建“出发前 72 小时 / 24 小时刷新天气”任务。用户之后发起新的天气查询时，以新查询生成新快照。

## 2. 数据源与粒度

中国境内天气使用中国天气网：

```text
https://www.weather.com.cn/weather40d/{city_code}.shtml
```

查询粒度为城市：例如“杭州淳安县”使用杭州城市代码。展示名称可保留实际行程标签，例如输出“杭州淳安县”。渲染器优先读取按日、按城市引用的可选展示标签 `day.city_display_names[city_id]`，并兼容 observation 或 city 上的展示标签；缺省时使用 `city.name`。展示标签只影响文案，天气请求始终使用 `weather_city_name` 和 `weather_code`。

城市代码资源位于 `assets/china-weather-city-codes.json`。同名城市结合省份消歧，直辖市各区统一归一到直辖市。

港澳及海外行程使用当地官方气象来源；可靠来源缺失时显示城市链。

每条 `available` observation 独立引用一条 `official + website + fact` 证据。证据与观测按以下五项一一对齐：

1. `evidence.url` 与 observation `source_url` 指向同一来源页。
2. `evidence.claim` 明确包含该 observation 的城市名。
3. `evidence.claim` 明确包含 `forecast_for` 的 ISO 日期，例如 `2026-09-10`。
4. `evidence.checked_at` 与 `queried_on` 一致。
5. observation 包含 `condition` 时，`evidence.claim` 也明确包含同一天气状态。

不同城市或不同行程日的观测使用各自对应的证据引用，使验证器可以同时核对城市、日期和来源。

## 3. 40 日边界

查询当天为 `D0`。

- `D0–D39`：显示已经查到的城市温度；来源同时提供天气状态时按固定映射显示 emoji。
- `D40` 及以后：显示城市链。
- 行程日期待定：显示城市链。
- 某个途经城市暂无完整预报：该城市只显示名称，已查到的其他城市继续显示温度。
- 当天全部途经城市均暂无完整预报：该日使用 `unavailable` 并显示城市链，其他内容继续规划和发布。

来源仅提供温度时，保留温度并将 emoji 留空。来源提供天气状态时，通过下表映射 emoji，工作包和渲染结果使用同一映射。

## 4. Tips 天气证据链

Tips / Plan B 中的具体天气状态使用结构化证据引用：

- `tips.contingencies[].day_id` 指向该天行程。
- `tips.contingencies[].weather_evidence_ids` 指向该 day 的 `sidebar.weather.observations[].evidence_id`。
- trigger 明确写出证据对应的城市和天气状态。该状态与 observation `condition` 相同，emoji 也由这一 `condition` 映射。
- 当来源只提供温度时，Tips 使用可执行的通用现场条件，例如“若现场出现持续降雨并影响步行安全”。这类现场条件表达运行时风险，`weather_evidence_ids` 可留空。

这条证据链使天气状态文字、emoji 和 Tips 条件共用同一份、同城市、同日期的规划快照。

## 5. 城市序列

每天从时间线提取所有城市，按首次出现顺序去重。

- 同城：`上海☁️25℃~30℃`
- 两城：`上海☁️25℃~30℃——杭州淳安县☀️22℃~33℃`
- 多城：按实际行程顺序用 `——` 连接所有城市展示标签。
- 部分城市有值：`上海☁️25℃~30℃——杭州`。
- 城市链：`上海——杭州淳安县`

温度顺序固定为 `最低温℃~最高温℃`。

## 6. emoji 映射

按从上到下的优先级匹配，复合天气选择对行程影响更大的状态：

| 天气状态关键词 | emoji |
|---|---|
| 雷暴、雷阵雨、雷 | ⛈️ |
| 暴雪、大雪、中雪、小雪、雨夹雪、雪 | 🌨️ |
| 暴雨、大雨、中雨、小雨、阵雨、雨 | 🌧️ |
| 雾、霾、沙尘、扬沙 | 🌫️ |
| 阴、多云 | ☁️ |
| 晴 | ☀️ |
| 其他或空状态 | 空 |

## 7. 工作包状态

| 状态 | 含义 |
|---|---|
| `available` | D0–D39 且至少一个途经城市有完整温度数据；其余城市保留名称 |
| `omitted_no_date` | 行程日期待定 |
| `omitted_out_of_range` | D40 或以后 |
| `omitted_past_date` | 行程日早于查询日 |
| `unavailable` | 来源请求、城市代码或完整预报暂无可用数据；显示城市链并继续发布 |

`available` 时工作包保留结构化温度和可用状态，格式化字符串由渲染器生成。
