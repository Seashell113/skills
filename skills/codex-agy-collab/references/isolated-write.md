# Antigravity → Codex 独立 worktree 隔离写规程

按 [SKILL.md](../SKILL.md) 第一节确认要直连 Codex CLI 后，才使用下列命令与建树步骤。环境已管理隔离工作树时，核实原树保护、写集和在途状态，复用已有隔离树与任务，按第四节独立验收。

## 一、触发与授权边界

1. **适用前提**：仅在 **Antigravity 宿主** 场景下触发。
2. **用户已点名或授权 Codex 执行当前任务**：按任务意图自动判断。**只读要求永远优先于混合意图**（例如“让 Codex 审一下并给出修改方案，只读”或“先别改代码”仍走 `references/cross-review.md`）；仅当明确包含编码、实现、重构、补单测意图且无只读约束时，自动走本规程，无需用户记忆显式开关。
3. **用户未点名且未授权 Codex**：**严禁静默外包写代码**。如果 Antigravity 判断某块硬核状态机、长链逻辑或复杂算法交给 Codex 实现更稳妥，先用一句话征求用户确认（例如：“这块逻辑边界比较清晰，要不要派 Codex 在独立 worktree 里写，写完我来跑验证验收？”），收到明确同意后再拉起。
4. **持续修回**。可独立验收的实现即使要分多轮也可委派，首轮就按[按任务续接](sessions.md)保留会话。仍需人在场实时决策的步骤由主控处理。

## 二、执行前可写根核对与隔离准备（必检）

1. **先核对实际可写根与主工作树无路径交集（有交集即停止）**：
   - `-C` 只决定工作目录，`workspace-write` 实际可写范围除 `-C` 目录外，还可能包含默认临时目录（macOS/Linux 为 `/tmp`、`$TMPDIR`，Windows 为 `%TEMP%`、`%TMP%`）及本机 Codex 配置中的额外可写根（`sandbox_workspace_write.writable_roots`）；
   - 创建 worktree 前，先比较解析后的真实路径：只要实际可写范围与原主工作树存在**任何路径交集**（无论原主工作树本身落入可写根，还是其子目录如 `/work/main/src` 被配置为可写根），新建另一个 worktree 都无法撤掉对交集路径的写权限。此时**直接停止自动隔离写**并向用户说明无法在沙箱层隔离原工作树（仅当用户调整路径/配置或明确放弃隔离保护确认继续时再执行）。
2. **再创建或核对独立隔离 worktree（绝不在脏主工作树直接写）**：
   - 核对目标仓库状态与基线分支/commit；
   - 从明确基线创建独立 Git worktree 和专用分支，或复用用户明确指定的干净隔离 worktree；
   - 若目标目录不是 Git 仓库，停止并说明无法做 worktree 隔离，由用户确认是否指定独立拷贝目录。
3. **冻结任务契约与写集边界**：给 Codex 的指令必须写清四件事：
   - 目标任务、输入契约与预期改动范围；
   - 明确禁止修改的文件或模块边界（含严禁改动主工作树）；
   - 完成后必须在隔离 worktree 内执行的验证命令（包括适用的历史回归、已知失败样本或最小复现）；
   - 明确禁止 `git push`、删除分支、改写主分支历史或再次调用其他 Agent CLI。

## 三、启动命令骨架

预计继续调试，优先使用[连续任务命令](sessions.md#新的连续任务)。原生方式需在下列命令的 `exec` 之后加 `--json` 取 ID，续接按同一目录和沙箱显式 `resume`。以下单次命令保留轨迹。

按 `SKILL.md` 第四节核实在列模型与支持档位，显式传入 `<MODEL_SLUG>` 和 `<EFFORT>`。

macOS / Linux：

```bash
<CODEX_BIN> exec -s workspace-write \
  -c 'sandbox_workspace_write.writable_roots=[]' \
  -m <MODEL_SLUG> \
  -c approval_policy=never \
  -c model_reasoning_effort=<EFFORT> \
  -c 'notify=[]' \
  -C <隔离worktree路径> "<冻结的任务契约与验证要求>"
```

Windows（PowerShell，经 UTF-8 stdin 传正文防止 `.cmd` 参数转发丢双引号）：

```powershell
$utf8NoBom = [System.Text.UTF8Encoding]::new($false)
$OutputEncoding = $utf8NoBom
[Console]::InputEncoding = $utf8NoBom
$prompt = @'
<冻结的任务契约与验证要求>
'@
$prompt | & $CODEX_BIN exec -s workspace-write `
  -c 'sandbox_workspace_write.writable_roots=[]' `
  -m <MODEL_SLUG> `
  -c approval_policy=never `
  -c model_reasoning_effort=<EFFORT> `
  -c 'notify=[]' `
  -C <隔离worktree路径> -
```

- 脚本和上述原生调用都仅在本次请求清空额外可写根，仍须核对实际生效范围。宿主临时目录等默认可写路径依然存在。
- **不加 `--ephemeral`**，让轨迹自然落盘到 `~/.codex/sessions/`（Windows 为 `%USERPROFILE%\.codex\sessions\`），方便用户在 Codex Desktop 侧边栏回看完整过程或 `resume` 续接。
- 回收时按 `SKILL.md` 第四节核对实际运行的模型与档位。

## 四、主控独立验收与收口

Codex 返回后，主控必须独立完成以下验收，不能只复述子进程的口头结论：

1. **检查写集与双工作树差异**：在隔离 worktree 内查看 `git status` 和 `git diff`，确认无越界改动、临时文件或敏感信息；同时复核原主工作树未受波及。
2. **独立复跑关键验证**：由主控亲自执行核心单测、构建或验收脚本，核实真实退出码与输出。
3. **修回**。仍在原授权内，沿用原 ID、原隔离树和允许范围，交给原执行者复现和修正。先确认未提交改动确属上轮结果，无其他人在写。每轮再查可写根、累计 diff、新增写集与回归结果。独立验收另开只读会话。
4. **收口交付**：
   - 验证通过后，按当前任务授权决定合并回目标分支或保留隔离分支供用户审阅；
   - 汇报时写清：改动摘要、主控实测验证结果、隔离分支/worktree 位置，以及是否存在未决边界或需人工复核点；
   - 未确认集成或保留状态前，不擅自删除仍有价值的隔离分支和 worktree。
