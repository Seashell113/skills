# orca-bot-creator

为 Orca 常驻 Bot 提供「职责准入与罗马音查重命名 → 90 年代日式 RPG 像素头像双轨管线 → `SOUL.md` 语感校准与 `orca bot create --offer` 建 Bot」的一体化工作流。

## 适用场景

- 新建长期固定职责的 Orca 常驻 Bot（日常助理、知识管理、专项主控等），需要统一命名、像素头像和 `SOUL.md` 边界
- 盘点本地像素头像池占用情况、筛选未占用头像或生成 128px / 48px / 32px 三尺寸对比页
- 参考风格锚点定制新的像素立绘，并执行分辨率、对比度与防撞脸验收

不适合用于一次性临时 Worker（应直接派 `orca orchestration worker-start`）、普通 UI 插画或日常 `orca bot set` 换模调整。

## 依赖与路径配置

- **Python 3.9+**（`scripts/avatar_pool.py` 仅使用 Python 标准库，零第三方依赖）
- **Orca CLI**（用于 `orca bot list`、`orca agent models`、`orca bot create --offer`）
- **默认路径（均可用环境变量或 CLI 参数覆盖）**：
  - `ORCA_BOTS_DIR`：默认 `~/.orca/bots`
  - `AI_WORKSPACE_DIR`：默认 `~/workspace/ai/ai-workspace`
  - `ORCA_BOT_AVATAR_ASSETS_DIR`：默认 `$AI_WORKSPACE_DIR/.local/artifacts/orca-bot-identity`
  - `AI_WORKSPACE_AGENTS_DIR`：默认 `$AI_WORKSPACE_DIR/system/agents`

## 常用命令示例

```bash
# 查看像素头像池清单及现役 Bot 占用情况
python3 scripts/avatar_pool.py --list

# 仅查看未占用头像并生成离线 HTML 对比面板
python3 scripts/avatar_pool.py --list --only-unassigned
python3 scripts/avatar_pool.py --preview-html /tmp/orca-avatar-pool-preview.html

# 检查候选罗马音名是否冲突或按方向推荐
python3 scripts/avatar_pool.py --check-name Ritsu
python3 scripts/avatar_pool.py --suggest-names 工程

# 导出单个未占用原图 PNG（可加 --include-refs 一并导出风格参考图）
python3 scripts/avatar_pool.py --extract-unassigned /tmp/orca-avatar-pick --only v4-16

# 验收新生成的像素头像并按需居中裁切为正方形
python3 scripts/avatar_pool.py --check-image /tmp/new-avatar.png \
  --crop-square /tmp/orca-avatar-pick/new-bot.png \
  --preview-html /tmp/orca-avatar-verify.html
```

## 目录结构

```text
orca-bot-creator/
├── SKILL.md                                 # 主真源：触发边界与三步建 Bot 流程
├── README.md                                # 本文件：人类使用说明
├── references/
│   └── dot-naming-and-pixel-spec.md         # 命名候选矩阵、像素画风约束、中英提示词母本与 SOUL 规范
└── scripts/
    └── avatar_pool.py                       # 纯标准库头像池索引、查重、导出、预览与验收脚本
```

详细执行流程与安全边界见 [SKILL.md](SKILL.md)。
