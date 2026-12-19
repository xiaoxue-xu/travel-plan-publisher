# Work packet v6.2

工作包是调研、规划与多平台发布的单一事实源。平台文档和数据库必须从同一个已验收工作包生成，不得分别规划或维护平行数据。

## 1. 顶层结构

```json
{
  "schema_version": "6.1",
  "profile": {},
  "intake": {},
  "trip": {},
  "update_control": {},
  "cities": [],
  "workflow": {},
  "research": {},
  "travel_inventory": {},
  "evidence": [],
  "places_database": {},
  "days": [],
  "decisions": [],
  "tips": {},
  "checklist": {},
  "expenses_database": {},
  "title": "目的地文化/地理锚点｜本次旅程核心画面",
  "sources_checked_at": "YYYY-MM-DD"
}
```

必填顶层字段如上。所有 ID 在工作包内唯一且稳定；日期使用 `YYYY-MM-DD`，日期时间使用带时区的 ISO 8601。未知值使用 `null` 或按规则省略，不使用 `0`、`待定餐厅`、`xx:xx` 等伪值。

`title` 只保存最终定稿，使用一个全角 `｜` 连接双句。前半句建立目的地文化/地理锚点，后半句写本次已排定旅程的核心画面。候选标题和比较过程不写入最终文档；详见 [document-style.md](document-style.md)。

## 2. Profile 与旅行简报

```json
{
  "profile": {
    "id": "general",
    "preference_snapshot": {
      "status": "not_configured",
      "profile_id": null,
      "revision": null,
      "loaded_at": null,
      "applied_preference_ids": []
    },
    "resolved_preferences": {
      "lodging": {
        "preferred_groups": [],
        "priority": "减少核心景点通勤",
        "source": "current_request",
        "preference_ids": []
      }
    },
    "output_policy": {
      "targets": ["feishu", "notion", "local_markdown"],
      "source": "user",
      "notion_parent_id": null,
      "local_root": null
    }
  },
  "intake": {
    "status": "ready",
    "lodging_required": true,
    "lodging_preference_status": "provided",
    "assumptions": []
  },
  "trip": {
    "origin_city_id": "CITY001",
    "destination_city_ids": ["CITY002"],
    "start_at": "2026-08-15T07:00:00+08:00",
    "end_at": "2026-08-16T17:30:00+08:00",
    "travelers": [
      {
        "id": "TRAV001",
        "name": "本人",
        "role": "primary",
        "origin_city_id": "CITY001",
        "return_city_id": "CITY001",
        "constraints": []
      },
      {
        "id": "TRAV002",
        "name": "同行人",
        "role": "companion",
        "origin_city_id": "CITY001",
        "return_city_id": "CITY003",
        "constraints": []
      }
    ],
    "transport_bookings": [
      {
        "id": "TB001",
        "traveler_ids": ["TRAV002"],
        "kind": "flight",
        "service_number": "MU0000",
        "departure_city_id": "CITY002",
        "arrival_city_id": "CITY003",
        "depart_at": "2026-08-16T18:30:00+08:00",
        "arrive_at": "2026-08-16T20:15:00+08:00",
        "status": "booked",
        "source": "user"
      }
    ],
    "transport_mode": "自驾",
    "budget": "舒适"
  }
}
```

- `profile.id` 指向构建时载入的 profile；共享 schema 不保存任何特定用户偏好。
- `preference_snapshot` 只保存运行时偏好档案的不透明 `profile_id`、修订号、载入时间和本次实际应用的偏好 ID。`status` 为 `not_configured / loaded / unavailable`；未配置或本次不可读时，其他字段使用 `null` 或空数组。不保存云文档 ID、URL、本地绝对路径、原始对话或未确认候选。
- `resolved_preferences` 只记录本次行程实际生效的值。每个顶层类别都带 `source` 与 `preference_ids`：`source` 为 `current_request / user_document / profile_default`；只有 `user_document` 引用已确认的偏好 ID，且必须与快照一致。用户当次明确要求始终优先，不因本次覆盖而自动改写长期偏好。
- `output_policy.source` 只能是 `user` 或 `profile_default`。通用 profile 不得在用户未选择时伪造默认平台。
- `intake.status` 为 `ready` 或 `needs_user_input`。
- 需要住宿且没有已配置或本次提供的住宿偏好时，`lodging_preference_status=needs_user_input`，不得进入最终排程和发布。本次提供使用 `provided`，偏好档案载入使用 `user_document`，构建 profile 默认使用 `profile_default`，无需住宿使用 `not_applicable`。
- `trip.start_at`、`trip.end_at` 可为 `null`；日期不明确时仍可制作不含天气值的阶段性计划。
- v6.2 使用 `trip.travelers[]` 为每位旅行者建立稳定 ID。简报中只有人数时可先使用匿名标签；只在某位旅行者的出发地、返程地或时间影响排线时补齐对应字段。v6.1 的人数文本仅作兼容输入，规范化后生成 `travelers[]`。
- `trip.transport_bookings[]` 保存已规划、已订、已完成或已取消的交通资产，每条以 `traveler_ids` 指明适用旅行者，并保留 `kind`、出发/到达城市、`depart_at/arrive_at`、可选班次与来源；`status` 使用 `planned|booked|completed|cancelled`。待选动态商品继续位于 `travel_inventory`。
- 冲突验证按单一 `traveler_id` 分区：同一人的已订资产与时间线在时间或城市上无法闭合时才是冲突；不同旅行者的不同返程地是合法分支。

### 更新控制

```json
{
  "update_control": {
    "mode": "partial",
    "allowed_sections": ["research", "evidence", "places_database"],
    "frozen_sections": ["title", "days", "decisions", "tips", "checklist", "expenses_database"],
    "baseline_section_sha256": {
      "title": "1111111111111111111111111111111111111111111111111111111111111111",
      "days": "2222222222222222222222222222222222222222222222222222222222222222",
      "decisions": "3333333333333333333333333333333333333333333333333333333333333333",
      "tips": "4444444444444444444444444444444444444444444444444444444444444444",
      "checklist": "5555555555555555555555555555555555555555555555555555555555555555",
      "expenses_database": "6666666666666666666666666666666666666666666666666666666666666666"
    }
  }
}
```

- `mode=full` 表示用户授权更新整份规划，`allowed_sections` 完整列出全部业务顶层，冻结集合和基线哈希为空。
- `mode=partial` 表示局部迭代，只允许改写 `allowed_sections`；所有其他可见章节列入 `frozen_sections`。
- `baseline_section_sha256` 为每个冻结章节保存更新前规范化 JSON 的 64 位小写 SHA-256。渲染与线上回读后重新计算，与基线一致时才完成局部更新。

## 3. 城市

```json
{
  "id": "CITY002",
  "name": "杭州",
  "province": "浙江",
  "country": "中国",
  "timezone": "Asia/Shanghai",
  "weather_city_name": "杭州",
  "weather_code": "101210101"
}
```

- 中国境内天气只使用城市级 `weather_city_name`；区县、景区和商圈归一到所属城市。
- 直辖市各区归一到直辖市。同名城市必须结合 `province` 消歧。
- 中国城市必须以 `province + weather_city_name` 在 `assets/china-weather-city-codes.json` 解析唯一记录，并使用该记录的 `weather_code`。同时交叉验证枚举中的省、城市、代码和实际中国天气网页面城市标题。港澳和海外可令该字段为 `null`，并使用当地官方气象来源。

## 4. 调研审计、研究应用与证据

```json
{
  "workflow": {
    "research_completed_at": "2026-08-10T12:00:00+08:00",
    "planned_at": "2026-08-10T13:00:00+08:00"
  },
  "research": {
    "status": "complete",
    "blocked_user_action": null,
    "discovery_assistant": {
      "policy": "required",
      "status": "complete",
      "provider": "xiaohongshu-diandian",
      "entry_url": "https://www.xiaohongshu.com/ai_chat",
      "scopes": [
        {
          "id": "DSCOPE001",
          "kind": "destination_city",
          "label": "杭州",
          "city_ids": ["CITY002"],
          "place_ids": ["P001"]
        }
      ],
      "searches": [
        {
          "id": "DSQ000",
          "dimension": "destination_landscape",
          "topic": "overview",
          "query": "杭州冷门景点",
          "location_terms": ["杭州"],
          "brief_basis": ["目的地为杭州"],
          "scope_ids": ["DSCOPE001"]
        },
        {
          "id": "DSQ001",
          "dimension": "destination_landscape",
          "topic": "overview",
          "query": "杭州旅游攻略",
          "location_terms": ["杭州"],
          "brief_basis": ["目的地为杭州", "两位成人", "两日舒适节奏"],
          "scope_ids": ["DSCOPE001"]
        }
      ],
      "sessions": [
        {
          "id": "DS000",
          "search_id": "DSQ000",
          "status": "needs_refinement",
          "searched_at": "2026-08-10T10:30:00+08:00",
          "answer_snapshot_ref": "research/xhs/hangzhou/diandian/DS000.md",
          "recalled_notes": [],
          "answer_claims": [],
          "refinement_reason": "结果为空，收窄为城市级攻略词",
          "refined_to_search_id": "DSQ001"
        },
        {
          "id": "DS001",
          "search_id": "DSQ001",
          "status": "complete",
          "searched_at": "2026-08-10T10:40:00+08:00",
          "answer_snapshot_ref": "research/xhs/hangzhou/diandian/DS001.md",
          "reported_synthesis_note_count": 99,
          "recalled_notes": [
            {
              "source_note_id": "example-note-id",
              "canonical_url": "https://www.xiaohongshu.com/explore/example-note-id"
            }
          ],
          "answer_claims": [
            {
              "id": "DC001",
              "topic": "overview",
              "summary": "湖滨核心步行可优先核验上午时段。",
              "recalled_note_ids": ["example-note-id"]
            }
          ]
        }
      ],
      "override": null
    },
    "original_note_access": {
      "status": "available",
      "selected_provider": "xiaohongshu-redbook",
      "providers": [
        {
          "provider": "xiaohongshu-redbook",
          "adapter_version": "0.8.1",
          "capabilities": ["search", "read", "snapshot"],
          "checked_at": "2026-08-10T10:15:00+08:00",
          "status": "available",
          "reason": null
        },
        {
          "provider": "xiaohongshu-browser",
          "adapter_version": "browser-session-v1",
          "capabilities": ["search", "read", "snapshot"],
          "checked_at": "2026-08-10T10:20:00+08:00",
          "status": "unavailable",
          "reason": "current_session_unavailable"
        }
      ]
    },
    "applications": [
      {
        "id": "RA001",
        "place_id": "P001",
        "evidence_id": "E_XHS_001",
        "discovery_claim_ids": ["DC001"],
        "applied_to": "timing",
        "summary": "采用作者实地动线，将核心户外体验安排在上午"
      }
    ],
    "candidate_evaluations": [
      {
        "id": "CE001",
        "candidate_name": "具体地点名称",
        "city_id": "CITY002",
        "status": "retained",
        "place_ref": "P001",
        "reason": "提供与其他候选有区分度的湖滨步行体验",
        "evidence_ids": ["E_XHS_001"]
      },
      {
        "id": "CE002",
        "candidate_name": "重复候选名称",
        "city_id": "CITY002",
        "status": "excluded",
        "place_ref": null,
        "reason": "与 CE001 为同一 POI 的别名，已合并",
        "evidence_ids": []
      }
    ],
    "image_batch": {
      "status": "complete",
      "checked_at": "2026-08-10T12:20:00+08:00",
      "processed_place_ids": ["P001", "P_STANDARD"],
      "verified_place_ids": ["P001"],
      "failed_place_ids": ["P_STANDARD"]
    },
    "image_exceptions": [
      {
        "id": "IMGX001",
        "place_id": "P_STANDARD",
        "reason": "已检查来源中没有权属和地点均可确认的图片",
        "checked_source_urls": ["https://example.com/checked-source"]
      }
    ]
  },
  "evidence": [
    {
      "id": "E_XHS_001",
      "claim": "上午步行动线更舒适，午后客流增加",
      "claim_type": "experience",
      "source_type": "ugc",
      "channel": "xiaohongshu",
      "publisher": "独立作者名称",
      "url": "https://www.xiaohongshu.com/explore/example-note-id",
      "presentation_url": "https://www.xiaohongshu.com/explore/example-note-id?xsec_token=fresh",
      "access_verified_at": "2026-08-10T11:45:00+08:00",
      "access_scope": "logged_in_chrome_profile",
      "published_at": "2026-07-20",
      "checked_at": "2026-08-10",
      "trip_period": "2026-07",
      "page_type": "note",
      "origin_kind": "original_note",
      "body_read": true,
      "content_nature": "natural_experience",
      "experience_basis": "firsthand",
      "independence_group": "XHS-GROUP-001",
      "usage": "support",
      "ugc_status": "single_report",
      "comment_status": "available_empty",
      "comment_count": 0,
      "read_audit": {
        "provider": "xiaohongshu-browser",
        "adapter_version": "browser-session-v1",
        "access_status": "available",
        "source_note_id": "example-note-id",
        "canonical_url": "https://www.xiaohongshu.com/explore/example-note-id",
        "fetched_at": "2026-08-10T11:42:00+08:00",
        "raw_snapshot_ref": "research/xhs/example/results/E_XHS_001.html",
        "field_paths": {
          "body": "visible_text.body",
          "author": "visible_text.author"
        },
        "link_verified_at": "2026-08-10T11:42:00+08:00"
      },
      "confidence": "medium"
    }
  ]
}
```

点点页面只提供聚合回答和综合笔记数、未暴露稳定单篇链接时，`complete` session 使用后续佐证模式：

```json
{
  "id": "DS_AGG001",
  "search_id": "DSQ001",
  "status": "complete",
  "searched_at": "2026-08-10T10:40:00+08:00",
  "answer_snapshot_ref": "research/xhs/hangzhou/diandian/DS_AGG001.html",
  "reported_synthesis_note_count": 99,
  "recalled_notes": [],
  "answer_claims": [
    {
      "id": "DC_AGG001",
      "topic": "overview",
      "summary": "湖滨核心步行可优先核验上午时段。",
      "corroborating_note_ids": ["later-redbook-source-note-id"]
    }
  ]
}
```

`corroborating_note_ids` 的元素是后续 Redbook 原帖 evidence 中的 `read_audit.source_note_id`，不是 evidence ID。该 evidence 的 `read_audit` 在通用回读字段之外同时记录：

```json
{
  "rechecked_at": "2026-08-10T11:50:00+08:00",
  "recheck_receipt_ref": "research/xhs/example/rechecks/DS_AGG001-corroboration.json"
}
```

`rechecked_at` 晚于点点会话，使“后续回读”以可验回执为准。

- `research_completed_at` 不得晚于 `planned_at`。
- `research.status` 为 `complete` 或 `blocked_user_action`。正式排线与发布使用 `complete`。
- `discovery_assistant.policy=required` 表示点点检索是 UGC 原帖调研的默认前置步骤。`status` 为 `complete`、`blocked_user_action` 或 `user_overridden`。
- `discovery_assistant.entry_url` 固定为 `https://www.xiaohongshu.com/ai_chat`，浏览器先从该入口执行点点短关键词发现。
- `scopes` 以 `destination_city` 或 `touring_region` 组织点点前置发现。每个目的地城市建立一个 `destination_city` scope，其 `city_ids` 只保存该城市，`place_ids` 收录 `city_id` 一致、已保留在地点收集的 core/standard POI；每个 POI 只归入一个 `destination_city` scope。`touring_region.place_ids` 中各地点的 `city_id` 都包含在该 scope 的 `city_ids` 中。
- `searches` 记录面向搜索引擎的短检索词。`query` 为 2–20 个字符，使用“地名/景点短名 + 单一主题”结构。`location_terms` 至少记录一个已出现在 `query` 中的地名或景点短名，且能与每个关联 scope 的 label、city name/province 或 place name 互为包含。
- `searches[].topic` 为 `overview|route|lodging|food|parking|ticket|scenario`，并与 `dimension` 对应：`destination_landscape→overview`，`route_timing→route`，`stay_food_logistics→lodging|food|parking|ticket`，`scenario_specific→scenario`。每个 `destination_city` scope 以 complete `overview` 完成点点目的地全景发现，行程以 complete `route` 完成关键路线发现；住宿、餐饮、停车等主题只在点点已给出有价值线索时追加独立短词会话，其完整性由合格原帖 evidence 与 scope 内 POI application 完成。多目的地行程的 `route` 检索与 claim 关联 scopes 的 `city_ids` 并集覆盖全部 `trip.destination_city_ids`；路线/交通/时段决策使用同样的城市并集口径。
- `sessions.status` 为 `complete` 或 `needs_refinement`。`complete` 会话记录 `search_id`、`searched_at`、私有快照和 `answer_claims[]`，并省略 refinement 字段。点点暴露稳定单篇链接时，`recalled_notes` 以 `source_note_id + canonical_url` 保存直接召回身份，claim 以 `recalled_note_ids[]` 回指同一会话原帖；交付验证在点点快照中核对这些稳定身份，使 Redbook 直搜结果保持在后续佐证链。
- 点点只提供聚合回答时，`recalled_notes=[]`、`reported_synthesis_note_count` 是页面显示的正整数，每个 claim 使用非空 `corroborating_note_ids[]`。每个 ID 精确指向合格 Redbook 单篇原帖；该 evidence 以 `rechecked_at + recheck_receipt_ref` 证明在 session 之后再次回读，回执中的 note ID、作者和标题与 evidence 及原始快照一致，再通过相同 evidence、claim topic、scope 内 POI 和 `research.applications` 完成闭合。`recalled_note_ids` 与 `corroborating_note_ids` 按 session 模式互斥。
- `answer_snapshot_ref` 使用 `research/xhs/<job>/diandian/<session>.<json|md|html|png>`，文件名与 `session.id` 一致。交付包的快照引用从工作包目录解析，每个 session 对应存在、非空、引用和内容均独立的快照。
- `answer_claims[].topic` 与所属 search 的 `topic` 完全一致，使每条 claim 只承担一个搜索主题。点点的 `overview` 和 `route` 关键发现 claim 通过 `research.applications` 落地；`food`、`lodging`、`parking` 的研究完整性则由同 topic 的合格原帖与 POI application 证明，既可来自点点链，也可来自 Redbook 直接调研。
- 空结果或召回不足时使用 `needs_refinement`，以 `refinement_reason` 记录原因，并以 `refined_to_search_id` 指向一条更具体的 search。新旧 search 保持同一 `dimension/topic`，新 search 的 `scope_ids` 为原范围的相同集或子集。refinement 链保持无环，并最终到达拥有 `complete` session 的 search；因此原 search 可以只保留 `needs_refinement` session。`reported_synthesis_note_count` 仅作会话审计，不代表已回读原帖数。
- 点点检索结果作为 discovery/synthesis 节点保存在 `research.discovery_assistant`。`evidence[]` 只收录逐篇读取后的原帖证据，UGC 2/1 配额和独立作者统计以这些原帖为准。
- `applications` 将合格小红书原帖落实到地点。`discovery_claim_ids` 回指点点 claim，应用的 `evidence_id` 与 claim 的直接召回或后续佐证原帖身份一致，且地点属于 claim 所在 scope。`applied_to` 为 `tag`、`guide`、`parking`、`selection`、`timing`、`meal`、`lodging` 或 `image`。直接原帖应用的 `applied_to` 无法唯一表达研究主题时，增加 `research_topic=overview|route|lodging|food|parking|ticket|scenario`；若同时引用点点 claim，该值与 claim topic 一致。
- `candidate_evaluations[]` 记录原始发现池到地点收集的筛选轨迹。`status=retained` 必须以 `place_ref` 回指唯一地点记录；`status=excluded` 使用 `place_ref=null`。两种状态均保留简洁、可审计的 `reason` 和实际支撑该判断的 `evidence_ids`。该对象只存在于工作包，不渲染到用户文档。
- `image_batch` 记录整个地点收集的精确 POI 图片处理进度。`status=complete|partial|not_run`；`processed_place_ids` 覆盖所有已处理地点，并由 `verified_place_ids` 和 `failed_place_ids` 完整分区。`failed_place_ids` 表示精确 POI 搜索/归属/授权检查已完成、但暂无可用图片；这些地点的可见图片留空。对影响发布覆盖门禁的 `scheduled/fallback` 地点，同时以 `image_exceptions` 保留原因和已检查来源；`recommended` 失败项由 `image_batch` 完整留痕即可。`research.status=complete` 时 `image_batch.status=complete`。
- 每个目的地 scope 至少有一条 `destination_landscape` claim 通过直接召回原帖或后续 Redbook 佐证原帖，应用到 scope 内的保留 POI；行程至少有一条 `route_timing` claim 完成同类闭环。其他主题和 POI 可由直接搜索发现，并按 `planning_role` 与结论类型完成分层覆盖。决策实际引用点点 claim 时使用 `decisions[].discovery_claim_ids` 建立完整链；直接原帖证据仍可独立支撑体验型决策。
- `original_note_access` 记录已注册 Provider 的契约版本、`read + snapshot` 能力、探测时间和 `available/unavailable` 状态，`selected_provider` 指向当前可用的逐篇回读路径。当前注册 `xiaohongshu-redbook / 0.8.1` 与 `xiaohongshu-browser / browser-session-v1`；Redbook 检测到且 `whoami` 成功时作为首选，否则使用已登录浏览器回读。
- 点点检索本身受阻时，`discovery_assistant.status=blocked_user_action` 与 `research.status=blocked_user_action` 保持一致，`blocked_user_action` 记录 `platform=xiaohongshu`、`reason` 与 `requested_action`；官方研究继续推进。
- 用户在当次请求中明确跳过点点时，使用 `discovery_assistant.status=user_overridden`，`override` 记录 `user_explicit=true`、`recorded_at` 和 `reason`。其他状态的 `override` 使用 `null`。
- `image_exceptions` 为图片为空、且受发布覆盖门禁约束的 `scheduled/fallback` 地点记录原因和至少一个已检查来源链接，该内部记录不渲染到平台字段。
- `claim_type` 为 `fact`、`experience` 或 `image`。
- `source_type` 使用 `official`、`ugc`、`commercial_inventory`、`ranking`；`channel` 使用 `website`、`wechat`、`xiaohongshu`、`flyai`，榜单可使用 `meituan` 或 `amap`。FlyAI 是共享默认动态库存源，不需要用户额外授权作为内容信源。榜单需有 `user_authorized_source=true`，使用 `usage=discovery`，并以 `ranking_name/ranking_edition/ranking_city/ranked_place_name` 精确记录榜单、版本、城市和门店；它不计入体验证据。
- 事实性数据优先官方，也可使用高质量 UGC。只有 UGC 时降低 `confidence` 并加入临行复核项，不虚构官方来源。
- 小红书证据记录 `trip_period`、`page_type`、`origin_kind`、`body_read`、`content_nature`、`experience_basis`、`independence_group`、`usage` 和 `ugc_status`。`page_type=note + origin_kind=original_note + body_read=true + content_nature=natural_experience + experience_basis=firsthand + usage=support` 构成体验配额基础；配额按不同 `independence_group` 计数。
- `comment_status` 使用 `available_empty|available_nonempty|unavailable`。`available_empty` 必须有 `comment_count=0`，`available_nonempty` 使用正整数，`unavailable` 使用 `null`；评论可用性不影响一篇合格正文的原帖身份。
- 每篇小红书原帖都使用统一 `read_audit`。该对象记录已注册 `provider`、契约版本、回读当时的 `access_status=available`、`source_note_id`、无 token 的 `canonical_url`、`fetched_at`、私有 `raw_snapshot_ref` 与实际字段路径。`source_note_id + canonical_url` 只用于稳定身份与去重；可见链接使用 `presentation_url`，并以 `access_verified_at + access_scope` 记录发布前的真实打开验收。作为聚合回答的后续佐证时，另外成对记录 `rechecked_at + recheck_receipt_ref`；回执使用 `research/xhs/<job>/rechecks/<receipt>.json`，精确包含该 note ID，作者与 `publisher` 一致，标题和作者与可检索的原帖快照一致。`read_audit.provider + adapter_version` 存在于 `original_note_access.providers[]`。交付时 `raw_snapshot_ref` 与可选的 `recheck_receipt_ref` 都必须在工作包目录内解析为存在且非空的真实文件；显式 fixture mode 仅用于单元测试。
- `presentation_url` 应使用 Provider 当次返回的新鲜访问链接。实测失效时重新搜索取得新链接；仍无法验收时保留来源标签与内部笔记身份，可见文档省略可点链接。
- 通用 `evidence.url` 继续服务官方页、天气和其他可追溯信源。小红书原帖中，v6.1 的 `url` 仅作兼容读取；v6.2 可见链接以 `presentation_url` 为准。
- 收藏板、搜索页、主页和推广内容使用 `usage=discovery`，承担候选发现作用。
- 易变事实的证据必须有 `checked_at`；图片必须引用 `claim_type=image` 的证据。

## 5. 动态旅行库存

```json
{
  "travel_inventory": {
    "preferred_provider": "flyai",
    "providers": [
      {
        "id": "flyai",
        "adapter_version": "1.0.16",
        "status": "available",
        "checked_at": "2026-08-10T12:10:00+08:00",
        "capabilities": ["flight", "hotel", "marriott-hotel", "poi"],
        "reason": null
      }
    ],
    "queries": [
      {
        "id": "TIQ001",
        "provider": "flyai",
        "kind": "hotel",
        "status": "success",
        "message": "success",
        "checked_at": "2026-08-10T12:12:00+08:00",
        "input": {
          "dest_name": "杭州",
          "check_in_date": "2026-08-15",
          "check_out_date": "2026-08-16"
        },
        "results": [
          {
            "id": "TIR001",
            "provider": "flyai",
            "kind": "hotel",
            "stable_id": "provider-stable-id",
            "name": "具体酒店名称",
            "city": "杭州",
            "status": "bookable",
            "price": {"raw": "¥250", "amount": 250, "currency": "CNY", "unit": "night"},
            "booking_url": "https://provider.example/booking?tracking=intact",
            "image_url": "https://provider.example/image.jpg",
            "raw_field_paths": {
              "stable_id": "$.data.itemList[0].shId",
              "name": "$.data.itemList[0].name",
              "price": "$.data.itemList[0].price",
              "booking_url": "$.data.itemList[0].detailUrl",
              "image_url": "$.data.itemList[0].mainPic"
            }
          }
        ]
      }
    ]
  }
}
```

- FlyAI 是机票、酒店、门票/POI 动态商品候选的默认高优先级真实库存源；官方主体发布的政策、安全、退改和会员权益仍是执行规则的最高优先级来源。
- Provider 探测记录 `available|unavailable`；查询记录 `success|no_results|error|not_run`。不可用、不需要查询或无结果时保留 `message`，可继续使用其他动态源或空候选。
- Provider 记录实际 `adapter_version`；每次查询都保留非空 `message`，成功时写 Provider 返回摘要，其他状态写可审计原因。
- 结果使用 `bookable|informational|unavailable`。`bookable` 保留预订链接，`informational` 可保留详情页，`unavailable` 的预订链接为 `null`。`price.raw` 保留原文，`price.amount` 保存可稳定解析的非负数值；不可稳定解析时为 `null`。
- `booking_url` 原样保留 FlyAI 返回的 `jumpUrl` / `detailUrl`，包括追踪参数；不解短链、去参数或改写。
- `raw_field_paths` 固定包含 `stable_id / name / price / booking_url / image_url`，有值字段保留实际原始路径，由多个原始字段组合时使用非空路径数组，没有返回的字段使用 `null`。价格对象全部为 `null` 时，`raw_field_paths.price` 同样为 `null`。工作包会递归检查 Provider、查询入参与结果的字段名，API Key、Authorization、Cookie、token 和其他凭证仅保存在运行环境。

## 6. 地点数据库

```json
{
  "places_database": {
    "field_policy": {
      "region_enabled": true,
      "reservation_enabled": true
    },
    "tag_vocabulary": [
      {"label": "建议上午", "kind": "objective", "synonyms": ["上午更适合"]},
      {"label": "视野开阔", "kind": "subjective", "synonyms": ["景观好"]}
    ],
    "records": [
      {
        "id": "P001",
        "sort_order": 10,
        "planning_role": "scheduled",
        "suitability_note": "适合以湖滨步行为当日核心体验",
        "research_tier": "core",
        "city_id": "CITY002",
        "name": "具体地点名称",
        "region": "杭州",
        "category": "景点",
        "tags": ["建议上午", "步行较多"],
        "guide_notes": "具体攻略，可为空",
        "reservation": {
          "required": true,
          "instruction": "预约方式、时间与入口",
          "evidence_ids": ["E001"]
        },
        "parking_advice": "停车建议",
        "images": [
          {
            "sort_order": 10,
            "source_url": "https://example.com/photo.jpg",
            "asset_ref": "assets/places/P001/P001-01-a1b2c3d4e5f6.webp",
            "asset": {
              "sha256": "64位小写十六进制摘要",
              "mime_type": "image/webp",
              "bytes": 245678,
              "width": 1600,
              "height": 1200,
              "retrieved_at": "2026-08-18T12:00:00+08:00"
            },
            "publication_rights": {
              "status": "user_directed_private_use",
              "basis": "用户明确要求用于本次私人旅行文档",
              "confirmed_at": "2026-08-18T11:50:00+08:00",
              "scopes": ["notion", "feishu", "markdown"]
            },
            "evidence_id": "E002",
            "source_kind": "xiaohongshu_ugc",
            "place_ref": "P001",
            "matched_place_name": "具体地点名称",
            "matched_city": "杭州",
            "source_image_index": 0,
            "source_image_id": "image_list.file_id",
            "inventory_result_ref": null,
            "visual_review": {
              "status": "accepted",
              "reviewed_at": "2026-08-10T12:20:00+08:00",
              "basis": "逐图确认主体为该地点，画面适合地点卡片"
            },
            "caption": "图片说明"
          }
        ],
        "evidence_ids": ["E001"]
      }
    ]
  }
}
```

- `name` 是主键语义字段；`category` 是可扩展单选，不把类别锁死在景点、住宿、商场、美食。
- 每条地点记录使用稳定 `city_id` 引用 `cities[].id`，作为 scope 归属、跨城问题覆盖与路线决策的城市口径。`region` 继续承担面向读者的地区展示与筛选。
- `planning_role` 使用 `scheduled|fallback|recommended`，并分别渲染为“已安排 / 备选 / 推荐”。时间线、入住和就餐只引用 `scheduled`；应急预案中的可执行替代地点使用 `fallback`；决策中未排入的合格候选使用 `fallback` 或 `recommended`。v6.1 `selected=true/false` 仅作兼容读取，true 规范化为 `scheduled`，false 需结合用途补齐为 `fallback/recommended`。
- `suitability_note` 是面向用户的正向选择信息，说明适合的需求、时段、路线或触发条件；原始候选的排除原因只位于内部调研审计。
- 地点收集的全部记录都使用 `research_tier=core|standard|transport_only`。核心体验采用 `core`，普通 POI 采用 `standard`，分类为交通、交通枢纽、机场、车站、港口或高速入口的纯交通节点采用 `transport_only`。
- `scheduled/fallback` core 地点绑定至少 2 篇、来自至少 2 个 `independence_group` 的合格亲历小红书笔记；`scheduled/fallback` standard 地点绑定至少 1 篇合格亲历笔记。`recommended` 至少具备一条可信来源；其标签、攻略或适用情境含主观体验时，至少绑定 1 篇合格亲历 UGC。
- `tags` 是多选字符串数组，兼容客观指标与主观体验。`places_database.tag_vocabulary` 保留规范词、类型 `objective|subjective` 和同义词映射；记录只使用规范词，并在发布前验证目标平台的选项规模。
- 行程包含多个城市或地区时 `region_enabled=true`，每条记录必须有 `region`；单一区域时关闭并省略该字段。
- 任一地点需要预约时 `reservation_enabled=true`，所有记录可有 `reservation`；全部无需预约时关闭并在平台数据库中省略该字段。
- `parking_advice` 与 `images` 字段始终存在。所有可发布记录都经过精确 POI 图片搜索和逐图归属；`scheduled/fallback` core 地点配置至少 1 张图片，全部 `scheduled/fallback` core/standard 地点的图片覆盖率达到 80% 以上。受该门禁约束的空数组地点在 `research.image_exceptions` 留下结构化检查记录；`recommended` 空图项保留在 `image_batch.failed_place_ids`，平台只展示空图片值。
- `source_url` 是原始图片的溯源与重新获取入口，不作为任一平台的图片字段值。原帖/官方页面的阅读入口由对应 evidence `url` 独立保留。
- `asset_ref` 是从工作包目录解析的相对本地路径，路径位于该目录之内。`asset` 保存从文件字节重新计算的 SHA-256、MIME、字节数与宽高；发布前将五项逐项与本地文件比对。受支持的资产格式为 PNG、JPEG、GIF 与 WebP。
- `publication_rights.status` 使用 `user_owned|licensed|provider_permitted|user_directed_private_use`，同时记录非空 `basis`、`confirmed_at` 和平台 `scopes`。授权状态与目标平台匹配的资产进入发布包；其余图片作为调研参考并进入图片例外。
- 使用 `materialize_image_assets.py` 在视觉复核后将 official、UGC 与 FlyAI 候选统一落地：实际下载字节、从文件内容识别 MIME/尺寸、生成哈希命名本地资产，再写回 `asset_ref + asset + publication_rights`。
- 每张图片绑定 `claim_type=image` 证据。证据 `claim` 明确写出目标地点的主键名称，来源类型与 URL/CDN 一致；`place_ref + matched_place_name + matched_city` 和 `visual_review.status=accepted` 记录结构化关联与逐图复核，并与可验证来源链共同完成归属。
- 小红书图片使用 `source_kind=xiaohongshu_ugc`、从 0 开始的 `source_image_index`、原返回 `image_list.file_id` 对应的 `source_image_id` 和 `read_audit.field_paths.images`。正文提到地点仅能建立候选，每张图仍须排除人像、无关封面、多地点拼图等错配。
- FlyAI 图片使用 `source_kind=flyai_inventory`，`inventory_result_ref` 引用同名、同城的 `hotel|marriott-hotel|poi` 结果，`source_url` 逐字与结果 `image_url` 一致。FlyAI 是可用图源之一，与官方、合格 UGC 图共同构成候选池。
- 小红书发布图使用 JSON/Markdown/HTML 原帖快照，`source_image_id` 实际出现在该快照中。泛路线、地区环境、同区域上下文和其他 POI 图不进入图片覆盖率。
- 相同 `source_image_id`、本地资产 SHA-256、`asset_ref` 或规范化 `source_url` 默认只用于一个地点。酒店与其内部餐厅在官方证据确认图片主体是同一物理空间时使用共图例外。两条 image 共用 `shared_space_evidence_id`，该 official/fact evidence 包含 `shared_space: {relationship: "hotel_internal_venue", place_refs: [酒店ID, 餐厅ID], image_depicts: "shared_physical_space"}`，且 claim 明确写出两个地点名。
- 没有合适图片时留空。
- 具体景点、住宿、餐厅、商场和其他排程 POI，以及决策中的可行地点候选，都必须先存在于地点收集。车站、机场、高速入口等纯交通节点可不入库。

## 7. 每日时间线

```json
{
  "id": "DAY01",
  "date": "2026-08-15",
  "label": "08.15",
  "city_sequence": ["CITY001", "CITY002"],
  "city_display_names": {
    "CITY001": "上海",
    "CITY002": "杭州淳安县"
  },
  "timeline": [
    {
      "id": "EV001",
      "sort_order": 10,
      "kind": "transit",
      "start_time": "07:00",
      "origin": "上海",
      "transport_mode": "自驾",
      "arrival_time": "09:30",
      "arrival_day_offset": 0,
      "destination": "杭州西湖湖滨",
      "activity": "抵达后步行游览",
      "place_ref": "P001",
      "note": "从指定停车场步行进入"
    }
  ],
  "sidebar": {},
  "decision_ids": ["D001"]
}
```

- `date` 可为 `null`，此时 `label` 使用 `Day 1` 等稳定标签。
- `city_display_names` 可选，用于“城市级查询、实际行程地名展示”；键为 `city_id`，值为文档中展示的实际地点名称。单条天气观测也可用 `display_name` 覆盖同一城市的展示名。
- `kind=transit` 必须包含六要素：`start_time`、`origin`、`transport_mode`、`arrival_time`、`destination`、`activity`。
- `kind=onsite` 必须包含 `start_time`、`destination`、`activity`；出发地、交通和到达时间等不适用字段可省略。
- 时间使用 `HH:MM`；跨午夜通过 `arrival_day_offset` 表示。事件按 `sort_order` 排序后不得倒序或重叠。
- `place_ref` 在事件涉及具体 POI 时必填，并指向地点库。纯交通节点可省略。
- `note` 只能写入口、集合、停车、行李、换乘等执行事项，不写理由、取舍、备选或 Plan B。
- 用餐事件按实际时间与其他事件一起排序；晚餐后的夜间活动、夜宵、继续赶路或返回休息仍使用普通 `onsite` / `transit` 事件表达。每日 `timeline` 的最后一项表示当天真实最后事件，其类型由当日行程决定。

## 8. 右栏

```json
{
  "sidebar": {
    "weather": {
      "status": "available",
      "queried_on": "2026-08-10",
      "forecast_for": "2026-08-15",
      "observations": [
        {
          "city_id": "CITY002",
          "condition": "多云",
          "emoji": "☁️",
          "low_c": 25,
          "high_c": 30,
          "source_url": "https://www.weather.com.cn/weather40d/101210101.shtml",
          "evidence_id": "E003"
        }
      ]
    },
    "lodging": {
      "status": "hotel",
      "place_ref": "P_HOTEL"
    },
    "meals": [
      {
        "meal_type": "lunch",
        "sort_order": 20,
        "place_ref": "P_RESTAURANT",
        "note": "可选特色说明"
      }
    ]
  }
}
```

右栏依次显示天气、实际过夜安排、适用餐次和可选的当天要做。每天可以有 `daily_tasks:[{"text":"带好预约码","checked":false}]`，位于 day 上，与 sidebar 同级。每日任务和物品清单都支持字符串或含 text、checked 及可选 id 的对象。

### 天气

- `status` 为 `available`、`omitted_no_date`、`omitted_out_of_range`、`omitted_past_date` 或 `unavailable`。
- 查询日为 D0。仅 D0–D39 可为 `available`；D40 起必须为 `omitted_out_of_range`。日期不明确时使用 `omitted_no_date`。
- `available` 要求至少一个途经城市有观测。已查到的城市显示温度和可用状态，未查到的城市只显示名称；当天全部城市均无有效数据时使用 `unavailable`。
- 中国天气源 URL 的代码必须与对应 `cities[].weather_code` 一致。
- 每条 observation 的 `evidence_id` 引用独立的 `official + website + fact` 证据。`evidence.url` 与 observation `source_url` 一致，claim 同时包含对应城市名、`forecast_for` ISO 日期、最低温、最高温，以及来源明确给出的天气状态，`evidence.checked_at` 与 `queried_on` 一致。每个城市、每个行程日依此精确绑定证据。
- 温度为数值，格式化字符串由渲染器生成。城市按 `city_sequence` 首次出现顺序去重：`上海☁️25℃~30℃——杭州☀️22℃~33℃`。非 `available` 状态只显示 `上海——杭州`。
- 页面只有温度、没有明确天气状况时可保留温度并省略 `condition`、`emoji`；emoji 必须符合 [weather-rules.md](weather-rules.md) 的固定映射。

### 入住

- `hotel` 通过 `place_ref` 引用住宿；`not_required` 省略此行。`home / host / car / overnight_transit` 在 `label` 写明回家、借宿、车宿地点或夜班交通。
- 可选 `alternative` 结构为 `place_ref + trigger + reason`，三者缺一不可。无真实必要时省略。

### 就餐

- `meal_type` 为 `breakfast`、`lunch`、`dinner`、`supper`；渲染时固定按此顺序，只显示实际适用餐次。
- 门店用餐引用美食或餐厅地点。非门店餐填 `source=packed|hosted|onboard` 和 `label`（如“车上吃自带的三明治”）。
- 行程开始前已结束的餐次不规划、不留空占位。
- 可选 `alternative` 同样必须包含 `place_ref + trigger + reason`。
- 右栏的三餐摘要与左栏事件顺序相互独立；`dinner` 只表示晚餐门店，当天结束点由 `timeline` 的真实最后事件确定。夜宵可标 `supper`。时间线用 `meal_type` 标门店餐次，右栏自动取主店；一餐多站明确主店，其余写 note。历史数据只对“提前午餐”等明确动作补全。

路线与人物字段见[行程选项](itinerary-options.md)，`route_map` 与 `amap_map` 见[路线图](route-maps.md)。地点比较字段见[数据库](database-schemas.md)。修订范围见[局部修订](revision.md)。

## 9. 决策与 Tips

```json
{
  "decisions": [
    {
      "id": "D001",
      "scope": "day",
      "day_id": "DAY01",
      "event_ids": ["EV001"],
      "place_ids": ["P001"],
      "category": "transport",
      "experience_based": true,
      "decision": "选择07:00自驾出发",
      "objective": "保留上午体验窗口",
      "constraints": ["当日完成跨城移动"],
      "user_fixed": false,
      "alternatives": [
        {"option": "07:00自驾", "place_ids": [], "pros": ["到达早"], "cons": ["需要早起"]},
        {"option": "09:00高铁", "place_ids": [], "pros": ["驾驶负担低"], "cons": ["换乘增加"]}
      ],
      "evidence_ids": ["E001"],
      "reason": "比较性理由",
      "tradeoff": "需要承担的代价",
      "confidence": "medium",
      "requires_contingency": true,
      "contingency_id": "C001"
    }
  ],
  "tips": {
    "overall_route": "总体路线逻辑",
    "notes": [],
    "decision_order": ["D001"],
    "contingencies": [
      {
        "id": "C001",
        "day_id": "DAY01",
        "trigger": "若出发前一日持续中雨",
        "weather_evidence_ids": ["E_WEATHER_DAY01"],
        "action": "改为室内路线",
        "reason": "室内地点已完成预约核验"
      }
    ],
    "recheck_items": ["支付前核验酒店房态与当次权益"]
  }
}
```

- 用户未指定的关键决策通常至少有两个可行候选；用户指定项使用 `user_fixed=true`，不伪造候选比较。
- 每项决策用 `place_ids` 记录关联地点，并用 `experience_based` 标记是否依赖现场体验判断。
- `alternatives[].place_ids` 记录该选项实际包含的 POI。非地点选项可为空数组；可行的酒店、餐厅、景点或商场候选必须回指地点收集，未排定者使用 `fallback/recommended`。
- `experience_based=true` 时，`evidence_ids` 至少包含一篇合格小红书笔记，且该笔记的 `research.applications[].place_id` 与决策 `place_ids` 相交。
- 每个关键决策必须包含目标、约束、证据、比较性理由、代价和置信度。
- 理由只在 `Tips > 为什么这样安排` 渲染；不得写入每日左右栏。
- `requires_contingency=true` 时必须引用有效预案；没有真实风险时不创建预案。
- Plan B 只在 Tips 渲染，写成“触发条件 → 替代动作”，可补充简短原因。
- Tips 写出晴、多云、中雨等具体预报状态时，`weather_evidence_ids` 引用同一日 sidebar observation 的证据；trigger 明确城市，天气文字、emoji 与 Tips 条件共同来自该 observation 的 `condition`。仅描述现场运行时风险的通用条件可不引用预报证据。
- `recheck_items` 放置预订、票务、营业、权益等用户可执行的复核。天气在规划时以当次快照完成记录，不生成 72h/24h 天气刷新项。

## 10. Check List

`checklist` 固定保留以下数组：

```json
{
  "important": [],
  "electronics": [],
  "daily": [],
  "clothing": [],
  "medical": [],
  "cosmetics": [],
  "bring": [],
  "take_home": []
}
```

数组可为空，内容必须按目的地、季节、活动和同行人裁剪。

## 11. 支出数据库

```json
{
  "expenses_database": {
    "currency": "CNY",
    "records": [
      {
        "id": "X001",
        "sort_order": 10,
        "item": "酒店 2N",
        "estimated_amount": 2400,
        "actual_amount": null,
        "category": "住宿",
        "creator": {"kind": "current_user"},
        "status": "待办",
        "booking_url": "https://provider.example/booking?tracking=intact",
        "inventory_result_ref": "TIR001",
        "product_ref": "provider-stable-id",
        "product_name": "具体酒店名称"
      }
    ]
  }
}
```

- 可见字段固定为项目、预估支出、实际支出、分类、创建人、状态、预订链接。`inventory_result_ref`、`product_ref`、`product_name` 是工作包内部精确匹配字段。
- 金额是数值，币种在数据库级记录。无法预估时使用 `null`，不用 0 表示未知。
- `creator.kind=current_user` 在发布时解析为当前平台用户。
- `status` 只有 `待办`、`已完成`，新建默认 `待办`；`已完成` 时 `actual_amount` 必填。
- 多人、多晚或多张票直接写入项目名，例如“酒店 2N”“门票 x5”。
- 项目与 FlyAI `bookable` 结果的 `product_name + product_ref` 精确匹配时，`booking_url` 原样复用该结果的链接，`inventory_result_ref` 回指结果；可解析价格用于 `estimated_amount`。
- 高速费、餐费等不存在飞猪预订的项目，以及 FlyAI 无精确匹配的项目，`booking_url`、`inventory_result_ref`、`product_ref`、`product_name` 均为 `null`。

## 12. 确定性顺序与跨平台映射

- 日期按旅行顺序，时间线、地点、图片和支出按 `sort_order` 再按 ID 排序；研究应用与图片例外按 ID 排序。
- 标签去重但保持首次出现顺序。
- 决策按日期、类别和 `tips.decision_order` 渲染。
- 渲染器不得读取当前时间或依赖系统 locale；日期、核验时间和币种均来自工作包。
- Notion 地点库映射为 gallery，支出库映射为 table。
- 飞书每次旅行创建独立 Base，含“地点收集”和“支出”两张表；无法稳定嵌入时文档只放对应视图链接，不维护普通表格副本。
- Markdown 使用表格与图片做语义等价降级。
- 三端的标题、日期、事件、天气、住宿、餐饮、决策、地点和支出必须保持同一语义；语义指纹包含每条地点的 `planning_role + suitability_note`、每条支出的 `booking_url`。`update_control=partial` 时同时输出各 `frozen_sections` 的独立哈希。
- 交付验证使用工作包真实路径运行 `validate_trip_plan.py packet <work-packet.json>`，以便对相对快照路径执行存在性、边界与内容核验。`fixture_mode` 只由单元测试显式调用，不是交付命令开关。
