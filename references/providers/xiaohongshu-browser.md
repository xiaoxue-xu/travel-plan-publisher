# 小红书浏览器原帖 Provider

将用户已登录的小红书网页作为受授权的可见页面通道。当 Redbook 尚未建立结构化回读能力时，浏览器作为原帖 fallback Provider。共享契约版本为 `browser-session-v1`，核心能力为 `search`、`read` 与 `snapshot`。登录凭证始终保留在浏览器内。

## 1. 页面路由与职责

| 页面 | 用途 | 记录位置 |
|---|---|---|
| `https://www.xiaohongshu.com/ai_chat` | 点点前置发现；逐个提交“地点 + 单一意图”短关键词 | `research.discovery_assistant` |
| 小红书搜索结果页与 `/explore/<note_id>` | 发现候选原帖并逐篇回读正文 | `research.original_note_access` 与 `evidence[]` |

浏览器控制能力只是交互通道。点点回答始终按 [xiaohongshu-diandian.md](xiaohongshu-diandian.md) 的 discovery/synthesis 契约记录；原帖搜索、单篇正文回读和快照始终按本 Provider 契约记录。

## 2. 访问检查

1. 请用户在准备使用的浏览器 profile 中打开小红书并完成登录；验证码与账号验证由用户在网页内完成。
2. 点点发现从固定入口 `https://www.xiaohongshu.com/ai_chat` 进入，以页面标题中的“点点”和可见检索交互区确认页面。
3. 原帖回读通过搜索结果页或当前可用的单篇链接进入，确认当前会话可查看单篇笔记正文。无参数 `canonical_url` 用于笔记身份，面向读者的链接使用发布前实测可打开的 `presentation_url`。
4. 将 Provider 记录为 `xiaohongshu-browser / browser-session-v1`，并在 `capabilities` 中保留 `search`、`read` 与 `snapshot`。
5. 当前浏览器控制能力无法加载或操作目标页时，探测另一个已授权、已登录且可控的浏览器通道，并重新打开相同页面路由。
6. 登录、验证码或会话恢复需要用户操作时，保存研究队列，将对应研究状态记录为 `blocked_user_action`，并请用户在网页内完成；恢复后从已保存队列继续。

## 3. 逐篇回读

对点点短关键词检索召回帖和直接搜索帖使用同一流程：

1. 打开单篇笔记，确认 URL 可解析出稳定 `source_note_id`。
2. 读取当前可见的标题、正文、作者、发布时间、图片和互动信息；只记录页面实际显示或可稳定解析的字段。对正文判断 `experience_basis`，并为转载、同素材或近重复内容设置共享 `independence_group`。
3. 将可回读页面保存为私有 `html / md / png`快照，位置形如 `research/xhs/<job>/results/<evidence-id>.<ext>`。
4. 在 evidence 中设置 `origin_kind=original_note`、`body_read=true`，并填写统一 `read_audit`：

```json
{
  "provider": "xiaohongshu-browser",
  "adapter_version": "browser-session-v1",
  "access_status": "available",
  "source_note_id": "...",
  "canonical_url": "https://www.xiaohongshu.com/explore/...",
  "fetched_at": "2026-08-10T11:00:00+08:00",
  "raw_snapshot_ref": "research/xhs/job/results/E001.html",
  "field_paths": {
    "body": "visible_text.body",
    "author": "visible_text.author"
  }
}
```

5. 将当前可用的访问链接记为 `presentation_url`。发布前在目标会话中实际打开，成功后写入 `access_verified_at + access_scope`；过期时回到搜索页取得新链接。
6. 评论区使用 `comment_status=available_empty|available_nonempty|unavailable`。只有页面确认可读且为 0 条时记录 `available_empty + comment_count=0`；读取不可用时使用 `unavailable + comment_count=null`。

`field_paths` 写实际的可见内容区域或结构路径。页面字段暂时不可确认时，保留快照并使用其他单篇原帖补足证据。

## 4. 操作边界

旅行调研使用短关键词搜索、打开、阅读与保存私有快照。帖子发布、评论、点赞、收藏、关注与其他账号写操作需要用户另行明确授权。登录凭证不写入工作包或调研日志。
