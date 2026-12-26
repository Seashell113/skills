# 按任务续接

本页仅用于直连对端 CLI。由环境派出的任务在原环境续接和回收，不把环境 ID 交给脚本或另行接管底层会话。

## 主控如何选择

把对端会话绑定到**一件事和一个角色**。判断下一轮是否需要前面的尝试、反例、取舍和原话，替用户选好路径。工程按同一问题修回，调研按同一问题补证，方案按同一组约束推演，文稿按同一读者和材料修改，都适合保留原执行者。无需等用户说“持久化”。一次长推理可以只用一次，短任务也可以分多轮。

- 先看本次任务已有的交接。确认是本任务创建、可继续使用的对端会话。不要接管桌面主控或在途会话。新任务、要求从头看、独立验收和盲审另开。不要用 fork 复制已有答案做盲审。
- 续接前核对方向、原 ID、角色、工作目录真实路径、分支、上轮改动和可用权限。核实前一进程结束，没有其他执行者占用。同一写任务独占一个隔离 worktree。只读转写入、写入改只读或范围改变时重新判断授权与隔离，不沿用旧权限。
- 只交本轮变化、必要约束和验收条件。例如“复测时跨日样本仍重复，见新增用例。只改原解析器，重跑原用例和新增用例。”前情可能被压缩，涉及关键数字、最新原件和否决条件时重新给依据。对端每轮禁止再委派。
- 人只需看结果、偏差和仍待决定的事。主控在现有任务交接里留一行，如“导出限额修回 · AGY → Codex · 任务名 / 对端 ID · 目录与分支 · 仅改 limit.py · 第 2 轮已验负数 · 待测非整数”。可引用本机回执，避免复制全文。个人 ID 不进公共仓。完成后标明收口，停止派工。续接不保持后台进程，也不会自动唤醒主控。

## 新的连续任务

在本机允许保存少量回执时，优先使用 [session.py](../scripts/session.py)。它每次只派一轮模型任务。用 Python 3.9+，先按 SKILL.md 第三、四节核对官方 CLI、可用模型和档位。脚本优先从 PATH 查找，macOS 也检查第三节的备用路径。把下列 `$S` 换成该脚本的绝对路径，命令在已核实的目标目录单独运行。示例的任务名、模型和内容按需替换，轮次由主控维护。

```bash
# Codex 调 agy。普通任务沿用本机设置，纯文本每轮禁工具
python3 "$S" agy export-notice 1 --model gemini-4-hydrogen-low -p '不调用工具。给研发群改写一句，保留事实和限制。导出已通过 8 个本地样本，预发待验。'
python3 "$S" agy export-notice 2 -p '不调用工具。补充预发已验 2 个样本，别扩大范围。'

# 另开独立盲审，复核留在这位审阅者的原会话
python3 "$S" agy check-limit 1 --agy-mode plan --model gemini-4-carbon-high -p '独立核对 limit.py 边界，引用源码和反例。'
python3 "$S" agy check-limit 2 -p '补充同目录的用例。原反例还成立吗？'

# Antigravity 调 Codex，持续只读
python3 "$S" codex quota-study 1 --model gpt-6.3-astra --effort medium -p '核对 README.md 与样例的限额定义，列出处和分歧。'
python3 "$S" codex quota-study 2 -p '新增一条反例，见 samples.md 最后一行。原判断要改吗？'

# Antigravity 调 Codex，先通过隔离写规程，每轮重申同一写集
python3 "$S" codex quota-fix 1 --model gpt-6.3-astra --effort medium --write limit.py -p '修复达到上限仍应通过的边界。跑 python3 -B check.py。'
python3 "$S" codex quota-fix 2 --write limit.py -p '负数仍放行，补修并验证反例和原用例。'
python3 "$S" show quota-fix
```

- 首轮用唯一短任务名和轮次 1。续接沿用任务名、方向和目录，按已核实的上一轮加一。默认重传原模型和档位，有依据时可显式调整。长正文可用 `-p -` 从 UTF-8 stdin 读。脚本自动补只读或写集、防套娃提示。审阅、润色及隔离写仍遵循各自规程。
- agy 新任务默认 `normal`，即不指定执行模式或终端沙箱，实际权限由本机设置决定。盲审首轮指定 `--agy-mode plan`，对应 `--mode plan --sandbox`。后续可省略，旧版无 `agy_mode` 的回执按 plan 延续。脚本拒绝中途切换。若宿主设置改变，主控仍需重新核对授权。
- 回执位于 `$GANCAO_SKILLS_HOME/codex-agy-collab/state/<任务名>/`，根默认 `~/.gancao-skills`，Windows 默认 `%USERPROFILE%\.gancao-skills`。采用本机私有目录，放在工作树和受托可写根之外。每轮独占一个编号，先占位再派工。它防止同一目录同一任务同轮重投，保护不到其他名称、手工调用或其他主控。前轮 ID 与最近正文记录不一致，或分支、HEAD、范围变化时会停下，先核对差异。
- `--write` 仅适用于已获准的 Codex 隔离写。它是给模型的写集约束，无法提供文件级强制保护。脚本做基本目录检查并请求清空额外可写根，主控仍要按 [隔离写规程](isolated-write.md) 核实实际沙箱、主树和临时目录。严格禁写目标不交给无法硬约束的 agy。
- 收到 `answered` 表示 CLI 返回了正文。主控仍要对照原件、复测、检查两棵树和实际模型。回执中 `model` 和 `effort` 是请求值，`seconds` 是本轮进程耗时。两端的 `usage` 等可能按会话累计，按同 ID 相邻回执核实口径后再取差值，勿直接累加或当作费用。上下文明显失真或维持成本高时，带关键证据重开。

## 原生调用

已有可靠 ID 的原生委派直接沿用。宿主只允许原生 CLI、不能写辅助回执、没有 Python 或使用 Windows `.cmd` 时也走这条路径。仅在新派工前选择路径，审批拒绝或已提交后不换入口重试。由主控在原交接处记录进行中、回执和验收结果，串行提交。以下展示两端各自的首轮和续接，按所在宿主二选一。

```bash
# AGY → Codex，-C 和 -s 放在 resume 前，正文通过 UTF-8 stdin 输入后关闭
"$CODEX_BIN" exec --json -C "$DIR" -s read-only -m "$MODEL" -c model_reasoning_effort="$EFFORT" -c approval_policy=never -c 'notify=[]' -
"$CODEX_BIN" exec --json -C "$DIR" -s read-only -m "$MODEL" -c model_reasoning_effort="$EFFORT" -c approval_policy=never -c 'notify=[]' resume "$THREAD_ID" -

# Codex → AGY，已在目标目录，每轮重申只读、禁 artifact 和再委派
# 普通调用如下。盲审或旧版 plan 任务每轮都在 --model 前加 --mode plan --sandbox
"$AGY_BIN" --model "$MODEL" --output-format json -p "$PROMPT"
"$AGY_BIN" --model "$MODEL" --output-format json --conversation "$CONVERSATION_ID" -p "$DELTA"
```

Windows 按 SKILL.md 第三节的 PowerShell 目录保护和 UTF-8 管道传参，把相应 JSON 参数与续接参数放在同一位置。持久 Codex 两轮都不加 `--ephemeral`。获准写入时在隔离 worktree 从首轮开始用 `-s workspace-write -c 'sandbox_workspace_write.writable_roots=[]'`，每轮重申写集、禁 Git 写、禁跨宿主和验证要求。

- Codex 从 JSONL 的 `thread.started.thread_id` 取 ID，确认退出码 0、`turn.completed`、无失败事件并取得最终 `agent_message`。不要把中间进度当结论。
- agy 取 JSON 的 `conversation_id`。确认退出码 0、`status=SUCCESS`、无 `denied_actions` 和错误、正文 `response` 有效，并查两路输出的拒权提示。要求必需原件被拒时以 `DENIED` 开头报告。脚本会拦截该标记，主控还要核对实际引用，防止漏读。
- 续接前确认 ID 来自该任务的成功回执且为完整 UUID，返回后再逐字核对。禁止 `--last`、`--continue`、会话标题或“最近一次”兜底。无论命令成功与否，都按本轮目标验收证据。

## 异常恢复

1. 等待超时先查原进程和结果。已有明确交接和回执时直接复用，不必每轮列目录。需要定位时用 `show` 列当前目录任务名，`show <任务名>` 查看轮号、状态和 PID。按任务归属核实，不自动选一条。先核对该目录 `latest.json` 中最近一次有效答复的 ID 和轮次，必要时核对 `.stdout`、`.stderr`、原宿主轨迹及工作树。进程仍在时只等原调用，不再派工。PID 可能被复用，核对命令和目录。成功时保留每轮元数据和最近一份正文，异常时保留现场。
2. 缺 ID、ID 不符、拒权、空回复、重复轮次、`pending` 或 `unconfirmed` 不算完成。勿删占位、改轮号、换名重投或借提权绕过拒绝。先查是否已有副作用。结果已经落地就验收并记入交接。
3. 已确认原进程结束且能核实原 ID、任务与权限，可按原生方式继续**剩余工作**，标明后续以原生交接为准。否则确认可安全交接后，保留原件、已验证结论、未决分歧、失败尝试和下一步，另开并记录换号原因。无法排除重复写入风险时只做独立核查并报告。
