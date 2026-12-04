# Antigravity → Codex 独立 worktree 隔离写规程

用于 Antigravity 将边界清晰、可机械验收的硬核实现模块单向委派给 Codex 在独立 Git worktree 中完成，并在完成后由主控独立验收。

## 一、触发与授权边界

1. **适用前提**：仅在 **Antigravity 宿主** 场景下触发。
2. **用户已点名 Codex**：按任务意图自动判断。**只读要求永远优先于混合意图**（例如“让 Codex 审一下并给出修改方案，只读”或“先别改代码”仍走 `references/cross-review.md`）；仅当明确包含编码、实现、重构、补单测意图且无只读约束时，自动走本规程，无需用户记忆显式开关。
3. **用户未点名 Codex**：**严禁静默外包写代码**。如果 Antigravity 判断某块硬核状态机、长链逻辑或复杂算法交给 Codex 实现更稳妥，先用一句话征求用户确认（例如：“这块逻辑边界比较清晰，要不要派 Codex 在独立 worktree 里写，写完我来跑验证验收？”），收到明确同意后再拉起。
4. **耗时与形态边界**：
   - 适合预计 5～20 分钟、输入输出明确、验收可机械化（单测、类型检查、构建、脚本校验）的单次实现任务；
   - 预计 30 分钟以上、需求仍在变化或需要中途人工盯盘纠偏的长时任务，建议直接在 Codex Desktop 启动独立会话推进，不用 CLI 盲跑。

## 二、执行前隔离与可写根准备（必检）

1. **绝不在当前共享或脏工作树直接跑 `workspace-write`**：
   - 先核对目标仓库状态与基线分支/commit；
   - 从明确基线创建独立 Git worktree 和专用分支，或复用用户明确指定的干净隔离 worktree；
   - 若目标目录不是 Git 仓库，停止并说明无法做 worktree 隔离，由用户确认是否指定独立拷贝目录。
2. **核对实际可写根，防止跨目录误写**：
   - `-C` 只决定工作目录，`workspace-write` 默认仍可能包含临时目录（macOS/Linux 为 `/tmp`、`$TMPDIR`，Windows 为 `%TEMP%`、`%TMP%`）及本机 Codex 配置中的额外可写根（`sandbox_workspace_write.writable_roots`）；
   - 若原主工作树本身位于上述临时目录或额外可写根内，仅在同一临时目录新建 worktree 无法物理阻止写回原目录。此时应将隔离 worktree 放在独立目录之外，或先核对原工作树状态并在任务结束后复核主工作树未被改动。
3. **冻结任务契约与写集边界**：给 Codex 的指令必须写清四件事：
   - 目标任务、输入契约与预期改动范围；
   - 明确禁止修改的文件或模块边界（含严禁改动主工作树）；
   - 完成后必须在隔离 worktree 内执行的验证命令（单测、lint、typecheck 或最小复现）；
   - 明确禁止 `git push`、删除分支、改写主分支历史或再次调用其他 Agent CLI。

## 三、启动命令骨架

macOS / Linux：

```bash
<CODEX_BIN> exec -s workspace-write \
  -c 'approval_policy="never"' \
  -c 'notify=[]' \
  -C <隔离worktree路径> "<冻结的任务契约与验证要求>"
```

Windows（PowerShell）：

```powershell
$prompt = @'
<冻结的任务契约与验证要求>
'@
& $CODEX_BIN exec -s workspace-write `
  -c 'approval_policy="never"' `
  -c 'notify=[]' `
  -C <隔离worktree路径> $prompt
```

- **不加 `--ephemeral`**，让轨迹自然落盘到 `~/.codex/sessions/`（Windows 为 `%USERPROFILE%\.codex\sessions\`），方便用户在 Codex Desktop 侧边栏回看完整过程或 `resume` 续接。
- 涉及复杂状态机、高难度排障修复或严密契约实现时，可追加 `-c 'model_reasoning_effort="high"'`。

## 四、主控独立验收与收口

Codex 返回后，主控必须独立完成以下验收，不能只复述子进程的口头结论：

1. **检查写集与双工作树差异**：在隔离 worktree 内查看 `git status` 和 `git diff`，确认无越界改动、临时文件或敏感信息；同时复核原主工作树未受波及。
2. **独立复跑关键验证**：由主控亲自执行核心单测、构建或验收脚本，核实真实退出码与输出。
3. **收口交付**：
   - 验证通过后，按当前任务授权决定合并回目标分支或保留隔离分支供用户审阅；
   - 汇报时写清：改动摘要、主控实测验证结果、隔离分支/worktree 位置，以及是否存在未决边界或需人工复核点；
   - 未确认集成或保留状态前，不擅自删除仍有价值的隔离分支和 worktree。
