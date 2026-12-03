#!/usr/bin/env python3
"""
illustration_audit.py — 插图门禁：图注有没有替页面说话、有没有压字、有没有变形

空白处补图最容易翻车的不是画得丑，是四件小事：
  1. 版画把正文压住了（后面翻页才发现）；
  2. 图注只写「示意图」，没写证明了什么、看哪里；
  3. SVG 被固定宽高拉变形；
  4. 同一张版画全篇用四遍，读者以为在注水。

用法:
    python3 tools/illustration_audit.py --index decks/ai-learning-report/index.html
    python3 tools/illustration_audit.py --index ... --json
    python3 tools/illustration_audit.py --index ... --ratio 4:3

检查项:
  P0  empty-plate（占位没有画）/ plate-distorted（长宽比失真 > 4%）
      plate-covers-text（压住别的文字）/ plate-outflow（越出画布）
  P1  caption-missing / caption-too-short（< 10 字）/ caption-no-anchor（没写"看哪里"）
  P2  plate-too-big（单张 > 26% 页面）/ plate-repeat（同一张 > 3 次）
      ornament-many（装饰版画 > 2 张）/ plate-monotone（≥4 张只用了一个类别）
      no-plates（全篇没有插图）

图注规则来自 AGENTS.md「图文因果链」：写「证明了什么」+「看这里」的锚点
（数字 / 位置 / 颜色 / 线 / 点 / 层），不写「这是什么」。

退出码: 0 = 通过（P2 提示不影响）；1 = 有 P0/P1；2 = 输入错误
"""
from __future__ import annotations

import _platform  # noqa: F401  — Windows GBK 管道下的 stdout UTF-8 兜底（见 _platform.py）
import argparse
import json
import math
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "capabilities" / "illustration" / "plates" / "manifest.json"

# 图注里的"锚点"：告诉眼睛往哪看。没有这些词，图注就只是给图起了个名字。
ANCHOR = re.compile(r"看|见|左|右|上|下|这|那|点|线|圈|弧|格|层|台阶|颗|条|颜色|数字|角|边|底|顶|密|疏|虚|实")

JS_COLLECT = r"""
() => {
  const slides = [...document.querySelectorAll('.slide')];
  return slides.map(s => {
    const sr = s.getBoundingClientRect();
    const rel = (r) => ({
      x: +(r.left - sr.left).toFixed(1), y: +(r.top - sr.top).toFixed(1),
      w: +r.width.toFixed(1), h: +r.height.toFixed(1),
    });
    const ownText = (el) => [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim().length > 1);
    const visible = (el) => {
      const cs = getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden' || +cs.opacity < .05) return false;
      const r = el.getBoundingClientRect();
      return r.width > 8 && r.height > 8;
    };
    const texts = [...s.querySelectorAll('h1,h2,h3,h4,p,li,span,div,strong,em,b,i,figcaption')]
      .filter(el => !el.closest('.notes') && ownText(el) && visible(el))
      .map(el => ({ rect: rel(el.getBoundingClientRect()), text: el.textContent.trim().slice(0, 60) }));

    const plates = [...s.querySelectorAll('.plate')].map(f => {
      const art = f.querySelector('.plate-art');
      const svg = art && art.querySelector('svg');
      const im = art && art.querySelector('img');
      const cap = f.querySelector('.plate__cap');
      const r = rel(f.getBoundingClientRect());
      let svgAspect = null, boxAspect = null;
      if (svg) {
        const vb = svg.viewBox && svg.viewBox.baseVal;
        if (vb && vb.width > 0 && vb.height > 0) svgAspect = +(vb.width / vb.height).toFixed(3);
        const rr = svg.getBoundingClientRect();
        if (rr.width > 1 && rr.height > 1) boxAspect = +(rr.width / rr.height).toFixed(3);
      }
      return {
        slide: s.id,
        plateId: f.getAttribute('data-plate') || '',
        ornament: f.hasAttribute('data-ornament') || f.classList.contains('plate--ornament'),
        hasArt: !!(art && (svg || art.querySelector('img'))),
        ariaHidden: !!(art && art.getAttribute('aria-hidden') === 'true'),
        ariaLabel: art ? (art.getAttribute('aria-label') || '') : '',
        rect: r,
        capRect: cap ? rel(cap.getBoundingClientRect()) : null,
        caption: cap ? cap.textContent.replace(/\s+/g, ' ').trim() : '',
        img: im ? {
          alt: im.getAttribute('alt') || '',
          src: im.getAttribute('data-src') || im.getAttribute('src') || '',
          nw: im.naturalWidth || 0, nh: im.naturalHeight || 0,
          complete: !!im.complete,
          rect: rel(im.getBoundingClientRect()),
        } : null,
        svgAspect, boxAspect,
        areaPct: +((r.w * r.h) / (sr.width * sr.height) * 100).toFixed(1),
      };
    });
    return { id: s.id, title: s.dataset.title || '', w: sr.width, h: sr.height, plates, texts };
  });
}
"""


def overlap(a, b) -> float:
    w = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
    h = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
    return max(0.0, w) * max(0.0, h)


def main() -> int:
    ap = argparse.ArgumentParser(description="插图门禁（图注 / 压字 / 变形 / 重复）")
    ap.add_argument("--index", default="index.html", help="deck 入口，如 decks/ai-learning-report/index.html")
    ap.add_argument("--only", default="", help="只查指定屏，如 s02,s14")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--ratio", default="16:9", choices=["16:9", "4:3"])
    args = ap.parse_args()

    index_path = ROOT / args.index
    if not index_path.exists():
        sys.exit(f"找不到 {args.index}，先运行 node build.mjs")
    meta = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}

    from playwright.sync_api import sync_playwright

    DES = {"16:9": (1600, 900), "4:3": (1200, 900)}[args.ratio]
    url = (index_path.as_uri() if args.index == "index.html"
           else f"http://127.0.0.1:8899/{args.index}") + "?export=1"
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
        page.wait_for_timeout(250)
        data = page.evaluate(JS_COLLECT)
        browser.close()

    only = {s.strip() for s in args.only.split(",") if s.strip()}
    if only:
        data = [d for d in data if d["id"] in only]

    issues = []
    notes = []
    plate_count = 0
    ornaments = 0
    ids_used = {}
    cats_used = set()

    for slide in data:
        for pl in slide["plates"]:
            plate_count += 1
            tag = f'{slide["id"]} · {pl["plateId"] or "?"}'
            if pl["ornament"]:
                ornaments += 1
            if pl["plateId"]:
                ids_used[pl["plateId"]] = ids_used.get(pl["plateId"], 0) + 1
                if pl["plateId"] in meta:
                    cats_used.add(meta[pl["plateId"]]["cat"])

            if not pl["hasArt"]:
                issues.append((tag, "P0", "empty-plate", "占位里没有画：检查 data-plate 名字与 build 是否内联了 SVG"))
            if pl["img"]:
                im = pl["img"]
                if not im["complete"] or not im["nw"] or not im["nh"]:
                    issues.append((tag, "P0", "photo-broken", "照片没加载出来（src 路径 / 懒加载 / 文件缺失）"))
                elif im["rect"]["h"] > 0 and abs(math.log((im["rect"]["w"] / im["rect"]["h"]) / (im["nw"] / im["nh"]))) > 0.03:
                    issues.append((tag, "P0", "photo-distorted",
                                   f'照片被拉变形：原图 {im["nw"]}×{im["nh"]}，版面上 {im["rect"]["w"]:.0f}×{im["rect"]["h"]:.0f}'))
                if not pl["ornament"] and not im["alt"].strip():
                    issues.append((tag, "P1", "photo-alt", "照片缺 alt：用一句画面描述（不写结论），装饰图请标 data-ornament"))
            if pl["svgAspect"] and pl["boxAspect"] and abs(math.log(pl["boxAspect"] / pl["svgAspect"])) > 0.04:
                issues.append((tag, "P0", "plate-distorted",
                               f'画面被拉变形：SVG {pl["svgAspect"]}:1 → 容器 {pl["boxAspect"]}:1'))
            r = pl["rect"]
            if r["x"] < -1 or r["y"] < -1 or r["x"] + r["w"] > slide["w"] + 1 or r["y"] + r["h"] > slide["h"] + 1:
                issues.append((tag, "P0", "plate-outflow", f'越出画布：({r["x"]},{r["y"]}) {r["w"]}×{r["h"]}'))
            for t in slide["texts"]:
                if pl["capRect"] and overlap(t["rect"], pl["capRect"]) > 1:
                    continue          # 图注自己的文字不算
                ov = overlap(t["rect"], r)
                if ov > 16 and ov > 0.04 * max(t["rect"]["w"] * t["rect"]["h"], 1):
                    issues.append((tag, "P0", "plate-covers-text", f'压住了「{t["text"][:18]}」'))
                    break
            if pl["areaPct"] > 26:
                issues.append((tag, "P2", "plate-too-big", f'占页面 {pl["areaPct"]}%，和主结论抢主语'))
            if pl["ornament"]:
                if pl["caption"]:
                    issues.append((tag, "P2", "ornament-with-caption", "装饰插图带了图注：要么去掉图注，要么改成有主张的插图"))
                # 装饰图对读屏器要静音：SVG 用 aria-hidden，照片用空 alt 即可
                if not pl["ariaHidden"] and not (pl["img"] and pl["img"]["alt"] == ""):
                    issues.append((tag, "P1", "ornament-not-hidden",
                                   "装饰插图对读屏器要静音：SVG 加 aria-hidden，照片用空 alt"))
                continue
            cap = pl["caption"]
            if not cap:
                issues.append((tag, "P1", "caption-missing", "没有图注：写上「证明了什么 + 看这里」"))
            else:
                if len(re.sub(r"\s+", "", cap)) < 10:
                    issues.append((tag, "P1", "caption-too-short", f'图注只有「{cap}」——补上主张与锚点'))
                if not ANCHOR.search(cap):
                    issues.append((tag, "P1", "caption-no-anchor", f'图注没有"看哪里"：{cap[:24]}'))

    for pid, n in ids_used.items():
        if n > 3:
            issues.append((f"全篇 · {pid}", "P2", "plate-repeat", f"同一张版画用了 {n} 次"))
    if ornaments > 2:
        issues.append(("全篇", "P2", "ornament-many", f"装饰版画 {ornaments} 张：封面与收尾各一张就够"))
    if plate_count >= 4 and len(cats_used) == 1 and not ornaments:
        issues.append(("全篇", "P1", "plate-monotone", f"4 张以上插图只用了「{next(iter(cats_used))}」一类"))
    if plate_count == 0:
        notes.append("全篇没有插图：如果页面不空可以不加；跑 blank_scan.py 看看有没有值得补的空白")

    P0 = sum(1 for i in issues if i[1] == "P0")
    P1 = sum(1 for i in issues if i[1] == "P1")
    P2 = sum(1 for i in issues if i[1] == "P2")

    if args.json:
        print(json.dumps({
            "index": args.index, "plates": plate_count, "ornaments": ornaments,
            "total": {"P0": P0, "P1": P1, "P2": P2},
            "issues": [{"slide": s, "sev": v, "rule": r, "detail": d} for s, v, r, d in issues],
        }, ensure_ascii=False, indent=2))
        return 1 if (P0 or P1) else 0

    print("=" * 84)
    print(f"illustration_audit · {len(data)} 屏 · 插图 {plate_count} 处（装饰 {ornaments}）"
          f' · P0 {P0} · P1 {P1} · P2 {P2}')
    print("=" * 84)
    for slide in data:
        if not slide["plates"]:
            continue
        for pl in slide["plates"]:
            if pl["img"]:
                cat, label = "照片", Path(pl["img"]["src"].split("?")[0]).name
            else:
                cat = meta.get(pl["plateId"], {}).get("cat", "装饰" if pl["ornament"] else "?")
                label = meta.get(pl["plateId"], {}).get("label", "")
            cap = pl["caption"]
            cap_len = len(re.sub(r"\s+", "", cap))
            tail = ("装饰 · 无图注" if pl["ornament"] else
                    (f"图注 {cap_len} 字" if cap else "缺图注"))
            print(f'  · {slide["id"]:<4} {cat} · {label}   {tail}')
    if notes:
        for n in notes:
            print(f"\n提示：{n}")
    if issues:
        print("\n问题：")
        for slide, sev, rule, detail in issues:
            print(f"  [{sev}] {slide} · {rule} — {detail}")
    else:
        print("\n✓ 插图都合格：有画、有图注、有锚点，不压字、不变形。")
    return 1 if (P0 or P1) else 0


if __name__ == "__main__":
    sys.exit(main())
