#!/usr/bin/env python3
"""
blank_scan.py — 版心空白体检：哪块空着、这块空适合补什么插图

「空白」不是一种：有的是呼吸（留着更好），有的是没做完（补一张图把话说完）。
这个工具不猜——它按 1600×900 的真实渲染逐屏截图，把墨迹（文字 / 卡片 / 图 /
细线 / 着色块）之外的整块空矩形量出来，再按空区形状 + 页面语义给出版画建议。

用法:
    python3 tools/blank_scan.py --index decks/ai-learning-report/index.html
    python3 tools/blank_scan.py --index ... --only s02,s14 --json
    python3 tools/blank_scan.py --index ... --overlay /tmp/blanks   # 存红框截图
    python3 tools/blank_scan.py --index ... --strict                # 有「待补」就退出 1
    python3 tools/blank_scan.py --self-test                         # 只验矩形算法

怎么量:
    截图 → 与纸色做逐像素差 → 5×5 均值（滤掉纸纹的点）→ 阈值定墨迹 → 6px 格 →
    最大空矩形（互不重叠取前三）。着色卡、浅分割线、伪元素画的台阶都算墨迹。
    已经内联了 .plate 的屏不再建议；标了 data-allow-blank 的屏放行（故意的呼吸）。

怎么判:
    · 空区 ≥ 2.5% 版心、短边 ≥ 120px 才报名（再小的空是排版留白，不是插槽）
    · 建议只给方向：版画按「画幅接近 + 语义命中 + 全篇没用过 + 别再加第二张示意图」排序
    · 一屏最多补一张；空白里塞两张图，等于没有视觉主角

退出码: 0 = 正常（--strict 时无「待补」空白）；1 = --strict 且有屏待补；2 = 输入错误
"""
from __future__ import annotations

import _platform  # noqa: F401  — Windows GBK 管道下的 stdout UTF-8 兜底（见 _platform.py）
import argparse
import io
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "capabilities" / "illustration" / "plates" / "manifest.json"

# 页面信号 → 候选版画（语义命中加分；画幅匹配在 recommend() 里单独算）
SIGNAL_PLATES = [
    (("数字", "量", "亿", "token", "统计", "规模", "投入", "频率"), ("field",)),
    (("作品", "台阶", "阶梯", "成长", "升级", "阶段"), ("trajectory",)),
    (("循环", "飞轮", "闭环", "复利", "迭代"), ("spiral", "orbit")),
    (("沉淀", "积累", "资产", "分层", "层积"), ("strata",)),
    (("研究", "论文", "阅读", "读书", "方法", "档案", "留档"), ("folio",)),
    (("人机", "对话", "协作", "反馈", "机制", "往返"), ("schema",)),
    (("知识", "连接", "网络", "迁移", "领域", "结构"), ("constellation",)),
    (("探索", "不确定", "转折", "起点", "第一次", "迷茫"), ("ink",)),
    (("收尾", "下一轮", "结语", "谢谢", "提问"), ("glow",)),
    (("主线", "三步", "三幕", "三个", "目录"), ("orbit",)),
]

SLOT_NAMES = ("竖栏", "方图", "宽幅", "横带")


def slot_name(aspect: float) -> str:
    if aspect >= 1.9:
        return "横带"
    if aspect >= 1.25:
        return "宽幅"
    if aspect >= 0.8:
        return "方图"
    return "竖栏"


def load_manifest() -> dict:
    if not MANIFEST.exists():
        sys.exit("找不到 capabilities/illustration/plates/manifest.json，先跑 python3 tools/plate.py build")
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


# ------------------------------------------------------------------ 算法
def largest_rects(mask, count: int = 3, margin: int = 2, min_w: int = 18, min_h: int = 14):
    """在布尔矩阵（True=空）里找最大的几块矩形，找到一块就挖掉（含 margin），再找下一块。

    返回 [(x, y, w, h), ...]，单位是 mask 的格子。历史栈法，O(H×W×count)。
    """
    import numpy as np

    m = np.ascontiguousarray(mask.astype(bool))
    H, W = m.shape
    out = []
    for _ in range(count):
        best = None
        heights = np.zeros(W, dtype=np.int32)
        for y in range(H):
            heights = (heights + 1) * m[y]
            stack = []          # (start_x, height)
            for x in range(W + 1):
                h = int(heights[x]) if x < W else 0
                start = x
                while stack and stack[-1][1] > h:
                    sx, sh = stack.pop()
                    if sh >= min_h and (x - sx) >= min_w:
                        area = sh * (x - sx)
                        if best is None or area > best[4]:
                            best = (sx, y - sh + 1, x - sx, sh, area)
                    start = sx
                if not stack or stack[-1][1] < h:
                    stack.append((start, h))
        if best is None:
            break
        x, y, w, h, _ = best
        out.append((x, y, w, h))
        m[max(0, y - margin):min(H, y + h + margin),
          max(0, x - margin):min(W, x + w + margin)] = False
    return out


def recommend(sig: dict, title: str, kicker: str, rail: str, aspect: float,
              plates: dict, used: dict) -> list:
    """给一块空区挑 2 张候选版画：画幅接近 + 语义命中 + 没在别处用过 + 别再加第二张示意图。"""
    text = f"{title} {kicker} {rail}"
    hits = set()
    for words, ids in SIGNAL_PLATES:
        if any(w in text for w in words):
            hits.update(ids)
    scored = []
    for pid, meta in plates.items():
        s = -2.4 * abs(math.log(max(meta["aspect"], 0.01) / max(aspect, 0.01)))
        if pid in hits:
            s += 2.4
        if meta["cat"] == "情绪" and not hits:
            s += 0.5          # 没有明确语义时，情绪图比示意图安全（不冒充机制）
        if sig.get("diagrams", 0) > 0 and meta["cat"] == "示意":
            s -= 1.2          # 页面已经有图了，再加一张示意图会抢主语
        if used.get(pid, 0) >= 2:
            s -= 1.0          # 同一张版画全篇最多上两次
        scored.append((s, pid))
    scored.sort(reverse=True)
    return [pid for _, pid in scored[:2]]


# ------------------------------------------------------------------ 采集
JS_METRICS = r"""
(id) => {
  const slides = [...document.querySelectorAll('.slide')];
  const s = slides.find(el => el.id === id);
  if (!s) return null;
  document.querySelectorAll('.slide').forEach(el => { el.style.display = (el === s) ? 'flex' : 'none'; });
  const r = s.getBoundingClientRect();
  const body = s.querySelector('.body');
  const foot = s.querySelector('.foot');
  const css = getComputedStyle(s);
  const pad = (v) => parseFloat(v) || 0;
  const br = body ? body.getBoundingClientRect() : {
    left: r.left + pad(css.paddingLeft),
    top: r.top + pad(css.paddingTop),
    width: r.width - pad(css.paddingLeft) - pad(css.paddingRight),
    height: r.height - pad(css.paddingTop) - pad(css.paddingBottom)
            - (foot ? foot.getBoundingClientRect().height : 0),
  };
  const count = (sel) => s.querySelectorAll(sel).length;
  return {
    id: s.id,
    title: s.dataset.title || '',
    kicker: (s.querySelector('.kicker') || {textContent: ''}).textContent.trim().slice(0, 60),
    rail: s.dataset.rail || '',
    allow: s.hasAttribute('data-allow-blank'),
    dark: s.classList.contains('slide--dark'),
    bg: css.backgroundColor,
    slide: { x: r.left, y: r.top, w: r.width, h: r.height },
    body: { x: br.left - r.left, y: br.top - r.top, w: br.width, h: br.height },
    sig: {
      stats: count('.stat,.fig,.metric'),
      diagrams: [...s.querySelectorAll('svg')].filter(el => !el.closest('.plate')).length,
      imgs: count('img'),
      cards: count('.card'),
      plates: count('.plate'),
    },
  };
}
"""


def parse_rgb(value: str):
    try:
        nums = [int(float(x)) for x in value.replace("rgba(", "").replace("rgb(", "").replace(")", "").split(",")[:3]]
        if len(nums) == 3:
            return tuple(nums)
    except Exception:
        pass
    return (247, 243, 234)


def scan_slide(page, slide_id: str, min_area: float, plate_meta: dict, used: dict):
    import numpy as np
    from PIL import Image, ImageFilter

    metrics = page.evaluate(JS_METRICS, slide_id)
    if not metrics:
        return None
    page.wait_for_timeout(60)
    el = page.query_selector(f"#{slide_id}")
    if not el:
        return None
    img = Image.open(io.BytesIO(el.screenshot())).convert("RGB")

    scale = img.width / metrics["slide"]["w"] if metrics["slide"]["w"] else 1
    bx = int(round(metrics["body"]["x"] * scale))
    by = int(round(metrics["body"]["y"] * scale))
    bw = int(round(metrics["body"]["w"] * scale))
    bh = int(round(metrics["body"]["h"] * scale))
    if bw < 120 or bh < 120:
        return None

    # 墨迹：离纸色越远越算墨；5×5 均值把纸纹的孤立点滤掉，保留浅色卡与细分割线
    bg = np.array(parse_rgb(metrics["bg"]), dtype=np.int16)
    arr = np.asarray(img, dtype=np.int16)
    diff = np.abs(arr - bg).max(axis=2).astype(np.uint8)
    ink = np.asarray(Image.fromarray(diff).filter(ImageFilter.BoxBlur(2)), dtype=np.float32) > 4.0
    sub = ink[by:by + bh, bx:bx + bw]

    cell = 6
    hc, wc = bh // cell, bw // cell
    occupied = sub[: hc * cell, : wc * cell].reshape(hc, cell, wc, cell).mean(axis=(1, 3)) > 0.2
    free = ~occupied

    rects = largest_rects(free, count=3, margin=2, min_w=max(18, 150 // cell), min_h=max(14, 120 // cell))
    slots = []
    body_area = metrics["body"]["w"] * metrics["body"]["h"]
    for (x, y, w, h) in rects:
        pw, ph = w * cell / scale, h * cell / scale
        area_pct = pw * ph / body_area * 100
        if area_pct < min_area:
            continue
        aspect = pw / ph
        slots.append({
            "x": round(metrics["body"]["x"] + x * cell / scale),
            "y": round(metrics["body"]["y"] + y * cell / scale),
            "w": round(pw), "h": round(ph),
            "area": round(area_pct, 1), "aspect": round(aspect, 2),
            "slot": slot_name(aspect),
        })

    result = {
        "id": slide_id,
        "title": metrics["title"],
        "kicker": metrics["kicker"],
        "rail": metrics["rail"],
        "allow": metrics["allow"],
        "dark": metrics["dark"],
        "sig": metrics["sig"],
        "plates": metrics["sig"]["plates"],
        "slots": slots,
        "suggest": [],
        "img": img,
        "scale": scale,
    }
    if slots and not metrics["allow"] and not metrics["sig"]["plates"]:
        top = slots[0]
        picks = recommend(metrics["sig"], metrics["title"], metrics["kicker"], metrics["rail"],
                          top["aspect"], plate_meta, used)
        result["suggest"] = [
            {"plate": p, "cat": plate_meta[p]["cat"], "label": plate_meta[p]["label"],
             "slot": plate_meta[p]["slot"], "aspect": plate_meta[p]["aspect"]}
            for p in picks
        ]
    return result


def draw_overlay(item, out_dir: Path):
    from PIL import ImageDraw

    img = item["img"].copy()
    dr = ImageDraw.Draw(img)
    for slot in item["slots"]:
        x = int(slot["x"] * item["scale"])
        y = int(slot["y"] * item["scale"])
        w = int(slot["w"] * item["scale"])
        h = int(slot["h"] * item["scale"])
        dr.rectangle((x, y, x + w, y + h), outline=(196, 48, 43), width=3)
        dr.text((x + 8, y + 6), f'{slot["slot"]} {slot["w"]}x{slot["h"]} {slot["area"]}%',
                fill=(150, 30, 25))
    out_dir.mkdir(parents=True, exist_ok=True)
    img.save(out_dir / f'{item["id"]}.png')


# ------------------------------------------------------------------ 自测
def self_test() -> int:
    import numpy as np

    ok = True
    m = np.ones((40, 60), dtype=bool)
    m[0:40, 0:20] = False
    x, y, w, h = largest_rects(m, count=1)[0]
    if (w * h) != 1600 or (x, y) != (20, 0):
        ok = False
        print(f"  ✗ 空块定位错误: {(x, y, w, h)}")
    m2 = np.zeros((20, 40), dtype=bool)
    m2[2:12, 2:22] = True
    m2[2:8, 26:36] = True
    areas = sorted((w * h for _, _, w, h in largest_rects(m2, count=2, margin=1, min_w=4, min_h=4)),
                   reverse=True)
    if areas[:2] != [200, 60]:
        ok = False
        print(f"  ✗ 两块空区排序错误: {areas}")
    if largest_rects(np.zeros((10, 10), dtype=bool)) != []:
        ok = False
        print("  ✗ 没有空区却返回了矩形")
    print("self-test:", "通过" if ok else "失败")
    return 0 if ok else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="版心空白体检（原生渲染 + 逐屏截图）")
    ap.add_argument("--index", default="index.html", help="deck 入口，如 decks/ai-learning-report/index.html")
    ap.add_argument("--only", default="", help="只查指定屏，如 s02,s14")
    ap.add_argument("--json", action="store_true", help="输出机器可读 JSON")
    ap.add_argument("--overlay", default="", help="把红框空区截图存到该目录")
    ap.add_argument("--min-area", type=float, default=2.5, help="最小空区占版心百分比（默认 2.5）")
    ap.add_argument("--strict", action="store_true", help="有待补空白时退出 1")
    ap.add_argument("--ratio", default="16:9", choices=["16:9", "4:3"])
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    index_path = ROOT / args.index
    if not index_path.exists():
        sys.exit(f"找不到 {args.index}，先运行 node build.mjs")

    plates = load_manifest()
    from playwright.sync_api import sync_playwright

    only = {s.strip() for s in args.only.split(",") if s.strip()}
    DES = {"16:9": (1600, 900), "4:3": (1200, 900)}[args.ratio]
    if args.index == "index.html":
        url = index_path.as_uri() + "?export=1"
    else:
        url = f"http://127.0.0.1:8899/{args.index}?export=1"
    if args.ratio == "4:3":
        url += "&ratio=4:3"

    with sync_playwright() as p:
        browser = _platform.launch_chromium(p, headless=True)
        page = browser.new_context(viewport={"width": DES[0], "height": DES[1]},
                                   device_scale_factor=1).new_page()
        page.goto(url, wait_until="load")
        page.wait_for_timeout(700)
        page.evaluate("() => document.fonts ? document.fonts.ready : null")
        page.evaluate("() => window.__deckHydrate && window.__deckHydrate(0, 999)")
        page.evaluate("""() => Promise.all([...document.images].map(i => i.complete ? 1 :
            new Promise(r => { i.onload = i.onerror = r; })))""")
        page.wait_for_timeout(250)

        ids = page.evaluate("() => [...document.querySelectorAll('.slide')].map(s => s.id)")
        if not ids:
            sys.exit("页面上没有 .slide，检查 --index 指向的 deck")
        used = {}
        items = []
        for sid in ids:
            if only and sid not in only:
                continue
            item = scan_slide(page, sid, args.min_area, plates, used)
            if not item:
                continue
            for sug in item["suggest"][:1]:
                used[sug["plate"]] = used.get(sug["plate"], 0) + 1
            items.append(item)
        browser.close()

    if args.overlay:
        out = Path(args.overlay)
        for item in items:
            draw_overlay(item, out)

    pending = [i for i in items if i["suggest"]]
    if args.json:
        payload = {
            "index": args.index,
            "slides": [{k: v for k, v in i.items() if k not in ("img", "scale")} for i in items],
            "total_slides": len(items),
            "pending": len(pending),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1 if (args.strict and pending) else 0

    covered = len([i for i in items if i["plates"]])
    print("=" * 92)
    print(f"blank_scan · {len(items)} 屏 · 已有插图 {covered} 屏 · 建议补图 {len(pending)} 屏")
    print("=" * 92)
    for item in items:
        if not item["slots"]:
            continue
        top = item["slots"][0]
        tail = "  · 已标 data-allow-blank（故意的呼吸，不动）" if item["allow"] else (
            f'  · 已有 {item["plates"]} 处插图' if item["plates"] else "")
        print(f'{item["id"]:<4} {item["title"][:20]:<22} '
              f'最大空区 {top["w"]}×{top["h"]} · {top["area"]:>4.1f}% 版心 · {top["slot"]} {top["aspect"]}:1{tail}')
        for n, sug in enumerate(item["suggest"]):
            print(f'       {"建议" if n == 0 else "备选"}：{sug["cat"]} · {sug["label"]}'
                  f'（{sug["plate"]}，{sug["slot"]}）')
    quiet = [i for i in items if not i["slots"]]
    if quiet:
        print(f'\n没有足够大的空区（{len(quiet)} 屏）：' + "、".join(i["id"] for i in quiet))
    if args.overlay:
        print(f'\n红框截图 → {args.overlay}/')
    if pending:
        print("\n写法见 capabilities/illustration/SKILL.md；补完跑 "
              "python3 tools/illustration_audit.py --index <同一个 deck> 复核。")
    return 1 if (args.strict and pending) else 0


if __name__ == "__main__":
    sys.exit(main())
