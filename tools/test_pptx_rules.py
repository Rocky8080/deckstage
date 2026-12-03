#!/usr/bin/env python3
"""Black-box regression for editable PPTX borders and one-pixel rules.

Run: python3 tools/test_pptx_rules.py [--out evidence-directory]

The fixture uses real CSS and the shipped browser exporter/PptxGenJS. Assertions
read the downloaded PPTX, not the exporter's intermediate model or shape count.
"""
from __future__ import annotations

import argparse
from functools import partial
import hashlib
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import json
from pathlib import Path
import posixpath
import shutil
import tempfile
from threading import Thread
import xml.etree.ElementTree as ET
import zipfile

import _platform
from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
NS = {
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
}
DESIGN_WIDTH, DESIGN_HEIGHT = 1600, 900
TOLERANCE_PX = 0.15


def box(name, x, y, width, height, *, borders=None, fill=None, extra="",
        alpha=100000, geometry=None):
    return {"name": name, "box": (x, y, width, height),
            "borders": borders or {}, "fill": fill, "extra": extra,
            "alpha": alpha, "geometry": geometry}


CASES = (
    box("top", 80, 80, 260, 90, borders={"top": (1, "B0413E")}),
    box("bottom", 420, 80, 260, 90, borders={"bottom": (2, "2E6F95")}),
    box("left", 760, 80, 120, 120, borders={"left": (3, "4B7F52")}),
    box("right", 960, 80, 120, 120, borders={"right": (4, "7F4F99")}),
    box("asymmetric", 80, 280, 300, 150, borders={
        "top": (1, "D1495B"), "right": (2, "00798C"),
        "bottom": (3, "30638E"), "left": (4, "6A4C93")}),
    # Content height is zero, but the visible border still occupies one pixel.
    box("zero-height", 450, 280, 280, 1, borders={"top": (1, "C27620")},
        extra="box-sizing:content-box;height:0"),
    box("horizontal-rule", 450, 370, 240, 1, fill="916C13"),
    box("vertical-rule", 760, 280, 1, 170, fill="496A81"),
    box("filled-no-border", 900, 280, 200, 140, fill="597D35"),
    box("uniform", 1180, 280, 240, 140, fill="E6D4B2", borders={
        side: (2, "92400E") for side in ("top", "right", "bottom", "left")}),
    box("filled-top", 900, 500, 200, 100, fill="BFC9CA",
        borders={"top": (3, "805A45")}),
    box("dashed", 80, 470, 220, 50, borders={"top": (3, "A32B63", "dashed")}),
    box("dotted", 450, 470, 220, 50, borders={"bottom": (3, "3F6D8A", "dotted")}),
    box("none-border", 80, 540, 250, 90,
        extra="border:4px none #14746f"),
    box("transparent-border", 450, 540, 250, 90,
        extra="border:4px solid rgba(170,187,204,0)"),
    box("pseudo-border", 450, 650, 220, 40),
    box("pseudo-rule", 800, 650, 220, 40),
    box("opacity-dot", 1200, 530, 4, 4, fill="557A95", alpha=50000,
        geometry="ellipse", extra="border-radius:50%;opacity:.5"),
    # The RGB channels must survive low alpha without canvas premultiplication loss.
    box("low-alpha-rgb", 1180, 730, 240, 100, fill="1E5B47", alpha=14000,
        extra="background:rgba(30,91,71,.14)"),
)


def expected_paints():
    expected = []
    for case in CASES:
        x, y, width, height = case["box"]
        if case["fill"]:
            expected.append({"name": case["name"], "color": case["fill"],
                             "box": (x, y, width, height), "alpha": case["alpha"],
                             "geometry": case["geometry"]})
        for side, specification in case["borders"].items():
            thickness, color = specification[:2]
            style = specification[2] if len(specification) > 2 else "solid"
            bounds = {
                "top": (x, y, width, thickness),
                "right": (x + width - thickness, y, thickness, height),
                "bottom": (x, y + height - thickness, width, thickness),
                "left": (x, y, thickness, height),
            }[side]
            expected.append({"name": case["name"] + "/" + side,
                             "color": color, "box": bounds, "style": style})
    expected.extend((
        {"name": "pseudo-border/after-top", "color": "993F6F",
         "box": (450, 650, 220, 2)},
        {"name": "pseudo-rule/after", "color": "824C8E",
         "box": (800, 650, 220, 1)},
    ))
    return expected


def fixture():
    elements = []
    for case in CASES:
        x, y, width, height = case["box"]
        styles = [f"left:{x}px", f"top:{y}px", f"width:{width}px",
                  f"height:{height}px"]
        if case["fill"]:
            styles.append("background:#" + case["fill"])
        for side, specification in case["borders"].items():
            thickness, color = specification[:2]
            style = specification[2] if len(specification) > 2 else "solid"
            styles.append(f"border-{side}:{thickness}px {style} #{color}")
        styles.append(case["extra"])
        elements.append(f'<div id="{case["name"]}" class="case" '
                        f'style="{";".join(styles)}"></div>')
    return """<!doctype html><html><head><meta charset="utf-8">
<title>PPTX rule regression</title><style>
*{box-sizing:border-box}body{margin:0;background:#fff}
.stage{transform:scale(.65);transform-origin:top left}
section.slide{position:relative;width:1600px;height:900px;background:#faf8f2}
section.slide::before{content:'';position:absolute;inset:0;pointer-events:none;
  background-image:radial-gradient(circle at 1px 1px,rgba(40,40,40,.12) .7px,transparent 0);
  background-size:26px 26px;background-position:0 0;background-repeat:repeat}
.case{position:absolute;border:0 solid transparent;background:transparent}
#pseudo-border::after{content:'';position:absolute;left:0;top:0;width:220px;
  height:0;border-top:2px solid #993f6f;background:transparent}
#pseudo-rule::after{content:'';position:absolute;left:0;top:0;width:220px;
  height:1px;background:#824c8e}
.inline-host{position:absolute;left:80px;top:650px;font:24px/1 monospace}
#inline-border{border-bottom:2px solid #286f6c}
.inline-paint-host{position:absolute;left:1100px;top:650px;font:24px/1.2 monospace}
.inline-paint-host p{margin:0}
#inline-paint{background:#fff;border:2px solid #c1121f}
</style></head><body><button data-export="pptx">Export PPTX</button>
<div class="stage"><section class="slide" id="rules">""" + "".join(elements) + """
<div class="inline-host"><span id="inline-border">Inline border</span></div>
<div class="inline-paint-host"><p><span id="inline-paint">Paint order</span></p></div>
</section></div><script src="vendor/pptxgen.bundle.js"></script>
<script src="src/js/pptx-export.js"></script></body></html>"""


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


def solid_color(parent):
    """Only explicit, visible OOXML paints are part of this solid-color fixture."""
    if parent is None or parent.find("a:noFill", NS) is not None:
        return None
    fill = parent.find("a:solidFill", NS)
    if fill is None:
        return None
    color = fill.find("a:srgbClr", NS)
    if color is None:
        raise AssertionError("Fixture shape unexpectedly uses a non-RGB solid color")
    alpha = color.find("a:alpha", NS)
    if alpha is not None and int(alpha.get("val")) == 0:
        return None
    return color.get("val").upper()


def solid_alpha(parent):
    alpha = parent.find("a:solidFill/a:srgbClr/a:alpha", NS)
    return int(alpha.get("val")) if alpha is not None else 100000


def native_paints(pptx):
    """Normalize native line/rectangle paints to their visible rectangular bounds.

    A CSS border is an inside strip. An equivalent PPTX stroke is centered on
    its path, so account for half its OOXML width when comparing positions.
    Filled skinny rectangles are accepted too, provided their true size matches.
    """
    paints = []
    with zipfile.ZipFile(pptx) as archive:
        slides = [name for name in archive.namelist()
                  if name.startswith("ppt/slides/slide") and name.endswith(".xml")]
        assert len(slides) == 1, f"Expected one fixture slide, got {slides}"
        presentation = ET.fromstring(archive.read("ppt/presentation.xml"))
        size = presentation.find("p:sldSz", NS)
        sx = int(size.get("cx")) / DESIGN_WIDTH
        sy = int(size.get("cy")) / DESIGN_HEIGHT
        assert abs(sx - sy) < 0.01, "Fixture export must preserve the 16:9 aspect ratio"
        slide_xml = archive.read(slides[0])
        slide = ET.fromstring(slide_xml)
        pictures = slide.findall(".//p:pic", NS)
        assert all(pic.find("p:nvPicPr/p:cNvPr", NS).get("name") == "pseudo-texture-before"
                   for pic in pictures), "Rules must remain native; only the named paper texture may be an image"
        for number, shape in enumerate(slide.findall(".//p:sp", NS), 1):
            props = shape.find("p:spPr", NS)
            if props is None:
                continue
            transform = props.find("a:xfrm", NS)
            if transform is None:
                continue
            assert int(transform.get("rot", "0")) % 21600000 == 0, \
                "Axis-aligned fixture unexpectedly rotated"
            off, ext = transform.find("a:off", NS), transform.find("a:ext", NS)
            x, y = int(off.get("x")) / sx, int(off.get("y")) / sy
            width, height = int(ext.get("cx")) / sx, int(ext.get("cy")) / sy
            geometry = props.find("a:prstGeom", NS)
            kind = geometry.get("prst") if geometry is not None else "custom"

            def add(color, bounds, source, style="solid", alpha=100000):
                if color is not None:
                    paints.append({"color": color, "box": bounds,
                                   "source": f"shape{number}/{source}", "style": style,
                                   "alpha": alpha, "geometry": kind, "order": len(paints)})

            fill = solid_color(props)
            if fill is not None:
                assert kind in ("rect", "ellipse"), f"Unexpected filled shape geometry: {kind}"
                add(fill, (x, y, width, height), "fill", alpha=solid_alpha(props))
            stroke = props.find("a:ln", NS)
            color = solid_color(stroke)
            if color is None:
                continue
            # Missing w means OOXML's default stroke, not an absent stroke.
            thickness = int(stroke.get("w", "12700")) / sx
            if thickness <= 0:
                continue
            dash = stroke.find("a:prstDash", NS)
            dash = dash.get("val") if dash is not None else "solid"
            style = ("solid" if dash == "solid" else
                     "dotted" if dash in ("dot", "sysDot") else
                     "dashed" if dash in ("dash", "sysDash", "lgDash") else dash)
            half = thickness / 2
            if kind in ("line", "lineInv"):
                assert min(width, height) < 0.01, "Fixture rule became diagonal"
                cap = stroke.get("cap", "flat")
                extra = half if cap in ("sq", "rnd") else 0
                bounds = ((x - extra, y - half, width + 2 * extra, thickness)
                          if width >= height else
                          (x - half, y - extra, thickness, height + 2 * extra))
                add(color, bounds, "stroke", style, solid_alpha(stroke))
            elif kind == "ellipse":
                # An unintended ellipse outline (notably the vendor's old
                # default white stroke) must be reported as extra paint too.
                add(color, (x - half, y - half, width + thickness, height + thickness),
                    "ellipse-stroke", style, solid_alpha(stroke))
            else:
                assert kind == "rect", f"Unexpected stroked geometry: {kind}"
                for side, bounds in (
                    ("top", (x - half, y - half, width + thickness, thickness)),
                    ("right", (x + width - half, y - half, thickness, height + thickness)),
                    ("bottom", (x - half, y + height - half, width + thickness, thickness)),
                    ("left", (x - half, y - half, thickness, height + thickness)),
                ):
                    add(color, bounds, "stroke-" + side, style, solid_alpha(stroke))
        return paints, slide_xml.decode("utf-8")


def compare(actual, expectations):
    errors = []
    remaining = list(actual)
    for expected in expectations:
        candidates = [paint for paint in remaining if paint["color"] == expected["color"]]
        matches = [paint for paint in candidates if
                   paint["style"] == expected.get("style", "solid") and
                   abs(paint["alpha"] - expected.get("alpha", 100000)) <= 1 and
                   (not expected.get("geometry") or paint["geometry"] == expected["geometry"]) and all(
            abs(a - b) <= TOLERANCE_PX
            for a, b in zip(paint["box"], expected["box"]))]
        if len(matches) != 1:
            errors.append({"case": expected["name"], "expected": expected,
                           "actual_same_color": candidates,
                           "problem": "missing, misplaced, wrong thickness, or duplicated paint"})
        else:
            remaining.remove(matches[0])
    if remaining:
        errors.append({"problem": "unexpected visible fills/strokes (including white outlines)",
                       "actual": remaining})
    return errors


def check_inline_paint_order(actual):
    fills = [paint for paint in actual if paint["color"] == "FFFFFF" and paint["source"].endswith("/fill")]
    borders = [paint for paint in actual if paint["color"] == "C1121F"]
    if len(fills) == 1 and len(borders) == 4 and all(
            border["order"] > fills[0]["order"] for border in borders):
        return []
    return [{"problem": "inline red borders must paint after their white background",
             "background": fills, "borders": borders}]


def inspect_texture(pptx):
    """Inspect actual embedded pixels; a non-empty image count is insufficient."""
    errors, metadata, payload = [], {}, None
    with zipfile.ZipFile(pptx) as archive:
        slide = ET.fromstring(archive.read("ppt/slides/slide1.xml"))
        pictures = [pic for pic in slide.findall(".//p:pic", NS)
                    if pic.find("p:nvPicPr/p:cNvPr", NS).get("name") == "pseudo-texture-before"]
        if len(pictures) != 1:
            return [{"problem": "expected one named slide::before paper texture", "actual_count": len(pictures)}], metadata, payload
        pic = pictures[0]
        blip = pic.find("p:blipFill/a:blip", NS)
        rid = blip.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed")
        relationships = ET.fromstring(archive.read("ppt/slides/_rels/slide1.xml.rels"))
        target = next(rel.get("Target") for rel in relationships if rel.get("Id") == rid)
        path = posixpath.normpath(posixpath.join("ppt/slides", target))
        payload = archive.read(path)
        image = Image.open(BytesIO(payload))
        alpha = image.convert("RGBA").getchannel("A")
        histogram = alpha.histogram()
        metadata = {"name": "pseudo-texture-before", "media_path": path,
                    "format": image.format, "size": list(image.size),
                    "alpha_extrema": list(alpha.getextrema()), "transparent_pixels": histogram[0],
                    "nontransparent_pixels": image.width * image.height - histogram[0]}
        if image.format != "PNG" or image.size != (1600, 900):
            errors.append({"problem": "paper texture must be a full-size embedded PNG", "actual": metadata})
        if not histogram[0] or not metadata["nontransparent_pixels"] or alpha.getextrema()[1] >= 255:
            errors.append({"problem": "paper texture lost its transparent and translucent pixels", "actual": metadata})
        if image.width > 27 and image.height > 13:
            samples = {"dot": alpha.getpixel((1, 1)), "next_tile_dot": alpha.getpixel((27, 1)),
                       "gap": alpha.getpixel((13, 13))}
            metadata["repeat_samples"] = samples
            if samples["dot"] <= 0 or samples["next_tile_dot"] != samples["dot"] or samples["gap"] != 0:
                errors.append({"problem": "paper texture does not retain the 26px repeated dots and clear gaps", "actual": samples})
        transform = pic.find("p:spPr/a:xfrm", NS)
        off, ext = transform.find("a:off", NS), transform.find("a:ext", NS)
        metadata["placement_emu"] = [int(off.get("x")), int(off.get("y")), int(ext.get("cx")), int(ext.get("cy"))]
        size = ET.fromstring(archive.read("ppt/presentation.xml")).find("p:sldSz", NS)
        if metadata["placement_emu"] != [0, 0, int(size.get("cx")), int(size.get("cy"))]:
            errors.append({"problem": "paper texture image does not cover the slide", "actual": metadata["placement_emu"]})
    return errors, metadata, payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, help="Keep the real PPTX, XML and failure evidence")
    parser.add_argument("--exporter", type=Path, default=ROOT / "src/js/pptx-export.js",
                        help="Exporter snapshot to test, for reproducible pre-fix baselines")
    args = parser.parse_args()
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)

    html = fixture()
    source = args.exporter
    exporter = source.read_bytes()
    vendor = ROOT / "vendor/pptxgen.bundle.js"
    result = {"exporter_sha256": hashlib.sha256(exporter).hexdigest(),
              "vendor_sha256": hashlib.sha256(vendor.read_bytes()).hexdigest(),
              "expected": expected_paints()}
    with tempfile.TemporaryDirectory(prefix="deckstage-pptx-rules-") as directory:
        site = Path(directory)
        (site / "src/js").mkdir(parents=True)
        (site / "vendor").mkdir()
        (site / "index.html").write_text(html, encoding="utf-8")
        (site / "src/js/pptx-export.js").write_bytes(exporter)
        shutil.copyfile(vendor, site / "vendor/pptxgen.bundle.js")
        server = ThreadingHTTPServer(("127.0.0.1", 0), partial(QuietHandler, directory=str(site)))
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        pptx = site / "rules.pptx"
        try:
            with sync_playwright() as playwright:
                browser = _platform.launch_chromium(playwright, headless=True)
                page = browser.new_page(viewport={"width": 1280, "height": 720},
                                        accept_downloads=True, reduced_motion="reduce")
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                page.goto(f"http://127.0.0.1:{server.server_port}/", wait_until="load")
                page.wait_for_function("typeof window.deckExportPptx === 'function'")
                # Browser observations help diagnose fixture errors, but are not
                # sourced from the exporter's model and do not replace the oracle.
                observations = page.evaluate("""() => {
                  const s = document.querySelector('.slide').getBoundingClientRect();
                  const items = [...document.querySelectorAll('.case, #inline-border, #inline-paint')].map(el => {
                    const r = el.getBoundingClientRect(), cs = getComputedStyle(el);
                    return {id:el.id, box:[(r.left-s.left)*1600/s.width,
                      (r.top-s.top)*900/s.height,r.width*1600/s.width,r.height*900/s.height],
                      background:cs.backgroundColor, borders:['Top','Right','Bottom','Left'].map(
                        side => [side,cs['border'+side+'Width'],cs['border'+side+'Style'],
                          cs['border'+side+'Color']])};
                  });
                  const inline = items.find(item => item.id === 'inline-border');
                  const [x,y,w,h] = inline.box;
                  const [px,py,pw,ph]=items.find(item=>item.id==='inline-paint').box;
                  return {items, dynamicExpected:[
                    {name:'inline-border/bottom',color:'286F6C',box:[x,y+h-2,w,2]},
                    {name:'inline-paint/background',color:'FFFFFF',box:[px,py,pw,ph]},
                    {name:'inline-paint/top',color:'C1121F',box:[px,py,pw,2]},
                    {name:'inline-paint/right',color:'C1121F',box:[px+pw-2,py,2,ph]},
                    {name:'inline-paint/bottom',color:'C1121F',box:[px,py+ph-2,pw,2]},
                    {name:'inline-paint/left',color:'C1121F',box:[px,py,2,ph]}]};
                }""")
                result["dom"] = observations["items"]
                # Font metrics affect an inline span's CSS border box. Read that
                # browser box independently; never use exporter measurement APIs.
                result["expected"].extend(observations["dynamicExpected"])
                with page.expect_download(timeout=60000) as download:
                    page.click('[data-export="pptx"]')
                download.value.save_as(str(pptx))
                page.wait_for_function("document.body.dataset.pptxExport === 'done'", timeout=30000)
                result["browser_errors"] = errors
                browser.close()
            actual, slide_xml = native_paints(pptx)
            result["actual"] = actual
            result["failures"] = compare(actual, result["expected"])
            result["failures"].extend(check_inline_paint_order(actual))
            texture_errors, texture_metadata, texture_payload = inspect_texture(pptx)
            result["texture"] = texture_metadata
            result["failures"].extend(texture_errors)
            if errors:
                result["failures"].append({"problem": "browser errors", "actual": errors})
            if args.out:
                shutil.copyfile(pptx, args.out / "rules.pptx")
                (args.out / "slide1.xml").write_text(slide_xml, encoding="utf-8")
                (args.out / "fixture.html").write_text(html, encoding="utf-8")
                (args.out / "exporter-snapshot.js").write_bytes(exporter)
                if texture_payload is not None:
                    (args.out / "pseudo-texture-before.png").write_bytes(texture_payload)
                (args.out / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
            for failure in result["failures"]:
                print("FAIL " + json.dumps(failure, ensure_ascii=False))
            print(f"PPTX rules: {len(result['expected'])} expected paints, "
                  f"{len(actual)} actual paints, paint-order + texture checks, "
                  f"{len(result['failures'])} failures")
            if args.out:
                print(f"Evidence: {args.out.resolve()}")
            return 1 if result["failures"] else 0
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=5)


if __name__ == "__main__":
    raise SystemExit(main())
