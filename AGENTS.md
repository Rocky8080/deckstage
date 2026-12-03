# AGENTS.md — 本仓库的写作与审查纪律

任何 agent（Codex / ZCode / DSH / Claude Code 等）在本仓库里**写或改内容**时，必须遵守下面这套纪律。
它对应四个可执行的能力包：`capabilities/causal-value-chain/`（表达）、`capabilities/point-hierarchy/`（结构）、
`capabilities/design-quality/`（视觉）与 `capabilities/illustration/`（插图）。

## 1. 触发条件

出现以下任一情况，先跑一次审查，再动笔：

- 写/改任一屏幻灯片、汇报、复盘、方案（`src/slides/*.html`、`decks/*/deck.json` 的文案）
- 用户说"这屏怎么表达""没有说服力""太空""改成结论"
- 内容里出现对比表、倍数、人月、收益、效率一类的数字

```bash
python3 tools/frame.py audit "src/slides/*.html"          # 规则级问题（P0 必须修）
python3 tools/frame.py framework                          # 方法骨架，可拼进 prompt
python3 tools/frame.py lint "<要写的句子>"                 # 单句检查，有问题是退出码 1
```

## 2. 硬性规则

1. **数字三件套**：口径 · 基准 · 结论，缺一条不算写完。
2. **一把尺子**：人月 = 人数 × 月数；人月 ÷ 12 = 年；倍数必须写口径（人月/日历/费用）。
3. **表格必须有"所以"**：没有结论句的对照表不允许进正式页；能换成一个倍数或一条曲线就换。
4. **反事实**：出现倍数就要有"不这么做会怎样"（换算成年 / 倍 / 元）。
5. **结论可反驳**：不许"我觉得 / 应该是 / 大幅 / 显著 / 效率翻倍"（引号内被否定的说法除外）。
6. **图文因果链**：图注写"证明了什么"+"看这里"的锚点（具体数字/位置/颜色），不是"这是什么"。
7. **不编数字**：缺数据写 `【需补：<具体是哪个数>】`。
8. **补充说明进备注**：口径、基准、折算、估算细节、题外解释一律写进当页备注
   （`aside.notes`，措辞如「口径与折算（页上不展开，被问再答）：…」），页面只留主证据与结论；
   唯一例外是一句话级的 `.source` 槽位。备注里的倍数同样要带基准词（frame 会查）。

## 3. 交付格式（改完一屏）

```
结论：<一句能被反驳的话>
因果链：现状（成本）→ 机制（可复述的动作）→ 结果（同一把尺子）→ 反事实（相当于 X 年）
价值链：投入 X 人月 → 转化（能力）→ 产出（可交付物）→ 价值（省下的时间/可复用性）
口径与基准：<分子分母、和谁比、什么场景（模拟/实盘）>
图与锚点：<哪张图、看哪里、证明什么>
```

## 4. 改完必须验证

```bash
node build.mjs --src src-sample --deck sample-deck     # 或对应 deck
python3 tools/check_slides.py                # 版面：0 问题
python3 tools/design_audit.py --index decks/<slug>/index.html   # 视觉：0 问题
python3 tools/projection_audit.py --index decks/<slug>/index.html   # 放映窗口中的主体占比及显示字号
python3 tools/layout_audit.py --index decks/<slug>/index.html    # 版式：骨架不单调
python3 tools/frame.py audit "src/slides/*.html"   # 表达：P0 = 0
python3 tools/hierarchy.py audit "src/slides/*.html"   # 结构：P0 = 0
```

## 5. 观点层级

出现以下任一情况，先审结构再改文案：

- 一页塞了多张卡 / 多个步骤，说不出「所以这页要我相信什么」
- 两个模块讲同一件事，或同一句话在相邻两页各讲一遍
- 要从一堆素材往上提炼观点（汇报、复盘、方案、路演）

```bash
python3 tools/hierarchy.py outline "src/slides/*.html"   # 每页断言 + 模块清单 + 相似度
python3 tools/hierarchy.py audit   "src/slides/*.html"   # H1–H10，P0 必须为 0
python3 tools/hierarchy.py map     "src/slides/*.html"   # 全册观点地图 + 跨页重复对
```

硬性规则：

1. **一页一断言**：每页标题是一句能被反驳的话；名词短语标题（核心功能 / 概述 / 价值 / 背景）不算观点，一页只承载一个观点。
2. **模块认领**：页面里每块内容（卡片 / 步骤 / 图 / 表 / 引文）都要认领一句——它支撑标题里的哪个词；认不出来就是孤儿模块，删或移页。
3. **重复必合并**：同页两块说同一件事就合并；跨页重复就合成一页，或把其中一处降成一句。
4. **并列要分类 + 主次**：三块以上并列时先判断是重复还是不同侧面——不同侧面加分类标签，不要硬合并；支撑同一句的模块只许一个「主」。
5. **接得住上一页**：每页开头要回答或追问上一页留下的问题——共用实词（承接）/ 带转折词（但·不够·还差·除了·反过来）/ 上一页写一句过渡句，三者有其一；都没有就是断链：换标题，或补桥。
6. **一页别放太多**：论据 ≤ 3 块、每块 1 句解释 + 1 个证据、可见字数 ≤ 520；「何时用 / 边界 / 参数」写进讲稿，现场被问再展开。
7. **每章要有结论页**：每个章节至少一页承担「结果 / 结论」；确实还没有结果就明说，不要用口号补。
8. **交付观点地图**：L0 全册主张 → L1 章节结论 → L2 页面断言 → L3 模块（主 / 次 + 证据）。

**写之前先填两行**：这页回答上一页提出的哪个问题？看完这页，对方会问什么？——填不出来就别开始排模块。

`P0` 必须为 0；`P1` 逐条解释为什么保留；`H9`（承接断点）/ `H10`（细节过载）是 P2 候选，逐条确认。
构建会跑同一套结构检查，P0 阻断。
详细规则、自检 12 问与观点地图格式见 `capabilities/point-hierarchy/SKILL.md`。

## 6. 设计质量门禁

任何封面、内容页、Q&A/收尾页、图表页改完，必须过视觉质量门禁。

```bash
python3 tools/design_audit.py --index decks/<slug>/index.html
python3 tools/design_audit.py --index decks/<slug>/index.html --ratio 4:3
```

硬性规则：

1. 信息文字对比度 ≥4.5:1；大字（≥24px 或 ≥18.66px 粗体）≥3:1。
2. 大字号低对比水印不算合格；Q&A、章节号、关键数字必须是实体字。
3. 单块高饱和强调色面积 ≤8%；>12% 视为问题；有意为之必须加 `data-design-allow` 并写理由。
4. 一页一个焦点；强调色是标点，不是背景板；层级优先用字号、字重、留白、细线。
5. 收尾页可以留白，但要有明确视觉锚点；不要用大色块硬填。
6. 页面骨架要换：一套 ≥10 屏至少 6 种骨架，相邻两屏不同骨架，同一骨架最多 3 次；
   先用 `capabilities/design-quality/LAYOUTS.md` 选型，再填内容，不要连续三屏「标题 + 卡片」。
7. 字号下限：解释性正文 18–20px；过渡句 / 脚注 / 口径 14.5–17.5px；标签 11.5–13.5px。
   13.5px 以下只做标签；不要用缩小正文字号来塞内容。

详细规则、修法和参考见 `docs/DESIGN.md`，能力包见 `capabilities/design-quality/SKILL.md`。

### 改完必须验证（补充视觉）

```bash
python3 tools/design_audit.py --index decks/<slug>/index.html --ratio 4:3
python3 tools/projection_audit.py --index decks/<slug>/index.html --ratio 4:3
python3 tools/layout_audit.py --index decks/<slug>/index.html
```

## 6.5 插图补白（v1.9.0 起）

空白处补图不是补装饰，是补一句这页还没说出口的话。四种用途：**概念**（抽象结构）、
**示意**（机制怎么动）、**风格**（这份材料定调成什么）、**情绪**（讲到这里该有的呼吸）；
一屏只认领一种，一屏最多补一张（并列三栏的三枚徽记算一组，不超过 3 枚）。

- **先量再补**：`python3 tools/blank_scan.py --index decks/<slug>/index.html`。
  空区 ≥2.5% 版心、短边 ≥120px 才值得补；居中对称的大空多半是故意呼吸，
  给 `<section>` 加 `data-allow-blank` 记一笔，不要填。
- **两种材料**：讲结构 / 机制用版画（SVG，`data-plate`）；讲语境 / 情绪 / 质感用**照片版画**
  （`<figure class="plate plate--photo">` + `<img>`）。照片先过 `tools/photo_plate.py`
  （按画幅裁切 + 双色调 + 颗粒 + 暗角），**别把图库照直接贴进页面**。
- **照片三条**：`alt` 写一句画面描述（装饰图用 `alt=""` 静音）；不写「实拍」、不当事实写进文案；
  照片来自照片库的是 AI 生成示意图，上线前换真实照片。
- **只写占位，不写 SVG**：`<figure class="plate" data-plate="field"><div class="plate-art"></div>
  <figcaption class="plate__cap">…</figcaption></figure>`。`build.mjs` 内联版画并校验名字，
  名字写错构建直接失败（不会在页面上留一个洞）。版画目录与画幅见
  `capabilities/illustration/PLATES.md`。
- **图注按第 2 节第 6 条**：证明什么 + 看这里（点 / 线 / 层 / 台阶 / 左 / 右 / 数字），
  ≤40 字、一行读完；写「示意图」「图 1：xxx」等于没写，`illustration_audit` 会拦。
- **装饰要认领**：封面/收尾的纯呼吸位可以放 `data-ornament` 装饰版画（`aria-hidden`、不配图注），
  全篇最多两张。
- **版画不冒充数据**：没有刻度、没有坐标轴，图注里不写百分比或倍数。
- **不写死颜色**：版画只用 `.p-*` 类与 `--plate-*` 变量；换主题整套跟着翻，PPTX 导出取计算样式。

```bash
python3 tools/blank_scan.py --index decks/<slug>/index.html          # 量空区、给候选
python3 tools/illustration_audit.py --index decks/<slug>/index.html  # 图注/压字/变形/重复：P0·P1 必须 0
python3 tools/plate.py list | gallery | check                        # 版画库本身
python3 tools/photo_plate.py --list-presets                          # 照片版画：裁切/双色调/颗粒
```

详细规则、三种已验证的落位配方与反例见 `capabilities/illustration/SKILL.md`。

## 7. PPTX 导出

页面导出的可编辑 PPTX，**不要同时使用 `slide.bkgd` 和 `slide.background`**；pptxgenjs 3.x 会让 `bkgd` 覆盖背景色，导致所有页变白、纸色/深色页失真。

导出后先检查：

```bash
python3 tools/check_pptx_bg.py 导出.pptx --expect F8F4EC
python3 tools/export_audit.py --index decks/<slug>/index.html --render-pptx --out exports/<slug>.pptx
```

`export_audit.py` 默认调用完整验收：无头导出真实 PPTX，用独立 DOM 测量与实际 OOXML 核对页数、背景、四边边框、细色条、文字内容/可明确匹配的样式和横向位置、图片范围、讲稿备注，任何结构不一致退出 1。`--background-only` 只做背景快速排查，不能代替交付验收。

交付前必须打开报告目录里的 `comparison.html`，逐页检查网页与 PPTX 实际渲染的细线、字体/换行、间距、图像清晰度与对齐，并记录人工复核结论。结构 PASS 不等于像素一致；LibreOffice 渲染也不能代替目标 PowerPoint/WPS 的最终兼容确认。未安装渲染器时必须明确记录缺少实际渲染验证，不能宣称已完成视觉验收。

修改导出器还必须运行以下真实 PPTX 回归用例；不得用导出器内部模型作为验收真值：

```bash
python3 tools/test_pptx_rules.py
python3 tools/test_pptx_text_details.py
python3 tools/test_export_audit.py
```

含 inline SVG 的页面（弧线、环形图、线稿）额外检查：不能出现黑色实心楔形、透明 SVG 周围的白底框。`docs/PPTX.md` 记录了 `fill:none` 与 `data:image/svg+xml` 两个已知陷阱。多行标题/结语还要检查导出后标题行数是否正确、末行是否压住下一块文字。

详见 `docs/PPTX.md`。
