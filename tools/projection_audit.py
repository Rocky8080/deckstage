#!/usr/bin/env python3
"""检查 DeckStage 放映窗口中的主体占比和正文字号。

退出码 0 表示通过，1 表示低于配置阈值，2 表示无法完成测量。
"""
from __future__ import annotations

import _platform  # noqa: F401  — Windows GBK 管道下的 stdout UTF-8 兜底
import argparse
import json
import math
import re
import sys
from pathlib import Path
from urllib.parse import quote, urlencode, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_VIEWPORTS = {"16:9": (1200, 675), "4:3": (900, 675)}

# 对应正常放映动画结束后的状态。保留页面尺寸、画幅与缩放。
SETTLED_STYLES = """
.stage, .slide { transition: none !important; }
.slide.is-active .reveal, .slide.is-active .stagger > *,
.slide.is-active .frag, .slide.is-active .grow-x,
.slide.is-active .grow-y, .slide.is-active .draw {
  animation: none !important;
  transition: none !important;
  opacity: 1 !important;
  transform: none !important;
  visibility: visible !important;
}
.slide.is-active .draw { stroke-dashoffset: 0 !important; }
"""

MEASURE_SLIDE = r"""
slide => {
  const auxiliary = [
    '.notes', '.foot', '.kicker', '.bridge', '.source', '.note', '.ax-note', 'small',
    '.label', '.tag', '.stat__label', '.kv__k', '.ax-arch__k', '.ax-toc__no',
    '.ax-ladder__no', '.ax-loop__no', '.ax-bridge__k', '.ax-quadrant__tag',
    '.ax-timeline__when', '.ax-bars__labels', 'figcaption', 'thead'
  ].join(',');
  const region = slide.querySelector(':scope > .body');
  const report = {
    id: slide.id,
    title: slide.dataset.title || '',
    arch: slide.dataset.arch || '',
    scale: window.__deck.scale,
    body_height_px: null,
    content_height_px: null,
    body_fill: null,
    top_space_px: null,
    bottom_space_px: null,
    fill_exception: slide.dataset.projectionFillAllow?.trim() || null,
    skipped: null,
    text: []
  };
  if (!report.fill_exception && ['cover', 'closing'].includes(report.arch)) {
    report.fill_exception = '封面或收尾页';
  }
  if (!region) {
    report.skipped = slide.hasAttribute('data-imported') ? '导入页未定义正文区域' : '缺少 .body';
    return report;
  }

  const body = region.getBoundingClientRect();
  report.body_height_px = body.height;
  if (!body.height) {
    report.skipped = '正文区域高度为零';
    return report;
  }

  const ignored = el => !!el.closest('[hidden], [aria-hidden="true"], .notes');
  const primary = el => {
    if (ignored(el)) return false;
    const role = el.closest('[data-projection-role]')?.dataset.projectionRole;
    if (role === 'primary' || role === 'auxiliary') return role === 'primary';
    return !el.closest(auxiliary);
  };
  const visible = el => {
    const css = getComputedStyle(el);
    return css.display !== 'none' && css.visibility === 'visible' &&
      (css.display === 'contents' || !el.checkVisibility ||
       el.checkVisibility({ opacityProperty: true }));
  };
  const location = el => {
    const cell = el.closest('td, th');
    if (cell) {
      return cell.tagName.toLowerCase() + '[row=' + (cell.parentElement.rowIndex + 1) +
        ',col=' + (cell.cellIndex + 1) + ']';
    }
    const classes = [...el.classList].slice(0, 2);
    return el.tagName.toLowerCase() + (el.id ? '#' + el.id : '') +
      (classes.length ? '.' + classes.join('.') : '');
  };

  // 一级块有主要文字或媒体时才计入。撑满正文区的布局盒改取实际渲染范围。
  const blocks = new Map();
  const include = (el, boxes) => {
    const useful = [...boxes].filter(r => r.width > 0 && r.height > 0);
    if (!useful.length) return false;
    let block = el;
    while (block.parentElement !== region && block !== region) block = block.parentElement;
    const rect = block.getBoundingClientRect();
    if (block !== region && rect.height > 0 && rect.height < body.height - 0.5) {
      blocks.set(block, rect);
    } else {
      for (const box of useful) blocks.set(box, box);
    }
    return true;
  };

  const walker = document.createTreeWalker(region, NodeFilter.SHOW_TEXT);
  const range = document.createRange();
  const slideZoom = slide.currentCSSZoom || 1;
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const value = node.textContent.trim().replace(/\s+/g, ' ');
    const el = node.parentElement;
    if (!value || !primary(el) || !visible(el)) continue;
    range.selectNodeContents(node);
    if (!include(el, range.getClientRects())) continue;
    const font = parseFloat(getComputedStyle(el).fontSize);
    if (!Number.isFinite(font) || font <= 0) continue;
    const zoom = (el.currentCSSZoom || 1) / slideZoom;
    report.text.push({
      text: value.slice(0, 48),
      element: location(el),
      font_px: font,
      effective_px: font * report.scale * zoom
    });
  }

  for (const el of region.querySelectorAll('img, svg, canvas, video')) {
    if (primary(el) && visible(el)) include(el, el.getClientRects());
  }
  if (!blocks.size) {
    report.skipped = '未找到可测量的主要文字或媒体';
    return report;
  }
  // 合并重合的高度区间，避免两栏重复计入，也保留内容块之间的空档。
  const intervals = [...blocks.values()]
    .map(r => [Math.max(body.top, r.top), Math.min(body.bottom, r.bottom)])
    .filter(([top, bottom]) => top < bottom)
    .sort(([top], [otherTop]) => top - otherTop);
  let end = body.top;
  let covered = 0;
  for (const [top, bottom] of intervals) {
    if (bottom <= end) continue;
    covered += bottom - Math.max(top, end);
    end = bottom;
  }
  report.content_height_px = covered;
  report.body_fill = report.content_height_px / body.height;
  report.top_space_px = (intervals[0]?.[0] ?? body.bottom) - body.top;
  report.bottom_space_px = body.bottom - end;
  return report;
}
"""


def playback_url(url, ratio):
    """Use the real player at the requested aspect ratio."""
    parts = urlsplit(url)
    query = urlencode({"present": 1, "fit": "contain", "ratio": ratio})
    return urlunsplit((parts.scheme, parts.netloc, parts.path, query, ""))


def collect(page, url, ratio, only=()):
    page.goto(playback_url(url, ratio), wait_until="load", timeout=30000)
    page.wait_for_function("() => window.__deck?.total > 0 && window.__deck.scale > 0")
    page.add_style_tag(content=SETTLED_STYLES)
    slides = page.locator(".slide")
    ids = slides.evaluate_all("slides => slides.map(s => s.id)")
    missing = set(only).difference(ids)
    if missing:
        raise ValueError("找不到指定页面 " + "、".join(sorted(missing)))

    reports = []
    for index, slide_id in enumerate(ids):
        if only and slide_id not in only:
            continue
        page.evaluate("(i) => window.__deck.go(i, {silent: true})", index)
        slide = slides.nth(index)
        slide.evaluate("""async slide => {
            slide.querySelectorAll('.frag').forEach(el => el.classList.add('is-shown'));
            await document.fonts.ready;
            const images = [...slide.querySelectorAll('img')];
            if (images.some(img => !img.complete)) {
                await Promise.race([
                    Promise.allSettled(images.map(img => img.decode())),
                    new Promise(resolve => setTimeout(resolve, 2000))
                ]);
            }
        }""")
        report = slide.evaluate(MEASURE_SLIDE)
        report["page"] = index + 1
        reports.append(report)
    return reports


def evaluate(reports, min_font, min_fill):
    """Turn render measurements into page-level findings and repair guidance."""
    for report in reports:
        text = report.pop("text")
        small = sorted(
            (item for item in text if item["effective_px"] < min_font - 0.01),
            key=lambda item: item["effective_px"],
        )
        report["min_effective_font_px"] = min((item["effective_px"] for item in text), default=None)
        issues = []
        fill = report["body_fill"]
        if report["skipped"] and not report["fill_exception"]:
            issues.append({
                "kind": "body-unmeasured",
                "message": report["skipped"],
                "action": "检查 .body 并从放映画面确认主体范围。",
            })
        if fill is not None and fill < min_fill and not report["fill_exception"]:
            issues.append({
                "kind": "body-underfill",
                "message": f"主体高度占正文区 {fill:.0%}，低于配置值 {min_fill:.0%}。",
                "action": "用多余的上下空间放大正文或主图，调整行高和列宽后复验。",
            })
        for item in small:
            need = math.ceil(item["font_px"] * min_font / item["effective_px"])
            issues.append({
                "kind": "body-font-small",
                **item,
                "needed_design_font_px": need,
                "message": f"{item['effective_px']:.1f}px < {min_font:g}px",
                "action": f"当前缩放下将此处正文调至约 {need}px。空间紧张时先重排列宽或拆页。",
            })
        report["issues"] = issues
    return reports


def print_report(result, max_report):
    width, height = result["viewport"]
    print(f"projection_audit · {result['ratio']} · {width}×{height} · "
          f"{len(result['slides'])} 屏 · {result['problem_count']} 个问题")
    for slide in result["slides"]:
        tag = "✗" if slide["issues"] else "✓"
        fill = slide["body_fill"]
        details = f"主体 {fill:.0%}" if fill is not None else slide["skipped"]
        if slide["fill_exception"]:
            details += f"，占比豁免 {slide['fill_exception']}"
        font = slide["min_effective_font_px"]
        if font is not None:
            details += f"，最小显示正文 {font:.1f}px"
        print(f"  {tag} {slide['id'] or slide['page']}  {slide['title']}  {details}")
        for issue in slide["issues"][:max_report]:
            label = (
                f" {issue['element']}「{issue['text']}」"
                if issue["kind"] == "body-font-small" else ""
            )
            print(f"      {issue['kind']}{label}  {issue['message']} {issue['action']}")
        remaining = len(slide["issues"]) - max_report
        if remaining > 0:
            print(f"      … 另有 {remaining} 项，使用 --json 查看完整记录。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--index", default="index.html", help="展示台内的 HTML 路径")
    parser.add_argument("--ratio", choices=DEFAULT_VIEWPORTS, default="16:9")
    parser.add_argument("--viewport", help="放映窗口宽x高，如 1200x675")
    parser.add_argument("--only", default="", help="检查指定页，如 s03,s15")
    parser.add_argument("--min-font", type=float, default=18, help="正文显示字号下限，单位 CSS px")
    parser.add_argument("--min-fill", type=float, default=0.70, help="主体占正文高度的比例，如 0.70")
    parser.add_argument("--max-report", type=int, default=6, help="每页最多打印的问题数")
    parser.add_argument("--json", action="store_true", help="输出完整的机器可读报告")
    parser.add_argument("--warn-only", action="store_true", help="记录问题，退出码仍为 0")
    args = parser.parse_args()

    width, height = DEFAULT_VIEWPORTS[args.ratio]
    if args.viewport:
        match = re.fullmatch(r"([1-9]\d*)[xX×]([1-9]\d*)", args.viewport)
        if not match:
            parser.error("--viewport 应为正整数宽x高，如 1200x675")
        width, height = map(int, match.groups())
    if not math.isfinite(args.min_font) or args.min_font <= 0:
        parser.error("--min-font 应为正数")
    if not 0 < args.min_fill <= 1:
        parser.error("--min-fill 应在 (0, 1] 内")
    if args.max_report < 1:
        parser.error("--max-report 应为正整数")

    path = (ROOT / args.index).resolve()
    if not path.is_file() or not path.is_relative_to(ROOT):
        parser.error("--index 应为仓库内已构建的 HTML 文件")
    url = "http://127.0.0.1:8899/" + quote(path.relative_to(ROOT).as_posix())
    only = tuple(part.strip() for part in args.only.split(",") if part.strip())

    from playwright.sync_api import Error, sync_playwright

    try:
        with sync_playwright() as playwright:
            browser = _platform.launch_chromium(playwright, headless=True)
            page = browser.new_page(
                viewport={"width": width, "height": height}, device_scale_factor=1,
                reduced_motion="reduce",
            )
            reports = collect(page, url, args.ratio, only)
            browser.close()
    except (Error, ValueError) as exc:
        print(f"projection_audit 无法完成测量。确认展示台已启动。{exc}", file=sys.stderr)
        return 2

    evaluate(reports, args.min_font, args.min_fill)
    count = sum(len(slide["issues"]) for slide in reports)
    result = {
        "ratio": args.ratio, "viewport": [width, height],
        "min_font_px": args.min_font, "min_fill": args.min_fill,
        "problem_count": count, "slides": reports,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print_report(result, args.max_report)
    return 1 if count and not args.warn_only else 0


if __name__ == "__main__":
    sys.exit(main())
