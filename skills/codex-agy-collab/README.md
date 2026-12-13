# codex-agy-collab

> 面向同时使用 Codex（Desktop / CLI）与 Antigravity（`agy`）双持用户的轻量协同 Skill 与入门指引。

## 是什么

`codex-agy-collab` 把 Codex 和 Antigravity 之间最容易踩坑的跨 CLI 互调、模型档位和防写边界收口成一个薄能力底座，覆盖三类高频场景：

1. **双向只读异构盲审与挑刺**：Codex 调受限只读 `agy`（Gemini 高推理）或 Antigravity 调只读 `codex exec`（按任务选档），基于冻结 commit/diff 和源真相独立找 `[阻断]/[缺口]/[过度]`。
2. **双持场景下的中文技术润色与理解转写**：提供两种按需可选策略——短文/群同步/PR 说明做**保真润色**（Codex 提取最小上下文信封调低推理 `agy` 去账本腔）；长底账/多线复盘可选**理解转写/决策重构**（Codex 交完整硬底账与逆转条件、`agy` 按读者视角重组主线并下沉明细、原主控反查事实防脑补与结论放大）。
3. **独立 worktree 隔离写任务（`Antigravity → Codex`）**：在 Antigravity 中点名 Codex 时按意图自动分流只读审查或隔离写（只读要求优先于混合意图）；未点名 Codex 时不静默外包，Antigravity 若判断某块硬核逻辑适合 Codex，会先一句话征求你的确认再拉起。

它**不绑死个人工作流**：平时以 Codex 还是 Antigravity 为主控、怎么切窗口、怎么分配配额，完全由每个人按习惯打磨。

## 什么时候人切窗口，什么时候用本 Skill

| 场景 | 推荐做法 | 原因 |
| --- | --- | --- |
| 长时交互开发（>30 分钟）、需中途盯盘纠偏 | **人切窗口 + 共享 Git 分支** | 保留各自桌面 Harness 的线程、worktree 和交互体验，不强行 CLI 套壳 |
| 常规单路径小改动、普通自检 | **当前宿主直接完成** | 不必消耗双端配额 |
| 架构选型、跨模块契约、复杂排障、大改动合入前 | **本 Skill 只读异构盲审** | 低摩擦引入异构模型冷读源真相，暴露盲区 |
| Codex 写完技术结论 / 长底账太拗口难读 | **本 Skill 中文润色或理解转写** | 短文保真润色；长底账可选由 Codex 交硬底账、`agy` 重构可读主线并由原主控反查关键前提 |
| Antigravity 规划清晰后的 5～20 分钟硬核模块实现 | **本 Skill 隔离 worktree 委派 Codex** | 写集与主工作树隔离，保留 Codex 会话可回看，主控独立跑测试验收 |

## 你可以这样说

```text
让 Codex 盲审一下当前分支的改造方案，重点看边界缺口和回归风险
调 agy 帮我挑挑这份技术方案的刺，别客气
调 agy 把上面这段 Codex 结论润色一下，改成适合发研发群的自然中文
让 Codex 在独立 worktree 把这个状态机解析器和单测写完，写完你来验收
```

## 前置条件与安全边界

- **Codex CLI**：已安装 ChatGPT 桌面端内置 Codex CLI 或官方 `codex` CLI，并完成本人账号登录（Windows 独立 CLI 默认路径通常为 `%LOCALAPPDATA%\Programs\OpenAI\Codex\bin\codex.exe`，npm 安装通常为 `%APPDATA%\npm\codex.cmd`；仅安装桌面端但终端无 `codex` 时需先安装官方 CLI，首次在 Windows 启用原生沙箱可按官方文档初始化，如 `codex sandbox setup --elevated --current-user`）。
- **Antigravity CLI**：已安装官方 `agy` CLI 并保持桌面端本人登录态（macOS/Linux 支持 `~/.local/bin/agy` 或 Homebrew Cask；Windows 可经 PowerShell 运行 `irm https://antigravity.google/cli/install.ps1 | iex`，默认路径 `%LOCALAPPDATA%\agy\bin\agy.exe`）。
- **跨平台实测状态**：macOS 双向互调（`Antigravity ↔ Codex`）已在真实会话跑通；Windows（PowerShell）路径探测、`-ErrorAction Stop` 目录保护和 UTF-8 stdin 传参已按官方 CLI 契约补齐，尚待 Windows 真机首轮实测反馈后微调。
- **合规红线**：仅走官方 CLI 复用本机本人登录态。严禁提取 OAuth Token 接入第三方代理，严禁读取桌面端内部服务凭证。
- **只读边界说明**：`codex exec -s read-only` 由 Codex 沙箱执行只读约束；`agy --mode plan --sandbox` 配合提示词约束适合常规仓库盲审与纯文本润色（纯文本润色不调用任何工具最稳妥）。对禁止产生任何写入的**严格不可写目标目录**，若启动前无法在工具或文件系统层硬约束禁写，应直接停止调用 `agy`，改用 `codex exec -s read-only` 或人工审阅；若连 CLI 自身状态目录落盘都不可接受，则直接人工审阅。

## 安装与分发

个人公开仓（`Seashell113/skills`）是本 Skill 的唯一开发主真源。团队内部如需分发，由维护者单向同步至团队私有 Skills 仓后，按团队仓库的统一安装命令拉取即可。

从个人公开仓安装（Codex 与 Antigravity 通用全局目录）：

```bash
npx skills add https://github.com/Seashell113/skills.git -g --skill codex-agy-collab -y
```

评审分支本地安装验证：

```bash
npx skills add . -g --skill codex-agy-collab -y
```

更新时重新执行对应来源的安装命令即可。

## 与相近 Skill 的区别

- **`natural-writing`**：单工具通用的中文技术写作与编辑规范，不涉及跨宿主 CLI 调用；`codex-agy-collab` 面向双持用户，核心价值在于跨工具安全互调、异构盲审以及在 Codex 中自动借低推理 `agy` 去账本腔改写并保真核验。
- **`fe-code-review`**：常规前端代码审查（版本级、局部、暂存、复审）由其承接；仅明确要求跨模型异构盲审时使用本 Skill。
- **`codex-chatgpt-dispatch`**：面向 Codex 调度 ChatGPT 网页版指定档位（如 Pro）或网页生图；本 Skill 全部走本机官方 CLI，不依赖网页浏览器。

## 目录结构

| 路径 | 用途 |
| --- | --- |
| `SKILL.md` | 意图分流、动态路径探测、安全边界、CLI 骨架与默认模型档位 |
| `references/cross-review.md` | 异构只读盲审协议（基线冻结、源真相先行、标签与本地裁决） |
| `references/prose-polish.md` | 上下文感知中文技术润色与理解转写规程（保真润色 / 决策重构双模式与防幻觉反查） |
| `references/isolated-write.md` | `Antigravity → Codex` 独立 worktree 隔离写、可写根核对与主控验收规程 |
| `evals/evals.json` | 触发分流、负触发与边界验证用例 |
| `LICENSE` | MIT 许可证 |

双向调用的模型选择见 [SKILL.md 第四节](SKILL.md)。通用 Codex 任务优先选当前清单中可用的 6.3 Astra，按任务难度和验收条件选档。用户指定优先。AGY 盲审与中文润色分别选型。
