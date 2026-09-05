# 小红书点点检索适配器

将小红书点点作为 UGC 调研的前置搜索引擎。首选固定入口是 `https://www.xiaohongshu.com/ai_chat`：在用户已登录的可控浏览器中打开该 URL，以页面标题中的“点点”和可见检索交互区确认入口。页面标题只用于识别页面，调研证据来自已保存的回答快照和逐篇回读的原帖。

点点与原帖通道承担两种独立职责：

| 通道 | 主要职责 | 工作包落点 |
|---|---|---|
| 点点 `ai_chat` | 用短关键词发现候选、组织查证方向、提取聚合 claim | `research.discovery_assistant` |
| Redbook 或已登录浏览器原帖页 | 搜索单篇笔记、回读正文、核对作者与稳定笔记身份 | `research.original_note_access` 与 `evidence[]` |

点点页面可能提供稳定单篇召回链接，也可能只提供聚合回答与综合数量。适配器可使用已授权浏览器或等价工具，核心契约与页面 selector 解耦。

## 0. Chrome 运行时预检与目标页验收

使用 Chrome 打开点点前，先运行只读预检：

```bash
python3 scripts/check_chrome_runtime_health.py
```

该脚本只比较正在运行与已经安装的 Chrome、浏览器桥接版本、进程是否晚于本次插件安装启动，以及桥接进程实际加载的文件实例；不读取页面、Cookie、历史或浏览器资料。预检只证明运行时连接，点点能力必须在真实目标页验收。按结果处理：

- `healthy`：代表版本与桥接进程一致。连接 Chrome 后，在 agent 新建的临时标签直接打开 `https://www.xiaohongshu.com/ai_chat`，确认页面标识、可编辑输入区，并用检索矩阵中的第一个真实短关键词完成提交、回答稳定与快照保存，将这一次作为功能验收和首个调研会话。
- `not_running`：按 Chrome 浏览器控制能力的受支持启动流程打开浏览器，然后复检。
- `restart_required`：暂停创建标签页、claim 会话和点点检索。检测到运行版本、安装代际或加载文件实例漂移时，在已有权限覆盖且浏览器内容已安全保存的前提下由代理完整退出并重开 Chrome；需要保护未提交内容时，请用户先确认可以重启。复检通过后继续。
- `unsupported`：使用所选浏览器控制能力的平台诊断，诊断通过后在点点目标页执行相同的功能验收。

当标签页、标题或 URL 等元数据可以读取，而点点页读取/交互首次超时时，保存当前检索队列并进入一次受支持的浏览器恢复。需要判断是通用页面桥接故障还是点点页特定故障时，再打开一个已知可读的普通 HTTPS 页作对照诊断；对照页成功不代表点点可用。恢复后点点目标页仍失败时，在获得用户对插件重装这一系统变更的授权后，通过 ChatGPT/Codex 插件界面重装 Browser/Chrome 插件。重装完成后再次运行预检，确认 `live_inode` 与 `disk_inode` 相同，再在点点目标页执行新的功能验收。技术恢复过程由代理完成，用户无需代输检索词或复制点点回答。

如果预检与普通 HTTPS 页烟雾测试均通过，但点点 URL 的页面导航命令在提交 URL 前超时并留下 `about:blank`，将其识别为页面导航接口兼容故障，并自动切换到同一 Chrome 的可见地址栏：

1. 读取 `com.google.Chrome` 的当前界面，在当前任务创建的空白标签中聚焦地址栏，输入固定入口 `https://www.xiaohongshu.com/ai_chat` 并回车。
2. 读取新的界面快照，同时核对页面 URL、“点点”标题或导航标识以及可编辑输入区；核对通过后进入检索。
3. 每轮点击输入区，写入一个短关键词；重新读取界面并确认焦点和输入值后提交，等待“AI总结 N 篇笔记生成”和回答正文稳定，再保存快照。
4. 该降级使用同一 Chrome 的可见操作通道，保留登录与安全边界。登录、验证码或安全认证出现时进入用户操作流程；纯页面控制或导航故障继续走代理恢复流程，不要求用户代输关键词或复制回答。

## 1. 检索矩阵

从已确认的旅行简报生成一组相互补充的短关键词。每个 `query` 使用“地点 + 单一搜索意图”，常用 2–12 个汉字，最长 20 个汉字。以下正向门禁同时成立时才执行搜索：

1. `query` 包含 scope 地名、景点名或经确认的地名别称。
2. `query` 包含一个明确意图词，例如自驾、攻略、美食、住宿、停车、门票、路线、拍照、亲子或避坑。
3. `query` 经 trim 后长度为 2–20 个字符，且不包含 `？?。！!`。
4. `query` 是可直接检索的短词组。

把旅行简报中的长问题拆成多个单一意图短词。每次只提交一个 `query`，待当前回答稳定并完成快照后，再提交下一个短词。

可选的发现维度如下：

| `dimension` | 搜索目标 | 短关键词示例 |
|---|---|---|
| `destination_landscape` | 建立景点、住宿、餐饮、商场与其他 POI 候选池 | `贵阳旅游攻略` |
| `route_timing` | 发现季节、时段、客流、动线和跨城衔接线索 | `贵州自驾游` |
| `stay_food_logistics` | 发现住宿区位、具体餐厅、点单、停车、门票和交通攻略 | `贵州美食`、`贵阳住宿`、`小七孔停车`、`黄果树门票攻略` |

为亲子、老人、摄影、自驾、雨天、早出晚归或特定饮食等情境增加 `scenario_specific` 检索。以目的地城市或独立游览区域建立 `scopes[]`，并用地点的稳定 `city_id` 完成归属：`destination_city` scope 只包含唯一城市及该城市 POI，每个 POI 只归入一个 `destination_city` scope；`touring_region` scope 的 `city_ids` 覆盖其全部 POI 所属城市。每条检索记录 `topic`、`location_terms`、`brief_basis` 与 `scope_ids`，使关键词可回溯到单一主题、用户约束和目的地范围。

每个 `destination_city` scope 至少完成 `overview` 点点检索；多目的地或存在明确路线决策时增加 complete `route_timing` / `route` 检索与 claim，将其关联 scopes 的 `city_ids` 取并集。点点回答已提供住宿、餐饮、停车或其他有价值线索时，用单主题短词追加发现；对应 topic 的完整性以合格原帖 evidence 和 scope 内 POI application 为准，不要求每个 topic 都存在独立点点会话。

## 2. 只读适配契约

适配器对外提供等价的只读契约：

```text
discovery.search(query, brief_context)
  -> session{
       search_id,
       status,
       searched_at,
       answer_text,
       reported_synthesis_note_count?,
       recalled_notes[{source_note_id, canonical_url, title?}],
       answer_claims[{
         id,
         topic,
         summary,
         recalled_note_ids[]? | corroborating_note_ids[]?
       }],
       answer_snapshot_ref,
       refinement_reason?
     }
```

实际操作时：

1. 在用户已登录的可控浏览器中打开 `https://www.xiaohongshu.com/ai_chat`，确认页面标题和可见检索交互区对应小红书点点。
2. 每轮提交一个由“地点 + 单一意图”组成的短关键词，完成回答快照后进入下一轮。
3. 将 `searches[].query`、`topic`、`location_terms`、检索时间、会话状态、私有快照、召回原帖身份和拆分后的 `answer_claims[]` 写入 `research.discovery_assistant`；每个会话以 `sessions[].search_id` 回指检索，每条 claim 使用与所属 search 一致的 `topic`。每个 session 同时保存以 `session.id` 命名的独立快照，例如 `DS003.html`。
4. 页面暴露结果召回卡片的稳定单篇链接时，提取 `source_note_id + canonical_url` 为 `recalled_notes`，每条 claim 以 `recalled_note_ids[]` 回指。交付验证在点点快照中核对每个稳定身份。
5. 页面只展示聚合回答与“总结 N 篇笔记生成”数量时，保存 `recalled_notes=[]` 和正整数 `reported_synthesis_note_count`，从回答拆分真实 claim。随后使用 Redbook 在同 scope/topic 内搜索并逐篇回读，每条 claim 以 `corroborating_note_ids[]` 指向后续 evidence 的 `read_audit.source_note_id`；evidence 以晚于该 session 的 `rechecked_at` 和 `recheck_receipt_ref` 保存当次回读证明。
6. `recalled_note_ids` 和 `corroborating_note_ids` 互斥。Redbook 直接搜索发现的笔记使用后续佐证模式，点点快照中实际存在的稳定链接才进入 `recalled_notes`。
7. 空结果、聚合回答无可查证 claim、或关键词范围过宽时，记录 `status=needs_refinement` 与 `refinement_reason`，缩短或替换为更具体的“地点 + 意图”关键词。`complete` 会话要么具有可在快照核对的直接召回链，要么每个聚合 claim 都通过带可验回执的后续 Redbook 原帖与 scope 内 application 闭合。

交付验证以工作包所在目录为基准解析 `answer_snapshot_ref`。快照文件实际存在、非空，且位于工作包目录内。不同 session 使用不同引用和不同快照内容；一份总结、一张截图或同一文件的多个别名不代表多个完成会话。单元测试可显式使用 fixture mode 构造路径；该模式不用于交付工作包。

## 3. 证据链与计数边界

点点会话形成 discovery/synthesis 节点，按以下链路使用：

```text
short-keyword query
  -> result snapshot
  -> answer claim
  -> recalled note identity OR later Redbook corroborating note identity + reread receipt
  -> single-note read / evidence
  -> research application
  -> experience-based decision
```

- 点点结果用于建立候选、组织查证方向、串联跨帖主题与发现冲突。
- `evidence[]` 收录逐篇读取后的原帖记录；UGC 2/1 配额与独立作者统计只使用其中已读正文、自然体验、`usage=support` 的单篇笔记。
- `research.applications[].discovery_claim_ids` 连接点点 claim 和原帖证据。关联的 `evidence_id` 与 claim 的直接召回或后续佐证原帖身份保持一致，并落到该 claim scope 内的保留 POI。
- 每个目的地 scope 至少有一条 `destination_landscape` claim 通过直接召回或后续 Redbook 佐证形成研究应用，行程的关键 `route_timing` claim 也完成该链。餐饮、住宿、停车等 topic 可由直接搜索原帖发现和补充，以同 scope/topic 的 evidence/application 完成研究层门禁。
- 决策实际使用点点归纳 claim 时，以 `decisions[].discovery_claim_ids` 连接 claim、同一原帖 evidence、关联地点和研究应用。

点点聚合回答中的陈述保留为发现摘要，并从后续 Redbook 原帖或官方渠道完成事实核验。后续 Redbook 链以 `read_audit.rechecked_at + recheck_receipt_ref` 为回读时点证明；回执中的 note ID、作者和标题与 evidence 及原帖快照一致。没有后续原帖闭环的聚合 claim 不进入正式规划。

## 4. 访问、恢复与用户覆盖

点点检索默认是正式旅行规划的必要前置步骤。纯页面控制或导航故障按第 0 节执行自动诊断与恢复；同一 Chrome 的 `about:blank` 导航故障优先使用可见地址栏降级。只有页面明确出现登录、验证码或安全认证，并需要账户持有人操作时，才进入以下用户操作流程：

1. 保存已生成的检索矩阵和已完成会话。
2. 将 `research.discovery_assistant.status` 与 `research.status` 设为 `blocked_user_action`。
3. 在 `research.blocked_user_action` 记录 `platform=xiaohongshu`、具体原因和期望用户完成的操作，同时继续官方渠道调研。
4. 用户完成操作后从保存状态继续检索与原帖回读。

用户在当次请求中明确要求跳过时，使用 `status=user_overridden`，并在 `override` 记录 `user_explicit=true`、时间与理由。该覆盖只对本次工作包生效。
