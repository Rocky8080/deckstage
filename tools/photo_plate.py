#!/usr/bin/env python3
"""
photo_plate.py — 照片版画：把照片处理成能上版面的插图（裁切 / 双色调 / 颗粒 / 暗角）

幻灯片上的「图片」不该是随手贴的图库照：它要和纸面、墨色、字号是一套东西。
这个工具把照片做成**印刷版画**——按目标画幅裁切（可指定焦点）、走一层双色调
（墨绿 → 纸色，或赭石暖调）、加细颗粒与暗角，输出 2× 显示尺寸的 JPEG。

用法:
    python3 tools/photo_plate.py --src assets/plates/_raw/desk.jpg \\
        --out assets/plates/thread-quantity.jpg --aspect 2.2 --focus 0.52,0.55 \\
        --preset duo-ink --width 620
    python3 tools/photo_plate.py --list-presets
    python3 tools/photo_plate.py --src a.jpg --out b.jpg --aspect 0.82 --preset duo-warm --fade .12

预设:
    air       空气感（默认推荐）：暖色单独降饱和 + 冷阴影 + 提亮——最清新、最现代
    color     低调彩色：降饱和 + 提亮阴影 + 暖高光 + 颗粒；照片本身色彩好时用
    duo-ink   墨绿双色调：深墨 → 墨绿 → 纸色；要和墨绿主色贴得极近时用
    duo-warm  赭石暖调：深褐 → 赭石 → 米白；书卷气（容易显旧，慎用）
    duo-sage  灰绿双色调：更淡、更退后
    night     暗夜：压暗中间调、保留一点绿；深色页（.slide--dark）上用的情绪图

纪律（与 capabilities/illustration/SKILL.md 一致）:
  · 照片是「情绪 / 语境」材料，不冒充数据；不要在图注里写百分比或倍数
  · 图注写「证明了什么 + 看这里」，照片必须带 alt（说明画面，不写结论）
  · 照片来自设计台照片库时是 AI 生成示意图：别写「实拍」，上线前换真实照片
  · 输出是 2× 显示尺寸（宽 600–900），导出 PPTX 不会虚

退出码: 0 = 成功；1 = 处理失败；2 = 参数错误
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 预设：双色调三停（阴影 / 中间调 / 高光）+ 调色参数
PRESETS = {
    "duo-ink": dict(
        kind="duo",
        stops=((0x14, 0x1C, 0x18), (0x3B, 0x4F, 0x46), (0xEF, 0xE6, 0xD4)),
        contrast=1.12, lift=0.0, grain=0.022, vignette=0.18,
        note="墨绿双色调（低饱和，像印刷版画）",
    ),
    "duo-warm": dict(
        kind="duo",
        stops=((0x17, 0x12, 0x0D), (0x6A, 0x51, 0x40), (0xF4, 0xE9, 0xD6)),
        contrast=1.1, lift=0.008, grain=0.022, vignette=0.16,
        note="赭石暖调（书卷气）",
    ),
    "duo-sage": dict(
        kind="duo",
        stops=((0x16, 0x1D, 0x19), (0x62, 0x79, 0x6C), (0xF4, 0xEF, 0xE2)),
        contrast=1.06, lift=0.015, grain=0.02, vignette=0.14,
        note="灰绿双色调（更淡）",
    ),
    "air": dict(
        kind="color",
        saturation=0.62, contrast=0.99, lift=0.055, warm=-0.02, cool_shadow=0.18,
        warm_desat=0.5, grain=0.006, vignette=0.02,
        note="空气感：去暖（木色/棕调压低）+ 冷阴影 + 提亮，最清新",
    ),
    "color": dict(
        kind="color",
        saturation=0.88, contrast=1.06, lift=0.012, warm=0.05,
        grain=0.015, vignette=0.14, note="低调彩色（降饱和 + 暖高光）",
    ),
    "night": dict(
        kind="duo",
        stops=((0x0C, 0x12, 0x0F), (0x1B, 0x3A, 0x30), (0x8E, 0xA8, 0x9B)),
        contrast=1.12, lift=-0.02, grain=0.02, vignette=0.3,
        note="暗夜（深色页用）",
    ),
}


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


def parse_focus(text: str):
    try:
        x, y = [float(v) for v in text.split(",")]
        return clamp(x, 0, 1), clamp(y, 0, 1)
    except Exception:
        raise argparse.ArgumentTypeError("--focus 要写成 0.5,0.45")


def parse_aspect(text: str):
    try:
        if ":" in text:
            a, b = text.split(":")
            return float(a) / float(b)
        return float(text)
    except Exception:
        raise argparse.ArgumentTypeError("--aspect 写成 2.2 或 16:10")


def crop_cover(img, aspect: float, focus=(0.5, 0.5)):
    """按目标画幅做 cover 裁切；focus 是焦点在画面里的相对位置（0–1）。"""
    w, h = img.size
    if w / h > aspect:          # 太宽：裁左右
        new_w = round(h * aspect)
        x = int(clamp(focus[0] * w - new_w / 2, 0, w - new_w))
        box = (x, 0, x + new_w, h)
    else:                        # 太高：裁上下
        new_h = round(w / aspect)
        y = int(clamp(focus[1] * h - new_h / 2, 0, h - new_h))
        box = (0, y, w, y + new_h)
    return img.crop(box)


def to_duotone(lum, stops):
    """把 0–1 的亮度映射到三段色带（阴影 / 中间 / 高光）。"""
    import numpy as np

    out = np.zeros(lum.shape + (3,), dtype=np.float32)
    for i in range(3):
        c = np.array(stops[i], dtype=np.float32) / 255.0
        out[..., i] = np.interp(lum, (0.0, 0.52, 1.0), (stops[0][i] / 255, stops[1][i] / 255, stops[2][i] / 255))
    return out


def process(src: Path, out: Path, aspect: float, focus, preset: str, width: int,
            grain_scale: float, fade: float, quality: int, note: str = ""):
    import numpy as np
    from PIL import Image, ImageEnhance

    cfg = PRESETS[preset]
    img = Image.open(src).convert("RGB")
    img = crop_cover(img, aspect, focus)
    out_h = max(1, round(width / aspect))
    img = img.resize((width, out_h), Image.LANCZOS)
    from PIL import ImageFilter
    img = img.filter(ImageFilter.UnsharpMask(radius=1.1, percent=52, threshold=2))

    arr = np.asarray(img, dtype=np.float32) / 255.0
    wb = cfg.get("wb")
    if wb:
        arr = np.clip(arr * np.array(wb, dtype=np.float32), 0, 1)
    lum = 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]
    lum = np.clip((lum - 0.5) * cfg.get("contrast", 1.0) + 0.5 + cfg.get("lift", 0.0), 0, 1)

    # 颗粒加在亮度上：双色调会把颗粒带进色带，像印刷网点
    rng = np.random.default_rng(20261129)
    grain = cfg.get("grain", 0.0) * grain_scale
    if grain:
        lum = np.clip(lum + rng.normal(0, grain, lum.shape), 0, 1)

    # 暗角：四角压暗，中心不动
    if cfg.get("vignette"):
        h, w = lum.shape
        yy, xx = np.mgrid[0:h, 0:w]
        cx, cy = w / 2, h / 2
        r = np.sqrt(((xx - cx) / (w / 2)) ** 2 + ((yy - cy) / (h / 2)) ** 2) / np.sqrt(2)
        lum = lum * (1 - cfg["vignette"] * r ** 2.2)

    if cfg["kind"] == "duo":
        rgb = to_duotone(lum, cfg["stops"])
    else:
        gray = lum[..., None]
        sat = cfg.get("saturation", 0.8)
        rgb = arr * sat + gray * (1 - sat)
        rgb = np.clip((rgb - 0.5) * cfg.get("contrast", 1.0) + 0.5 + cfg.get("lift", 0.0), 0, 1)
        warm = cfg.get("warm", 0.0)
        rgb[..., 0] = np.clip(rgb[..., 0] + warm * 0.5, 0, 1)
        rgb[..., 2] = np.clip(rgb[..., 2] - warm * 0.5, 0, 1)
        warm_desat = cfg.get("warm_desat", 0.0)
        if warm_desat:
            # 暖色（木、棕、黄）单独降饱和：照片里"旧"的感觉多来自这些颜色
            gray = (0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2])[..., None]
            warm_mask = np.clip((rgb[..., 0] - rgb[..., 2]) * 2.2, 0, 1)[..., None]
            rgb = rgb - (rgb - gray) * warm_desat * warm_mask
        cool = cfg.get("cool_shadow", 0.0)
        if cool:
            # 暗部往青绿偏一点、亮部保持干净：现代感的来源是"阴影有色、高光无色"
            shadow = np.clip(1 - lum * 2.0, 0, 1)[..., None]
            rgb = rgb + shadow * np.array([-0.6, -0.2, 0.9], dtype=np.float32) * cool
        # 暗部压一点冷、亮部提一点暖，像胶片
        rgb = rgb + (rng.normal(0, cfg.get("grain", 0.012) * grain_scale * 0.6, rgb.shape))

    # fade：往纸色里掺，做「配角」用的淡版（比容器 opacity 更稳，PPTX 也带得出去）
    if fade > 0:
        paper = np.array([0xF7, 0xF3, 0xEA], dtype=np.float32) / 255.0
        rgb = rgb * (1 - fade) + paper * fade

    rgb = np.clip(rgb, 0, 1)
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray((rgb * 255 + 0.5).astype(np.uint8)).save(
        out, "JPEG", quality=quality, subsampling=0, optimize=True, progressive=True)
    return out, out_h


def main() -> int:
    ap = argparse.ArgumentParser(description="照片版画：裁切 / 双色调 / 颗粒 / 暗角")
    ap.add_argument("--src", help="源照片")
    ap.add_argument("--out", help="输出 JPEG，如 assets/plates/thread-quantity.jpg")
    ap.add_argument("--aspect", default="2.2", help="目标画幅，如 2.2 / 1:1 / 16:10")
    ap.add_argument("--focus", default="0.5,0.5", type=parse_focus, help="裁切焦点 x,y（0–1）")
    ap.add_argument("--preset", default="duo-ink", choices=sorted(PRESETS))
    ap.add_argument("--width", type=int, default=700, help="输出宽度（2× 显示尺寸，默认 700）")
    ap.add_argument("--grain", type=float, default=1.0, help="颗粒倍率（0 关闭，默认 1）")
    ap.add_argument("--fade", type=float, default=0.0, help="往纸色里掺的比例（配角版画 0–0.3）")
    ap.add_argument("--quality", type=int, default=88)
    ap.add_argument("--note", default="", help="记一笔用途，打印在终端里")
    ap.add_argument("--list-presets", action="store_true")
    args = ap.parse_args()

    if args.list_presets:
        for k, v in PRESETS.items():
            print(f"{k:10}{v['note']}")
        return 0
    if not args.src or not args.out:
        print("需要 --src 与 --out（--list-presets 可看预设）", file=sys.stderr)
        return 2

    src = Path(args.src)
    if not src.exists():
        print(f"找不到源照片：{src}", file=sys.stderr)
        return 2
    try:
        out, h = process(src, Path(args.out), parse_aspect(args.aspect), args.focus,
                         args.preset, args.width, args.grain, args.fade, args.quality)
    except Exception as e:
        print(f"处理失败：{e}", file=sys.stderr)
        return 1
    size_kb = out.stat().st_size / 1024
    print(f"✓ {out}  {args.width}×{h} · {args.preset} · {size_kb:.0f} KB"
          + (f" · {args.note}" if args.note else ""))
    print("  照片来自设计台照片库时是 AI 生成示意图：别写「实拍」，上线前换真实照片。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
