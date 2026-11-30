#!/usr/bin/env python3
"""以同一份内容验证偏小稿件和排版稿件在真实播放器中的验收结果。"""
from __future__ import annotations

import math
from pathlib import Path
import tempfile

import _platform
from playwright.sync_api import sync_playwright

import projection_audit as audit

ROOT = Path(__file__).resolve().parent.parent


def table_slide(number, body_class):
    rows = "".join(
        f'<tr><th>计划 {row}</th><td class="frag">确认材料和负责人</td></tr>'
        for row in range(1, 5)
    )
    return f"""
      <section class="slide" id="s{number:02d}" data-arch="matrix" data-title="排期表">
        <div class="body test-body {body_class}">
          <table class="test-table">
            <thead><tr><th>节点</th><th>任务</th></tr></thead>
            <tbody>{rows}</tbody>
          </table>
          <p data-projection-role="auxiliary" style="font-size:8px">表格说明</p>
        </div>
      </section>
    """


def fixture(directory):
    template = (ROOT / "src-sample/shell.html").read_text(encoding="utf-8")
    css = "\n".join(
        (ROOT / "src/css" / name).read_text(encoding="utf-8")
        for name in ("tokens.css", "base.css", "deck.css")
    ) + """
      .slide .test-body { flex: none; height: 600px; justify-content: center; gap: 0; }
      .test-table { border-collapse: collapse; }
      .test-table td, .test-table th { padding: 0 12px; }
      .test-before .test-table { font-size: 22px; }
      .test-before tr { height: 60px; }
      .test-after .test-table { font-size: 30px; }
      .test-after tr { height: 90px; }
      .test-stretch { height: 100%; font-size: 28px; }
      .slide .test-apart { justify-content: space-between; font-size: 28px; }
      body.ratio-4x3 .test-after .test-table { zoom: .9; }
      body.ratio-4x3 .test-after tr { height: 100px; }
    """
    slides = table_slide(1, "test-before") + table_slide(2, "test-after") + """
      <section class="slide" id="s03" data-arch="point" data-projection-fill-allow="单观点页">
        <div class="body test-body"><p style="font-size:22px">保留实际放映字高检查</p></div>
      </section>
      <section class="slide" id="s04" data-arch="cover">
        <h1>项目复盘</h1>
      </section>
      <section class="slide" id="s05" data-arch="point">
        <div class="body test-body"><div class="test-stretch">实际只有一行正文</div></div>
      </section>
      <section class="slide" id="s06" data-arch="point">
        <div class="body test-body test-apart"><p>区间起点</p><p>区间终点</p></div>
      </section>
    """
    runtime = (ROOT / "src/js/deck.js").read_text(encoding="utf-8")
    page = (
        template.replace("/*@STYLES*/", css)
        .replace("<!--@SLIDES-->", slides)
        .replace('<script src="src/js/deck.js"></script>', f"<script>{runtime}</script>")
        .replace('<script src="vendor/pptxgen.bundle.js"></script>', "")
        .replace('<script src="src/js/pptx-export.js"></script>', "")
    )
    path = Path(directory) / "projection.html"
    path.write_text(page, encoding="utf-8")
    return path.as_uri()


def kinds(slide):
    return {issue["kind"] for issue in slide["issues"]}


def main():
    with tempfile.TemporaryDirectory(prefix="deckstage-projection-") as directory, sync_playwright() as p:
        url = fixture(directory)
        browser = _platform.launch_chromium(p, headless=True)
        page = browser.new_page(reduced_motion="reduce")
        for ratio, (width, height) in audit.DEFAULT_VIEWPORTS.items():
            page.set_viewport_size({"width": width, "height": height})
            before, after, exception, cover, stretched, apart = audit.evaluate(
                audit.collect(page, url, ratio), min_font=18, min_fill=0.70
            )
            assert kinds(before) == {"body-underfill", "body-font-small"}, before
            assert math.isclose(before["min_effective_font_px"], 16.5, abs_tol=0.1), before
            assert not after["issues"], after
            expected = 22.5 if ratio == "16:9" else 20.25
            assert math.isclose(after["min_effective_font_px"], expected, abs_tol=0.2), after
            assert kinds(exception) == {"body-font-small"}, exception
            assert not cover["issues"] and cover["fill_exception"], cover
            assert kinds(stretched) == {"body-underfill"}, stretched
            assert stretched["body_fill"] < 0.10, stretched
            assert kinds(apart) == {"body-underfill"} and apart["body_fill"] < 0.15, apart
            selected = audit.collect(page, url, ratio, only=("s02",))
            assert [slide["id"] for slide in selected] == ["s02"], selected
            print(f"  ✓ {ratio} 放映窗口抓到偏小稿、接受改版稿，并保留留白页的字号检查")
        browser.close()


if __name__ == "__main__":
    main()
