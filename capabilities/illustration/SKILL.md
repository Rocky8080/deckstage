---
name: illustration
description: 空白处的插图——用确定性的几何版画（概念 / 示意 / 风格 / 情绪）补版心里的空，配「证明了什么 + 看这里」的图注。用户说"这页太空/空一块/想补点图/配张示意图/来点氛围"，或要在不依赖图片素材的前提下给幻灯片加插图时加载。
whenToUse: 幻灯片某一屏有明显空区（右栏、底部横带、三栏中间）、页面只有文字需要一个视觉锚点、收尾或封面需要一点情绪/风格；或需要审查插图是否压字、变形、图注没写锚点时。
---

# 插图补白

> 一句话：**空白处补的不是装饰，是替这页说一句话的图形；图注写「证明了什么 + 看这里」，不写「这是什么」。**

插图是**证据链之外**的一层：它不承担数据，只负责把这一页的抽象结构、机制、气质或呼吸，
变成一眼能看见的东西。数据页的主证据仍然是数字和图表，插图不许抢这个位置。

材料有两种，先选材料再选画：

| 材料 | 什么时候用 | 文件 | 质感来源 |
| --- | --- | --- | --- |
| **版画（SVG）** | 要讲结构 / 机制：密度、层次、循环、台阶、往返 | `capabilities/illustration/plates/*.svg` | 细线、点阵、留白 |
| **照片版画（JPEG）** | 要讲语境 / 情绪 / 质感：一张桌子、一摞书、一段楼梯、一束光 | `tools/photo_plate.py` 处理后的照片 | 双色调 + 颗粒 + 暗角 |

照片不是图库照直接贴：先按目标画幅裁切（可指定焦点），再走一层**双色调**（墨绿 / 赭石 / 灰绿）、
加细颗粒与暗角，做成像印刷版画的东西。**人像不要裁到脸中间、文字不要进画面、色彩要和纸面是一套。**

## 0. 四种用途，先认领哪一种

| 用途 | 它替页面说的 | 典型页 | 版画 |
| --- | --- | --- | --- |
| **概念** | 这页的抽象结构长什么样（密度 / 层次 / 循环 / 连接） | 数字页、章节总览、总结页 | `field` `orbit` `spiral` `constellation` |
| **示意** | 机制怎么动（台阶 / 往返 / 分层） | 方法页、机制页、成长页 | `trajectory` `schema` `strata` |
| **风格** | 这份材料定调成什么（档案 / 手稿 / 发布会） | 封面、复盘、研究页 | `folio` |
| **情绪** | 讲到这里该有的呼吸（不确定 / 黎明） | 转折页、收尾页 | `ink` `glow` |

一屏**只认领一种**（并列三栏的三枚徽记算一组，不超过 3 枚）。既想要概念又想要情绪，
说明这页还没想清楚要说什么。

## 1. 先量空白，再决定补不补

```bash
python3 tools/blank_scan.py --index decks/<slug>/index.html
python3 tools/blank_scan.py --index decks/<slug>/index.html --overlay /tmp/blanks   # 红框截图
```

照片还要多一步：先把照片处理成版画（裁切 + 双色调 + 颗粒），**不要**把原图直接贴进页面。

```bash
python3 tools/photo_plate.py --list-presets
python3 tools/photo_plate.py --src assets/plates/_raw/desk.jpg \
    --out assets/plates/air-quantity.jpg --aspect 2.4 --focus 0.62,0.58 \
    --preset air --width 640
```

预设：**`air`（空气感，默认推荐：暖色单独降饱和 + 冷阴影 + 提亮——最清新、最现代）**、
`color`（低调彩色）、`duo-ink`（墨绿双色调）、`duo-warm`（赭石书卷气，**容易显旧**）、
`duo-sage`（灰绿更淡）、`night`（深色页情绪图）。照片本身很暖（木色、棕调）时用 `air`；
`duo-warm` 只在页面确实要"旧纸/档案"气质时用。
照片来自设计台照片库时是 **AI 生成示意图**：不写「实拍」、不当事实写进文案，上线前换真实照片。

它逐屏截图、按纸色算墨迹之外的**最大空矩形**，给出「空区尺寸 / 占版心 / 画幅」和两张候选版画。
判读只有三条：

1. **空区 ≥ 2.5% 版心、短边 ≥ 120px** 才值得看一眼；比这小的空是排版留白。
2. **空区在上/下、左/右都对称**（如居中的飞轮两侧）→ 多半是故意的呼吸，**不补**；
   在 `<section>` 上加 `data-allow-blank` 记一笔，工具下次就跳过它。
3. 空区**只有一侧**、或三栏里三栏都空着**同一种位置** → 版面失衡，补一张（或一组）。

`blank_scan` 的建议是**方向**，不是命令：它按画幅接近、语义命中、全篇没用过排序，
最终由你按「这页还差哪句话」定。已有 `.plate` 的屏它不会再建议。

## 2. 选版画：画幅先对上，再谈意思

完整清单、每张的画幅与「替页面说的那句话」见 [PLATES.md](PLATES.md)，
一览页 `capabilities/illustration/gallery.html`（`python3 tools/plate.py gallery` 可重生成）。

- **横带**（≥2.2:1）：`field` `strata` `orbit` `trajectory`
- **宽幅**（1.3–2.2:1）：`folio` `glow`（1.5）`constellation` `schema`
- **方图 / 竖栏**（1:1 上下）：`spiral` `ink` `constellation`

画幅差太远就别硬塞：一张 2.6:1 的横带放进 1:1 的洞里，上下会剩一块比图还大的空。

## 3. 写进页面：三行标记，build 内联

```html
<figure class="plate act__plate" data-plate="field">
  <div class="plate-art"></div>
  <figcaption class="plate__cap">点阵越密，<b>投入越集中</b>，不是均匀花的。</figcaption>
</figure>
```

- `data-plate` 只能是 [PLATES.md](PLATES.md) 里的名字；**写错会构建失败**（不会留一个洞）。
- `build.mjs` 把 `capabilities/illustration/plates/<id>.svg` 内联进 `.plate-art`，并补
  `role="img" aria-label="插图 · 类别 · 名字"`；可用 `data-alt="…"` 覆盖。
- 版画只用 `.p-*` 色类（`--plate-ink / --plate-accent / --plate-line / --plate-fill`），
  换主题（C 键）整套跟着翻；深色页自动换成亮线版。
- 尺寸：只给 `.plate` 宽度（`max-width` / 固定 `width`），SVG 等比缩放；
  **不要给 SVG 写死 width/height**，那会拉变形（`illustration_audit` 会拦）。
- 想更淡一点（配角）用 `class="plate plate--faint"`（仅 SVG）；照片用 `--fade` 在处理时掺纸色，
  **不要**用容器 `opacity`——导出 PPTX 时容器透明度带不进去。
- 照片版画写法：`<figure class="plate plate--photo">` + `<div class="plate-art"><img src="…" alt="…"
  width="…" height="…"></div>` + 图注；照片必须写 `alt`（一句画面描述，不写结论）。
- 相框是 **10px 圆角 + 无边框 + 一层很轻的阴影**（`.plate--photo .plate-art`）：这是"现代"的
  一半来源——不要再加 1px 细边或做旧。
- 装饰照片（封面/收尾）用 `alt=""`（读屏器静音），`data-ornament` 可省。

三种落位方式：

| 版面 | 落位 | 做法 |
| --- | --- | --- |
| 三栏并列 | 每栏一枚**徽记** | 每栏 `margin-top:auto` 撑到底，宽 280–320，图注一行 |
| 左图右空 | 右侧**配角** | `.loop` 里追加 `figure`（`flex:none; width: 380–440`），`align-items:center` |
| 底部横带 | **收束** | 横带版画 + 一行图注，宽度 ≈ 空区宽度的 40–55%，别铺满 |

封面 / 收尾的纯呼吸位可以放**装饰版画**：`data-ornament`（构建成 `aria-hidden`，不配图注），
全篇最多两张。

## 4. 图注：一句话，两个部件

`证明什么` + `看哪里`，≤ 40 字，一行读完：

- ✅ `七道层线 —— 七件作品，一层比一层抽象。`（看这里：七道线）
- ✅ `看这里：每一圈都比上一圈大 —— 循环不是原地打转，是半径在变大。`
- ✅ `三个点绕同一个核心 —— 三幕是一条轨道。`
- ❌ `示意图` / `插图：学习曲线` / `AI 时代的循环` —— 这些是名字，不是主张（`caption-no-anchor` 会拦）

锚点词要具体：**点 / 线 / 圈 / 层 / 台阶 / 颗 / 左 / 右 / 数字 / 颜色**。
图注里的 `<b>` 只标主张里的关键词，不要整句加粗。

## 5. 验收

```bash
node build.mjs --src src-<名字> --deck <slug>        # 构建时会内联并校验版画名
python3 tools/check_slides.py --index decks/<slug>/index.html      # 压字 / 溢出 / 图片
python3 tools/illustration_audit.py --index decks/<slug>/index.html # 图注 / 变形 / 越界 / 重复
python3 tools/design_audit.py --index decks/<slug>/index.html       # 图注对比度
python3 tools/blank_scan.py --index decks/<slug>/index.html         # 补完还剩多少空区
```

`illustration_audit` 的 P0（没画 / 照片没加载 / 变形 / 压字 / 越界）与
P1（缺图注 / 图注太短 / 没锚点 / 照片缺 alt / 装饰没静音）必须清零；
P2（图太大 / 同图超 3 次 / 装饰超 2 张 / 只有一种类别）逐条判断。

导出 PPTX 时，内联 SVG 会按计算样式栅格化成图片（`data-ornament` 也一样），
所以**版画里不要写死颜色**——导出取的是计算出来的实色；换主题后再导出，得到的是新主题的色。

## 6. 六个反例

1. **给数据冒充证据**：版画里出现隐含的坐标轴、刻度、百分比 → 读者会当成数据。版画只做定性结构。
2. **同一张用四遍**：读者会以为在注水；同一张全篇 ≤ 3 次，且最好换画幅/类别。
3. **图注描述式**：「图 1：学习飞轮示意图」——没写证明了什么，删掉图注反而更诚实。
4. **塞满**：空区 400×400 就放 400×400 的图，等于把呼吸也填了；插图占版心 5–15% 最舒服。
5. **压字**：定位写 `absolute` 忘了留白，图压住正文；用流式布局（`margin` / `flex`）而不是绝对定位。
6. **拿照片当证据**：一张桌面照不能证明「我投入了多少」；照片只做语境，数字仍要数字。
   照片来自照片库时更要注意：它是 AI 示意图，不是这个人 / 这件事的真实记录。

## 7. 要一张新版画

版画是**代码生成**的确定性几何，不是手绘素材，所以加一张的成本很低：

```bash
python3 tools/plate.py list          # 看现有画幅与用途
# 1) 在 tools/plate.py 的 PLATES 里加元数据（类别 / 名字 / 画幅 / 哪天用）
# 2) 写一个 art_<名字>(rng) 函数，返回 SVG 元素字符串数组（只用 .p-* 类）
# 3) 注册到 ART 字典
python3 tools/plate.py build --only <名字>
python3 tools/plate.py check          # 禁字 / 禁色 / 禁外部资源 / 禁渐变
python3 tools/plate.py gallery        # 一览页里肉眼验一张
```

硬规则：不写 `<text>`（文字交给图注）、不写死颜色（用 `.p-*`）、
不用渐变/滤镜/外链（PPTX 导出不稳）、viewBox 固定比例。
画完先在一张真页面上看尺寸与灰度，再进 deck。

## 8. 要一张新照片

照片不需要「画」，需要「处理」与「合规」：

```bash
# 1) 从设计台照片库找图（会复制到 assets/，并提示这是 AI 示意图）
#    在 DSH 里用 find_photos 工具；没有工具时把真实照片放进 assets/plates/_raw/
# 2) 按目标画幅裁切 + 双色调 + 颗粒
python3 tools/photo_plate.py --src assets/plates/_raw/iced.jpg \
    --out assets/plates/air-loop.jpg --aspect 0.95 --focus 0.5,0.42 \
    --preset air --width 880
# 3) 写进页面（见第 3 节照片写法），补图注与 alt
```

三条硬线：**不写「实拍」**（照片库是 AI 生成示意图）、**不止一次核对主体没被切**（`--focus` 跟着主体走）、
**上线前换真实照片**（除非你有权使用并愿意署名）。照片版画的「淡」用 `--fade` 控制，
不要用容器 `opacity`——PPTX 导出带不进去。
