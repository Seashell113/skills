# Antigravity 本地会话与可见答复

在 [collect.py](../scripts/collect.py) 显式传入 `--agy-dir ~/.gemini`，按需与 Claude Code、Codex 一起采集。省略该参数时不扫描 Antigravity，以前留下的相关缓存也不会进入本次聚合。适配器只覆盖 Antigravity 本地现存导出，无法从最早记录推断启用时间，也不读取独立 Gemini CLI 的聊天历史。

## 渠道与归属

[agy.py](../scripts/agy.py) 在指定目录下检查 `antigravity`、`antigravity-cli` 两个宿主的 `conversation_summaries.db`，按会话 ID 关联 `brain/<id>/.system_generated/logs/transcript_full.jsonl` 和同宿主的 `conversations/<id>.db`。两份摘要可能互相收录，用主摘要的来源、正文所在宿主和轨迹来源区分渠道。相同 ID 的两份正文须逐字节一致，冲突时排除并记录原因。

| 渠道 | 识别与统计 |
| --- | --- |
| `root` | 主摘要中嵌套深度为零、无父代理且来源为空的会话。分叉仍属根会话，另存 `parent_id`。空来源不能证明设备或操作者身份。 |
| `branch` | `conversation_parents` 中的用户旁支。只读自己导出的对话，既不补入父会话历史，也不按相同文字删除追问。 |
| `cli` | 来源后缀 `_CLI`、仅有 CLI 正文或轨迹来源 17 等命令行记录。按 `thread_source=exec` 单列，排除在常规会话与 facet 之外。 |

摘要中的嵌套深度、父代理 ID 或 `trajectory_metadata_blob` 的外部父 ID（字段 5）及子代理标记（字段 8）可识别子代理。子代理排除。轨迹来源 19 可能为自动化，即使有 `USER_EXPLICIT` 也保留 `possible_automation` 提示。根会话与旁支按显式输入统计，不能据此断言为真人发起的任务数。

## 编辑、分叉和时间窗口

1. 以物理行号定位，同一 `step_index` 只保留最后一次导出。输入须为 `USER_INPUT`、`source=USER_EXPLICIT`，且 `<USER_REQUEST>` 内有非空文字。答复仅取 `PLANNER_RESPONSE`、`status=DONE` 且正文含非空白字符的片段，包括同时带工具调用的片段。工具参数、结果和推理内容不作为事件。
2. `parent_references.data` 的字段 6 指向会话，指向自身的记录不构成分叉。取最后一个外部引用。优先使用 `steps.metadata` 的字段 20 → 4 确认步骤来源，排除来自其他会话的步骤。分叉有时会改写答复里的会话 ID，仅靠全文相同会漏排。步骤来源缺失时，仅在确认分叉并可核对父导出时，按时间、角色、全文一次匹配一条，保留多次独立输入。父导出缺失时排除该分叉并提示。
3. `agy_scan(base)` 返回来源清单和诊断，`agy_parse(info, ParsedSession)` 生成 `user` 与 `assistant_text` 事件。事件含带时区的 `ts`、`line`（物理行从 1 开始）、`step`、`text`、`model` 和 `has_tools`。由 `project_window` 统一按 `(since, as_of]` 裁切。后来编辑可能改变旧窗口的重跑结果。
4. `agy_response_models` 按带模型标识的可见答复片段计。一段对话可以使用多个模型。不能把宿主名等同于模型名，或将答复片段视作原生轮次、任务、费用或完整工具活动。

## 复核与缓存

- 先看采集摘要的 `antigravity_scan`。其中 `exports`、`summary_mirrors`、`duplicate_exports`、`children_excluded` 和 `channels` 是扫描全量。`issues` 列出缺失或损坏的索引、会话库、导出、未知归属及冲突。损坏的 JSONL 或解析期间源文件变化会进入 `failure_details`。有缺口时注明覆盖边界。
- 查看单会话 `source_audit` 的 `path`、`parent_id` 和各项物理行号。重点检查 `superseded_user_lines`、`empty_user_lines`、`missing_request_lines`、`blank_response_lines`、`inherited_lines`。其中 `origin_only_lines` 标明依据步骤来源排除且未精确配对的行。`inherited_inputs` 是整份导出的继承输入数，窗口内数量按 `inherited_input_timestamps` 另算。
- `unrepresented_db_steps` 列出数据库里未见对应导出行的输入或答复型步骤（14、15），不补写正文。`end_with_text` 仅反映整份导出最后一条记录能否看到完成态文字，无法判定窗口末尾状态、任务结果或 CLI 的 stdout。
- `transcript_sha256` 是导出物理字节摘要。缓存指纹 `sha256` 还包含渠道、归属元数据与分叉父导出身份。父导出改变即重算分叉并使旧 facet 失效。SQLite 只读打开，存在非空 WAL 时在临时目录回放私有副本。多个文件没有全局一致快照，采集中若宿主持续写入，排查诊断后再采集。

上述数据库字段来自本地格式观察。遇到未知版本时先核对元数据和导出对应关系。离线回归可在本 Skill 目录执行 `python3 -B -m unittest discover -s tests -p 'test_agy.py'`，用例仅使用合成数据。
