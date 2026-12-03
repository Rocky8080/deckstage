#!/usr/bin/env node
/* ============================================================
   build.mjs — 把 src/slides/*.html 拼装成单文件 index.html
   · 每屏文件可携带 <style>（提取到 head，按屏顺序）
   · 每屏文件可携带 <script>（提取到 body 末尾）
   · 其余标记按文件名顺序放进 .slides
   构建前会跑「因果链 / 价值链」门禁（tools/frame.py audit）：
     P0 问题 → 构建失败；P1/P2 → 只提示。
   构建前还会跑「观点层级」结构门禁（tools/hierarchy.py）：P0 问题 → 构建失败。
   <src>/plan.json 施工图存在时还会跑「施工图门禁」（tools/plan.py）：P0 问题 → 构建失败，
   并按施工图把骨架注入缺 data-arch 的页面。
    跳过门禁：--no-frame / --no-hierarchy / --no-plan（不推荐；仅用于应急排查）
   ============================================================ */
import { readFileSync, writeFileSync, readdirSync, existsSync, mkdirSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = dirname(fileURLToPath(import.meta.url));
const srcIdx = process.argv.indexOf('--src');
const SRC = join(ROOT, srcIdx > -1 ? process.argv[srcIdx + 1] : 'src');
const THEME = join(ROOT, 'src/css');   // 主题 token / base 永远共用主树的

const read = (p) => readFileSync(p, 'utf8');

/* ---------- 跨平台解释器解析（Windows 支持）----------
   Windows 常见只有 python.exe / py -3，没有 python3 别名；找不到就返回 null，
   各门禁按 fail-open 打印提示。子进程统一注入 UTF-8 输出环境（GBK 管道下
   Python 打印 emoji 会 UnicodeEncodeError）。 */
let _pythonCmd = null;
function resolvePython() {
  if (_pythonCmd !== null) return _pythonCmd;
  const isWin = process.platform === 'win32';
  const tries = isWin
    ? [['python3'], ['python'], ['py', '-3']]
    : [['python3'], ['python']];
  for (const cmd of tries) {
    const probe = spawnSync(cmd[0], [...cmd.slice(1), '-c', 'print(1)'], { encoding: 'utf8' });
    if (!probe.error && probe.status === 0) {
      _pythonCmd = cmd;
      return _pythonCmd;
    }
  }
  return null;
}
const PY_SPAWN_ENV = Object.assign({}, process.env, { PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1' });
function spawnPy(args, opts = {}) {
  const py = resolvePython();
  if (!py) return { error: new Error('no python'), status: 127 };
  return spawnSync(py[0], [...py.slice(1), ...args], Object.assign({ env: PY_SPAWN_ENV }, opts));
}

/* ---------- 0. 写作门禁：因果链 / 价值链 ----------
   P0（无基准倍数 / 表格无结论 / 量纲未统一）→ 直接失败，不允许产出 deck；
   P1/P2 → 打印提示，不阻断。任何 agent（Codex / ZCode / DSH）构建时都会撞上这道门。 */
function frameGate(slideGlob) {
  if (process.argv.includes('--no-frame')) {
    console.log('[frame] 已跳过写作门禁（--no-frame）');
    return;
  }
  const r = spawnPy([join(ROOT, 'tools/frame.py'), 'audit', slideGlob, '--json'],
    { encoding: 'utf8', maxBuffer: 8 * 1024 * 1024 });
  if (r.error || r.status === 2) {
    console.log('[frame] 检查器不可用（需要 python3 / python / py -3），跳过门禁（可手动跑 python3 tools/frame.py audit）');
    return;
  }
  let data = null;
  try { data = JSON.parse(r.stdout || '{}'); } catch { /* 忽略解析失败 */ }
  if (!data || !data.total) {
    console.warn('[frame] 未收到可用的表达检查结果，跳过门禁');
    return;
  }
  const { P0 = 0, P1 = 0, P2 = 0 } = data.total;
  if (P0 > 0) {
    console.error(`\n[frame] ✗ 写作门禁未通过：P0 ${P0} · P1 ${P1} · P2 ${P2}`);
    for (const slide of data.slides || []) {
      const hits = (slide.issues || []).filter(i => i.sev === 'P0');
      if (!hits.length) continue;
      console.error(`  · ${slide.slide}`);
      hits.forEach(h => console.error(`      [P0] ${h.rule} — ${h.detail}`));
    }
    console.error('\n  修法见 capabilities/causal-value-chain/SKILL.md（数字三件套 / 人月口径 / 反事实）');
    console.error('  确需临时跳过：node build.mjs ... --no-frame\n');
    process.exit(1);
  }
  console.log(`[frame] 门禁通过（P0 0 · P1 ${P1} · P2 ${P2}）`);
}

/* ---------- 0b. 结构门禁：观点层级（一页一断言 / 模块认领 / 重复必合并）
   P0（同页高度重复的模块）→ 直接失败；P1/P2 → 只计数提示。
   跳过门禁：--no-hierarchy。 */
function hierarchyGate(slideGlob) {
  if (process.argv.includes('--no-hierarchy')) {
    console.log('[hierarchy] 已跳过结构门禁（--no-hierarchy）');
    return;
  }
  const script = join(ROOT, 'tools/hierarchy.py');
  if (!existsSync(script)) {
    console.log('[hierarchy] 未安装 tools/hierarchy.py，跳过结构门禁');
    return;
  }
  const r = spawnPy([script, 'audit', slideGlob, '--json'],
    { encoding: 'utf8', maxBuffer: 8 * 1024 * 1024 });
  if (r.error || r.status === 2) {
    console.log('[hierarchy] 检查器不可用（需要 python3 / python / py -3），跳过结构门禁');
    return;
  }
  let data = null;
  try { data = JSON.parse(r.stdout || '{}'); } catch { /* 忽略解析失败 */ }
  if (!data || !data.total) {
    console.warn('[hierarchy] 未收到可用的结构检查结果，跳过门禁');
    return;
  }
  const { P0 = 0, P1 = 0, P2 = 0 } = data.total;
  if (P0 > 0) {
    console.error(`\n[hierarchy] ✗ 结构门禁未通过：P0 ${P0} · P1 ${P1} · P2 ${P2}`);
    for (const slide of data.slides || []) {
      const hits = (slide.issues || []).filter(i => i.sev === 'P0');
      if (!hits.length) continue;
      console.error(`  · ${slide.slide || slide.file || ''}`);
      hits.forEach(h => console.error(`      [P0] ${h.rule} — ${h.detail}`));
    }
    console.error('\n  修法见 capabilities/point-hierarchy/SKILL.md（一页一断言 / 模块认领 / 重复必合并）');
    console.error('  确需临时跳过：node build.mjs ... --no-hierarchy\n');
    process.exit(1);
  }
  console.log(`[hierarchy] 门禁通过（P0 0 · P1 ${P1} · P2 ${P2}）`);
}

/* ---------- 0c. 施工图门禁：plan.json（可选）----------
   <src>/plan.json 存在时：先校验施工图与页面的一致性（tools/plan.py，P0 → 失败），
   再把施工图里的骨架写进缺少 data-arch 的 <section>。没有 plan.json 的旧 deck 不受影响。 */
function planGate(slideDir) {
  const planPath = join(SRC, 'plan.json');
  if (process.argv.includes('--no-plan')) return null;
  if (!existsSync(planPath)) return null;
  const r = spawnPy([join(ROOT, 'tools/plan.py'), 'audit', slideDir, '--plan', planPath, '--json'],
    { encoding: 'utf8', maxBuffer: 8 * 1024 * 1024 });
  if (r.error || r.status === 2) {
    console.log('[plan] 检查器不可用（需要 python3 / python / py -3），跳过施工图门禁（可手动跑 python3 tools/plan.py audit）');
    return null;
  }
  let data = null;
  try { data = JSON.parse(r.stdout || '{}'); } catch { /* 忽略解析失败 */ }
  if (!data || !data.total) {
    console.warn('[plan] 未收到可用的施工图检查结果，跳过门禁');
    return null;
  }
  const { P0 = 0, P1 = 0 } = data.total;
  if (P0 > 0) {
    console.error(`\n[plan] ✗ 施工图未通过：P0 ${P0} · P1 ${P1}`);
    for (const slide of data.slides || []) {
      for (const h of (slide.issues || []).filter(i => i.sev === 'P0')) {
        console.error(`  · ${slide.file}  [P0] ${h.rule} — ${h.detail}`);
      }
    }
    console.error('\n  修法见 capabilities/point-hierarchy/SKILL.md（先填两行）与 design-quality/LAYOUTS.md（骨架选型）');
    console.error('  确需临时跳过：node build.mjs ... --no-plan\n');
    process.exit(1);
  }
  console.log(`[plan] 施工图通过（P0 0 · P1 ${P1}）`);
  return data.arch_map || {};
}

/* ---------- 1. 样式 ---------- */
const cssFiles = ['tokens.css', 'base.css', 'deck.css']
  .map(f => join(THEME, f));

/* ---------- 2. 各屏文件 ---------- */
const slideDir = join(SRC, 'slides');
const files = readdirSync(slideDir).filter(f => f.endsWith('.html')).sort();

// 施工图（可选）：存在即校验，并拿到「文件 → 骨架」映射用于注入 data-arch
const archMap = planGate(slideDir);

/* ---------- 2b. 插图版画：把 <figure class="plate" data-plate="x"> 内联成 SVG ----------
   版画源文件在 capabilities/illustration/plates/（python3 tools/plate.py build 生成），
   这里只做两件事：校验名字，把空 .plate-art 换成 SVG，并补上无障碍标签。
   未知版画名直接失败——空白里留一个洞，比没有插图更糟。 */
const PLATES_DIR = join(ROOT, 'capabilities/illustration/plates');
const PLATE_MANIFEST = (() => {
  const manifestPath = join(PLATES_DIR, 'manifest.json');
  if (!existsSync(manifestPath)) return null;
  try { return JSON.parse(read(manifestPath)); } catch { return null; }
})();
const plateUse = new Map();
let plateOrnaments = 0;

function inlinePlates(markup, file) {
  if (!markup.includes('data-plate=')) return markup;
  if (!PLATE_MANIFEST) {
    console.error('\n[plate] ✗ 缺 capabilities/illustration/plates/manifest.json');
    console.error('  先跑：python3 tools/plate.py build\n');
    process.exit(1);
  }
  const out = markup.replace(
    /<figure\b([^>]*\bdata-plate="([a-z0-9-]+)"[^>]*)>([\s\S]*?)<\/figure>/g,
    (whole, attrs, id, inner) => {
      const meta = PLATE_MANIFEST[id];
      if (!meta) {
        console.error(`\n[plate] ✗ ${file}：不认识的版画 data-plate="${id}"`);
        console.error(`  可选：${Object.keys(PLATE_MANIFEST).join(' · ')}`);
        console.error('  清单与画风见 capabilities/illustration/PLATES.md\n');
        process.exit(1);
      }
      if (!/class="plate-art"/.test(inner)) {
        console.error(`\n[plate] ✗ ${file}：data-plate="${id}" 的 <figure> 里缺 <div class="plate-art"></div>`);
        console.error('  版画只负责画，位置由 .plate-art 占位\n');
        process.exit(1);
      }
      const svgPath = join(PLATES_DIR, meta.file);
      if (!existsSync(svgPath)) {
        console.error(`\n[plate] ✗ 缺 ${svgPath}：先跑 python3 tools/plate.py build\n`);
        process.exit(1);
      }
      const alt = ((attrs.match(/\bdata-alt="([^"]+)"/) || [])[1] || `插图 · ${meta.cat} · ${meta.label}`)
        .replace(/"/g, '&quot;');
      // 装饰版画（封面/收尾的呼吸）不承担论证，标记 aria-hidden、不要求图注
      const ornament = /\bdata-ornament\b/.test(attrs);
      plateUse.set(id, (plateUse.get(id) || 0) + 1);
      if (ornament) plateOrnaments += 1;
      const art = ornament
        ? `<div class="plate-art" aria-hidden="true">${read(svgPath).trim()}</div>`
        : `<div class="plate-art" role="img" aria-label="${alt}">${read(svgPath).trim()}</div>`;
      return `<figure${attrs}>` + inner.replace(/<div class="plate-art"[^>]*>\s*<\/div>/, art) + '</figure>';
    });
  // 名字带大写 / 下划线，或 data-plate 写在非 <figure> 上时，上面那条正则不会命中——
  // 这种「没内联成」的占位必须失败，否则页面上会留一块看不见的洞。
  if (/<div class="plate-art"[^>]*>\s*<\/div>/.test(out)) {
    console.error(`\n[plate] ✗ ${file}：有 .plate-art 占位没被内联（数据属性没生效）`);
    console.error('  名字只允许小写字母 / 数字 / 连字符，并且要写在 <figure ... data-plate="..."> 上\n');
    process.exit(1);
  }
  return out;
}

// 按屏懒加载：首屏（第 1 张）之外的图片先留 1×1 占位，真实地址放 data-src，
// 翻到该屏时由 src/js/deck.js 的 hydrateWindow() 补回。--inline 单文件版不做。
const LAZY_IMAGES = process.argv.includes('--deck') && !process.argv.includes('--inline');
const IMG_PLACEHOLDER = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';

const slideStyles = [];
const slideScripts = [];
const slideMarkup = [];

for (const f of files) {
  const raw = read(join(slideDir, f));
  let rest = raw;

  // 提取 <style> 块
  rest = rest.replace(/<style[^>]*>([\s\S]*?)<\/style>/gi, (_, css) => {
    slideStyles.push(`/* ---- ${f} ---- */\n${css.trim()}`);
    return '';
  });
  // 提取 <script> 块
  rest = rest.replace(/<script[^>]*>([\s\S]*?)<\/script>/gi, (_, js) => {
    slideScripts.push(`/* ---- ${f} ---- */\n${js.trim()}`);
    return '';
  });

  let trimmed = rest.trim();
  if (!trimmed) continue;

  // 第 2 屏起把 <img src> 换成占位 + data-src（PPTX 导出读 data-src，见 src/js/pptx-export.js）。
  // 只换 src 这一个属性，alt / class / style 等一律保留。
  if (LAZY_IMAGES && slideMarkup.length >= 1) {
    trimmed = trimmed.replace(/<img\b[^>]*>/g, (tag) => {
      const m = tag.match(/\ssrc="([^"]+)"/);
      if (!m) return tag;
      return tag
        .replace(m[0], ` src="${IMG_PLACEHOLDER}" data-src="${m[1]}"`)
        .replace(/\s*\/?>$/, ' decoding="async">');
    });
  }

  // 施工图里的骨架写到没有 data-arch 的 section 上；页面自己写了以页面为准
  // （plan.py 会校验两边一致，不一致 P0）
  const plannedArch = archMap && archMap[f];
  if (plannedArch && !/<section[^>]*\bdata-arch=/.test(trimmed)) {
    trimmed = trimmed.replace('<section', `<section data-arch="${plannedArch}"`);
  }

  // 给没有 id 的 section 补一个
  const idMatch = /<section[^>]*\bid="([^"]+)"/.exec(trimmed);
  if (!idMatch) {
    const n = files.indexOf(f) + 1;
    trimmed = trimmed.replace('<section', `<section id="s${String(n).padStart(2, '0')}"`);
    console.warn(`[build] ${f} 缺少 id，已自动补为 s${String(n).padStart(2, '0')}`);
  }
  slideMarkup.push(inlinePlates(trimmed, f));
}
if (plateUse.size) {
  const total = [...plateUse.values()].reduce((a, b) => a + b, 0);
  const detail = [...plateUse.entries()].map(([id, n]) => (n > 1 ? `${id}×${n}` : id)).join(' · ');
  console.log(`[plate] ${total} 处插图 · ${plateUse.size} 张版画（${detail}）`
    + (plateOrnaments ? ` · 装饰 ${plateOrnaments} 处` : ''));
}

/* ---------- 3. 组装 ---------- */
frameGate(join(slideDir, '*.html'));
hierarchyGate(join(slideDir, '*.html'));
// deck 级样式：<src>/deck.css 与 --deck 构建保持一致，
// 否则「本机实例」根构建会漏掉它（新增的 .take / 降级的 .bridge 会失效）。
const srcDeckCss = join(SRC, 'deck.css');
const styles = [
  ...cssFiles.map(p => `/* ===== ${p.split('/src/').pop()} ===== */\n${read(p)}`),
  ...(existsSync(srcDeckCss)
    ? [`/* ===== ${SRC.split('/').pop()}/deck.css（deck 级） ===== */\n${read(srcDeckCss)}`]
    : []),
  '/* ===== 各屏专属样式 ===== */',
  ...slideStyles,
].join('\n\n');

const scripts = slideScripts.length
  ? `\n<script>\n${slideScripts.join('\n\n')}\n</script>\n`
  : '';

const shell = read(join(SRC, 'shell.html'))
  .replace('/*@STYLES*/', () => styles)
  .replace('<!--@SLIDES-->', () => slideMarkup.join('\n\n'))
  .replace('<!--@SCRIPTS-->', () => scripts)
  // 导出包与导出脚本只在点「导出 PPTX」时才需要 → defer，别挡住首屏
  .replace('<script src="vendor/pptxgen.bundle.js"></script>',
           '<script defer src="vendor/pptxgen.bundle.js"></script>')
  .replace('<script src="src/js/pptx-export.js"></script>',
           '<script defer src="src/js/pptx-export.js"></script>');

writeFileSync(join(ROOT, 'index.html'), shell, 'utf8');

/* ---------- 3b. 可选：自包含单文件（图片全部转 base64 data URI） ---------- */
if (process.argv.includes('--inline')) {
  const MIME = { jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', webp: 'image/webp', svg: 'image/svg+xml' };
  let imgs = 0, scripts = 0, missing = [];

  // 1) 图片 -> data URI
  let standalone = shell.replace(/src="(assets\/[^"]+)"/g, (m, rel) => {
    try {
      const buf = readFileSync(join(ROOT, rel));
      const ext = rel.split('.').pop().toLowerCase();
      imgs++;
      return `src="data:${MIME[ext] || 'application/octet-stream'};base64,${buf.toString('base64')}"`;
    } catch { missing.push(rel); return m; }
  });

  // 2) 脚本 -> 内联（pptxgen 这类大包也一起内联，做到真正单文件）
  standalone = standalone.replace(/<script src="([^"]+)"><\/script>/g, (m, rel) => {
    try {
      const js = readFileSync(join(ROOT, rel), 'utf8').replace(/<\/script>/gi, '<\\/script>');
      scripts++;
      return `<script>\n/* inlined: ${rel} */\n${js}\n</script>`;
    } catch { missing.push(rel); return m; }
  });

  const outIdx = process.argv.indexOf('--out');
  const out = join(ROOT, outIdx > -1 ? process.argv[outIdx + 1] : 'deck-standalone.html');
  writeFileSync(out, standalone, 'utf8');
  console.log(`[build] ${out}  ${(standalone.length / 1024 / 1024).toFixed(2)} MB   ` +
              `内联图片 ${imgs} 张 · 内联脚本 ${scripts} 个` +
              (missing.length ? `  ⚠ 缺: ${missing.join(', ')}` : ''));
}

/* ---------- 5. 可选：Web 轻量版（图片走 assets/web/ + 脚本内联，减少请求数） ---------- */
if (process.argv.includes('--web')) {
  let web = shell.replace(/src="(assets\/[^"]+)\.(?:jpg|png)"/g, (_m, base) => {
    const rel = `assets/web/${base.replace('assets/', '')}.jpg`;
    return existsSync(join(ROOT, rel)) ? `src="${rel}"` : _m;   // 没有压缩版就保留原图
  });
  let scripts = 0;
  web = web.replace(/<script src="([^"]+)"><\/script>/g, (_m, rel) => {
    try {
      const js = readFileSync(join(ROOT, rel), 'utf8').replace(/<\/script>/gi, '<\\/script>');
      scripts++;
      return `<script>\n/* inlined: ${rel} */\n${js}\n</script>`;
    } catch { return _m; }
  });
  writeFileSync(join(ROOT, 'index-web.html'), web, 'utf8');
  console.log(`[build] index-web.html  ${(Buffer.byteLength(web)/1024).toFixed(0)} KB  ` +
              `图片→assets/web/ · 内联脚本 ${scripts} 个`);
}

/* ---------- 6. 可选：多套 PPT 展示工具 —— 输出到 decks/<slug>/ ---------- */
let builtDeck = null;
{
  const i = process.argv.indexOf('--deck');
  if (i > -1) {
    const slug = process.argv[i + 1];
    if (!slug) { console.error('[build] --deck 需要一个 slug，例如 --deck 我的汇报'); process.exit(1); }
    const outDir = join(ROOT, 'decks', slug);
    mkdirSync(outDir, { recursive: true });

    // (1) 组装时不带 deck.css（与所有 deck 共享），只保留主题与各屏样式
    const deckCssPath = join(SRC, 'deck.css');
    const themeStyles = [
      ...['tokens.css', 'base.css'].map(f => read(join(THEME, f))),
      ...(existsSync(deckCssPath) ? [`/* ===== ${srcIdx > -1 ? process.argv[srcIdx + 1] : 'src'}/deck.css ===== */\n` + read(deckCssPath)] : []),
      '/* ===== 各屏专属样式 ===== */',
      ...slideStyles,
    ].join('\n\n');

    let html = read(join(SRC, 'shell.html'))
      .replace('/*@STYLES*/', () => themeStyles)
      .replace('<!--@SLIDES-->', () => slideMarkup.join('\n\n'))
      .replace('<!--@SCRIPTS-->', () => scripts)
      .replace('<link rel="stylesheet" href="/_shared/deck.css">', '');

    // (2) 共享运行时内联进每套 deck（单一来源 src/js/deck.js + src/css/deck.css，
    //     构建时内联 → 公网少两个请求；隧道对 text/css 的边缘缓存偶发极慢，内联最稳）
    const sharedCss = read(join(THEME, 'deck.css'));
    const sharedJs = read(join(ROOT, 'src/js/deck.js')).replace(/<\/script>/gi, '<\\/script>');
    html = html.replace('</head>',
      `  <style>\n/* ===== _shared/deck.css（构建内联，改 src/css/deck.css 后重跑 build） ===== */\n${sharedCss}\n  </style>\n</head>`);
    html = html.replace('<script src="src/js/deck.js"></script>', `<script>\n/* ===== _shared/deck.js（构建内联） ===== */\n${sharedJs}\n</script>`);

    // (3) 图片：优先 Web 压缩版，全部改成站点绝对路径
    html = html.replace(/src="(assets\/[^"]+)\.(?:jpg|png)"/g, (_m, base) => {
      const rel = `assets/web/${base.replace('assets/', '')}.jpg`;
      return existsSync(join(ROOT, rel)) ? `src="/${rel}"` : _m.replace('src="assets/', 'src="/assets/');
    });
    html = html.replace(/src="assets\//g, 'src="/assets/');
    html = html.replace(/href="assets\//g, 'href="/assets/');
    html = html.replace(/data-src="assets\//g, 'data-src="/assets/');

    // (3.5) 导出包 468 KB 不进首屏：pptx-export.js 的 ensurePptxGenJS() 会在第一次点「导出 PPTX」
    //       时注入 /vendor/pptxgen.bundle.js（绝对路径，站点根部署即可命中）。
    //       实测：4× CPU + Slow 4G 下 DCL 4756ms → 639ms。
    html = html.replace('<script src="vendor/pptxgen.bundle.js"></script>',
      '<!-- pptxgen 按需加载：点「导出 PPTX」时由 pptx-export.js 注入 /vendor/pptxgen.bundle.js -->');

    // (4) 其余脚本照旧内联（pptx 导出脚本本身只有 70 KB，保留内联让按钮即时可用）
    html = html.replace(/<script src="([^"]+)"><\/script>/g, (_m, rel) => {
      try {
        const js = readFileSync(join(ROOT, rel), 'utf8').replace(/<\/script>/gi, '<\\/script>');
        return `<script>\n/* inlined: ${rel} */\n${js}\n</script>`;
      } catch { return _m; }
    });

    // 回归护栏：导出包（468 KB）不允许再被内联回首屏——它只在点「导出 PPTX」时才需要
    if (/inlined: vendor\/pptxgen\.bundle\.js/.test(html)) {
      console.error('[build] ✗ 导出包被内联进首屏了：vendor/pptxgen.bundle.js 应保持外部、按需加载');
      process.exit(1);
    }
    writeFileSync(join(outDir, 'index.html'), html, 'utf8');
    console.log(`[build] decks/${slug}/index.html  ${(Buffer.byteLength(html)/1024).toFixed(0)} KB  共享运行时 /_shared/`);
    builtDeck = slug;
  }
}

/* ---------- 7. 把交互运行时同步到 _shared/（所有 deck 共用一份） ---------- */
{
  const shared = join(ROOT, '_shared');
  mkdirSync(shared, { recursive: true });
  const pairs = [['src/js/deck.js', 'deck.js'], ['src/css/deck.css', 'deck.css']];
  for (const [from, to] of pairs) {
    const body = read(join(ROOT, from));
    writeFileSync(join(shared, to), body, 'utf8');
  }
  console.log(`[_shared] deck.js + deck.css 已同步`);
}

/* ---------- 8. 构建后自动刷新该 deck 的缩略图 / 展示台版本号 ---------- */
if (builtDeck) {
  const thumb = spawnPy(['tools/build_library.py', '--deck', builtDeck], {
    cwd: ROOT,
    stdio: 'inherit',
  });
  if (thumb.error || thumb.status !== 0) {
    console.warn(`[build] 缩略图自动刷新失败（${builtDeck}），可手动运行 python3 tools/build_library.py --force`);
  }
}
