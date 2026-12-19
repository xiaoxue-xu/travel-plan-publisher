# Third-Party Notices

本仓库的 MIT 许可证适用于仓库中由维护者原创且有权许可的代码和文档。它不自动授予任何第三方软件、服务、商标、API、网页内容、UGC、商品数据、天气数据、城市代码或图片的权利。

本项目与下列第三方无隶属、赞助或背书关系。产品和公司名称可能是其各自权利人的商标。

## FlyAI and Fliggy

- 本 Skill 可选调用用户自行安装和配置的 FlyAI CLI，以只读方式发现航班、酒店、POI/门票、图片候选和预订落地页。
- FlyAI、飞猪/Fliggy 及相关名称和标识属于其各自权利人。
- FlyAI CLI、API、目录、库存、价格、图片和跳转链接受 FlyAI/飞猪的许可、服务条款、开发者规则和动态商品条件约束，不属于本仓库 MIT 许可的内容。
- 本仓库不分发 FlyAI API Key。用户必须使用自己的账号与凭证，并在落地页重新确认价格、库存、退改、付款和推广归因状态。
- 参考：<https://open.fly.ai/>、<https://open.fly.ai/docs>。

## AMap / 高德地图

- 路线规划、静态地图、专属地图与导航由高德提供。用户自备访问凭证。地图和路线数据的使用、署名与分享范围遵循服务提供方的规则。
- 生成专属地图或联网查询前，确认可以向高德传送相应行程信息。可选二维码依赖 qrcode，仓库不分发该依赖。
- 参考：<https://lbs.amap.com/>、<https://pypi.org/project/qrcode/>。

## Redbook CLI

- 本 Skill 可选兼容 `lucasygu/redbook`，用于用户已登录会话下的小红书身份确认、搜索和原帖只读回读。
- Redbook CLI 本身不在本仓库中分发，其代码与使用受上游仓库声明的许可证和条款约束。
- 参考：<https://github.com/lucasygu/redbook>。

## Xiaohongshu / RED

- 小红书、RED 及相关名称和标识属于其各自权利人。
- 点点 AI 回答、搜索结果、原帖正文、作者信息、互动数据和图片均来自第三方平台或内容创作者，不因被本 Skill 检索、引用或下载而进入 MIT 许可范围。
- 用户须通过自己的已授权账号访问，并遵守平台规则、访问频率限制、内容权利和隐私要求。
- 原帖链接只用于溯源。将 UGC 图片发布到 Notion、飞书或本地文档前，仍须核验图片与 POI 的关联、内容授权和目标发布范围。
- 参考：<https://www.xiaohongshu.com/>。

## China Weather / weather.com.cn

- 本 Skill 可从中国天气网 `weather.com.cn` 获取中国境内的城市级天气快照。
- 网站内容、预报、接口响应和城市标识数据受其来源方的权利和使用条款约束，不属于本仓库 MIT 许可的内容。
- 参考：<https://www.weather.com.cn/>。

### City-code data exception

`assets/china-weather-city-codes.json` 是用于天气查询解析的第三方城市代码数据集合。**除非其原始来源条款明确允许，否则该数据文件不在本仓库的 MIT 许可范围内。** 仓库中保留该文件不代表维护者对数据版权、完整性、长期可用性或再分发权作出保证。再使用或再分发前，使用者应核验数据来源、最新状态和适用条款；无法确认时，应自行从获授权的来源生成替代映射。

## Notion

- Notion 名称和标识属于 Notion Labs, Inc. 或其关联权利人。
- 本 Skill 生成 Notion 兼容内容并可通过用户已授权的连接创建页面和数据库；Notion API、账号数据和托管文件受 Notion 条款约束。
- 本仓库不分发 Notion 令牌，也不授予对 Notion 服务或用户工作区数据的权利。
- 参考：<https://developers.notion.com/>。

## Feishu / Lark

- 飞书、Feishu、Lark 及相关名称和标识属于其各自权利人。
- 本 Skill 生成飞书兼容文档和多维表结构，并可通过用户已授权的工具创建文档、Base 和附件。
- 飞书/Lark API、账号数据、云文档和托管附件受其平台条款约束；本仓库不分发访问令牌。
- 参考：<https://open.feishu.cn/>、<https://open.larksuite.com/>。

## Your responsibilities

使用者负责为自己的账号、访问方式、数据收集、引用、图片使用、文档发布和预订行为取得必要授权，并遵守适用法律及第三方条款。如第三方条款与本 Skill 示例或说明不一致，以第三方当前有效条款为准。
