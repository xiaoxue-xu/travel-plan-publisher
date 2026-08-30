# Changelog

本文件记录 Travel Plan Publisher 的公开版本。公开历史从 `v3.0.2` 开始；此前仅在本地生产和验证的版本有意不纳入本仓库。

版本号遵循 [Semantic Versioning](https://semver.org/)。已发布版本通过独立 Git 标签与 GitHub Release 保留，不覆盖或复写历史发布。

## [3.1.1] - 2026-08-30

### Added

- 通用版新增可选的可复用旅行偏好流程：识别稳定候选、在自然检查点最多询问一次、逐项授权、敏感项单独确认。
- 新增 Skill 外部单一 canonical 偏好档案规范，支持 Notion 原生 database、飞书 Base 和本地 Markdown + 私有 JSON。
- 新增偏好档案验证器、语义哈希、删除 tombstone、冲突与凭证/原始对话拦截门禁。
- 新增权限收紧的本机 canonical 定位注册表，方便后续行程精确回读已确认档案，不在注册表保存偏好内容或凭证。

### Changed

- 工作包升至 `v6.1`，记录本次实际使用的偏好来源、档案修订号与已应用偏好 ID，并保留对 `v6.0` 的读取兼容。
- 公开发布流程增加真实偏好档案、私密运行时、缓存与本机路径拦截，发布包不包含用户个人数据。

## [3.0.2] - 2026-08-20

### Added

- 首个公开发行版本。
- 官方信息、小红书点点 AI、Redbook/浏览器原帖回读与 FlyAI 动态商品候选的分层调研方法。
- `work-packet v6` 单一事实源、地点/支出数据库结构和可追溯决策链。
- 本地 Markdown、Notion 与飞书三端确定性渲染和验证脚本。
- 图片下载、字节核验、发布权利范围及线上可见性验证规则。
- 城市级天气快照、天气状态与 emoji 的同证据映射。
- 晚餐后的夜景、演出、散步、夜宵、继续赶路或返回休息等可选日程建模。

[3.1.1]: https://github.com/xiaoxue-xu/travel-plan-publisher/releases/tag/v3.1.1
[3.0.2]: https://github.com/xiaoxue-xu/travel-plan-publisher/releases/tag/v3.0.2
