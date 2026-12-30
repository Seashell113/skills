---
name: orca-bot-creator
description: >
  End-to-end workflow for creating persistent Orca Bots with Dot's romanized naming system,
  late-90s JRPG pixel-art avatars (curated v1+v4 pool or reference-anchored generation),
  calibrated SOUL.md persona drafting, `orca bot create --offer` proposal, and ai-workspace
  snapshot registration. Use whenever the user wants to create a new Orca Bot, pick or generate
  an Orca Bot pixel avatar, name a persistent assistant/specialist bot, check unused pixel
  avatars, or configure a new bot's SOUL.md and avatar in Orca. Do NOT trigger for general UI
  design, web illustrations, temporary Orca workers (`orca orchestration worker-start`),
  everyday `orca bot set` model tweaks without bot creation/identity work, or ordinary chats
  with existing bots.
---

# Orca Bot Creator

把「角色定界与罗马音命名 → 90 年代日式 RPG 像素头像选图/锚定生图 → `orca bot create --offer` 建 Bot 与人设归档」串成零画风漂移、可控授权的标准闭环。

本技能依赖随包脚本 `scripts/avatar_pool.py`（纯 Python 标准库，零第三方依赖）与参考规范 `references/dot-naming-and-pixel-spec.md`。涉及命名候选库、完整中英提示词母本或人设语感细则时，按需读取 `references/dot-naming-and-pixel-spec.md`。

---

脚本示例均从本技能目录运行。先配置本机资产和 Bot 目录，确认登记快照完整。尖括号和方括号为用法说明，不能原样粘贴到 shell。每次选择新的输出路径，不覆盖旧文件。退出 0 表示命令执行成功，1 表示输入或读写错误，2 表示参数错误或重名，3 表示验图 WARN。仅验图返回的 JSON 和清册的 `--json` 适合程序解析。

## Step 1 · 建 Bot 准入判断与角色命名

先判断这个需求值不值得建常驻 Bot，避免制造多头负责人和空壳机器人：

1. **准入红线（Dot 原则）**：
   - 仅当职责**长期固定、需要跨天持续接续**（个人助理、长期专项主控、固定协作伙伴）时，才新建常驻 Bot 并分配独立罗马音短名。
   - **一次性研究、短期重构、临时查数或单次并行执行**，直接用 `orca orchestration worker-start` 派临时 Worker，不建常驻 Bot，也不专门配独立像素头像。
   - 先运行 `orca bot list` 检查现有 Bot 职责；如果已有对应负责人（如日常杂务→Nagi、知识查漏→Shiori、设计交付规范→Rei、日志工作台→决策师/交付主控），优先复用原 Bot。
2. **实时查重与命名推荐**：
   - 运行 `python3 scripts/avatar_pool.py --suggest-names [类别关键词]` 与 `--check-name <候选名>`，自动合并 `~/.orca/bots/*/bot.json` 和 `~/workspace/ai/ai-workspace/system/agents/`（可通过环境变量 `AI_WORKSPACE_DIR` / `ORCA_BOTS_DIR` 覆盖）排除全部已占用名（含云端 `Christina`）。
   - 按角色气质推荐 **3 个未占用短罗马音名**（好读、好输入，不强绑汉字或岗位，因为职责会演进、名字长期不变）。
3. **起草 `--purpose` 与 `SOUL.md` 草案**：
   - `--purpose` 浓缩为 1~2 句清晰职责边界（它会自动成为新建 `SOUL.md` 首行）。
   - `SOUL.md` 语感校准：清爽、自然、平实的现代普通话口语，**禁用话剧腔、过度卖萌，禁用北方方言/江湖气口癖**（如「咱、呗、整点、好嘞、妥、妥啦、妥妥的」）；明确「闲聊 / 讨论 / 交办」区分、独立判断不迎合、出错直接认错并交代修正，以及只读起步的 `Never` 安全边界。详细写作细则见 `references/dot-naming-and-pixel-spec.md`。

---

## Step 2 · 双轨像素头像确定性管线

为什么分双轨：纯文字提示词在不同生图模型下极易退化成平滑矢量插画或美漫风；优先复用已验收的本地像素池可实现 **100% 零画风漂移**，仅在池中无匹配气质时才走参考图锚定生图。

### 轨道 A（首选）：从 Dot v1 + v4 预审像素池直选

1. **实时盘点未占用池**：
   ```bash
   python3 scripts/avatar_pool.py --list --only-unassigned
   ```
   脚本免解压直接读取本机 `~/workspace/ai/ai-workspace/.local/artifacts/orca-bot-identity/`（可通过环境变量 `ORCA_BOT_AVATAR_ASSETS_DIR` 或 `AI_WORKSPACE_DIR` 覆盖）下的 v1 目录与 v4 ZIP，并通过纯标准库像素指纹自动标出已被现役 Bot 占用的头像（如 `v1-01` 已被 Nagi 占用），优先推荐 **v4 无角标 309×309 像素立绘**（姿态朝向最多样，无旧项目徽章）。
2. **生成三尺寸同屏对比选图页**：
   ```bash
   python3 scripts/avatar_pool.py --preview-html /tmp/orca-avatar-pool-preview.html
   ```
   在当前资产包上实测约 341 KiB，生成离线单文件 HTML（支持亮/暗主题切换、按状态/关键词筛选，并列展示 `128px / 48px / 32px` 像素硬边预览）。按角色气质向 owner 推荐 3~4 个未占用编号，请 owner 一眼拍板。
3. **按需导出所选原图 PNG**：
   ```bash
   python3 scripts/avatar_pool.py --extract-unassigned /tmp/orca-avatar-pick --only v4-16
   ```
   导出原始无损 PNG（不修改源资产目录），用于 Step 3 挂载。

### 轨道 B（定制）：锚定参考图的像素立绘生成

当现成池无合适形象时，读取 `references/dot-naming-and-pixel-spec.md` 构造提示词，并严格按「参考图锚定 → 硬边裁切 → 缩略验收」执行：

1. **提示词构造规则（防脸盲与防跑偏）**：
   - 保留固定画风底座（90 年代末 16/32-bit JRPG 像素立绘、清晰像素块与阶梯硬边、深色描边、成块明暗、头肩特写占满、32px/48px 可辨识）。
   - 显式填满 **6 维差异化槽位**（年龄气质、脸型发型、朝向眼神、动作细节、衣着与唯一辨识物、高对比纯色底），与现有 Bot 至少变化 3 项，禁止留未填写的 `{占位符}`。
   - 保留负向禁令：禁平滑矢量插画、禁美漫厚唇高颧骨、禁重复「偏头托腮微笑」、禁文字/边框/职位角标/Logo。
2. **按当前宿主选择生图通道**：
   - **Antigravity 宿主（首选，零额外密钥且支持参考图）**：先导出风格参考图 `python3 scripts/avatar_pool.py --extract-unassigned /tmp/orca-avatar-ref --only v4-01 --include-refs`，以 `_references/01-已认可风格参考-v3.png` 为唯一风格锚点（提示词明确：**只复刻像素笔触、硬边轮廓与明暗块面，严禁复刻参考图里的任何人物、发型、姿势或背景色**），调用内置 `image-generator`（Nano Banana）子代理生成单张 1:1 像素立绘并落盘。
   - **其他宿主（如 Codex / 无内置生图工具）**：检查本地是否有可用生图接口（如 `gpt-image-2` 仅在配置 Garden API key 时可本地直出；无密钥时切回 Advisor 模式）；或者直接输出**零占位符纯中文即贴提示词**给 owner 粘贴至 Orca 内置头像生成框 / ChatGPT Dot（上传 `01-已认可风格参考-v3.png`）。同时提醒：Orca 内置生图框若退化成平滑矢量图，直接改用轨道 A 现成 PNG 或切 Antigravity 参考图生成。
3. **机械验收与无拉伸正方形裁切**：
   ```bash
   python3 scripts/avatar_pool.py --check-image <新图.png> \
     --crop-square /tmp/orca-avatar-pick/<name>.png \
     --preview-html /tmp/orca-avatar-verify.html
   ```
   仅接收 8 位非交错 PNG，tRNS 请先转 RGBA，透明度会合成到深色底。JSON 的尺寸与正方形状态针对原图，裁切尺寸见 crop_size。裁后单独对成品再执行 --check-image，确认正方形、边长至少 256、对比度和相似度未报警。MAE 是提示，仍须人工判断，并打开验收卡在暗/亮双底上确认 `48px`、`32px` 仍一眼可辨。

---

## Step 3 · Orca 建 Bot、人设落盘与真源闭环

向 owner 一次确认「Bot 名 + 默认底座/模型/档位 + 选定头像 + `--purpose` 草案」后，按以下顺序落地：

1. **发起 Orca 建 Bot 提案卡（唯一需 owner 点确认的创建动作）**：
   先用 `orca agent models --agent <agent>` 核对合法模型 ID（如 `antigravity` / `codex`），再在 Bot Chat 中运行：
   ```bash
   orca bot create --offer \
     --name "<Bot名>" \
     --purpose "<一句话职责与主入口>" \
     --agent <antigravity|codex|claude> \
     --model <已核对的model-id> \
     --effort <low|medium|high> \
     --watches "<关注范围>" \
     --does "<行动边界>" \
     --reports "<汇报规则>"
   ```
   - Orca 安全边界：`--offer` 不会静默建出 Bot，只会在对话中渲染提案卡片；**等待 owner 点击一次 `Create bot`**（创建完成后才会生成 `~/.orca/bots/<slug>/`）。
   - 后续需调模型或档位时，执行 `orca bot set --bot "<Bot名>" --agent ... --model ... --effort ...`。
2. **写入校准后的 `SOUL.md` 并同步知识库快照**：
   - 确认 `~/.orca/bots/<slug>/` 已建好后，将完整校准版 `SOUL.md` 写入 `~/.orca/bots/<slug>/SOUL.md`（保留默认只读安全边界，不擅自扩权）。
   - 遵循 `~/workspace/ai/ai-workspace/system/agents/orca-bots/README.md` 同步约定：把同一份 `SOUL.md` 同步到 `~/workspace/ai/ai-workspace/system/agents/orca-bots/<Bot名>/SOUL.md`（`cmp` 核对逐字一致）并更新该目录 `README.md` 清单；若属个人助理体系，按需在 `~/workspace/ai/ai-workspace/system/agents/个人助理/` 补齐说明。
3. **完成头像挂载（当前 CLI 边界说明）**：
   - `orca bot` CLI 当前不提供 `--avatar` 或 `bot avatar` 子命令；Orca 会在 UI 上传自定义头像时自动重采样为 512×512 写入 `~/.orca/bots/<slug>/avatar.png`，并更新 `bot.json` 中的 `"avatar": "upload:<sha256前16位>"` 与 `avatarRevision`。
   - **最快最稳闭环**：将选定/验收好的 PNG 导出路径直接给 owner（可征得同意后用 `open -R <png路径>` 在 Finder 高亮定位），由 owner 在 Orca Bot 设置页点一次「上传图片」即可立即生效并刷新全部客户端缓存。不要绕过 UI 手改 `bot.json` 伪造 `upload:` 字段，以免触发 UI 缓存不同步。

---

## 快速自检清单（交付前核对）

- [ ] 确属长期固定职责，未与 `orca bot list` 现有 Bot 重叠
- [ ] 已跑 `avatar_pool.py --check-name`，未与当前可见 Bot 及 `Christina` 重名
- [ ] 头像已通过 32px/48px 暗亮双底辨识度检查，且未与现役 Bot 撞图
- [ ] `SOUL.md` 语感清爽自然（无话剧腔与北方江湖口癖），且已同步快照到 `ai-workspace/system/agents/orca-bots/`
- [ ] 仅通过 `orca bot create --offer` 提案，未越权修改现有 Bot 或原资产包
