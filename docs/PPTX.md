# PPTX 导出与验收

在放映页工具栏点击「导出 PPTX」可下载可编辑的 `.pptx`。文字和可转换的形状在 PowerPoint 中保留为可编辑对象。需要以整页截图保留浏览器画面时，运行 `python3 tools/make_pptx.py` 从构建生成的根目录 `index.html` 制作图片版。

## 交付验收：完整结构检查与实际渲染

在仓库根目录构建公开示例并启动服务。检查器使用 Playwright 管理的 Chromium。

```bash
node build.mjs --src src-sample --deck sample-deck
python3 tools/serve_deck.py
```

服务运行在 `127.0.0.1:8899`。在另一个终端执行以下命令。

```bash
python3 tools/export_audit.py --index decks/sample-deck/index.html \
  --out exports/sample-deck.pptx --render-pptx \
  --report-dir exports/fidelity/sample-deck
```

该入口默认调用 `tools/export_fidelity_audit.py`，从网页实际下载原生 PPTX，用独立 DOM 测量对照实际 OOXML，而不是复用导出器内部模型。逐页检查：页数和背景、四边边框/描边的位置与颜色/宽度、细色条、正文覆盖、可明确匹配文字的字号/颜色/强调/字距及横向起点、图片实际绘制范围、讲稿备注。实际渲染模式另用 PDF 字形基线核对可明确匹配的单行文本。差异返回非零；`--warn-only` 仅供诊断，不能作为通过记录。

报告目录保留真实 `export.pptx`、DOM/OOXML测量数据、`report.json`、`report.md`，以及网页截图。`--render-pptx` 调用 LibreOffice 和 Poppler 生成 PPTX 的实际渲染图与 `comparison.html`。缺少渲染器或渲染失败时该模式返回非零。macOS 上优先使用系统字体目录，避免中文字体的无谓替换。

必须打开 `comparison.html` 逐页复核：细线是否连续、文字行数/末行位置、数字与单位的间距、字体替换、图片裁切/清晰度、对齐、页脚及纸纹。把检查人、全部页码、结论与剩余差异写入验收记录。结构 PASS 不能证明像素一致；LibreOffice 只提供独立渲染证据，目标 PowerPoint/WPS 的字体与字形度量仍可能不同。

已有导出文件可以直接验收，不必再生成一份：

```bash
python3 tools/export_fidelity_audit.py --index decks/sample-deck/index.html \
  --pptx exports/sample-deck.pptx --out-dir exports/fidelity/sample-deck --render-pptx
```

纹理图片按命名与内容图片分开统计；复杂渐变/SVG、字体度量和无法无歧义匹配的混排文字会明确列为人工复核项。文字覆盖检查用规范化字符计数，不能替代内容语义核对。渲染或自动检查覆盖不到的项目必须记录，不得默认为通过。

现有装饰兼容边界包括卡片阴影、部分小面积渐变装饰，以及部分 SVG marker/图标细节；它们可能未完整导出。必须看实际对照图并说明影响，不能用结构 PASS 宣称这些效果也一致。

## 背景快速排查

旧版页数与纯色背景检查保留为快速诊断模式：

```bash
python3 tools/export_audit.py --index decks/sample-deck/index.html --background-only
```

这个模式只比较页数与 `<p:bg>`，不能发现透明元素边框丢失等问题，也不能代替完整交付验收。

`--out` 可选，用于保留导出的文件。已有 PPTX 时，可以直接检查每一页的纯色背景。将 `--expect` 换成该 deck 的预期色值，混用多种纯色时可用 `--allow` 追加允许值。

```bash
python3 tools/check_pptx_bg.py /tmp/sample-deck.pptx --expect F7F3EA
```

## 排查常见导出问题

### 纸色或深色页面变白

在 PptxGenJS 3.x 中，旧字段 `slide.bkgd` 会覆盖 `slide.background`。在 [PPTX 导出器](../src/js/pptx-export.js) 中统一用 `slide.background` 设置纯色或图片背景。

```js
slide.background = { color: 'F7F3EA' };
```

如果纯色背景已匹配，仍可在实际交付用的 PowerPoint 或 WPS 中对照网页，检查阅读器渲染和显示器色彩设置。

### SVG 出现黑色楔形或白框

- 复制内联 SVG 时保留计算样式中的 `fill:none` 和 `stroke:none`。丢掉 `fill:none` 后，缺省黑色填充会把弧线变成黑色楔形。
- 识别 `data:image/svg+xml` 并栅格化为保留透明通道的 PNG。将其按 JPEG 处理会在图形周边铺白色。
- 将页面定位样式放在 SVG 外层容器上，避免 SVG 在导出时偏离自身画布。
- 打开生成的 PPTX，检查图形填充、线条和透明边缘。

### 图片被拉扁 / 框和图片比例不一致

第 2 屏起图片是懒加载的（`data-src`）。导出如果发生在真实图片加载之前，量到的是 1×1 占位符
的方框，照片就会被按正方形拉扁。`pptx-export.js` 现在做两件事：

- 导出前调用 `__deckHydrate(0, n)` 把所有懒加载图片水合回来，并等 `load/error` 结束再量版面；
- 图片没加载出来时，再按作者写的 `width`/`height` 兜底原图比例；图片已加载则以页面上实际显示的框为准
  （`object-fit: cover` 裁切后的显示比例本来就不等于原图比例，不能改回去）。

自己写 `<img>` 时仍然建议写 `width`/`height`（原图尺寸）——占位期布局不跳，导出也有兜底。

### 多行标题压住下方内容

PptxGenJS 3.x 可能在换行与行内颜色变化相邻的位置多插入一个段落。导出器为多行文本逐行生成文本框。打开生成的文件，核对标题的行数、颜色和末行位置，并确认末行底部在下一块内容上方。

### 分割线消失或细色条变白

透明背景元素的 CSS 边框是独立绘制内容。导出器分别读取四边，完整相同边框使用原生轮廓，单边/非对称边框使用原生线条；不能因为 `background-color:transparent` 提前跳过，也不能用 `border-top` 代替整个矩形描边。

无描边的填色形状使用 `line: {type:'none', transparency:100}`。本地 PptxGenJS 3.x 将 `line.width:0` 按 `width || 1` 改为 1pt，白边会盖住细色条。1px形状也不能强行扩张为最小0.02英寸。

RGB/RGBA 计算颜色直接解析通道与 alpha。低透明度颜色若通过 canvas 像素回读，会因预乘和反预乘量化偏色；不能为消除告警而放宽原始颜色检查。

### 行内间距、flex短线与备注

普通 rich text run 没有 CSS margin/padding 和 flex gap。含这类定位的文本块使用 DOM Range 按可视行拆为原生文本框，保留数字/单位间距与 kicker 伪元素后的文字起点；不能既拆行又重复写整段。`aside.notes` 原样收集进入 `slide.addNotes`，网页按钮导出与离线文件使用同一路径，不依赖事后补 XML。

中英文/数字混排同样按实际脚本边界定位，避免阅读器在同一文字框的汉字与拉丁文字之间额外插入约¼em。仍保留原生可编辑文字；一个原文句子可能由多个文本框组成。实际渲染验收需比较这些边界的字形原点，不能只查文字没有遗漏。

浏览器还可能把行内起始全角开标点压缩半字宽。导出器比较 Canvas 名义 advance 与实际字符 Range 宽度，对已测到的压缩补偿左侧 bearing；此时框原点有意不同于 Range 左侧。验收用证据标注该例外，并严格检查其后汉字/拉丁字的实际 PDF 字形原点，括号自身墨迹仍须看逐页对照图。

Range 字体框顶、CSS 内容框顶、原生文字框顶是不同坐标，不能直接互换。文字以实际 DOM 基线（Range 首字顶部加 Canvas 字体 ascent）定位；拆分的裸文本组和多行框保留各自基线及显式行距。`nativeLineDescenderRatio` 是可配置的阅读器校准值，默认0.2来自本机 LibreOffice 实测，不代表所有 PowerPoint/WPS 的统一规范。新增字号/字体或换目标阅读器时，必须看实际渲染和基线差异，不能依赖结构 PASS 猜测。

### 修改导出器后的回归

```bash
python3 tools/test_pptx_rules.py
python3 tools/test_pptx_text_details.py
python3 tools/test_export_audit.py
```

这些测试从独立 HTML fixture 实际导出 PPTX，再读取 OOXML（纸纹另查嵌入PNG）验证：透明背景各边/非对称/纯边框伪元素、1px色条、默认描边、绘制顺序、透明度、数字单位间距、flex gap、换行不重复、字距与讲稿备注。测试会保存证据；功能修复须先证实旧实现失败，再证实新实现通过。修改后还要重建实际 deck，再完成全册导出验收。
