---
name: codex-agy-collab
description: |-
  Codex 与 Antigravity（agy）双工具安全互调与协同底座：覆盖双向只读异构盲审与挑刺、
  双持场景下的中文技术文本润色（在 Codex 中调低推理 agy 把生硬高推理输出改写为自然中文，或在 Antigravity 中按同套去账本腔规则改写），
  以及 Antigravity 向 Codex 委派独立 worktree 隔离写任务。
  当用户说“让 Codex / agy / Antigravity 盲审、复核、挑刺、查缺口”、
  “让 Codex 写这块逻辑或补单测”、“调 agy 润色、把 Codex 回复改人话、去账本腔、润色发群里”，
  或显式点名 codex-agy-collab 时使用。
  常规前端代码审查（版本级、局部、暂存或复审，用 fe-code-review）、单工具常规写作与文案编辑（用 natural-writing）、
  网页版 ChatGPT 调度（用 codex-chatgpt-dispatch）以及 HTML 网页交付（用 human-html-artifact / beautiful-article）不触发本 skill。
---

# codex-agy-collab

Codex 与 Antigravity（`agy`）的轻量双工具协同底座。只封装官方 CLI 安全互调、异构盲审、中文技术润色和隔离写委派，不绑定个人主控习惯，也不依赖特定知识库或私有配置。

普通小改、单路径实现或需要长时间人工盯盘纠偏的工作，直接留在当前宿主或由人切换窗口共享 Git 分支处理，不必为自动化强行跨 CLI 套壳。

## 一、意图分流与触发优先级

命中场景后只读取对应的 `references/` 文件，避免盲审、润色和编码规则互相串味：

| 用户意图 | 执行路由与前置条件 | 需读取的规程 |
| --- | --- | --- |
| 明确要求另一侧模型做方案复核、异构盲审、边界挑刺或交叉排障 | 双向只读互调（默认） | `references/cross-review.md` |
| 在 Codex 中需借 `agy`/Gemini 去账本腔改人话，或显式要求按本 Skill 润色回复、群同步、PR 说明 | Antigravity 内直接改写；Codex 内单向调低推理 `agy` | `references/prose-polish.md` |
| 在 Antigravity 中**已点名 Codex** 且意图为编码、实现模块、重构或补单测 | 自动分流为独立 worktree 隔离写，无需记忆额外开关；**只读要求永远优先于混合意图**（如“让 Codex 审一下并给出修改方案，只读”仍走盲审） | `references/isolated-write.md` |
| 在 Antigravity 中**未点名 Codex** 的编码任务 | **严禁静默外包写代码**；仅当判断某块边界清晰的硬核逻辑交给 Codex 更稳妥时，先用一句话征询用户同意，确认后再拉起 | `references/isolated-write.md` |

相邻 Skill 边界：常规前端审查（含版本级、局部、暂存、复审）由 `fe-code-review` 承接，仅在明确要求跨模型异构复核时进入本 Skill；单工具常规写作与文案编辑由 `natural-writing` 承接；网页版 ChatGPT 调度由 `codex-chatgpt-dispatch` 承接。

## 二、安全与合规底线

1. **走官方 CLI 复用桌面登录态**：只调用官方 `codex` 与 `agy` 可执行文件。严禁提取 OAuth Token 接入第三方代理，严禁读取桌面端内部服务凭证，严禁绕过宿主权限审批。
2. **单层互调防套娃**：任意一次任务链最多允许 **1 层** 跨宿主调用（主控 → 受控算子 → 返回结果退出）。提示词中必须明确要求受控算子禁止再次发起跨宿主调用。
3. **沙箱提权最小化**：若当前宿主沙箱阻止访问外部二进制、登录态或网络，只对单次 CLI 调用申请必要权限，不放宽全局配置，不把提权命令与无关操作拼接。
4. **区分强只读与约定型防护**：
   - `codex exec -s read-only` 由 Codex CLI 沙箱执行只读限制；
   - `agy --mode plan --sandbox` 在部分环境下仍可能允许工作区或临时目录写入，且禁 artifact 与防套娃依赖提示词约束。对严格只读敏感目录调用 `agy` 前，先核对工作区基线干净（或在临时副本目录执行），调用后复查 `git status` 确认零意外写入；若环境无法满足只读前提，停止调用并向用户说明。

## 三、CLI 动态探测与调用骨架

发起调用前先按顺序探测并核验实际可执行文件（`[ -x "<path>" ]`）；未找到时直接报告缺失并给出官方安装指引，不猜测未核实的路径：

- **Codex CLI（`<CODEX_BIN>`）**：依次检查 `command -v codex`、`/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex`、`/opt/homebrew/bin/codex`、`/usr/local/bin/codex`。
- **Antigravity CLI（`<AGY_BIN>`）**：依次检查 `command -v agy`、`~/.local/bin/agy`、`/opt/homebrew/bin/agy`、`/usr/local/bin/agy`。

### 1. Antigravity → Codex（只读盲审 / 挑刺）

```bash
<CODEX_BIN> exec -s read-only --ephemeral \
  -c 'approval_policy="never"' \
  -c 'model_reasoning_effort="high"' \
  -c 'notify=[]' \
  -C <目标工作树> "<指令>"
```

- 严格只读场景直接从 `stdout` 回收结果，不加 `-o`；仅当用户明确要求将报告落盘时再加 `-o <报告路径>`。
- `--ephemeral` 避免向 Codex Desktop 侧边栏写入临时审阅会话。
- 注意：`codex` 中 `-p` 表示 `--profile`，单次非交互直调固定使用 `codex exec`。

### 2. Antigravity → Codex（独立 worktree 隔离写）

具体前置检查、可写根核对与验收步骤见 `references/isolated-write.md`。核心命令骨架：

```bash
<CODEX_BIN> exec -s workspace-write \
  -c 'approval_policy="never"' \
  -c 'notify=[]' \
  -C <预建独立worktree> "<指令>"
```

- **不加 `--ephemeral`**，保留 `~/.codex/sessions/` 会话轨迹，便于在 Codex Desktop 回看或 `resume`。
- 复杂算法或架构实现可按需追加 `-c 'model_reasoning_effort="high"'`。

### 3. Codex → Antigravity（受限只读盲审 / 润色）

调用前显式进入已核定的目标工作树（确保读取目标仓库而非错误目录），调用结束后核对工作区无意外写入：

```bash
cd <目标工作树> && <AGY_BIN> --mode plan --sandbox --model <模型ID> -p '单次非交互只读调用：直接在回复正文输出最终结果，严禁修改任何文件，严禁创建 implementation_plan.md 或任何 artifact，严禁停下等待确认，严禁再次发起跨宿主调用。
<具体任务与上下文>'
```

- `-p` 后必须紧跟提示词参数，且首句必须显式声明直出正文、禁写文件、禁建 artifact 与防套娃。
- 统一从 `stdout` 回收纯文本结果，由主控核验后再展示或按授权落盘。

## 四、默认模型档位参考

模型 ID 可能随宿主版本迭代；若指定模型报不可用，先检查本机可用模型列表并向用户说明，不静默换成错误推理强度。

| 场景 | 方向 | 默认模型 / 强度 | 说明 |
| --- | --- | --- | --- |
| 异构盲审、边界挑刺 | `Antigravity → Codex` | `model_reasoning_effort="high"` | 走只读 `codex exec` |
| 异构盲审、反方复核 | `Codex → Antigravity` | `gemini-4-carbon-high` | 高推理，走 `--mode plan --sandbox` |
| 日常文本润色、改人话 | `Codex → Antigravity` | `gemini-4-hydrogen-low`（超 150 行跨段重组用 `medium`） | **严禁开启 High / XHigh** |
| 显式精修定稿 | `Codex → Antigravity` | `gemini-4-carbon-low`（长文 `medium`） | 仅用户明确要求精修或点名 Carbon 时选用 |
| 显式叙事备选 | `Codex → Antigravity` | `claude-sonnet-5-5-low`（长文 `medium`） | 仅用户明确点名 Sonnet 时选用 |
| 独立 worktree 隔离写 | `Antigravity → Codex` | Codex 默认主力模型（复杂逻辑加 `high`） | 走预建隔离 worktree |

## 五、失败与异常处理

- CLI 缺失、未登录或配额耗尽：直接汇报具体报错与可替代路径（例如人切窗口完成），不伪造结果，不绕道非官方渠道。
- 只读防护异常（如 `agy` 仍试图创建文件或生成 plan artifact）：立即中止并记录现场，向用户报告限制，不忽略异常继续推进。
- 模型 ID 过期或参数行为变化：记录原始错误输出，提醒用户核对最新 CLI 帮助信息后更新对应参数。
- 子进程超时或中途异常：保留已回收的 `stdout` / `stderr` 与隔离 worktree 现场，不自动执行破坏性清理。
