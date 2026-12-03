# illustration

插图补白能力包：在版心的空白处补一张**替这页说话**的几何版画（概念 / 示意 / 风格 / 情绪），
配「证明了什么 + 看这里」的图注，并把「压字 / 变形 / 图注没锚点 / 同图刷屏」做成门禁。

- 纪律：`SKILL.md`
- 版画目录（10 张、画幅、三种已验证的配方）：`PLATES.md`
- 一览页：`gallery.html`（`python3 tools/plate.py gallery` 可重生成）
- 版画源：`plates/*.svg` + `plates/manifest.json`（`python3 tools/plate.py build` 生成）
- 材料：几何版画（SVG，讲结构 / 机制）与**照片版画**（JPEG，讲语境 / 情绪 / 质感）
- 工具：
  - `python3 tools/blank_scan.py --index decks/<slug>/index.html` —— 量空区、给候选、存红框截图
  - `python3 tools/illustration_audit.py --index decks/<slug>/index.html` —— 图注 / 压字 / 变形 / 重复 / 照片加载与 alt
  - `python3 tools/plate.py list | build | gallery | check` —— 版画库本身
  - `python3 tools/photo_plate.py` —— 照片处理：按画幅裁切 + 双色调 + 颗粒 + 暗角（`--list-presets` 看预设）
- 页面写法：`<figure class="plate" data-plate="field"><div class="plate-art"></div><figcaption class="plate__cap">…</figcaption></figure>`，
  `build.mjs` 负责内联与校验；样式在 `src/css/base.css` 的 `.plate` 段
- 工作区约定：`AGENTS.md` 第 6.5 节；写作规范：`docs/AUTHORING.md` 第 6.5 节
- 安装：`./install.sh` 会把本技能与另外三个能力包一起装进本机已检测到的 AI 客户端；
  只装某个客户端用 `python3 tools/install_capability.py --agents codex --user`
