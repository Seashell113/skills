---
name: codex-agy-collab
description: |-
  Codex 与 Antigravity（agy）双工具安全互调与协同底座：覆盖双向只读异构盲审与挑刺、
  双持场景下的中文技术文本润色与理解转写（在 Codex 中调 agy 把生硬高推理输出改为自然中文或按决策视角重构长底账，或在 Antigravity 中按同套规则改写并反查事实），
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
| 明确要求另一侧模型做方案复核、异构盲审、边界挑刺、交叉排障或多文档只读调研抽取 | 双向只读互调（默认） | `references/cross-review.md` |
| 在 Codex 中需借 `agy`/Gemini 去账本腔改人话，或将长底账/多线调研转写为决策阅读材料 | Antigravity 内直接处理；Codex 内单向调 `agy`（可选保真润色或理解转写模式）并反查事实 | `references/prose-polish.md` |
| 在 Antigravity 中**已点名 Codex** 且意图为编码、实现模块、重构或补单测 | 自动分流为独立 worktree 隔离写，无需记忆额外开关；**只读要求永远优先于混合意图**（如“让 Codex 审一下并给出修改方案，只读”仍走盲审） | `references/isolated-write.md` |
| 在 Antigravity 中**未点名 Codex** 的编码任务 | **严禁静默外包写代码**；仅当判断某块边界清晰的硬核逻辑交给 Codex 更稳妥时，先用一句话征询用户同意，确认后再拉起 | `references/isolated-write.md` |

相邻 Skill 边界：常规前端审查（含版本级、局部、暂存、复审）由 `fe-code-review` 承接，仅在明确要求跨模型异构复核时进入本 Skill；单工具常规写作与文案编辑由 `natural-writing` 承接；网页版 ChatGPT 调度由 `codex-chatgpt-dispatch` 承接。

## 二、安全与合规底线

1. **走官方 CLI 复用桌面登录态**：只调用官方 `codex` 与 `agy` 可执行文件。严禁提取 OAuth Token 接入第三方代理，严禁读取桌面端内部服务凭证，严禁绕过宿主权限审批。
2. **单层互调防套娃**：任意一次任务链最多允许 **1 层** 跨宿主调用（主控 → 受控算子 → 返回结果退出）。提示词中必须明确要求受控算子禁止再次发起跨宿主调用。
3. **沙箱提权最小化**：若当前宿主沙箱阻止访问外部二进制、登录态或网络，只对单次 CLI 调用申请必要权限，不放宽全局配置，不把提权命令与无关操作拼接。
   - Antigravity 调 Codex 时，若同一会话已明确遇到 Codex 配置拒读，原命令按次申请后成功，且环境未变、本次委派仍获授权，可直接为这一次调用申请必要的外层权限。保留 Codex 内层沙箱，每次单独审批。原因不明或环境变化时重新核查，审批拒绝即停。
4. **区分强只读与常规受限模式**：
   - `codex exec -s read-only` 由 Codex CLI 沙箱执行只读限制；
   - `agy --mode plan --sandbox` 在部分环境下仍可能允许工作区、临时目录或工作树外写入，禁 artifact 与防套娃依赖提示词约束，且事后 `git status` 无法提前阻止写入，也无法发现被 Git 忽略或落在工作树外的写入。
   - 因此按风险分级执行：
     - **常规仓库盲审 / 纯文本润色**：可使用 `agy --mode plan --sandbox` 配合提示词约束（纯文本润色要求不调用任何工具最稳妥），并在调用后抽检输出与 `git status`；
     - **严格不可写目标目录（禁止对目标目录产生任何写入）**：启动前若无法通过宿主文件权限、只读挂载或工具权限策略在工具层硬约束禁写，**直接停止调用 `agy`**，改用 `codex exec -s read-only` 或人工审阅，不把干净工作树或事后 `git status` 当成严格只读护栏；若连 CLI 自身状态目录落盘都不可接受，直接人工审阅，不启动任何外部 Agent CLI。

## 三、CLI 动态探测与调用骨架（macOS / Linux / Windows）

发起调用前先按当前操作系统探测并核验实际可执行文件；未找到时直接报告缺失并给出官方安装指引，不猜测未核实的路径：

- **macOS / Linux（zsh / bash，用 `[ -x "<path>" ]` 核验）**：
  - `codex`（`<CODEX_BIN>`）：依次检查 `command -v codex`、`/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex`、`/opt/homebrew/bin/codex`、`/usr/local/bin/codex`。
  - `agy`（`<AGY_BIN>`）：依次检查 `command -v agy`、`~/.local/bin/agy`、`/opt/homebrew/bin/agy`、`/usr/local/bin/agy`。
- **Windows（优先 PowerShell，用 `Get-Command -CommandType Application` / `Test-Path` 核验；避免用 `cmd.exe` 单引号传参）**：
  - `codex`（`$CODEX_BIN`）：依次检查 `(Get-Command codex -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source`、`"$env:LOCALAPPDATA\Programs\OpenAI\Codex\bin\codex.exe"`（独立 CLI 安装路径）、`"$env:APPDATA\npm\codex.cmd"`（npm 全局安装路径）。若仅安装了桌面端且终端未暴露 `codex`，上述候选可能全部为空，需先按官方指引安装独立 CLI 或 npm 包。
  - `agy`（`$AGY_BIN`）：依次检查 `(Get-Command agy -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source`、`"$env:LOCALAPPDATA\agy\bin\agy.exe"`、`"$env:USERPROFILE\.local\bin\agy.exe"`。
  - Windows 原生参数转发说明：PowerShell 7.3+ 才默认启用新版原生参数转发，且遇到 `.cmd`（如 `codex.cmd`）时仍可能经过 `cmd.exe` 导致内嵌双引号丢失。因此 `-c` 枚举值优先传不带内层双引号的写法（如 `-c approval_policy=never`、`-c model_reasoning_effort=high`），**Codex 多行/含引号提示词统一通过 UTF-8 stdin（末尾 `-`）传入**；调用 `agy` 时若正文含复杂引号且使用旧版 PowerShell，优先在 PowerShell 7.3+ 执行或规避裸双引号。

### 1. Antigravity → Codex（只读盲审 / 挑刺）

调用前先按第四节从本机 Codex 模型清单动态确定 `<MODEL_SLUG>` 与 `<EFFORT>`（不依赖本机默认 `config.toml`，防止他人环境默认落到轻量模型）。

macOS / Linux：

```bash
<CODEX_BIN> exec -s read-only --ephemeral \
  -m <MODEL_SLUG> \
  -c approval_policy=never \
  -c model_reasoning_effort=<EFFORT> \
  -c 'notify=[]' \
  -C <目标工作树> "<指令>"
```

Windows（PowerShell，经 UTF-8 stdin 传正文以防 `.cmd` 吞引号）：

```powershell
$utf8NoBom = [System.Text.UTF8Encoding]::new($false)
$OutputEncoding = $utf8NoBom
[Console]::InputEncoding = $utf8NoBom
$prompt = @'
<指令>
'@
$prompt | & $CODEX_BIN exec -s read-only --ephemeral `
  -m <MODEL_SLUG> `
  -c approval_policy=never `
  -c model_reasoning_effort=<EFFORT> `
  -c 'notify=[]' `
  -C <目标工作树> -
```

- 严格只读场景直接从 `stdout` 回收结果，不加 `-o`；仅当用户明确要求将报告落盘时再加 `-o <报告路径>`。
- `--ephemeral` 避免向 Codex Desktop 侧边栏写入临时审阅会话。
- 注意：`codex` 中 `-p` 表示 `--profile`，单次非交互直调固定使用 `codex exec`。

### 2. Antigravity → Codex（独立 worktree 隔离写）

具体前置检查、可写根核对与验收步骤见 `references/isolated-write.md`；`<MODEL_SLUG>` 与 `<EFFORT>` 按第四节动态选型。核心命令骨架：

macOS / Linux：

```bash
<CODEX_BIN> exec -s workspace-write \
  -m <MODEL_SLUG> \
  -c approval_policy=never \
  -c model_reasoning_effort=<EFFORT> \
  -c 'notify=[]' \
  -C <预建独立worktree> "<指令>"
```

Windows（PowerShell）：

```powershell
$utf8NoBom = [System.Text.UTF8Encoding]::new($false)
$OutputEncoding = $utf8NoBom
[Console]::InputEncoding = $utf8NoBom
$prompt = @'
<指令>
'@
$prompt | & $CODEX_BIN exec -s workspace-write `
  -m <MODEL_SLUG> `
  -c approval_policy=never `
  -c model_reasoning_effort=<EFFORT> `
  -c 'notify=[]' `
  -C <预建独立worktree> -
```

- **不加 `--ephemeral`**，保留 `~/.codex/sessions/`（Windows 为 `%USERPROFILE%\.codex\sessions\`）会话轨迹，便于在 Codex Desktop 回看或 `resume`。
- 按第四节选择实现档位。已有兼容性用例或失败样本时，随任务一并提供。

### 3. Codex → Antigravity（常规只读盲审 / 润色）

调用前必须确保目录切换成功后再启动 `agy`（防止切目录失败而在原目录误审错误仓库）。**重要运行机制**：headless `-p` 模式下，具体哪些文件允许读取取决于本次运行模式与本机 `agy` 有效权限规则；凡命中需要交互审批却无法弹窗授权的读取（例如 `--mode plan` 下默认访问工作树外路径），都会被自动拒绝（`read_file` auto-denied），**且进程退出码仍可能为 `0`**。因此：

- **不要在 `-p` 中让 `agy` 再去读取 `~/.agents/skills/` 下的规程文件**；纯文本润色直接将规则要点、上下文信封与原文内联并声明“不调用任何工具”。
- 跨目录盲审如受当前模式或权限规则限制，可按需通过 `--add-dir <目录>` 扩展可读目录，但 `--add-dir` 会将该目录纳入工作区范围，若需只读保护必须另行落实权限约束。
- 回收结果时**不能只看退出码为 `0`**，必须同时检查 `stdout` 与 `stderr` 是否包含 `no output produced` / `auto-denied` 等拒权提示，并核实审阅正文确实引用了目标文件证据。

macOS / Linux：

```bash
cd <目标工作树> && <AGY_BIN> --mode plan --sandbox --model <模型ID> -p '单次非交互只读调用：直接在回复正文输出最终结果，严禁修改任何文件，严禁创建 implementation_plan.md 或任何 artifact，严禁停下等待确认，严禁再次发起跨宿主调用。
<具体任务与上下文>'
```

Windows（PowerShell，必须 `-LiteralPath` 加 `-ErrorAction Stop` 防止切目录失败继续执行）：

```powershell
$prompt = @'
单次非交互只读调用：直接在回复正文输出最终结果，严禁修改任何文件，严禁创建 implementation_plan.md 或任何 artifact，严禁停下等待确认，严禁再次发起跨宿主调用。
<具体任务与上下文>
'@
Push-Location -LiteralPath <目标工作树> -ErrorAction Stop
try {
  & $AGY_BIN --mode plan --sandbox --model <模型ID> -p $prompt
} finally {
  Pop-Location
}
```

- `-p` 后必须紧跟提示词参数，且首句必须显式声明直出正文、禁写文件、禁建 artifact 与防套娃；纯文本润色额外声明“不调用任何工具”。
- 注意：不要同时传入 `--disable-slash-commands`，在已实测版本（`v1.5.22`）中该参数会触发告警并使 `--mode plan` 失效。
- 统一检查 `stdout` / `stderr` 并核验正文证据后再展示或按授权落盘。

## 四、按任务选模型和档位

### Antigravity → Codex

先看这次委派要交付什么。优先满足用户点名的模型或档位。未指定时，通用任务优先用在列的 `gpt-6.3-astra`，在同一模型内调节推理强度。下表给出起点，允许根据错误代价、可验证性、时间和额度调整。

| 这次要交什么 | 建议从哪档开始 |
| --- | --- |
| 判据明确的机械核对、逐项回归、按固定字段摘录原文和出处 | `low` |
| 需要归并语义的批量提取、局部讨论、边界清楚的隔离实现与补测 | `medium` |
| 独立审查、验收裁决、兼容修复、跨来源判断或处理缺失与矛盾 | `high` |
| 跨模块架构取舍、复杂状态机、多个相互制约的时序问题 | `xhigh` |
| 难以拆分、已有几种解法仍难判定的单点问题 | 按需 `max` |
| 多条证据线深度耦合，确需一次独立综合 | 按需 `ultra`，仍只委派一层 |

大批材料可用脚本预筛或带出处的摘要定位，最后要挑刺也无需整批升档。按失真风险决定抽查还是直读相关原件，尤其注意分母、主语、时序和例外条件。篇数不决定档位，也无需一律拆段或禁用摘要。给出已有失败样本和可执行的验收条件，升档无法补回缺失的证据。

**调用前查清单。** 读取 `$CODEX_HOME/models_cache.json`（默认 `~/.codex/models_cache.json`，Windows 用 `%USERPROFILE%\.codex\models_cache.json`）。在 `visibility == "list"` 的条目中核对 `slug` 和 `supported_reasoning_levels[].effort`。截图审查还要核对图像输入能力，可按任务选择在列的视觉特长模型。目录 `priority` 只表示排序，与 Fast 无关。

- 未点名且首选不在列或不支持所需档位时，结合当前清单的能力描述和支持档位选同等适用的模型，说明选择。别仅凭 `complex coding` 之类的词命中旧版，也别将轻量模型用于高风险裁决。
- 清单缺失、疑似过期时，先用当前宿主可用模型列表核实。配置里的 `model` 只是线索。用户指定的组合不可用，或无法确认满足任务要求时，说明缺口和替代方案，等待确认，不静默换档。
- 显式传 `-m <MODEL_SLUG> -c model_reasoning_effort=<EFFORT>`。回收时核对启动头或可靠回执中的 `model` 和 `reasoning effort`，汇报实际值。缺证据只报请求值，发生不符说明偏差，不能算指定组合已验收。Codex 普通子代理的默认值不决定这次 CLI 调用。

### Codex → Antigravity

按当前可用清单核对模型的完整 ID，清单缺失或过期时用 `agy models` 刷新，再显式传 `--model`。用户已点名的组合不可用时说明情况，不擅自替换。

- 异构盲审、反方复核可用 `gemini-4-neon-high` 或 `gemini-4-carbon-high`。按任务和当前可用性选一位，通常无需双跑。按第三节检查拒权提示和正文证据。
- 调度 Antigravity 内置 Claude Opus（用户点名“Opus / 反重力 Opus”且未显式点名 `Claude Code / claude CLI` 时默认路由至此）：先通过 `agy models` 动态核对当前在列的 Opus 完整 ID（若 CLI 请求超时，先检查代理环境变量是否已注入系统代理）；Codex 侧显式传 `agy --mode plan --sandbox --model <OPUS_ID>`，Antigravity 内部若 `invoke_subagent` 未开放 Opus 枚举，走内置 `conversations`（`ConversationService/CreateConversation` + `transcript_full.jsonl` 回收），不误调外部 `claude` CLI。
- 中文加工按 `references/prose-polish.md` 区分两类可选策略：短文与常规回复做保真润色选低、中推理档；长底账理解转写可按体量选对应理解档并由原主控反查关键前提，避免套用盲审流程。

## 五、失败与异常处理

- CLI 缺失、未登录或配额耗尽：直接汇报具体报错与可替代路径（例如人切窗口完成），不伪造结果，不绕道非官方渠道。
- 只读防护异常（如 `agy` 仍试图创建文件或生成 plan artifact）：立即中止并记录现场，向用户报告限制，不忽略异常继续推进。
- 模型 ID 过期或参数行为变化：记录原始错误输出，提醒用户核对最新 CLI 帮助信息后更新对应参数。
- 子进程超时或中途异常：保留已回收的 `stdout` / `stderr` 与隔离 worktree 现场，不自动执行破坏性清理。
