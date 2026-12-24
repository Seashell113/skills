# Codex Session Schema → 统一事件流映射表

旧格式基于 Codex CLI 0.137.x、2025-12 至 2026-06 的 rollout 文件。2026-10-15 增加 `item_completed/UserMessage` 格式兼容；新格式的具体发行版本未据此推定。`collect.py` 的 `codex_parse()` 按此表实现。

## 存储布局

```
~/.codex/sessions/YYYY/MM/DD/rollout-{ISO时间戳}-{uuid}.jsonl
```

- 物理 `session_id` = 文件名中会话的 uuid（有续写后缀时取下划线前的 UUID），并与首条 `session_meta.payload.id` 交叉校验。
- 每行一个 JSON 对象：`{timestamp, type, payload}`，timestamp 为 ISO 8601 UTC。
- fork、resume 或 subagent rollout 可能内嵌祖先会话的 `session_meta` 与历史事件；不能把整份文件聚合到文件名 session，也不能把每个内嵌 block 再计入祖先 session。

## 物理会话归属

按以下层次处理：

1. 文件名 uuid 与首条 `session_meta` 定义物理会话身份；二者不一致时停止计量并记录异常。
2. 物理会话自己的连续 block 标为 `owned`。
3. 其他 session id 的 block 标为 `imported_history`，保留 lineage 但不重复计量。
4. subagent 旧格式可能没有再次写入物理 `session_meta`；以 `inter_agent_communication_metadata` 及其紧邻的 `task_started/turn_context` 恢复 live tail。
5. 首条 meta 前的有效行标为 orphan；非法 JSON 行保留行号和字节偏移，不静默丢弃。
6. 审计运行固定每个文件的 `byte_length`、`mtime_ns` 与前缀 SHA-256；追加中的文件只读取 cutoff 前缀。

## 顶层 type 与映射

| 顶层 type | payload 关键字段 | 映射到统一事件 |
|---|---|---|
| `session_meta` | `id, cwd, originator, source, cli_version, forked_from_id, parent_thread_id, thread_source` | 物理身份、`project_path`、`source`、会话起点与 lineage |
| `turn_context` | `cwd, model?, approval_policy, sandbox_policy` | 兜底 `project_path` |
| `event_msg` | 见下表 | 见下表 |
| `response_item` | 见下表 | 见下表 |
| `compacted` / 其他 | — | 忽略 |

## event_msg.payload.type

| type | 映射 | 说明 |
|---|---|---|
| `user_message` | `user` 事件，text=`payload.message` | 旧用户输入入口。过滤以 `<environment_context>`、`<user_instructions>`、`<permissions`、`<turn_context>` 开头的注入消息 |
| `item_completed`，`item.type=UserMessage` | `user`，按顺序连接 `item.content` 内 `type=text` 的文本块 | 新用户输入入口；保留 payload.turn_id、item.id（缺失时用 client_id）。非文本/空内容不计文本消息 |
| `token_count` | `tokens` 事件 | 取 `info.last_token_usage`（per-call 增量；`total_token_usage` 是累计值不要累加）。`info` 可为 null。口径对齐：`input = input_tokens - cached_input_tokens` |
| `turn_aborted` (reason=`interrupted`) | `interrupt` 事件 | 用户打断 |
| `web_search_end` | `tool_use(web_search)` | 置 uses_web_search |
| `agent_message` | 忽略 | 与 `response_item.message(assistant)` 重复 |
| `task_started/task_complete/context_compacted/thread_rolled_back/patch_apply_end/mcp_tool_call_end/image_generation_end` | 忽略 | UI/状态事件 |
| `item_completed/AgentMessage` | 可见答复 | 同轮次、同原生 ID 的 response_item 仅作旧版回退。call_ 交互按调用 ID 关联工具，保留 native_phase，单列 interaction |
| 其余未知 item 类型 | 忽略 | 保留已知事件 |

## response_item.payload.type

| type | 映射 | 说明 |
|---|---|---|
| `message` role=`assistant` | `assistant_text`，拼接 content 里 `output_text` 块 | |
| `message` role=`user`/`developer` | 忽略 | 用户文本走上表两个 event_msg 入口；response user 还含宿主注入内容，不能全部回退为人类输入 |
| `reasoning` | 忽略 | 思维链不参与统计 |
| `function_call` | `tool_use(name, JSON.parse(arguments))` | 工具调用主来源；保留 `id/call_id/turn_id` |
| `custom_tool_call` | `tool_use(name)` | 主要是 `apply_patch`，patch 文本在 `payload.input` |
| `function_call_output` / `custom_tool_call_output` | `tool_result` | 保留 `id/call_id/turn_id`；`output` 含 `"exited with code N"`，N≠0 → is_error（Command Failed）|

## 工具名 → 行为类别（与 Claude 对齐用）

| Codex 工具 | 类别 | Claude 对应 |
|---|---|---|
| `exec_command` / `shell` / `local_shell` / `write_stdin` / `read_thread_terminal` | shell | Bash |
| `apply_patch` | edit | Edit/Write |
| `view_image` | read | Read |
| `web_search` | web | WebSearch |
| `update_plan` | plan | TodoWrite/TaskCreate |
| `spawn_agent` / `wait_agent` / `close_agent` | agent | Task/Agent |
| `click` / `navigate_page` / `take_screenshot` / `evaluate_script` 等 | browser | （Claude 侧通常走 mcp__) |
| `mcp__*` | mcp | mcp__* |

## apply_patch 文本解析

```
*** Begin Patch
*** Add File: path/to/file.md      ← 文件 + 语言（扩展名）
+新增行                             ← 行首 + 计 lines_added
*** Update File: src/x.py
-删除行                             ← 行首 - 计 lines_removed
*** Delete File: old.txt
*** End Patch
```

排除 `+++`/`---`/`*** ` 前缀的行。文件路径计入 files_modified，扩展名映射语言。

## 用户消息身份与轮次

- 在 owned live 过滤之后处理新旧用户消息。同一 turn 内相同 native id 的重放只计一次；同一来源没有 id 的重复文本保留。
- `item_completed` 明确携带其他 thread_id 时不计入当前会话，也不改变当前 turn；没有 thread_id 的兼容记录仍按 owned live 分段处理。这是针对身份冲突的合成防御，不代表已发现真实历史泄漏。
- 新旧表示同时出现时，只有 native turn 相同、文本完全相同、native id 不冲突，才一对一配对。两个来源分别出现两次和一次时保留两条，不用全局文本集合去重。
- 缺少 turn id 时，只有 native id 能证明重复；不会仅凭相同文本合并。不同 turn 或不同明确消息 id 的相同文本仍计为独立输入。
- 无 id 的跨格式配对以“同 turn、同文本是双写表示”为兼容假设；极少数同一 turn 中切换格式后真正重复输入的记录可能无法区分，应保留原始快照供审计。
- UserMessage 的 turn_id 用于归属，不新增模型配置事件。一个 turn 可以包含多条追加输入；例如合成回归为 7 条用户消息、24 条助手消息、6 个 native turn 模型配置。
- 模型/强度仍从 turn_context 获取并按 turn_id 去重；旧记录缺少可用 turn_id 时保留其记录级统计，不用用户消息数补齐或猜测模型轮次。

## 合成回归

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s skills/insights-aggregator/tests -v
```

从源仓根目录运行。测试只创建临时合成会话与独立 `--home`，覆盖新旧双写、重复输入、未知/空内容、归属隔离、冻结前缀、旧 meta/facet 失效、Claude 缓存保留及窗口/数量上限；不会扫描真实历史或调用模型。

## 其他信号

- **git commit/push**：`exec_command.arguments.cmd`（string 或 list）含 `git commit` / `git push` 子串。
- **响应时间**：上一个 assistant_text/tool_use 时间戳 → 下一个 user_message 时间戳，2s–1h 有效（与 Claude 口径一致）。
- **first_prompt**：第一条非注入 user_message 前 200 字符。
- **会话摘要**：Codex 无内置 summary 行（Claude 有 `type:summary`），留空由 facet 提取补足。
- **分支与继承**：单个物理文件内部仍是线性 JSONL，但可能物化父会话历史。通过物理 owner 与 lineage 排除继承历史，不使用 Claude 的 parentUuid 最佳分支算法。


## 续写、交互与复核

新旧用户输入和可见助手答复都排除整条消息为 `automation_heartbeat_run_now`、单独的 `<automation_heartbeat_run_now>` 标签或该标签包裹的控制消息。正文中讨论该名称或标签的消息照常保留。实际答复仍按同一轮次和原生消息 ID 去重。

`rollout-时间-会话UUID_分段UUID.jsonl[.zst]` 的各段分别验身份。相同物理分段在归档与活动目录重复时选最新副本。预冻结 manifest 在同一会话条目里用 `continuations` 数组列出续写段，每段提供自己的 path、session_id、byte_length、mtime_ns 和 sha256。分段的原生轮次配置重复或身份矛盾时整条报错，不能靠相似文字猜归属。分叉比对仍只使用父源的首段，后续段延续的累计计数缺少可靠基线时不可据此估算费用。分叉首轮前没有本地上下文的孤立中断以行号单列。

Codex exec 和子代理单列。桌面端同一会话中的自动心跳与带有 Automation ID 的任务模板排除，保留后续用户补充。结构化答复取 answer，批注保留 annotation 和补充请求，去除宿主界面上下文。交互名称来自调用 ID，不能将通知当提问。按[可见消息索引](review-evidence.md)复查交付和后续反馈。
