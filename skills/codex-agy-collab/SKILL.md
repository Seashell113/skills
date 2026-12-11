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
| 明确要求另一侧模型做方案复核、异构盲审、边界挑刺、交叉排障或多文档只读调研抽取 | 双向只读互调（默认） | `references/cross-review.md` |
| 在 Codex 中需借 `agy`/Gemini 去账本腔改人话，或显式要求按本 Skill 润色回复、群同步、PR 说明 | Antigravity 内直接改写；Codex 内单向调低推理 `agy` | `references/prose-polish.md` |
| 在 Antigravity 中**已点名 Codex** 且意图为编码、实现模块、重构或补单测 | 自动分流为独立 worktree 隔离写，无需记忆额外开关；**只读要求永远优先于混合意图**（如“让 Codex 审一下并给出修改方案，只读”仍走盲审） | `references/isolated-write.md` |
| 在 Antigravity 中**未点名 Codex** 的编码任务 | **严禁静默外包写代码**；仅当判断某块边界清晰的硬核逻辑交给 Codex 更稳妥时，先用一句话征询用户同意，确认后再拉起 | `references/isolated-write.md` |

相邻 Skill 边界：常规前端审查（含版本级、局部、暂存、复审）由 `fe-code-review` 承接，仅在明确要求跨模型异构复核时进入本 Skill；单工具常规写作与文案编辑由 `natural-writing` 承接；网页版 ChatGPT 调度由 `codex-chatgpt-dispatch` 承接。

## 二、安全与合规底线

1. **走官方 CLI 复用桌面登录态**：只调用官方 `codex` 与 `agy` 可执行文件。严禁提取 OAuth Token 接入第三方代理，严禁读取桌面端内部服务凭证，严禁绕过宿主权限审批。
2. **单层互调防套娃**：任意一次任务链最多允许 **1 层** 跨宿主调用（主控 → 受控算子 → 返回结果退出）。提示词中必须明确要求受控算子禁止再次发起跨宿主调用。
3. **沙箱提权最小化**：若当前宿主沙箱阻止访问外部二进制、登录态或网络，只对单次 CLI 调用申请必要权限，不放宽全局配置，不把提权命令与无关操作拼接。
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
- 常规实现用主力编码档（`medium`/`high`），复杂状态机或高风险跨模块实现切换至旗舰能力档 + `high`。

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

## 四、按任务动态选型与默认模型档位

### 1. `Antigravity → Codex` 动态选型（严禁盲目依赖本机默认模型）

不同用户的 `~/.codex/config.toml` 可能未配置或默认停留在轻量档（如 `luna` / 旧版模型），直接省略 `-m` 会在高风险任务中静默降智；反过来全部锁死单一 `high` 档也会造成轻量任务浪费。调用 `codex exec` 前按以下 3 步动态选型（用户显式指定模型或档位时优先服从）：

1. **读取本机可用模型清单**：读取 `$CODEX_HOME/models_cache.json`（默认 macOS/Linux 为 `~/.codex/models_cache.json`，Windows 为 `%USERPROFILE%\.codex\models_cache.json`），仅筛选 `visibility == "list"` 的在列模型，按 `priority`、`description` 与 `supported_reasoning_levels` 识别以下四类角色（不把具体版本号写死进调用习惯）：
   - **旗舰复杂档**（`description` 标明 `most capable` / `complex coding`，如当前 `gpt-6.2-astra` 家族）；
   - **主力编码档**（`description` 标明 `go-to model for coding`，如当前 `gpt-6.2-sol` 家族）；
   - **视觉/操作特长档**（`description` 标明 `visual understanding` / `computer use`，如当前 `gpt-6.1-terra` 家族；缺失时回退旗舰或主力档）；
   - **轻量快速档**（`description` 标明 `easier tasks` / `affordable`，如当前 `gpt-6-luna` 家族；**严禁用于架构盲审、复杂编码或验收裁决**）。
2. **按任务类型显式传入 `-m <MODEL_SLUG>` 与 `-c model_reasoning_effort=<EFFORT>`**（见下表）。
3. **无缓存兜底与实际模型核验**：若本机不存在或无法读取 `models_cache.json`，先检查 `config.toml` 的 `model` 字段；若发现默认模型为轻量档（如 `luna`）或已过时旧版且当前属于盲审/核心实现任务，必须先向用户明示风险，不得静默降智执行。每次执行后核对 `codex exec` 启动头打印的 `model` 与 `reasoning effort`，向用户汇报时附注实际运行的模型与档位（若发生回退或降级须显式说明）。

### 2. 双向任务档位对照表

模型 ID 可能随宿主版本迭代；若指定模型报不可用，先核对本机可用模型列表并向用户说明，不静默换成错误能力水位或推理强度。

| 场景 | 方向 | 推荐模型角色 / ID | 推理强度 | 说明 |
| --- | --- | --- | --- | --- |
| 高风险架构裁决、全量 diff/评测反乐观盲审 | `Antigravity → Codex` | Codex 旗舰复杂档（如 `gpt-6.2-astra`） | `high`（极难按需 `xhigh`） | 显式传 `-m` 与 `effort`，不依赖默认配置 |
| 常规只读盲审、局部挑刺、方案讨论 | `Antigravity → Codex` | Codex 主力编码档（如 `gpt-6.2-sol`） | 常规审查 `high` / 短文规则讨论 `medium` | 兼顾深度与耗时 |
| 多文档调研、批量资料抽取与归纳 | `Antigravity → Codex` | Codex 主力编码档（如 `gpt-6.2-sol`） | `medium`（含深度去魅或复杂归纳可 `high`） | 默认参考档；按输入体量与摘要失真风险权衡，不硬锁上限 |
| 独立 worktree 隔离写（常规 / 复杂核心） | `Antigravity → Codex` | 常规用主力编码档；复杂状态机用旗舰复杂档 | 常规 `medium`~`high` / 复杂 `high` | 走预建隔离 worktree，严禁落到轻量档 |
| 截图视觉、UI 走查或浏览器相关审查 | `Antigravity → Codex` | Codex 视觉特长档（如 `gpt-6.1-terra`）或旗舰档 | `medium`~`high` | 视本机在列模型择优 |
| 纯轻量机械核查 / 简单格式检查 | `Antigravity → Codex` | Codex 轻量快速档（如 `gpt-6-luna`） | `low`~`medium` | 仅限低风险简单任务 |
| 异构盲审、反方复核 | `Codex → Antigravity` | `gemini-4-carbon-high` | 高推理 | 走 `--mode plan --sandbox` |
| 日常文本润色、改人话 | `Codex → Antigravity` | `gemini-4-hydrogen-low`（超 150 行跨段重组用 `medium`） | 低/中推理 | **严禁开启 High / XHigh** |
| 显式精修定稿 | `Codex → Antigravity` | `gemini-4-carbon-low`（长文 `medium`） | 低/中推理 | 仅用户明确要求精修或点名 Carbon 时选用 |
| 显式叙事备选 | `Codex → Antigravity` | `claude-sonnet-5-5-low`（长文 `medium`） | 低/中推理 | 仅用户明确点名 Sonnet 时选用 |

- **大体积语料与混合任务的选型权衡（参考，非硬锁）**：表内档位为默认参考坐标。当任务同时包含“大吞吐原始语料/长文检索抽取”与“去魅挑刺/方案判断”时，避免仅因尾步带审阅性质就惯性直上旗舰复杂档粗读全量原文；常规大语料优先通过本地脚本预筛或交主力编码档（如 `gpt-6.2-sol`）处理，兼顾吞吐耗时与额度开销。若跨文档隐含矛盾咬合极深、先做中间摘要容易丢失关键边界或分母细节（或额度充裕且追求单次零折损深读），再按需选用旗舰复杂档直读原文。

## 五、失败与异常处理

- CLI 缺失、未登录或配额耗尽：直接汇报具体报错与可替代路径（例如人切窗口完成），不伪造结果，不绕道非官方渠道。
- 只读防护异常（如 `agy` 仍试图创建文件或生成 plan artifact）：立即中止并记录现场，向用户报告限制，不忽略异常继续推进。
- 模型 ID 过期或参数行为变化：记录原始错误输出，提醒用户核对最新 CLI 帮助信息后更新对应参数。
- 子进程超时或中途异常：保留已回收的 `stdout` / `stderr` 与隔离 worktree 现场，不自动执行破坏性清理。
