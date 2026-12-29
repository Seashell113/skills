# Dot 命名规范、像素头像母本与 SOUL 校准细则

本文档整合 Dot v1（`2026-12-27-v1`）与 v4（`2026-12-27-v4`）全量命名、画风与中英提示词资产，并结合本机 Orca 实况标注已占用项，供 `orca-bot-creator` 在需要命名选型、定制生图或起草 `SOUL.md` 时按需查阅。

---

## 一、命名原则与候选矩阵

### 1. 核心原则
- **谁需要专属名**：只给日常助理及**职责长期固定**的常驻 Bot 分配独立罗马音短名；一次性/短期任务直接派临时 Worker（按职责或任务标识命名），不滥建常驻 Bot，不给临时 Worker 配专属像素头像。
- **命名形态**：优先简短、好读、好输入的日语罗马音（如 Nagi、Shiori、Rei），也可混用清爽英文短名。名字是长期身份，不强绑定汉字字义或单一岗位。
- **先查重再定名**：命名必须同时排除本机 `~/.orca/bots/*/bot.json` 与 `ai-workspace/system/agents/` 已登记角色（含云端 Dot `Christina`）。

### 2. 当前已占用名单（实时以 `scripts/avatar_pool.py --list` 为准）

| 角色名 | 归属与形态 | 当前头像来源 | 备注 |
|---|---|---|---|
| **Nagi** | 本机 Orca 常驻（Antigravity） | `v1-01` (`01-personal/01-christina.png`) | 日常个人助理 |
| **Shiori** | 本机 Orca 常驻（Codex） | `v1-09` (`03-other-projects/04-forest.png`) | 跨会话知识管理 |
| **Rei** | 本机 Orca 常驻（Codex） | `v1-06` (`03-other-projects/01-lilac.png`) | 设计交付规范专项 |
| **交付主控** | 本机 Orca 常驻（Codex） | `v1-03` (`02-log-project/02-delivery.png`) | Web 日志工作台交付 |
| **决策师** | 本机 Orca 常驻（Codex） | `v1-02` (`02-log-project/01-decision.png`) | Web 日志工作台决策 |
| **Christina** | Dot 云端个人助理 | 保留原设定（与 Nagi 同源图） | 跨端已占用，Orca 侧禁用重名 |

### 3. 未占用候选名矩阵（整合 v1 ADR + v4 命名索引）

| 适用方向 | 未占用罗马音候选（意象 / 关联 v4 编号） | 英文备选 |
|---|---|---|
| **日常助理 / 通用常驻** | `Akari`（灯里，小灯）、`Aoi`（葵/青，清爽）、`Chiyo`（v4-04 治愈捧杯）、`Nemuri`（v4-13 松弛夜间）、`Hana`（v4-15 优雅机敏） | `Mira`, `Lumi`, `Nora` |
| **知识管理 / 深度研读** | `Tsumugi`（紬，编织脉络）、`Fumiya`（v4-07 银发学者男）、`Asha`（v4-10 从容顾问） | `Vera`, `Theo` |
| **团队协作 / 信息传递** | `Ritsu`（律，节律）、`Haruka`（遥，远方）、`Satsuki`（v4-11 飞行帽纸飞机）、`Nene`（v4-09 元气欢笑） | `Iris`, `Kai` |
| **项目决策 / 风控审查** | `Saku`（朔，开端）、`Rin`（凛，冷静）、`Reika`（v4-02 银发冷静威严）、`Ruka`（v4-05 粉发锐利审查） | `Nova` |
| **工程交付 / 技术监控** | `Kanade`（奏，协调）、`Tsukasa`（司，掌管）、`Mio`（澪，航路）、`Towa`（v4-16 蓝发红耳机）、`Kiri`（v4-12 赛博机械眼）、`Taiga`（v4-14 红发豪爽男） | `Felix` |
| **产品设计 / 创意探索** | `Nami`（波，灵动）、`Noa`（v4-08 魔女帽灵感）、`Kanna`（v4-06 橙围巾回眸）、`Ranka`（v4-01 护目镜竖拇指）、`Asahi`（v4-03 金辫左侧大笑） | — |
| **可选轻量吉祥物** | `Momo` / `Pico` / `Bloop`（仅用于独立可爱型 Bot，不给临时 Worker 分配） | — |

---

## 二、90 年代复古 RPG 像素画风铁律与 6 维差异化

### 核心审美定义
- 定位是一支「可收集的 90 年代末 16/32-bit 日式 RPG 角色队伍」，不是企业扁平图标、不是通用机器人套壳、更不是高清动漫图套像素滤镜。
- **必须具备**：真实清晰的像素块、阶梯状硬边（crisp stepped pixel clusters）、深色轮廓描边、成块的有限色板明暗、有表现力的日式动漫五官、头肩特写填满安全中心区、与主体高对比的简洁背景。
- **角色偏好**：以年轻成年女性为主（约 80%–90%），少量男性；造型可跨风格混搭（街头、运动、轻科幻、魔女、和风、温暖日常），统一的是**像素渲染质感与 32px/48px 缩略可辨识度**，而非统一制服。

### 6 维差异化槽位（每次新角色至少变化 3 项）
1. **年龄与气质**：沉着、开朗、锐利、治愈、洒脱、冷峻、学者感等。
2. **脸型与发型轮廓**：短直发、高马尾、双髻、大背头、麻花辫、齐刘海、卷发等（轮廓在 32px 下必须有区别）。
3. **头部朝向与眼神**：**强制打破「偏头托腮微笑」摄影棚套路**——轮换正面直视、严格左/右侧面、转身回眸、微仰视、低头专注阅读等。
4. **动作与手势**：竖拇指、比耶、双手捧杯、翻书、捏纸飞机、噤声手势、抱臂、双手张开欢呼等（不遮挡关键五官）。
5. **衣着与唯一辨识物**：护目镜、圆框/方框眼镜、大耳机、魔女帽、飞行员帽、橙围巾、和风发簪、赛博义眼（克制聚焦 1 个核心标志，不堆砌复杂零件）。
6. **高对比纯色背景**：与头发/服装拉开明暗和冷暖对比，确保在 Orca 暗色侧栏与亮色设置页都一眼跳出。

### 绝对禁令（负向约束）
- 严禁平滑矢量插画、光滑渐变、油画笔触、3D 渲染或照片写实。
- 严禁欧美漫画风、夸张高颧骨/厚唇、过度成熟贵妇或商务证件肖像。
- 严禁复刻参考图已有角色身份，或只换发色/配饰充当新角色。
- 严禁任何文字、字母、水印、外边框、徽章、职位角标、Logo。

---

## 三、中文提示词母本（零占位符即贴，适配 Orca 内置框 / 中文模型）

### 1. 固定画风底座（可直接复用）
```text
精致的日式复古 RPG 像素动漫头像，正方形构图，90 年代末 16/32 位日式游戏的角色立绘质感。真实清晰的像素块和阶梯状硬边，深色描边，成块的明暗，精细有表现力的动漫五官。脸部与肩部占据主要空间，背景简单、颜色与人物形成对比，缩小到 32 像素或 48 像素也能辨识。无文字、无边框、无标志。避免平滑矢量插画、欧美漫画风、夸张的美漫五官、光滑渐变、过度成熟的贵妇造型或重复的偏头托腮姿势。
```

### 2. 六类即贴完整模板（使用时按目标角色微调具体细节，不得留空括号）

- **安静的知识型**：
  ```text
  精致的90年代日式RPG像素动漫头像，正方形。年轻成年女性，墨绿色短发、浅绿眼睛、圆框眼镜，浅色高领毛衣。正面直视，安静、略有好奇心，背景低饱和暖黄。脸部和肩部为主体，清晰可见的像素块、阶梯状硬边、深色描边、成块阴影、日式动漫五官。不要平滑矢量插画、欧美漫画风、成熟贵妇造型或夸张颧骨厚唇。无文字、边框、标志。
  ```
- **轻快的运动型**：
  ```text
  精致的90年代日式RPG像素动漫头像，正方形。年轻成年女性，浅棕色短发、明亮琥珀色眼睛，浅黄运动外套。头部端正，面向镜头开怀笑，一只手在画面侧边比耶，背景用清爽的天蓝色。清晰可见的像素块、阶梯状硬边、深色描边、成块阴影。不要平滑矢量插画、欧美漫画风或固定偏头托腮姿势。无文字、边框、标志。
  ```
- **冷静的科技型**：
  ```text
  精致的90年代日式RPG像素动漫头像，正方形。年轻成年女性，黑色齐刘海短发，琥珀色眼睛，深蓝高领外套，佩戴小巧的青色耳机。正面端坐，直视镜头，神情专注冷静，略带严肃。背景为低饱和浅青色。清晰可见的像素块和阶梯状硬边，深色描边、成块阴影、日式动漫五官。不要欧美漫画、矢量插画、复杂的机械零件。无文字、边框、标志。
  ```
- **治愈的日常型**：
  ```text
  精致的90年代日式RPG像素动漫头像，正方形。年轻成年女性，栗色微卷中长发，温柔的浅褐色眼睛，米白毛绒外套。双手捧着小小的茶杯，稍微低头看着杯子自然微笑，背景为沉静的深绿色。面部五官清晰，清晰可见的像素块、阶梯状硬边、深色描边、成块阴影。不要平滑矢量插画、欧美漫画风、夸张成熟造型。无文字、边框、标志。
  ```
- **俏皮的冒险型**：
  ```text
  精致的90年代日式RPG像素动漫头像，正方形。年轻成年女性，深红色高马尾、蓝色眼睛，黑色短夹克、橙色围巾。肩膀转向右侧，回头看向镜头，眼神灵动、带一点得意的笑，发带随动作飘起，背景为青蓝色。脸够大、轮廓鲜明，清晰可见的像素块、阶梯状硬边、深色描边、成块阴影。不要矢量插画、欧美漫画风、托腮姿势。无文字、边框、标志。
  ```
- **少量男角色**：
  ```text
  精致的90年代日式RPG像素动漫头像，正方形。年轻成年男性，深棕微卷短发，浅棕眼睛，简洁的深蓝毛衣和小方框眼镜。头部不偏，略微低头读一本打开的书，神情认真放松，背景为淡青绿色。主体脸部和肩膀，清晰可见的像素块、阶梯状硬边、深色描边、成块阴影、日式动漫五官。不要平滑矢量插画、欧美漫画风、成熟商务肖像。无文字、边框、标志。
  ```

---

## 四、英文参考图锚定母本（首选配合 `01-已认可风格参考-v3.png`）

**关键认知**：纯文字提示词不能保证每次画风完全一致，**参考图才是真正的风格锚点**。生图时务必附上 `01-已认可风格参考-v3.png`（来自 v4 ZIP，可通过 `scripts/avatar_pool.py --extract-unassigned <dir> --only v4-01 --include-refs` 导出至 `<dir>/_references/`）。

### 1. 单张新角色母本（替换 `{...}` 为具体描述，不要原样提交占位符）
```text
Create a new collectible avatar portrait for an independent bot, in the
art direction of the supplied reference. Use the reference for rendering
style and expressive variety only; do not duplicate the existing character
identities, pose, outfit, layout, typography, or colors.

CHARACTER: {age / gender / temperament / distinctive silhouette}
DESIGN: {hair and face shape / outfit / one signature accessory}
GESTURE AND EXPRESSION: {precise head orientation / gaze / action / mood}
PALETTE: {foreground colors / contrasting simple backdrop}

Rich late-90s 16/32-bit JRPG anime pixel art. Deliberate, sharply stepped
pixel clusters, bold readable dark contours, clean palette shading,
expressive eyes, memorable character design, strong color contrast.
May range from cute chibi to refined anime, urban streetwear, cyber,
fantasy or everyday cozy characters, as appropriate to the identity.

Square 1:1 close-up avatar. Place the face and identifying silhouette in
the safe center area, no unnecessary empty space, legible at 32px and
48px on a dark app sidebar. One independent portrait, not a scene.
The pose and expression must communicate the personality at thumbnail
size, not rely on tiny facial detail or decorative props.

Avoid repetitive tilted heads, generic three-quarter smirks, hand under
chin, same facial proportions, cosmetic recolors, busy backgrounds,
soft gradients, painterly blur, photorealism, text, logos, job badges
and watermarks. No framing border. Preserve the avatar's own distinct
identity while matching the visual family.
```

### 2. 批量 4×4 扩充图集母本（需一次扩充 16 个新候选时）
先按矩阵规划全部 16 行（`候选名 | 性格 | 正侧面/朝向 | 表情 | 动作 | 轮廓/配饰 | 主色/底色`），再拼接以下规则：
```text
Create one atlas of EXACTLY FOUR columns by FOUR rows, 16 equally sized
SQUARE tiles, edge-to-edge, zero outer margin, no gutters, no dividers,
no typography, one independently usable avatar per tile. 14 adult
women and 2 adult men, unless otherwise specified.

Plan all 16 identities left to right, top to bottom. Deliberately vary
age, facial anatomy, body angle, eye direction, silhouette, palette,
personality, genre, and expression. Mix upright direct-facing portraits,
strict left and right profiles, over-the-shoulder glances, looking up and
down, energetic forward poses, and distinctive hand gestures. At least
half of the characters should have upright or otherwise non-tilted heads.
No generic repeated face/pose with a different hair color.

[ROW 1: four concrete character descriptions]
[ROW 2: four concrete character descriptions]
[ROW 3: four concrete character descriptions]
[ROW 4: four concrete character descriptions]
```

### 3. 验收四条红线
1. **非平滑矢量**：放大观察必须是清晰的阶梯像素簇与深色硬边描边，不是模糊抗锯齿插画或美漫风。
2. **姿态轮廓差异**：与现役 5 个 Bot（Nagi、Shiori、Rei、交付主控、决策师）在发型轮廓、头部朝向与配色上显著区隔，不是换发色复刻。
3. **1:1 无拉伸裁切**：原生正方形或居中硬边裁剪（`--crop-square`），严禁拉伸变形，且无任何文字、边框或职位角标。
4. **32px / 48px 暗亮双底可辨**：在 `avatar_pool.py --check-image ... --preview-html ...` 生成的验收卡中，缩小到 32px 仍能一眼认出眼睛、轮廓与性格。

---

## 五、本机生图通道对照（核实状态）

| 通道 | 参考图支持 | 适用场景与边界 |
|---|---|---|
| **Antigravity 内置 `image-generator`（Nano Banana）** | 支持本地参考图 | **本机定制生图首选**。在 Antigravity 宿主中调用 `invoke_subagent(TypeName="image-generator")`，附上 `01-已认可风格参考-v3.png` 路径与完整英文/双语提示词，直接落盘 PNG，无需额外 API Key。 |
| **ChatGPT Dot / 网页端生图** | 支持上传参考图 | 非 Antigravity 宿主且需高一致性定制时，上传 `01-已认可风格参考-v3.png` + 英文母本，下载后归档入本地并经 `avatar_pool.py --check-image` 验收。 |
| **Orca UI 内置头像生成框** | 仅纯文本提示词 | 仅用于快速试水，直接粘贴「第三节」零占位符纯中文提示词；若退化为平滑矢量图，立即放弃并切回轨道 A 现成 PNG 或 Nano Banana。 |
| **本地 `gpt-image-2` 脚本** | 视 API 配置 | 当前本机未配置 Garden / OpenAI API Key（`check-mode.js` 为 `MODE B/C`），默认不走脚本直连。 |

---

## 六、新 Bot `SOUL.md` 语感与结构校准模板

参考现役 `Nagi/SOUL.md`、`Shiori/SOUL.md`、`Rei/SOUL.md` 的已认可实践：

- **首行职责**：直接写清我是谁、负责什么长期范围、关联的知识库真源或主案路径。
- **语感红线**：
  - 使用干净、轻盈、自然的现代普通话口语；
  - **避开话剧腔、播音腔、公文套话**；
  - **禁用北方方言、江湖气或粗重感**（禁用「咱、呗、正常处、整点、好嘞、妥、妥啦、妥妥的」）；日常确认用「好的、好呀、搞定啦、弄好了」等清爽说法，且不把单个词变成每句必带的固定口癖；
  - 不刻意卖萌、不自夸、不频繁向用户解释「我是怎样的助理」。
- **行为骨架（3 个必含模块）**：
  1. **场景区分**：区分闲聊、讨论与明确交办；讨论时有独立判断不迎合；出错或返工时收起轻松语气，直接坦荡认错并交代修正。
  2. **分工与边界**：写清与 `Nagi`、`Shiori`、`Rei` 等既有 Bot 的边界，不重复开工、不越界接管他人项目；若会派临时 Worker，明确显式指定 `--model` / `--effort` 并核对首条回执。
  3. **安全护栏（`Never`）**：保留只读起步约定——未经本人对具体对象和内容确认，不对外发送消息、不改线上/业务仓、不删数据、不改写 Git 历史。
