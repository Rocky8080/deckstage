#!/usr/bin/env python3
"""
plate.py — 插图版画库：确定性 SVG 小插图（概念 / 示意 / 风格 / 情绪）

一屏的空白处要补的不是「装饰」，而是能替这页说一句话的图形。版画库把这件事
做成了可复用的零件：每张版画只画几何（线 / 点 / 曲线 / 半色调），不带文字、
不引外部图、不用渐变与滤镜，所以幻灯片里内联、换主题、导出 PPTX 都不会崩。

用法:
    python3 tools/plate.py list                     # 版画清单（分类 / 画幅 / 适用）
    python3 tools/plate.py build                    # 重新生成全部 SVG 到 capabilities/illustration/plates/
    python3 tools/plate.py build --only field,spiral
    python3 tools/plate.py gallery                  # 写一览页 capabilities/illustration/gallery.html
    python3 tools/plate.py check                    # 体检版画（禁字 / 禁色 / 禁外部资源）

版画约定（build.mjs 在拼 deck 时把 SVG 内联进 .plate-art）:
  · 坐标固定：每张版画有自己的 viewBox，页面里只给宽度，等比缩放，不裁切、不变形
  · 颜色只用 .p-* 类（定义在 src/css/base.css）：p-line / p-line-2 / p-hair /
    p-accent / p-dot / p-dot-accent / p-fill / p-ribbon / p-dash / p-dash-line
    好处：换主题（C 键 / 预设主题）时整套跟着翻，PPTX 导出读计算样式也是实色
  · 不写 <text>：版画的文字一律放在图注（figure > figcaption）里，方便审稿与
    对照「图注必须写证明了什么 + 看这里」的纪律
  · 不写十六进制：颜色漂移会让六套主题里的某几套崩掉（check 会拦）

退出码: 0 = 正常；1 = check 发现问题；2 = 输入错误
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import zlib
from pathlib import Path
from random import Random

ROOT = Path(__file__).resolve().parent.parent
PLATE_DIR = ROOT / "capabilities" / "illustration" / "plates"
MANIFEST = PLATE_DIR / "manifest.json"
GALLERY = ROOT / "capabilities" / "illustration" / "gallery.html"

# 版画元数据：分类 / 名字 / 画幅 / 适合的插槽 / 它替页面说的那句话
# 画幅写成 (宽, 高)，比例决定它进哪种空白：横带塞底部，方图塞侧栏，竖图塞边栏。
PLATES = {
    "field": dict(
        cat="概念", label="规模场", view=(520, 200), slot="横带 · 2.6:1",
        use="把「量」铺开成密度：越靠右越密——投入不是均匀的，是堆出来的。",
        see="点阵从疏到密", signal="数字页 / 规模 / 投入 / 频率",
    ),
    "strata": dict(
        cat="示意", label="层积", view=(520, 200), slot="横带 · 2.6:1",
        use="一层压一层：说明作品、判断、资产不是并列的，是一年一年积起来的。",
        see="七道层线 + 一条赭石分界", signal="沉淀 / 积累 / 分层 / 时间",
    ),
    "orbit": dict(
        cat="概念", label="三幕轨道", view=(520, 200), slot="横带 · 2.6:1",
        use="三个季度、三幕结构围着一个核心转：量 → 物 → 法是同一个轨道的三站。",
        see="外轨三个卫星点", signal="三章结构 / 主线 / 章节目录",
    ),
    "trajectory": dict(
        cat="示意", label="台阶轨迹", view=(520, 200), slot="横带 · 2.6:1",
        use="每上一级都有一段平台期：成长不是斜线，是台阶——平台才是消化期。",
        see="四级台阶 + 四颗里程碑点", signal="成长 / 阶段 / 迁移 / 能力升级",
    ),
    "spiral": dict(
        cat="概念", label="复利螺旋", view=(400, 400), slot="方图 · 1:1",
        use="每一圈都比上一圈大：同一个动作重复，产出半径会自己变大。",
        see="三圈后半径翻倍", signal="循环 / 飞轮 / 复利 / 迭代",
    ),
    "constellation": dict(
        cat="概念", label="知识星丛", view=(420, 320), slot="近方 · 1.3:1",
        use="知识不是清单，是连接：学会一个新点，会同时点亮它连着的旧点。",
        see="一颗赭石节点连着三条线", signal="关系 / 网络 / 知识结构 / 迁移",
    ),
    "schema": dict(
        cat="示意", label="一次往返", view=(440, 340), slot="近方 · 1.3:1",
        use="人给问题、机器给候选、人再判断：一次往返才是「用 AI 学习」的最小单位。",
        see="上弧去、下弧回的箭头", signal="人机协作 / 对话 / 机制 / 反馈",
    ),
    "folio": dict(
        cat="风格", label="学习档案", view=(480, 220), slot="宽幅 · 2.2:1",
        use="把这份汇报定调成「档案」：纸、页边、印章——不是发布会，是留档。",
        see="右下角的印章", signal="封面 / 复盘 / 研究 / 档案 / 收尾",
    ),
    "ink": dict(
        cat="情绪", label="墨晕", view=(400, 400), slot="方图 · 1:1",
        use="给不确定留一块地方：探索期的判断是晕开的，不是切齐的。",
        see="三团墨从浓到淡", signal="探索 / 不确定性 / 转折 / 起点",
    ),
    "glow": dict(
        cat="情绪", label="地平线", view=(440, 300), slot="高宽 · 1.5:1",
        use="收尾的呼吸：一轮刻线太阳压在地平线上，下一轮从更靠前的位置开始。",
        see="地平线上 17 道刻线", signal="收尾 / 希望 / 黎明 / 下一轮",
    ),
}

CATS = ("概念", "示意", "风格", "情绪")


def f1(v: float) -> str:
    return f"{v:.1f}"


def arrow(x: float, y: float, dx: float, dy: float, size: float = 9, half: float = 4.2,
          cls: str = "p-line") -> str:
    """在 (x, y) 画一个指向 (dx, dy) 的箭头（版画里的流向都用它，避免手写变形）。"""
    n = math.hypot(dx, dy) or 1
    tx, ty = dx / n, dy / n
    nx, ny = -ty, tx
    ax, ay = x - size * tx, y - size * ty
    return (f'<path class="{cls}" d="M {f1(ax + half * nx)} {f1(ay + half * ny)} '
            f'L {f1(x)} {f1(y)} L {f1(ax - half * nx)} {f1(ay - half * ny)}"/>')


def circle(cx, cy, r, cls="p-dot", opacity=None, extra=""):
    o = f' opacity="{opacity:.2f}"' if opacity is not None else ""
    return f'<circle class="{cls}" cx="{f1(cx)}" cy="{f1(cy)}" r="{r:.2f}"{o}{extra}/>'


# ---------------------------------------------------------------- 概念
def art_field(rng: Random):
    """规模场：24×8 的半色调点阵，密度沿右下方爬升。一眼是「铺开」，不是图表。"""
    out, cols, rows = [], 24, 8
    x0, y0, dx, dy = 14, 20, 20.6, 21.0
    for j in range(rows):
        for i in range(cols):
            t = i / (cols - 1)
            mid = 1 - abs(j - (rows - 1) / 2) / ((rows - 1) / 2)
            k = t * 0.86 + mid * 0.14
            r = max(0.62, 0.68 + 3.7 * (k ** 1.85) + rng.uniform(-0.2, 0.2))
            cx = x0 + i * dx + rng.uniform(-0.7, 0.7)
            cy = y0 + j * dy + rng.uniform(-0.7, 0.7)
            op = 0.34 + 0.62 * k
            cls = "p-dot"
            if i == cols - 2 and j in (3, 4):
                cls = "p-dot-accent"
            out.append(circle(cx, cy, r, cls, round(op, 2)))
    return out


def art_orbit(rng: Random):
    """三幕轨道：同心三圈 + 三个卫星点 + 一段带箭头的弧。"""
    cx, cy = 260, 100
    out = [
        f'<ellipse class="p-hair" cx="{cx}" cy="{cy}" rx="224" ry="70"/>',
        f'<ellipse class="p-dash-line" cx="{cx}" cy="{cy}" rx="158" ry="48"/>',
        f'<ellipse class="p-dash" cx="{cx}" cy="{cy}" rx="92" ry="26"/>',
    ]
    # 卫星点：外轨两颗、中轨一颗
    for ang, rx, ry, cls in ((205, 224, 70, "p-dot"), (330, 224, 70, "p-dot"),
                             (118, 158, 48, "p-dot")):
        a = math.radians(ang)
        out.append(circle(cx + rx * math.cos(a), cy + ry * math.sin(a), 3.1, cls))
    # 中心核
    out.append(circle(cx, cy, 10, "p-line", extra=' fill="none"'))
    out.append(circle(cx, cy, 3.6, "p-dot-accent"))
    # 一段顺时针弧 + 箭头（外轨 18° → 58°）
    a1, a2 = math.radians(18), math.radians(58)
    p1 = (cx + 224 * math.cos(a1), cy + 70 * math.sin(a1))
    p2 = (cx + 224 * math.cos(a2), cy + 70 * math.sin(a2))
    out.append(f'<path class="p-line" d="M {f1(p1[0])} {f1(p1[1])} A 224 70 0 0 1 {f1(p2[0])} {f1(p2[1])}"/>')
    # 切线方向箭头
    out.append(arrow(p2[0], p2[1], -224 * math.sin(a2), 70 * math.cos(a2), size=8.5, half=3.8))
    return out


def art_spiral(rng: Random):
    """复利螺旋：阿基米德螺旋三圈 + 外圈虚线 + 三颗转完一圈的点。"""
    cx, cy, out = 200, 204, []
    turns, steps = 3.0, 260
    pts = []
    for i in range(steps + 1):
        th = 2 * math.pi * turns * i / steps
        r = 4 + 148 * (th / (2 * math.pi * turns)) ** 1.02
        pts.append((cx + r * math.cos(th), cy + r * math.sin(th)))
    d = "M " + " L ".join(f"{f1(x)} {f1(y)}" for x, y in pts)
    out.append(f'<circle class="p-hair" cx="{cx}" cy="{cy}" r="172"/>')
    out.append(f'<path class="p-line" d="{d}"/>')
    # 三颗圈末点 + 终点强调
    for t in (1.0, 2.0, 3.0):
        idx = round(steps * t / turns)
        x, y = pts[min(idx, steps)]
        out.append(circle(x, y, 3.0 if t < 3 else 4.6, "p-dot" if t < 3 else "p-dot-accent"))
    # 末端切线箭头
    (x1, y1), (x2, y2) = pts[-2], pts[-1]
    out.append(arrow(x2, y2, x2 - x1, y2 - y1, size=9, half=4.2))
    out.append(circle(cx, cy, 3.2, "p-dot-accent"))
    return out


def art_constellation(rng: Random):
    """知识星丛：12 个节点、几条细连线、一颗赭石节点带环。"""
    nodes = [
        (96, 88, 3.4), (150, 142, 2.2), (214, 96, 4.0), (262, 152, 2.6),
        (330, 110, 3.0), (352, 198, 2.2), (268, 232, 4.2), (180, 234, 2.8),
        (112, 196, 2.0), (210, 168, 3.2), (284, 116, 2.4), (304, 262, 1.8),
    ]
    edges = [(0, 1), (1, 2), (2, 3), (3, 4), (4, 5), (5, 6), (6, 7), (7, 8),
             (8, 9), (9, 1), (9, 3), (2, 10), (10, 4), (6, 3), (11, 6)]
    out = []
    for a, b in edges:
        (x1, y1, _), (x2, y2, _) = nodes[a], nodes[b]
        out.append(f'<line class="p-hair" x1="{f1(x1)}" y1="{f1(y1)}" x2="{f1(x2)}" y2="{f1(y2)}" opacity=".55"/>')
    for i, (x, y, r) in enumerate(nodes):
        cls = "p-dot-accent" if i == 5 else "p-dot"
        out.append(circle(x, y, r, cls))
    x, y, _ = nodes[5]
    out.append(f'<circle class="p-accent" cx="{x}" cy="{y}" r="9.5" opacity=".75"/>')
    return out


# ---------------------------------------------------------------- 示意
def art_strata(rng: Random):
    """层积：七道沉积层线 + 一条加粗的「这一层」+ 赭石分界 + 左缘刻度。"""
    ys = [30, 56, 80, 106, 132, 158, 184]
    amp = [2.4, 5.0, 3.4, 6.0, 4.0, 5.4, 2.4]
    out = [f'<line class="p-hair" x1="18" y1="18" x2="18" y2="196"/>']
    for i, (y, a) in enumerate(zip(ys, amp)):
        d = (f"M 30 {y} C 120 {f1(y - a)} 190 {f1(y + a)} 268 {y} "
             f"S 418 {f1(y - a * 0.8)} 500 {f1(y + 1)}")
        if i == 3:
            out.append(f'<path class="p-ribbon" d="{d}"/>')
        cls = "p-accent" if i == 5 else ("p-line-2" if i == 3 else "p-line")
        op = ' opacity=".9"' if i in (0, 6) else ""
        out.append(f'<path class="{cls}" d="{d}"{op}/>')
        out.append(f'<line class="p-hair" x1="12" y1="{y}" x2="22" y2="{y}"/>')
    out.append(circle(330, 80, 2.6, "p-dot-accent"))
    return out


def art_trajectory(rng: Random):
    """台阶轨迹：四级台阶 + 平台下的细刻度 + 起点基线 + 终点强调。"""
    pts = [(30, 168), (112, 168), (112, 140), (212, 140), (212, 106),
           (312, 106), (312, 72), (400, 72), (400, 44), (470, 44)]
    d = "M " + " L ".join(f"{x} {y}" for x, y in pts)
    out = [f'<line class="p-dash-line" x1="30" y1="168" x2="470" y2="168"/>',
           f'<path class="p-line-2" d="{d}"/>']
    for x, y in ((112, 140), (212, 106), (312, 72)):
        out.append(circle(x, y, 3.0, "p-dot"))
    # 终点：环 + 赭石点 + 落地刻度
    out.append(f'<circle class="p-accent" cx="400" cy="44" r="9" opacity=".8"/>')
    out.append(circle(400, 44, 4.4, "p-dot-accent"))
    for x in (112, 212, 312, 400):
        out.append(f'<line class="p-hair" x1="{x}" y1="168" x2="{x}" y2="178"/>')
    return out


def art_schema(rng: Random):
    """一次往返：左「人」右「机器」两张卡，上弧去、下弧回，中间留白。"""
    out = [
        '<rect class="p-hair" x="40" y="86" width="156" height="112" rx="12"/>',
        '<rect class="p-hair" x="244" y="86" width="156" height="112" rx="12"/>',
    ]
    for i, y in enumerate((118, 140, 162)):
        out.append(f'<line class="p-line" x1="62" y1="{y}" x2="{168 - i * 14}" y2="{y}" opacity=".85"/>')
    for r in range(3):
        for c in range(4):
            out.append(circle(268 + c * 30, 114 + r * 30, 2.3, "p-dot", 0.7))
    # 上弧：人 → 机器
    out.append('<path class="p-line" d="M 198 92 C 212 58 228 58 242 92"/>')
    out.append(arrow(242, 92, 14, 34, size=8.5, half=3.8))
    # 下弧：机器 → 人（虚线）
    out.append('<path class="p-dash" d="M 242 192 C 228 226 212 226 198 192"/>')
    out.append(arrow(198, 192, -14, -34, size=8.5, half=3.8, cls="p-dash"))
    out.append(circle(378, 106, 3.4, "p-dot-accent"))
    out.append('<circle class="p-accent" cx="378" cy="106" r="8.5" opacity=".7"/>')
    return out


# ---------------------------------------------------------------- 风格
def art_folio(rng: Random):
    """学习档案：两张错位的纸、页边线、七道横格、右下角印章、折角。"""
    out = ['<g transform="rotate(-1.3 240 110)">']
    # 后一张纸（错位）
    out.append('<rect class="p-hair" x="60" y="32" width="300" height="172" rx="2" opacity=".7"/>')
    # 前一张纸
    out.append('<rect class="p-line" x="44" y="22" width="300" height="176" rx="2"/>')
    # 折角
    out.append('<path class="p-line" d="M 316 22 L 344 22 L 344 50"/>')
    out.append('<path class="p-hair" d="M 316 22 L 344 50" opacity=".8"/>')
    # 页边线 + 段落刻度
    out.append('<line class="p-accent" x1="78" y1="44" x2="78" y2="182" opacity=".75"/>')
    for y in (72, 108, 144):
        out.append(f'<line class="p-hair" x1="72" y1="{y}" x2="82" y2="{y}"/>')
    # 横格
    widths = [236, 258, 196, 258, 222, 258, 132]
    for i, w in enumerate(widths):
        y = 54 + i * 21
        cls = "p-line" if i == 0 else "p-hair"
        out.append(f'<line class="{cls}" x1="96" y1="{y}" x2="{96 + w}" y2="{y}" opacity="{0.9 if i == 0 else 0.8}"/>')
    # 印章：方框 + 圆点
    out.append('<rect class="p-accent" x="288" y="142" width="30" height="30" rx="3" opacity=".8"/>')
    out.append(circle(303, 157, 3.6, "p-dot-accent", 0.85))
    out.append('</g>')
    return out


# ---------------------------------------------------------------- 情绪
def _blob(cx, cy, R, ph1, ph2, n=30):
    pts = []
    for i in range(n):
        a = 2 * math.pi * i / n
        r = R * (1 + 0.16 * math.sin(3 * a + ph1) + 0.08 * math.sin(5 * a + ph2))
        pts.append((cx + math.cos(a) * r, cy + math.sin(a) * r))
    mids = [((pts[i][0] + pts[(i + 1) % n][0]) / 2, (pts[i][1] + pts[(i + 1) % n][1]) / 2) for i in range(n)]
    d = f"M {f1(mids[-1][0])} {f1(mids[-1][1])}"
    for i in range(n):
        x, y = pts[i]
        mx, my = mids[i]
        d += f" Q {f1(x)} {f1(y)} {f1(mx)} {f1(my)}"
    return d + " Z"


def art_ink(rng: Random):
    """墨晕：三团墨色由淡到浓叠在一起 + 一条等高细线 + 纸上的飞白点。"""
    out = [
        f'<path class="p-wash" d="{_blob(196, 186, 102, 0.6, 2.1)}" opacity=".05"/>',
        f'<path class="p-wash" d="{_blob(238, 212, 68, 2.4, 0.9)}" opacity=".08"/>',
        f'<path class="p-wash" d="{_blob(162, 228, 44, 1.1, 3.3)}" opacity=".13"/>',
        '<path class="p-accent" d="M 96 252 C 152 224 242 266 318 234" opacity=".7"/>',
        '<path class="p-hair" d="M 112 142 C 176 122 250 160 312 142" opacity=".9"/>',
        '<path class="p-hair" d="M 138 214 C 176 200 214 224 244 214" opacity=".7"/>',
    ]
    for _ in range(18):
        x = rng.uniform(74, 330)
        y = rng.uniform(84, 320)
        out.append(circle(x, y, rng.uniform(0.6, 1.6), "p-dot", rng.uniform(0.16, 0.36)))
    out.append(circle(204, 190, 2.6, "p-dot-accent", 0.9))
    return out


def art_glow(rng: Random):
    """地平线：17 道刻线太阳压在地平线上，下面三层渐弱的倒影。"""
    out = [
        '<line class="p-hair" x1="40" y1="206" x2="400" y2="206"/>',
        '<line class="p-hair" x1="40" y1="206" x2="40" y2="212"/>',
        '<line class="p-hair" x1="400" y1="206" x2="400" y2="212"/>',
    ]
    for r in range(16, 113, 6):
        op = 0.42 * (1 - (r - 16) / 97) ** 1.5 + 0.04
        out.append(
            f'<path class="p-line" d="M {220 - r} 206 A {r} {r} 0 0 1 {220 + r} 206"'
            f' opacity="{op:.2f}"/>'
        )
    out.append('<line class="p-line" x1="40" y1="206" x2="400" y2="206"/>')
    for y, w, op in ((224, 96, 0.20), (242, 68, 0.13), (260, 40, 0.08)):
        out.append(f'<line class="p-hair" x1="{220 - w}" y1="{y}" x2="{220 + w}" y2="{y}" opacity="{op}"/>')
    out.append(circle(220, 206, 2.8, "p-dot-accent"))
    return out


ART = {
    "field": art_field, "orbit": art_orbit, "spiral": art_spiral,
    "constellation": art_constellation, "strata": art_strata,
    "trajectory": art_trajectory, "schema": art_schema, "folio": art_folio,
    "ink": art_ink, "glow": art_glow,
}


def render(name: str) -> str:
    meta = PLATES[name]
    w, h = meta["view"]
    # 固定种子：版画必须可逐字节复现（Python 的 hash() 每个进程都不同）
    body = ART[name](Random(zlib.crc32(name.encode("utf-8")) & 0xFFFF))
    head = (
        f'<svg class="plate-svg" viewBox="0 0 {w} {h}" '
        f'xmlns="http://www.w3.org/2000/svg" role="presentation" focusable="false">'
    )
    return head + "\n  " + "\n  ".join(body) + "\n</svg>\n"


# ---------------------------------------------------------------- 子命令
def cmd_list(args) -> int:
    print(f"{'id':14}{'类':6}{'名字':12}{'画幅':14}{'适合的空白'}")
    print("-" * 96)
    for pid, m in PLATES.items():
        w, h = m["view"]
        print(f"{pid:14}{m['cat']:6}{m['label']:12}"
              f"{f'{w}×{h} · {w / h:.1f}:1':14}{m['slot']:16}{m['signal']}")
    print(f"\n共 {len(PLATES)} 张版画："
          + " · ".join(f"{c} {sum(1 for m in PLATES.values() if m['cat'] == c)}" for c in CATS))
    print("用法见 capabilities/illustration/SKILL.md；一览页 python3 tools/plate.py gallery")
    return 0


def cmd_build(args) -> int:
    only = [s.strip() for s in (args.only or "").split(",") if s.strip()]
    names = only or list(PLATES)
    unknown = [n for n in names if n not in PLATES]
    if unknown:
        print(f"[plate] ✗ 不认识的版画：{', '.join(unknown)}", file=sys.stderr)
        print(f"  可选：{', '.join(PLATES)}", file=sys.stderr)
        return 2
    PLATE_DIR.mkdir(parents=True, exist_ok=True)
    total = 0
    for n in names:
        svg = render(n)
        (PLATE_DIR / f"{n}.svg").write_text(svg, encoding="utf-8")
        total += len(svg)
        print(f"  ✓ plates/{n}.svg  {len(svg) / 1024:.1f} KB")
    # manifest.json：build.mjs（内联与 aria-label）与 blank_scan.py（插槽建议）共用一份元数据
    manifest = {
        pid: dict(m, w=m["view"][0], h=m["view"][1],
                  aspect=round(m["view"][0] / m["view"][1], 3),
                  file=f"{pid}.svg")
        for pid, m in PLATES.items()
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"[plate] 清单 → {MANIFEST.relative_to(ROOT)}")
    print(f"[plate] {len(names)} 张 · {total / 1024:.1f} KB → {PLATE_DIR.relative_to(ROOT)}")
    return 0


def cmd_check(args) -> int:
    import re

    bad = 0
    files = sorted(PLATE_DIR.glob("*.svg"))
    if not MANIFEST.exists():
        print("[plate] ✗ 缺 manifest.json：先跑 python3 tools/plate.py build", file=sys.stderr)
        return 1
    if not files:
        print(f"[plate] ✗ {PLATE_DIR.relative_to(ROOT)} 里没有 SVG，先跑 python3 tools/plate.py build", file=sys.stderr)
        return 2
    for p in files:
        pid = p.stem
        issues = []
        svg = p.read_text(encoding="utf-8")
        if pid not in PLATES:
            issues.append("版画不在 PLATES 清单里（元数据缺失）")
        if "viewBox" not in svg:
            issues.append("缺 viewBox（页面里会按错误比例缩放）")
        if re.search(r"<text\b", svg):
            issues.append("含 <text>：版画不许带字，文字交给图注")
        if re.search(r"<image\b|<foreignObject\b|href=", svg):
            issues.append("引外部资源：换机器 / 导出会缺图")
        if re.search(r"<(filter|linearGradient|radialGradient|mask|clipPath)\b", svg):
            issues.append("用渐变 / 滤镜 / 遮罩：PPTX 导出不稳，版画只允许实色与透明度")
        if re.search(r"#(?:[0-9a-fA-F]{3,8})\b", svg):
            issues.append("写死十六进制颜色：换主题会漂移，请用 .p-* 类")
        if re.search(r"rgba?\(|hsla?\(", svg):
            issues.append("写死 rgb/hsl 颜色：请用 .p-* 类 + opacity")
        root = re.search(r"<svg\b[^>]*>", svg)
        if root and (re.search(r"\swidth=", root.group(0)) or re.search(r"\sheight=", root.group(0))):
            issues.append("SVG 根上写死 width/height：页面里会压过宽度约束")
        for cls in re.findall(r'class="([^"]+)"', svg):
            for c in cls.split():
                if c != "plate-svg" and not c.startswith("p-"):
                    issues.append(f"未知 class「{c}」（只允许 .p-* 色类）")
        if issues:
            bad += 1
            print(f"  ✗ {pid}")
            for i in dict.fromkeys(issues):
                print(f"      · {i}")
        else:
            print(f"  ✓ {pid:14}{PLATES[pid]['cat']} · {PLATES[pid]['label']}")
    print(f"\n[plate] {len(files) - bad}/{len(files)} 张通过")
    return 1 if bad else 0


def _gallery_html() -> str:
    cards = []
    for pid, m in PLATES.items():
        w, h = m["view"]
        svg = render(pid).strip()
        cards.append(f"""      <article class="card" id="{pid}">
        <header><span class="cat cat--{m['cat']}">{m['cat']}</span>
          <span class="pid mono">{pid}</span></header>
        <h2>{m['label']}</h2>
        <div class="art">{svg}</div>
        <p class="use">{m['use']}</p>
        <dl><dt>看这里</dt><dd>{m['see']}</dd><dt>画幅</dt><dd>{w}×{h} · {w / h:.1f}:1 · {m['slot']}</dd>
        <dt>适用</dt><dd>{m['signal']}</dd></dl>
      </article>""")
    dark = "".join(
        f'<div class="dart">{render(pid).strip()}</div>'
        for pid in ("glow", "spiral", "constellation")
    )
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>插图版画库 · DeckStage</title>
<style>
  :root {{
    --paper:#F7F3EA; --paper-2:#FFFDF7; --ink:#14201B; --ink-2:#3D4E47; --ink-3:#525F58;
    --line:#DCD2BF; --green:#1E5B47; --green-2:#2E7D62; --green-3:#5E9A82;
    --green-tint:#E4EDE5; --green-wash:#EEF3EC; --terra:#B4522B; --gold:#A9863C;
    --font-serif:"Songti SC","Noto Serif SC","Source Han Serif SC",STSong,serif;
    --font-sans:"PingFang SC","Hiragino Sans GB","Microsoft YaHei","Noto Sans CJK SC",sans-serif;
    --font-mono:"SF Mono",ui-monospace,Menlo,Consolas,monospace;
    /* 版画色类：与 src/css/base.css 的 .plate 保持一致 */
    --plate-ink:var(--green); --plate-accent:var(--terra);
    --plate-line:var(--line); --plate-fill:var(--green-tint); --plate-soft:var(--green-wash);
  }}
  * {{ box-sizing:border-box; }}
  body {{
    margin:0; padding:72px 56px 96px; background:var(--paper); color:var(--ink);
    font-family:var(--font-sans);
    background-image:radial-gradient(circle at 1px 1px, rgba(20,32,27,.045) 1px, transparent 0);
    background-size:26px 26px;
  }}
  .wrap {{ max-width:1280px; width:100%; margin:0 auto; }}
  .kicker {{ font:600 11.5px/1 var(--font-mono); letter-spacing:.2em; color:var(--green); margin:0 0 18px; }}
  h1 {{ font-family:var(--font-serif); font-weight:500; font-size:52px; line-height:1.16; margin:0 0 16px; letter-spacing:.01em; }}
  .lead {{ font-size:19px; line-height:1.8; color:var(--ink-2); max-width:62ch; margin:0 0 14px; }}
  .hint {{ font:13.5px/1.7 var(--font-mono); color:var(--ink-3); }}
  .rule {{ height:1px; background:var(--line); margin:44px 0 36px; }}
  .grid {{ display:grid; grid-template-columns:repeat(2, minmax(0,1fr)); gap:28px; }}
  .card {{ display:flex; flex-direction:column; background:var(--paper-2); border:1px solid rgba(20,32,27,.09); border-radius:14px;
          padding:26px 28px 24px; box-shadow:0 18px 40px -32px rgba(20,32,27,.5); }}
  .card header {{ display:flex; align-items:center; justify-content:space-between; margin-bottom:6px; }}
  .cat {{ font:600 11.5px/1 var(--font-mono); letter-spacing:.14em; color:var(--green);
         background:var(--green-wash); border:1px solid rgba(30,91,71,.16); border-radius:99px; padding:5px 10px; }}
  .cat--示意 {{ color:var(--terra); background:#F8EEE7; border-color:rgba(180,82,43,.18); }}
  .cat--风格 {{ color:var(--gold); background:#F6EFDF; border-color:rgba(169,134,60,.2); }}
  .cat--情绪 {{ color:#7A4B6B; background:#F3EAF0; border-color:rgba(122,75,107,.16); }}
  .pid {{ font-size:11.5px; letter-spacing:.12em; color:var(--ink-3); }}
  .card h2 {{ font-family:var(--font-serif); font-weight:500; font-size:26px; margin:8px 0 16px; }}
  .art svg {{ display:block; width:100%; height:auto; }}
  .use {{ font-size:15.5px; line-height:1.75; color:var(--ink-2); margin:18px 0 12px; }}
  dl {{ display:grid; grid-template-columns:auto 1fr; gap:6px 14px; margin:auto 0 0; padding-top:16px; font-size:13px; line-height:1.6; color:var(--ink-3); }}
  dt {{ font:11.5px/1.5 var(--font-mono); letter-spacing:.1em; color:var(--green); }}
  dd {{ margin:0; }}
  .dark {{ background:#101A16; border-radius:14px; padding:30px 32px; margin-top:34px;
          display:grid; grid-template-columns:repeat(3,1fr); gap:30px;
          --plate-ink:#7FB3A0; --plate-accent:#D0703F; --plate-line:#2C3B33; --plate-fill:rgba(94,154,130,.2); }}
  .dark .dart svg {{ display:block; width:100%; height:auto; }}
  .dark p {{ grid-column:1/-1; color:#A8A29E; font-size:13.5px; line-height:1.7; margin:6px 0 0; }}
  h3 {{ font:600 11.5px/1 var(--font-mono); letter-spacing:.2em; color:var(--green); margin:46px 0 16px; }}
  .p-line {{ fill:none; stroke:var(--plate-ink); stroke-width:1.15; stroke-linecap:round; }}
  .p-line-2 {{ fill:none; stroke:var(--plate-ink); stroke-width:1.7; stroke-linecap:round; }}
  .p-hair {{ fill:none; stroke:var(--plate-line); stroke-width:1; }}
  .p-accent {{ fill:none; stroke:var(--plate-accent); stroke-width:1.15; stroke-linecap:round; }}
  .p-dot {{ fill:var(--plate-ink); }}
  .p-dot-accent {{ fill:var(--plate-accent); }}
  .p-fill {{ fill:var(--plate-fill); }}
  .p-ribbon {{ fill:none; stroke:var(--plate-fill); stroke-width:13; }}
  .p-dash {{ fill:none; stroke:var(--plate-ink); stroke-width:1.1; stroke-dasharray:1 6; stroke-linecap:round; }}
  .p-dash-line {{ fill:none; stroke:var(--plate-line); stroke-width:1; stroke-dasharray:2 5; }}
  @media (max-width:980px) {{ .grid {{ grid-template-columns:1fr; }} .dark {{ grid-template-columns:1fr; }} }}
</style>
</head>
<body><div class="wrap">
  <p class="kicker">DECKSTAGE · ILLUSTRATION PLATES</p>
  <h1>空白处的插图，不是装饰</h1>
  <p class="lead">每张版画替页面说一句话。四种用途：<b>概念</b>（这页的抽象结构长什么样）、
    <b>示意</b>（机制怎么动）、<b>风格</b>（这份材料定调成什么）、<b>情绪</b>（讲到这里该有的呼吸）。
    点阵、层线、台阶、纸页、墨、地平线——都是几何，没有任何一张依赖图片素材。</p>
  <p class="hint">python3 tools/plate.py list · build · gallery · check ｜ 页面里写
    &lt;figure class="plate" data-plate="field"&gt; + &lt;div class="plate-art"&gt;&lt;/div&gt; + 图注</p>
  <div class="rule"></div>
  <h3>全部版画 · {len(PLATES)} 张</h3>
  <div class="grid">
{chr(10).join(cards)}
  </div>
  <h3>深色页的样子</h3>
  <div class="dark">{dark}<p>深色页只换版画变量（--plate-ink / --plate-line / --plate-fill），图形本身不动。</p></div>
</div></body>
</html>
"""


def cmd_gallery(args) -> int:
    out = Path(args.out) if args.out else GALLERY
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(_gallery_html(), encoding="utf-8")
    print(f"[plate] 一览页 → {out.relative_to(ROOT)}  ({len(PLATES)} 张)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="插图版画库（确定性 SVG）")
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("list", help="列出全部版画")
    b = sub.add_parser("build", help="生成 SVG 到 capabilities/illustration/plates/")
    b.add_argument("--only", default="", help="只生成指定版画，逗号分隔")
    g = sub.add_parser("gallery", help="生成一览页")
    g.add_argument("--out", default="", help="输出路径（默认 capabilities/illustration/gallery.html）")
    sub.add_parser("check", help="体检版画约定")
    args = ap.parse_args()
    if not args.cmd:
        ap.print_help()
        return 0
    return {"list": cmd_list, "build": cmd_build, "gallery": cmd_gallery, "check": cmd_check}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
