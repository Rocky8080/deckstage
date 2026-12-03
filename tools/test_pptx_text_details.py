#!/usr/bin/env python3
"""Black-box PPTX checks for inline spacing, line breaks, tracking and notes.

Run: python3 tools/test_pptx_text_details.py [--out evidence-directory]
The browser's actual DOM Ranges are the horizontal placement oracle. Real
downloaded OOXML must retain independently positioned editable text, rather than
simulated spaces. Rendered font baselines belong to the separate fidelity audit:
a text frame's top edge is not a font baseline or a browser glyph-box top.
"""
from __future__ import annotations

import argparse
from functools import partial
import hashlib
from html import escape
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import shutil
import tempfile
from threading import Thread
import xml.etree.ElementTree as ET
import zipfile

import _platform
from playwright.sync_api import sync_playwright

from test_pptx_rules import NS, ROOT, QuietHandler

NOTES = ("虚构备注第一段：此处仅为合成测试，示例值12.5不对应任何真实记录。\n"
         "虚构备注第二段：A&B <C>；中文、换行及符号应完整保留。")
NOTES_EXTRA = "虚构补充备注：测试计划尚未执行，本句仅用于验证原生备注完整性。"
POSITION_TOLERANCE = 0.25


def fixture():
    return """<!doctype html><html><head><meta charset="utf-8">
<title>PPTX text details regression</title><style>
*{box-sizing:border-box}body{margin:0;background:#fff}
.stage{transform:scale(.65);transform-origin:top left}
section.slide{position:relative;width:1600px;height:900px;background:#faf8f2;
  color:#232323;font-family:Arial,sans-serif}
p,figure,figcaption{margin:0}
#metric{position:absolute;left:100px;top:100px;width:550px;font-size:80px;line-height:1.2}
#unit{font-size:24px;margin-left:12px}
figure{position:absolute;left:100px;top:280px;width:800px}
figcaption{font-size:32px;line-height:1.4}
#draft{font-size:24px;margin-left:20px}
#multiline{position:absolute;left:100px;top:400px;width:700px;font-size:36px;line-height:64px}
#second-line{color:#42664a;margin-left:12px}
.tracking{position:absolute;left:100px;width:700px;font-size:32px;line-height:1.4}
#positive{top:620px;letter-spacing:2px}#negative{top:710px;letter-spacing:-1px}
#flex-kicker{position:absolute;left:96px;top:810px;display:flex;align-items:center;
  gap:12px;width:600px;font-size:16px;line-height:1.4}
#flex-kicker::before{content:'';flex:0 0 26px;width:26px;height:1px;background:#6f7654}
.mixed{position:absolute;left:800px;width:700px;font-size:32px;line-height:1.4;white-space:pre}
#mixed-spaced{top:100px}#mixed-tight{top:210px}
#mixed-ascii-dash{top:320px}#mixed-unicode-dash{top:430px}
aside.notes{display:none!important}
</style></head><body><button data-export="pptx">Export PPTX</button>
<div class="stage"><section class="slide" id="details">
<p id="metric">246<span id="unit">项</span></p>
<figure><figcaption id="caption">业务架构<span id="draft">初步方案</span></figcaption></figure>
<p id="multiline">第一行<br><span id="second-line">第二行</span></p>
<p id="positive" class="tracking">TRACKPOS</p>
<p id="negative" class="tracking">TRACKNEG</p>
<p id="flex-kicker">FLEX KICKER</p>
<p id="mixed-spaced" class="mixed">SDG示例 12个样本 AI 测试</p>
<p id="mixed-tight" class="mixed">示例AI12样本</p>
<p id="mixed-ascii-dash" class="mixed">甲方-乙方A-Team服务</p>
<p id="mixed-unicode-dash" class="mixed">甲方–乙方A–Team服务</p>
<aside class="notes">""" + escape(NOTES) + """</aside>
<aside class="notes">""" + escape(NOTES_EXTRA) + """</aside>
</section></div><script src="vendor/pptxgen.bundle.js"></script>
<script src="src/js/pptx-export.js"></script></body></html>"""


def read_native(pptx):
    texts = []
    with zipfile.ZipFile(pptx) as archive:
        slides = [name for name in archive.namelist()
                  if name.startswith("ppt/slides/slide") and name.endswith(".xml")]
        assert len(slides) == 1, f"Expected one slide, got {slides}"
        presentation = ET.fromstring(archive.read("ppt/presentation.xml"))
        size = presentation.find("p:sldSz", NS)
        sx, sy = int(size.get("cx")) / 1600, int(size.get("cy")) / 900
        assert abs(sx - sy) < .01, "16:9 fixture export changed aspect ratio"
        xml = archive.read(slides[0]).decode("utf-8")
        slide = ET.fromstring(xml)
        assert not slide.findall(".//p:pic", NS), "Text fixture became an image"
        for number, shape in enumerate(slide.findall(".//p:sp", NS), 1):
            body = shape.find("p:txBody", NS)
            if body is None:
                continue
            paragraphs, runs = [], []
            for paragraph in body.findall("a:p", NS):
                paragraph_text = []
                for child in paragraph:
                    if child.tag == "{" + NS["a"] + "}br":
                        paragraph_text.append("\n")
                    elif child.tag == "{" + NS["a"] + "}r":
                        text = child.find("a:t", NS)
                        value = text.text or "" if text is not None else ""
                        props = child.find("a:rPr", NS)
                        runs.append({"text": value, "spacing": props.get("spc") if props is not None else None})
                        paragraph_text.append(value)
                paragraphs.append("".join(paragraph_text))
            text = "\n".join(paragraphs)
            if not text:
                continue
            transform = shape.find("p:spPr/a:xfrm", NS)
            assert transform is not None, f"Text shape {number} has no placement"
            off, ext = transform.find("a:off", NS), transform.find("a:ext", NS)
            body_props = body.find("a:bodyPr", NS)
            left_inset = int(body_props.get("lIns", "91440")) if body_props is not None else 91440
            top_inset = int(body_props.get("tIns", "45720")) if body_props is not None else 45720
            texts.append({
                "text": text, "runs": runs, "shape": number,
                "box": [int(off.get("x")) / sx, int(off.get("y")) / sy,
                        int(ext.get("cx")) / sx, int(ext.get("cy")) / sy],
                "origin": [(int(off.get("x")) + left_inset) / sx,
                           (int(off.get("y")) + top_inset) / sy],
            })
        notes_path = "ppt/notesSlides/notesSlide1.xml"
        notes_xml = archive.read(notes_path).decode("utf-8") if notes_path in archive.namelist() else ""
        notes = []
        if notes_xml:
            for shape in ET.fromstring(notes_xml).findall(".//p:sp", NS):
                placeholder = shape.find("p:nvSpPr/p:nvPr/p:ph", NS)
                if placeholder is not None and placeholder.get("type") == "body":
                    notes.append("\n".join("".join(t.text or "" for t in paragraph.findall(".//a:t", NS))
                                           for paragraph in shape.findall("p:txBody/a:p", NS)))
        return {"texts": texts, "notes": notes, "slide_xml": xml,
                "notes_xml": notes_xml, "emu_per_px": sx}


def evaluate(native, observations):
    failures, checks = [], []
    texts = native["texts"]
    complete = "\n".join(item["text"] for item in texts)
    for expected in observations["parts"]:
        token = expected["text"]
        occurrences = complete.count(token)
        if occurrences != 1:
            failures.append({"case": expected["name"], "problem": "missing or duplicated editable text",
                             "expected": token, "occurrences": occurrences})
    # The margin after <br> exercises the same spacing path across visible lines.
    for expected in observations["parts"][:4] + observations["parts"][5:]:
        candidates = [item for item in texts if item["text"] == expected["text"]]
        if len(candidates) != 1:
            failures.append({"case": expected["name"],
                             "problem": "inline fragment has no independent native placement",
                             "expected_range": expected,
                             "containing_shapes": [item for item in texts if expected["text"] in item["text"]]})
            continue
        actual = candidates[0]
        if abs(actual["origin"][0] - expected["box"][0]) > POSITION_TOLERANCE:
            failures.append({"case": expected["name"], "problem": "native text x differs from DOM Range",
                             "expected_range": expected["box"], "actual": actual})
        else:
            checks.append(expected["name"] + " horizontal placement")
    first, second = observations["parts"][4:6]
    line_shapes = [[item for item in texts if item["text"] == expected["text"]]
                   for expected in (first, second)]
    if all(len(items) == 1 for items in line_shapes):
        actual_delta = line_shapes[1][0]["origin"][1] - line_shapes[0][0]["origin"][1]
        expected_delta = second["box"][1] - first["box"][1]
        if abs(actual_delta - expected_delta) > POSITION_TOLERANCE:
            failures.append({"case": "multiline", "problem": "line spacing differs from DOM Range",
                             "expected_delta": expected_delta, "actual_delta": actual_delta})
        else:
            checks.append("multiline text occurs once with the correct vertical separation")
    else:
        failures.append({"case": "multiline", "problem": "lines are missing, duplicated, or not separately placed",
                         "actual": line_shapes})
    for expected in observations["tracking"]:
        values = [run["spacing"] for item in texts for run in item["runs"]
                  if expected["text"] in run["text"]]
        spacing = round(expected["css_px"] * native["emu_per_px"] / 12700 * 100)
        if not values or any(value is None or int(value) != spacing for value in values):
            failures.append({"case": expected["name"], "problem": "OOXML tracking not preserved",
                             "expected_spc": spacing, "actual": values})
        else:
            checks.append(expected["name"] + " OOXML tracking")
    expected_notes = NOTES + "\n\n" + NOTES_EXTRA
    if native["notes"] != [expected_notes]:
        failures.append({"case": "notes", "problem": "native notes missing or incomplete",
                         "expected": expected_notes, "actual": native["notes"]})
    elif NOTES not in complete and NOTES_EXTRA not in complete:
        checks.append("full native notes retained outside visible slide text")
    else:
        failures.append({"case": "notes", "problem": "notes leaked into visible slide text"})
    for expected in observations.get("mixed", []):
        # These fixtures occupy their own column and row. Select the actual
        # native boxes spatially, not through exporter-internal names or models.
        x, y, width, _height = expected["box"]
        fragments = [item for item in texts
                     if x - POSITION_TOLERANCE <= item["origin"][0] <= x + width and
                     abs(item["origin"][1] - y) < 45]
        normalize = lambda value: re.sub(r"\s+", "", value)
        coverage = "".join(item["text"] for item in fragments)
        if normalize(coverage) != normalize(expected["text"]):
            failures.append({"case": expected["name"], "problem": "mixed-script native text coverage differs",
                             "expected": expected["text"], "actual": coverage, "fragments": fragments})
        else:
            checks.append(expected["name"] + " complete editable text coverage")
        cursor, placement_errors = 0, []
        for item in fragments:
            value = item["text"]
            if not normalize(value):
                continue
            if re.search(r"[\u3400-\u9fff]", value) and re.search(r"[A-Za-z0-9]", value):
                placement_errors.append({"problem": "one native box still crosses CJK/Latin-or-number scripts",
                                         "actual": item})
            if re.search(r"[\u3400-\u9fff]", value) and re.search(r"[-\u2010-\u2015]", value):
                placement_errors.append({"problem": "CJK native box retains a Western dash that may expand in rendering",
                                         "actual": item})
            start = expected["text"].find(value, cursor)
            if start < 0:
                placement_errors.append({"problem": "native fragment is not an ordered DOM substring", "actual": item})
                continue
            cursor = start + len(value)
            expected_x = expected["characters"][start]["box"][0]
            if abs(item["origin"][0] - expected_x) > POSITION_TOLERANCE:
                placement_errors.append({"problem": "mixed-script fragment x differs from its DOM Range",
                                         "expected_x": expected_x, "actual": item})
        if placement_errors:
            failures.append({"case": expected["name"], "problem": "mixed-script native placement is unsafe",
                             "details": placement_errors})
        elif fragments:
            checks.append(expected["name"] + " script-separated DOM Range horizontal placement")
    return failures, checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Keep real PPTX, XML, DOM ranges and exporter snapshot")
    parser.add_argument("--exporter", type=Path, default=ROOT / "src/js/pptx-export.js",
                        help="Exporter snapshot to test, for reproducible pre-fix baselines")
    args = parser.parse_args()
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
    html = fixture()
    exporter = args.exporter.read_bytes()
    vendor = ROOT / "vendor/pptxgen.bundle.js"
    result = {"exporter_sha256": hashlib.sha256(exporter).hexdigest(),
              "vendor_sha256": hashlib.sha256(vendor.read_bytes()).hexdigest()}
    with tempfile.TemporaryDirectory(prefix="deckstage-pptx-text-") as directory:
        site = Path(directory)
        (site / "src/js").mkdir(parents=True)
        (site / "vendor").mkdir()
        (site / "index.html").write_text(html, encoding="utf-8")
        (site / "src/js/pptx-export.js").write_bytes(exporter)
        shutil.copyfile(vendor, site / "vendor/pptxgen.bundle.js")
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(site)))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        pptx = site / "text-details.pptx"
        try:
            with sync_playwright() as playwright:
                browser = _platform.launch_chromium(playwright, headless=True)
                page = browser.new_page(viewport={"width": 1280, "height": 720},
                                        accept_downloads=True, reduced_motion="reduce")
                browser_errors = []
                page.on("pageerror", lambda error: browser_errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/", wait_until="load")
                page.wait_for_function("typeof window.deckExportPptx === 'function'")
                result["dom"] = page.evaluate("""() => {
                  const slide=document.querySelector('.slide').getBoundingClientRect();
                  const entries=[['number','metric',true],['unit','unit'],
                    ['caption','caption',true],['caption-status','draft'],
                    ['first-line','multiline',true],['second-line','second-line'],
                    ['flex-kicker','flex-kicker',true]];
                  const parts=entries.map(([name,id,firstText])=>{
                    const el=document.getElementById(id), range=document.createRange();
                    if(firstText) range.selectNode(el.firstChild); else range.selectNodeContents(el);
                    const r=range.getBoundingClientRect();
                    return {name,text:range.toString(),box:[(r.left-slide.left)*1600/slide.width,
                      (r.top-slide.top)*900/slide.height,r.width*1600/slide.width,r.height*900/slide.height]};
                  });
                  const mixed=['mixed-spaced','mixed-tight','mixed-ascii-dash','mixed-unicode-dash'].map(id=>{
                    const el=document.getElementById(id), r=el.getBoundingClientRect();
                    const relative=box=>[(box.left-slide.left)*1600/slide.width,
                      (box.top-slide.top)*900/slide.height,box.width*1600/slide.width,box.height*900/slide.height];
                    const text=el.firstChild.textContent, characters=[];
                    for(let i=0;i<text.length;i++){
                      const range=document.createRange();range.setStart(el.firstChild,i);range.setEnd(el.firstChild,i+1);
                      characters.push({text:text[i],box:relative(range.getBoundingClientRect())});
                    }
                    return {name:id,text,box:relative(r),characters};
                  });
                  return {parts,mixed,tracking:['positive','negative'].map(id=>{
                    const el=document.getElementById(id);return {name:id,text:el.textContent,
                      css_px:parseFloat(getComputedStyle(el).letterSpacing)};
                  })};
                }""")
                with page.expect_download(timeout=60000) as download:
                    page.click('[data-export="pptx"]')
                download.value.save_as(str(pptx))
                page.wait_for_function("document.body.dataset.pptxExport === 'done'", timeout=30000)
                browser.close()
            native = read_native(pptx)
            failures, checks = evaluate(native, result["dom"])
            if browser_errors:
                failures.append({"problem": "browser errors", "actual": browser_errors})
            result.update(native=native, failures=failures, checks=checks,
                          browser_errors=browser_errors)
            if args.out:
                shutil.copyfile(pptx, args.out / "text-details.pptx")
                for name in ("slide_xml", "notes_xml"):
                    (args.out / (name + ".xml")).write_text(native[name], encoding="utf-8")
                (args.out / "fixture.html").write_text(html, encoding="utf-8")
                (args.out / "exporter-snapshot.js").write_bytes(exporter)
                (args.out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            for check in checks:
                print("PASS " + check)
            for failure in failures:
                print("FAIL " + json.dumps(failure, ensure_ascii=False))
            print(f"PPTX text details: {len(checks)} passed checks, {len(failures)} failures")
            if args.out:
                print(f"Evidence: {args.out.resolve()}")
            return 1 if failures else 0
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
