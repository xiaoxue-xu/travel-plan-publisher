# 每日路线图和高德导航

先排好当天去哪里，再挑出需要导航的路段。自驾选停车场入口，步行选实际进出的门。把同一地点的连续活动合成一站，折返时保留再次到达的顺序。候选地点留在地点收集里。

## 把路线和日程对齐

在需要地图的日期添加 `day.route_map`。用高德核对城市、分店、入口、POI ID 和 GCJ-02 经纬度。下面是虚构的字段示例。

```json
{
  "coordinate_system": "GCJ-02",
  "stops": [
    {"event_id":"a","endpoint":"origin","name":"甲站","poi_id":"TESTA","lon":110,"lat":30},
    {"event_id":"a","name":"乙园","poi_id":"TESTB","lon":110.01,"lat":30,"mode":"driving"},
    {"event_id":"b","name":"丙门","poi_id":"TESTC","lon":110.01,"lat":30.01,"mode":"walking"}
  ]
}
```

每站引用当天 timeline 的事件 ID，按行程顺序排列。首站可取移动事件的 origin，其余站取 destination。实际入口与活动名称不同时，在事件写 navigation_name 或 origin_navigation_name，地图用入口名。第二站起，mode 表示从上一站到本站的交通方式。

每天选一段连续的驾车、步行路线。乘机或高铁的日子可从到达站开始。少于两站、关键入口没查清时，保留当天文字行程，省略 route_map。

## 生成图片和逐段导航

在 Skill 目录运行，工作包和所有输出放同一目录，输出文件用新名字。

```sh
python3 scripts/route_maps.py build plan.json --output mapped.json
```

默认离线生成逐段高德导航链接。打开链接时，高德会收到起终点的名称和坐标。需要道路图且允许将路线坐标发给高德时，通过环境变量 `AMAP_MAPS_API_KEY` 注入有路径规划和静态图权限的 Web 服务 Key，再运行：

```sh
python3 scripts/route_maps.py build plan.json --online --output mapped-road.json
```

程序逐段请求高德路径规划，用道路轨迹和站点编号生成[高德静态图](https://lbs.amap.com/api/webservice/guide/api/staticmaps/)，图片存入工作包的 `assets/routes/`。ready 包含图片、里程、预计耗时和导航链接。缺少 Key、服务无结果、超过 10 站或静态图装不下时，links_only 只提供逐段导航。正文直接写地点、交通方式和已取得的里程耗时。

## 可选的高德专属地图

用户希望在高德里保存、调整行程，并同意提交标题、日期、地点和坐标时，先导出[高德 MCP](https://lbs.amap.com/api/mcp-server/application-case/travel-planning-case) 请求。

```sh
python3 scripts/route_maps.py request mapped-road.json --output request.json
```

用已连接的高德 MCP 调用 request.json 中的 name 和 arguments。将同一次调用返回的 result（含 content）或完整 JSON-RPC 响应保存为 response.json。保留原始请求用于核对。此步骤创建的是按天分组的站点地图，实际导航使用每天的分段链接。

```sh
python3 scripts/route_maps.py attach mapped-road.json --request request.json --response response.json --output final.json
```

安装了可选的 qrcode（测试版本 8.2）时会生成二维码，否则保留原生入口。没有 MCP 时直接使用上一步的工作包。Key 只放环境变量，工作包、请求、响应和二维码留在私人目录。

用户指定圆周旅迹时，优先复用已有行程链接与平台正式支持的导入或编辑工具。仅在用户允许的情况下用已登录浏览器操作；回读分日站点、交通方式和会合点后再分享。原地图无法原地更新时，按新路线生成并核实新链接，保留原图。

## 改行程和交付

改动后同步更新停靠点，再运行 build。日期、标题、站点变化后，重新申请需要的专属地图。运行工作包校验，传入工作包目录以核对图片内容、相对路径和摘要。校验会逐段重算导航链接，并检查日程、顺序、交通方式及专属地图是否匹配。

打开最终文档，逐日对照路线编号、道路、入口和文字顺序，保留地图署名。按平台使用允许发布的图片范围。抽查驾车和步行链接，确认终点和模式。交付二维码前在手机试扫，检查打开的行程和分日站点。手机端尚未实测时，在交付说明里写清验证范围。
