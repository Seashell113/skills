---
name: codex-agy-collab
description: |-
  Codex 与 Antigravity（agy、反重力）双向委派。跨宿主做工程实现与调试修回、持续调研、方案讨论、
  技术文稿润色与理解转写、只读复核和独立盲审时使用。包括“让 Codex 补单测”“调 agy 润色”
  “按复测结果再改一版”“接着上次让他查的继续”“换个人独立挑刺”或点名 codex-agy-collab。
  看已有委派上下文，用户无需重报工具、会话 ID 或选择持久模式。写代码仅限获准的 Antigravity 委派 Codex 在独立 worktree 实施。
  常规前端代码审查（版本级、局部、暂存或复审，用 fe-code-review）、单工具常规写作与文案编辑（用 natural-writing）、
  网页版 ChatGPT 调度（用 codex-chatgpt-dispatch）以及 HTML 网页交付（用 human-html-artifact / beautiful-article）不触发本 skill。
---

# codex-agy-collab

主控负责判断是否需要另一端、选择会话、验收结果。小改和普通自检直接在当前宿主完成。已获准的连续委派由主控维护，用户给反馈即可。

## 一、意图分流与触发优先级

先根据任务和角色选择会话，再读相应规程。持续多久和单轮推理档位分别决定。

- **同一目标需要前情**。预期要修回、补证、比较方案或反复改稿，首轮即保留 ID。收到新证据、失败样本或反馈时，优先回到原执行者，只给变化和本轮验收条件。按 [按任务续接](references/sessions.md) 操作，主控记录任务与对端 ID，核对目录、权限、上一轮是否结束。无需用户指定轮次。
- **需要新判断**。独立盲审、独立验收、对照组和无关任务各自新开，不带前一人的结论。原审阅者复核新证据可续接，标明是跟进。一次问答沿用第三节单次命令，Codex 一次性只读保留 `--ephemeral`。
- **没有可靠对应关系**。不要按最近会话、标题或目录猜。先看原任务交接和回执。超时、占用或结果不明时先查执行状态与产物，不重发。若旧会话已不可恢复或上下文反复失真，确认无在途写入后带关键原件和验证结果另开，记下原因。

连续任务的会话规程与下列业务规程配合使用。

| 用户意图 | 执行路由与前置条件 | 需读取的规程 |
| --- | --- | --- |
| 双向只读排障、调研、方案讨论 | 沿用同一问题的假设、反例和出处。agy 按本机配置正常调用，Codex 显式只读 | 连续时读 `references/sessions.md` |
| 要求另一侧模型做独立方案复核、异构盲审或挑刺 | 冻结原件与基线，新开只读会话。agy 用 `--mode plan --sandbox`，脚本首轮选 `--agy-mode plan` | `references/cross-review.md` |
| 在 Codex 中需借 `agy`/Gemini 去账本腔改人话，或将长底账/多线调研转写为决策阅读材料 | Antigravity 内直接处理；Codex 内单向调 `agy`（可选保真润色或理解转写模式）并反查事实 | `references/prose-polish.md` |
| 在 Antigravity 中**已点名或已授权 Codex 接手同一任务** 且意图为编码、实现模块、重构或补单测 | 自动分流为独立 worktree 隔离写，无需记忆额外开关；**只读要求永远优先于混合意图**（如“让 Codex 审一下并给出修改方案，只读”仍走盲审） | `references/isolated-write.md` |
| 在 Antigravity 中**未点名且未授权 Codex** 的编码任务 | **严禁静默外包写代码**；仅当判断某块边界清晰的硬核逻辑交给 Codex 更稳妥时，先用一句话征询用户同意，确认后再拉起 | `references/isolated-write.md` |

相邻 Skill 边界：常规前端审查（含版本级、局部、暂存、复审）由 `fe-code-review` 承接，仅在明确要求跨模型异构复核时进入本 Skill；单工具常规写作与文案编辑由 `natural-writing` 承接；网页版 ChatGPT 调度由 `codex-chatgpt-dispatch` 承接。

## 二、安全与合规底线

1. **走官方 CLI 复用桌面登录态**：只调用官方 `codex` 与 `agy` 可执行文件。严禁提取 OAuth Token 接入第三方代理，严禁读取桌面端内部服务凭证，严禁绕过宿主权限审批。
2. **单层委派**。每一轮都由发起端直接调用对端并回收。提示词明确禁止受托端再委派或调回。调换主控时由另一端独立发起。
3. **按需申请一次调用的权限**。同一会话已确认原命令受外层限制、按次申请后成功且环境未变时，后续已授权的同类委派直接申请该次必要权限，不重复试跑已知会失败的命令。比如反重力启动 Codex 时无法读配置。每次仍由宿主审批，保留受托端隔离。环境变化或原因不明时先核查。审批被拒即停，不改全局权限、不切模式重投、不拼接无关命令。
4. **按任务决定受托端权限**。在派工前选好，续接时保留原调用方式。
   - Codex 调研、讨论和盲审显式用 `-s read-only`。这允许读取可访问的全局技能和项目规则。裸调用可能继承可写配置。只有明确授权的实现与修回用[隔离工作树](references/isolated-write.md)与 `-s workspace-write`。
   - agy 调研、讨论和改稿用本机正常模式。只给所需原件和范围，要求只读。纯文本直接给材料，禁止工具。独立盲审用 `--mode plan --sandbox`，只给审查所需的原件，不带原作者的判断。
   - 普通模式可能自动批准编辑。终端沙箱限制命令，文件工具另有权限，plan 也不能保证禁写。两者都要核对原件和工作树。严格禁写且没有文件系统级保护时，改用只读 Codex 或人工审阅。连 CLI 自身状态都不允许落盘时直接人工审阅。

## 三、CLI 动态探测与调用骨架（macOS / Linux / Windows）

发起调用前先按当前操作系统探测并核验实际可执行文件；未找到时直接报告缺失并给出官方安装指引，不猜测未核实的路径：

- **macOS / Linux（zsh / bash，用 `[ -x "<path>" ]` 核验）**：
  - `codex`（`<CODEX_BIN>`）：依次检查 `command -v codex`、`/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex`、`/opt/homebrew/bin/codex`、`/usr/local/bin/codex`。
  - `agy`（`<AGY_BIN>`）：依次检查 `command -v agy`、`~/.local/bin/agy`、`/opt/homebrew/bin/agy`、`/usr/local/bin/agy`。
- **Windows（优先 PowerShell，用 `Get-Command -CommandType Application` / `Test-Path` 核验；避免用 `cmd.exe` 单引号传参）**：
  - `codex`（`$CODEX_BIN`）：依次检查 `(Get-Command codex -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source`、`"$env:LOCALAPPDATA\Programs\OpenAI\Codex\bin\codex.exe"`（独立 CLI 安装路径）、`"$env:APPDATA\npm\codex.cmd"`（npm 全局安装路径）。若仅安装了桌面端且终端未暴露 `codex`，上述候选可能全部为空，需先按官方指引安装独立 CLI 或 npm 包。
  - `agy`（`$AGY_BIN`）：依次检查 `(Get-Command agy -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1).Source`、`"$env:LOCALAPPDATA\agy\bin\agy.exe"`、`"$env:USERPROFILE\.local\bin\agy.exe"`。
  - Windows 原生参数转发说明：PowerShell 7.3+ 才默认启用新版原生参数转发，且遇到 `.cmd`（如 `codex.cmd`）时仍可能经过 `cmd.exe` 导致内嵌双引号丢失。因此 `-c` 枚举值优先传不带内层双引号的写法（如 `-c approval_policy=never`、`-c model_reasoning_effort=high`），**Codex 多行/含引号提示词统一通过 UTF-8 stdin（末尾 `-`）传入**；调用 `agy` 时若正文含复杂引号且使用旧版 PowerShell，优先在 PowerShell 7.3+ 执行或规避裸双引号。

以下为单次调用骨架。多轮时先读 [按任务续接](references/sessions.md)，按该页首轮命令或脚本起步，尤其注意 Codex 持久只读要去掉 `--ephemeral`。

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
  -c 'sandbox_workspace_write.writable_roots=[]' \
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
  -c 'sandbox_workspace_write.writable_roots=[]' `
  -m <MODEL_SLUG> `
  -c approval_policy=never `
  -c model_reasoning_effort=<EFFORT> `
  -c 'notify=[]' `
  -C <预建独立worktree> -
```

- **不加 `--ephemeral`**，保留 `~/.codex/sessions/`（Windows 为 `%USERPROFILE%\.codex\sessions\`）会话轨迹，便于在 Codex Desktop 回看或 `resume`。
- 按第四节选择实现档位。已有兼容性用例或失败样本时，随任务一并提供。

### 3. Codex → Antigravity

先核对目标目录，在该目录单独执行。调研、方案讨论和文稿使用下列普通调用。让 CLI 采用用户现有设置，不强制 `auto`，不关闭终端沙箱，不跳过审批。**独立盲审**在可执行文件后添加 `--mode plan --sandbox`。持续盲审的脚本首轮指定 `--agy-mode plan`。

```bash
"$AGY_BIN" --model "$MODEL" --output-format json -p '只读，直接返回正文，禁止修改文件、创建计划或 artifact、再次委派。必需材料被拒时以 DENIED 开头说明缺项。
<本轮任务、可用材料与验收条件，纯文本加“不调用任何工具”>'
```

Windows 使用上文 UTF-8 设置和 here-string。

```powershell
$prompt = @'
只读，直接返回正文，禁止修改文件、创建计划或 artifact、再次委派。必需材料被拒时以 DENIED 开头说明缺项。
<本轮任务、可用材料与验收条件，纯文本加“不调用任何工具”>
'@
Push-Location -LiteralPath $dir -ErrorAction Stop
try {
  & $AGY_BIN --model $model --output-format json -p $prompt
} finally {
  Pop-Location
}
```

- **按需加载**。可见名称仅表示发现了 Skill。需要某项全局技能时点名，按实际读取路径、关键条款和原件核实。不要读取凭据或整份私有配置来验证生效。桌面权限、CLI 设置与项目规则分别核对。不要混用 `--disable-slash-commands`，它会关闭技能展开，且在实测的 agy 1.5.22 上与 plan 冲突。
- **避免不必要的读取和审批**。执行者无需加载派工方的协作规程。纯文本内联规则与原文。计划模式可能拒读项目外材料，盲审前准备独立快照或内联必要片段。`--add-dir` 会扩大工作区，不能当作只读授权。
- **验收**。检查退出码、JSON、两路输出和必需证据。无头调用无法交互审批，退出码 0 和 `SUCCESS` 也可能伴随 `denied_actions`、`auto-denied`、空正文或仅在正文报告受阻。按[异常恢复](references/sessions.md#异常恢复)核对，缺证不算完成。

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
- 中文加工按 `references/prose-polish.md` 区分两类可选策略：短文与常规回复做保真润色选低、中推理档；长底账理解转写可按体量选对应理解档并由原主控反查关键前提，避免套用盲审流程。

## 五、失败与异常处理

- CLI 缺失、未登录或配额耗尽：直接汇报具体报错与可替代路径（例如人切窗口完成），不伪造结果，不绕道非官方渠道。
- 只读防护异常（如 `agy` 仍试图创建文件或生成 plan artifact）：立即中止并记录现场，向用户报告限制，不忽略异常继续推进。
- 模型 ID 过期或参数行为变化：记录原始错误输出，提醒用户核对最新 CLI 帮助信息后更新对应参数。
- 超时或中断后保留原进程信息、已收到的输出和隔离 worktree，按 [异常恢复](references/sessions.md#异常恢复) 核查，禁止另起一轮重复写入。
