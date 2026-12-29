# codex-agy-collab

> 面向同时使用 Codex（Desktop / CLI）与 Antigravity（`agy`）双持用户的轻量协同 Skill 与入门指引。

## 是什么

Codex 和 Antigravity 可以把同一件事交给原执行者继续做。主控根据任务决定续接或新开，记住会话 ID 和工作目录。你可以直接给反馈，无需管理编号。

- **持续调研和方案讨论**。保留比较标准、争议和出处，补一份材料后让原分析者重新判断。
- **独立盲审**。让另一端从原件出发，检查遗漏、回归风险和不必要的复杂度。
- **中文润色与理解转写**。短文保留事实改表达，长稿可按读者需求重组，主控核对原文和结论成立的条件。
- **隔离写入**。在 Antigravity 中点名或授权 Codex 后，由它在独立工作树实现、修回，主控独立验证。只读要求优先。

## 谁来调度

当前环境能把任务交给另一端并收回结果，且满足本次模型、权限与隔离要求时，优先使用环境的调度能力。已有的执行者在原任务回报，修回沿原渠道继续。环境提供的调度命令也属于这条路径。

只能切换模型或调用同一宿主的子代理时，仍可在授权范围内由 Codex 直接调用 `agy`，或由 Antigravity 直接调用 `codex`。两条路径不重复派同一任务，审批拒绝或回报超时都不会触发自动改道。

## 怎么选会话

| 场景 | 推荐做法 | 原因 |
| --- | --- | --- |
| 接着修复、核对新证据、根据意见改稿 | 原任务、原角色继续 | 保留失败样本和取舍。每轮仍核对最新文件和权限 |
| 新问题、对照组、独立验收 | 新开 | 避免沿袭原判断 |
| 常规单路径小改动、普通自检 | **当前宿主直接完成** | 不必消耗双端配额 |
| 架构选型、跨模块契约、复杂排障、大改动合入前 | **本 Skill 只读异构盲审** | 低摩擦引入异构模型冷读源真相，暴露盲区 |
| Codex 写完技术结论 / 长底账太拗口难读 | **本 Skill 中文润色或理解转写** | 短文保真润色；长底账可选由 Codex 交硬底账、`agy` 重构可读主线并由原主控反查关键前提 |
| Antigravity 委派边界明确的模块实现与修回 | **本 Skill 隔离 worktree 委派 Codex** | 写集与主工作树隔离，保留 Codex 会话可回看，主控独立跑测试验收 |

## 你可以这样说

```text
让 Codex 盲审一下当前分支的改造方案，重点看边界缺口和回归风险
调 agy 帮我挑挑这份技术方案的刺，别客气
调 agy 把上面这段 Codex 结论润色一下，改成适合发研发群的自然中文
让 Codex 在独立 worktree 把这个状态机解析器和单测写完，写完你来验收
复测发现跨日样本仍重复，让刚才写的人修，再单独找人盲审
上次反重力整理的两个方案，补了压测数据，再看看选型会不会变
刚才那版群通知，预发只过了两个样本，把范围说清楚
```

## 直连 CLI 的前置条件与安全边界

- 连续任务可用 Python 3.9+ 标准库脚本，每轮一次调用。只在本机 `~/.gancao-skills/codex-agy-collab/state/` 按任务保存回执和最近一份正文，可通过 `GANCAO_SKILLS_HOME` 调整根目录。异常时保留输出以便恢复。没有 Python、只允许原生 CLI 或不宜额外落盘时，按[续接用法](references/sessions.md)选适用的官方 CLI 方式。

- **Codex CLI**：已安装 ChatGPT 桌面端内置 Codex CLI 或官方 `codex` CLI，并完成本人账号登录（Windows 独立 CLI 默认路径通常为 `%LOCALAPPDATA%\Programs\OpenAI\Codex\bin\codex.exe`，npm 安装通常为 `%APPDATA%\npm\codex.cmd`；仅安装桌面端但终端无 `codex` 时需先安装官方 CLI，首次在 Windows 启用原生沙箱可按官方文档初始化，如 `codex sandbox setup --elevated --current-user`）。
- **Antigravity CLI**：已安装官方 `agy` CLI 并保持桌面端本人登录态（macOS/Linux 支持 `~/.local/bin/agy` 或 Homebrew Cask；Windows 可经 PowerShell 运行 `irm https://antigravity.google/cli/install.ps1 | iex`，默认路径 `%LOCALAPPDATA%\agy\bin\agy.exe`）。
- 在 macOS 验证了两端 CLI 的按 ID 续接。宿主的技能加载和执行权限需要分别核实。Windows 尚未真机验证，使用 `.cmd` 时按原生 PowerShell 步骤执行。
- **合规红线**：仅走官方 CLI 复用本机本人登录态。严禁提取 OAuth Token 接入第三方代理，严禁读取桌面端内部服务凭证。
- **日常任务**。调研、讨论和改稿时，agy 使用本机正常配置，按需读取指定的全局 Skill 和授权材料。纯文本内联原文并禁止工具。Codex 显式使用 `-s read-only`，避免继承本机写权限。
- **盲审和隔离**。独立盲审另开会话。agy 选 `--mode plan --sandbox`，脚本首轮加 `--agy-mode plan`，旧版会话自动沿用该组合。普通模式可能允许编辑，plan 也不提供严格禁写保证。严格禁写需硬隔离、只读 Codex 或人工复核。

## 安装与分发

个人公开仓（`Seashell113/skills`）是本 Skill 的唯一开发主真源。团队内部如需分发，由维护者单向同步至团队私有 Skills 仓后，按团队仓库的统一安装命令拉取即可。

从个人公开仓安装（Codex 与 Antigravity 通用全局目录）：

```bash
npx skills add https://github.com/Seashell113/skills.git -g --skill codex-agy-collab -y
```

评审分支本地安装验证：

```bash
npx skills add . -g -a codex -a antigravity -a antigravity-cli --skill codex-agy-collab -y
```

更新时重新执行对应来源的安装命令。Skill 列表、正文和所需引用分别核实。无头模式可能因权限限制返回空正文或仅在正文中报告拒权。遇拒先查原回执和实际产物，不放开全局权限或切换模式重投。

## 与相近 Skill 的区别

- **`natural-writing`**：单工具通用的中文技术写作与编辑规范，不涉及跨宿主 CLI 调用；`codex-agy-collab` 面向双持用户，核心价值在于跨工具安全互调、异构盲审以及在 Codex 中自动借低推理 `agy` 去账本腔改写并保真核验。
- **`fe-code-review`**：常规前端代码审查（版本级、局部、暂存、复审）由其承接；仅明确要求跨模型异构盲审时使用本 Skill。
- **`codex-chatgpt-dispatch`**：面向 Codex 调度 ChatGPT 网页版指定档位（如 Pro）或网页生图；本 Skill 使用环境跨宿主调度或直连官方 CLI，不依赖网页浏览器。

## 目录结构

| 路径 | 用途 |
| --- | --- |
| `SKILL.md` | 调度方式、会话选择、权限与验收、直连 CLI 命令和模型档位 |
| `references/sessions.md`、`scripts/session.py` | 直连 CLI 的双向续接、本机回执和异常恢复 |
| `references/cross-review.md` | 异构只读盲审协议（基线冻结、源真相先行、标签与本地裁决） |
| `references/prose-polish.md` | 上下文感知中文技术润色与理解转写规程（保真润色 / 决策重构双模式与防幻觉反查） |
| `references/isolated-write.md` | `Antigravity → Codex` 独立 worktree 隔离写、可写根核对与主控验收规程 |
| `evals/evals.json` | 触发分流、负触发与边界验证用例 |
| `tests/test_session.py` | macOS / Linux 运行 `python3 -B tests/test_session.py`，离线检查串线、超时、重复派工和异常回执 |
| `LICENSE` | MIT 许可证 |

双向调用的模型选择见 [SKILL.md 第四节](SKILL.md)。通用 Codex 任务优先选当前清单中可用的 6.3 Astra，按任务难度和验收条件选档。用户指定优先。AGY 盲审与中文润色分别选型。
