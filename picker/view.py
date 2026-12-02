# -*- coding: utf-8 -*-
"""picker/view.py — 피커 화면 계산(순수 Python, Blender·Qt 없이 시험 가능).

Maya판 ui/canvas.py · ui/item.py의 값과 규칙을 그대로:
  확대 0.2~6배, 휠 한 칸 1.15배, 전체 보기 여백 24 · 최대 2배, 자동 맞춤(휠·이동하면 꺼짐, F/Home이면 켜짐),
  색 완화(휘도 0.6 초과만 채도 ×0.85·명도 ×0.88), 글자색(휘도 0.45 초과면 검정).
좌표: 장면은 Maya판과 같음(x 오른쪽, y 아래로 증가). 화면은 Blender 영역 픽셀(x 오른쪽, y 위로 증가, 원점 왼쪽 아래).
"""
from __future__ import absolute_import

import colorsys
import math

MIN_SCALE, MAX_SCALE, FRAME_MAX_SCALE = 0.2, 6.0, 2.0
WHEEL_STEP = 1.15
FRAME_PAD = 24.0
BG = "#2B2B2B"
SOFTEN_LUMINANCE, SOFTEN_SATURATION, SOFTEN_VALUE = 0.6, 0.85, 0.88
DARK_TEXT_LUMINANCE = 0.45
LABEL_POINT_SIZE = 7.5
CORNER = 3.0
# 탭 줄(Maya TAB_STYLE): 바탕 #2B2B2B, 탭 #3A3A3A/글자 #BDBDBD, 선택 #5A5A5A/#FFFFFF, 사이 1, 최소 높이 16, 좌우 여백 10
TAB_BG, TAB, TAB_TEXT, TAB_SEL, TAB_SEL_TEXT, TAB_HOVER = "#2B2B2B", "#3A3A3A", "#BDBDBD", "#5A5A5A", "#FFFFFF", "#444444"
TAB_H, TAB_PAD_X, TAB_GAP, TAB_MIN_W = 22.0, 10.0, 1.0, 40.0


# ── 색 ────────────────────────────────────────────────────────────────
def hex_rgb(h, default=(0.5, 0.5, 0.5)):
    try:
        h = h.lstrip("#")
        return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except (AttributeError, ValueError, IndexError):
        return default


def luminance(rgb):
    """상대 휘도(0~1) — Maya판 ui/item.luminance와 같은 식."""
    def lin(c):
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def soften(rgb):
    if luminance(rgb) <= SOFTEN_LUMINANCE:
        return tuple(rgb)
    h, s, v = colorsys.rgb_to_hsv(*rgb)
    return colorsys.hsv_to_rgb(h, s * SOFTEN_SATURATION, v * SOFTEN_VALUE)


def lighter(rgb, factor):
    """Qt QColor.lighter(factor) 근사 — 명도에 factor/100을 곱함(넘치면 채도를 줄여 밝게)."""
    h, s, v = colorsys.rgb_to_hsv(*rgb)
    v2 = v * factor / 100.0
    if v2 > 1.0:
        s = max(0.0, s - (v2 - 1.0))
        v2 = 1.0
    return colorsys.hsv_to_rgb(h, s, v2)


def darker(rgb, factor):
    h, s, v = colorsys.rgb_to_hsv(*rgb)
    return colorsys.hsv_to_rgb(h, s, v * 100.0 / factor)


def text_rgb(fill):
    return hex_rgb("#111111") if luminance(fill) > DARK_TEXT_LUMINANCE else hex_rgb("#F2F2F2")


# ── 보기 ──────────────────────────────────────────────────────────────
class View(object):
    """장면 중심(cx, cy)과 배율 z. 캔버스 크기(w, h, 픽셀)는 그릴 때마다 넘긴다."""

    def __init__(self):
        self.cx, self.cy, self.z = 0.0, 300.0, 1.0
        self.auto_fit = True

    def to_screen(self, sx, sy, w, h):
        return w * 0.5 + (sx - self.cx) * self.z, h * 0.5 - (sy - self.cy) * self.z

    def to_scene(self, px, py, w, h):
        return self.cx + (px - w * 0.5) / self.z, self.cy - (py - h * 0.5) / self.z

    def fit(self, rect, w, h):
        """전체 보기(Maya frame_all) — rect = (x, y, 너비, 높이) 장면 단위. 자동 맞춤을 다시 켠다."""
        self.auto_fit = True
        if rect is None or w <= 1 or h <= 1:
            return
        x, y, rw, rh = rect
        x, y, rw, rh = x - FRAME_PAD, y - FRAME_PAD, rw + 2 * FRAME_PAD, rh + 2 * FRAME_PAD
        if rw <= 0 or rh <= 0:
            return
        z = min(w / rw, h / rh)
        z = min(z, FRAME_MAX_SCALE)
        self.z = max(MIN_SCALE, min(MAX_SCALE, z))
        self.cx, self.cy = x + rw * 0.5, y + rh * 0.5

    def zoom_at(self, steps, px, py, w, h):
        """휠 — 마우스 아래 장면 점을 고정한 채 1.15^steps 배. 자동 맞춤은 꺼짐."""
        sx, sy = self.to_scene(px, py, w, h)
        self.z = max(MIN_SCALE, min(MAX_SCALE, self.z * (WHEEL_STEP ** steps)))
        self.cx = sx - (px - w * 0.5) / self.z
        self.cy = sy + (py - h * 0.5) / self.z
        self.auto_fit = False

    def pan(self, dx, dy):
        """가운데 버튼 끌기 — 픽셀 이동량. 자동 맞춤은 꺼짐."""
        self.cx -= dx / self.z
        self.cy += dy / self.z
        self.auto_fit = False


# ── 버튼·배경 범위 ────────────────────────────────────────────────────
def _union(a, b):
    if a is None:
        return b
    if b is None:
        return a
    x0, y0 = min(a[0], b[0]), min(a[1], b[1])
    x1, y1 = max(a[0] + a[2], b[0] + b[2]), max(a[1] + a[3], b[1] + b[3])
    return (x0, y0, x1 - x0, y1 - y0)


def shape_rect(sh):
    """배경 도형 하나의 범위(Maya PickerBackgroundItem._shape_rect)."""
    try:
        kind = sh.get("type")
        if kind == "circle":
            (x, y), r = sh["c"], float(sh["r"])
            return (x - r, y - r, r * 2, r * 2)
        if kind == "line":
            (x1, y1), (x2, y2), wd = sh["p1"], sh["p2"], float(sh.get("width", 1)) / 2.0
            return (min(x1, x2) - wd, min(y1, y2) - wd, abs(x2 - x1) + 2 * wd, abs(y2 - y1) + 2 * wd)
        if kind in ("rect", "svg", "image"):
            x, y, w, h = sh["rect"]
            return (float(x), float(y), float(w), float(h))
    except (KeyError, TypeError, ValueError):
        return None
    return None


def page_rect(page, visible=None):
    """전체 보기에 쓸 범위 — 보이는 버튼 + 배경(Maya frame_all과 같음). 버튼이 없으면 None."""
    rect = None
    items = [i for i in page.items if visible is None or visible(i)]
    if not items:
        return None
    for it in items:
        rect = _union(rect, (it.pos[0], it.pos[1], it.size[0], it.size[1]))
    for sh in page.background:
        rect = _union(rect, shape_rect(sh))
    return rect


def item_at(page, sx, sy, visible=None):
    """장면 점 아래 버튼(위에 그린 것 우선). 원은 타원 안쪽만."""
    for it in reversed(page.items):
        if visible is not None and not visible(it):
            continue
        x, y = it.pos
        w, h = it.size
        if not (x <= sx <= x + w and y <= sy <= y + h):
            continue
        if it.shape == "circle":
            rx, ry = w * 0.5, h * 0.5
            if rx <= 0 or ry <= 0 or ((sx - x - rx) / rx) ** 2 + ((sy - y - ry) / ry) ** 2 > 1.0:
                continue
        return it
    return None


# ── 탭 줄 ─────────────────────────────────────────────────────────────
TAB_CLOSE_W = 14.0            # 피커 탭의 ✕ 자리(Maya판: 모든 탭 ✕로 닫기)


def tab_rects(labels, text_w, x0=0.0, scale=1.0, close=False):
    """[(x, 너비)] — 글자 폭 + 좌우 여백(+ ✕ 자리), 최소 폭, 사이 1(Maya TAB_STYLE)."""
    out, x = [], x0
    for lab in labels:
        w = max(TAB_MIN_W * scale, text_w(lab) + 2 * TAB_PAD_X * scale + (TAB_CLOSE_W * scale if close else 0.0))
        out.append((x, w))
        x += w + TAB_GAP * scale
    return out


def tab_at(rects, px):
    for i, (x, w) in enumerate(rects):
        if x <= px <= x + w:
            return i
    return None


def circle_points(cx, cy, rx, ry, seg=32):
    return [(cx + rx * math.cos(2 * math.pi * k / seg), cy + ry * math.sin(2 * math.pi * k / seg)) for k in range(seg)]


def rounded_rect_points(x, y, w, h, r, seg=4):
    """둥근 사각 외곽 점(화면 좌표, y 위로). r은 픽셀."""
    r = max(0.0, min(r, w * 0.5, h * 0.5))
    if r < 0.5:
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    pts = []
    for cx, cy, a0 in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0), (x + r, y + h - r, 90), (x + r, y + r, 180)):
        for k in range(seg + 1):
            a = math.radians(a0 + 90.0 * k / seg)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


# ── SVG 배경(벡터) ────────────────────────────────────────────────────
import re as _re

_SVG_TOK = _re.compile(r"[MmCcLlZzHhVv]|-?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _cubic(p0, p1, p2, p3, n):
    out = []
    for k in range(1, n + 1):
        t = k / float(n)
        a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t ** 3
        out.append((a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0], a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1]))
    return out


def svg_path_polys(d, seg=10):
    """SVG 경로 d → [닫힌 다각형 점 목록]. M·L·H·V·C·Z(대소문자) 지원 — 기본 배경 그림이 쓰는 범위."""
    toks = _SVG_TOK.findall(d)
    polys, cur, pos, start, cmd, i = [], [], (0.0, 0.0), (0.0, 0.0), None, 0

    def num():
        nonlocal i
        v = float(toks[i])
        i += 1
        return v
    while i < len(toks):
        if toks[i].isalpha():
            cmd = toks[i]
            i += 1
            if cmd in "Zz":
                if len(cur) >= 3:
                    polys.append(cur)
                cur, pos = [], start
                continue
        if cmd is None:
            i += 1
            continue
        rel = cmd.islower()
        ox, oy = (pos if rel else (0.0, 0.0))
        c = cmd.upper()
        if c == "M":
            if len(cur) >= 3:
                polys.append(cur)
            pos = (ox + num(), oy + num())
            start, cur = pos, [pos]
            cmd = "l" if rel else "L"                     # M 뒤에 이어지는 좌표는 L
        elif c == "L":
            pos = (ox + num(), oy + num())
            cur.append(pos)
        elif c == "H":
            pos = ((pos[0] if rel else 0.0) + num(), pos[1])
            cur.append(pos)
        elif c == "V":
            pos = (pos[0], (pos[1] if rel else 0.0) + num())
            cur.append(pos)
        elif c == "C":
            p1 = (ox + num(), oy + num())
            p2 = (ox + num(), oy + num())
            p3 = (ox + num(), oy + num())
            cur.extend(_cubic(pos, p1, p2, p3, seg))
            pos = p3
        else:
            i += 1
    if len(cur) >= 3:
        polys.append(cur)
    return polys


def svg_shapes(text):
    """SVG 글 → (viewBox(x, y, w, h), [(채움색 hex, [다각형])]). 읽지 못하면 (None, [])."""
    m = _re.search(r'viewBox="([-\d.\s,]+)"', text)
    if not m:
        return None, []
    vb = tuple(float(v) for v in _re.split(r"[\s,]+", m.group(1).strip())[:4])
    out = []
    for p in _re.findall(r"<path\b[^>]*>", text):
        dm = _re.search(r'\bd="([^"]*)"', p)
        if not dm:
            continue
        fm = _re.search(r'\bfill="(#[0-9a-fA-F]{6})"', p)
        out.append((fm.group(1) if fm else "#A0A0A0", svg_path_polys(dm.group(1))))
    return vb, out


def mix(a, b, t):
    """a 위에 b를 불투명도 t로 — 미리 섞은 색(가장자리 선과 겹쳐도 진해지지 않게)."""
    return tuple(a[k] * (1 - t) + b[k] * t for k in range(3))


def fit_label_width(label, text_w, script=False, label_pad=12.0, min_w=24.0, mark_w=8.0):
    """Maya fit_to_label — 글자 폭 + 여백(스크립트 ▶ 자리), 최소 24. text_w는 배율 1의 글자 폭."""
    return max(min_w, round(text_w + label_pad + (mark_w if script else 0.0), 1))


def fill_trapezoids(polys):
    """다각형들을 SVG nonzero 채우기 규칙으로 사다리꼴 [(x0a, x1a, ya, x0b, x1b, yb)] 목록으로(겹치는 윤곽도 정확).
    꼭짓점 높이마다 가로 띠로 자르면 띠 안의 변은 모두 직선이라, 띠 가운데에서 감김 수로 구간을 정하고
    그 구간 끝 변의 띠 위·아래 x로 사다리꼴을 만든다."""
    edges = []
    for poly in polys:
        n = len(poly)
        for k in range(n):
            (x1, y1), (x2, y2) = poly[k], poly[(k + 1) % n]
            if y1 != y2:
                edges.append((x1, y1, x2, y2, 1 if y2 > y1 else -1))
    ys = sorted({y for poly in polys for _x, y in poly})
    out = []

    def x_at(e, y):
        x1, y1, x2, y2, _d = e
        return x1 + (x2 - x1) * (y - y1) / (y2 - y1)
    for a, b in zip(ys, ys[1:]):
        if b - a < 1e-9:
            continue
        m = (a + b) * 0.5
        hits = sorted(((x_at(e, m), e) for e in edges if min(e[1], e[3]) < m < max(e[1], e[3])),
                      key=lambda t: t[0])
        wind, left = 0, None
        for _x, e in hits:
            before = wind
            wind += e[4]
            if before == 0 and wind != 0:
                left = e
            elif before != 0 and wind == 0 and left is not None:
                out.append((x_at(left, a), x_at(e, a), a, x_at(left, b), x_at(e, b), b))
                left = None
    return out


def trapezoid_area(traps):
    return sum(((x1a - x0a) + (x1b - x0b)) * 0.5 * (yb - ya) for x0a, x1a, ya, x0b, x1b, yb in traps)


def image_size(raw):
    """PNG·JPG 바이트 → (너비, 높이). 읽지 못하면 None(이미지가 아님) — Blender엔 Qt QImage가 없어 머리만 읽음."""
    import struct
    if raw[:8] == b"\x89PNG\r\n\x1a\n" and len(raw) >= 24:
        w, h = struct.unpack(">II", raw[16:24])
        return (w, h) if w and h else None
    if raw[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(raw):
            if raw[i] != 0xFF:
                i += 1
                continue
            marker = raw[i + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                i += 2
                continue
            seg = struct.unpack(">H", raw[i + 2:i + 4])[0]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                h, w = struct.unpack(">HH", raw[i + 5:i + 9])
                return (w, h) if w and h else None
            i += 2 + seg
    return None


def repack_rows(items, before, gap=4.0, tol=0.6):
    """글자 폭을 다시 맞춘 뒤, 원래 사이 gap으로 붙어 있던 같은 줄 버튼들을 줄의 왼쪽 끝부터 다시 붙여 놓는다.
    템플릿 _flow는 Maya 글꼴 기준 어림 폭으로 흘려 놓고, 화면은 가운데를 고정해 넓혀서 겹치기 때문
    (Body 페이지 팔다리 줄은 몸 쪽 기준이라 부르는 쪽에서 뺌). before = {id: (원래 x, 원래 폭)}"""
    rows = {}
    for it in items:
        if it.shape == "circle" or it.id not in before:
            continue
        rows.setdefault((round(it.pos[1], 2), round(it.size[1], 2)), []).append(it)
    for row in rows.values():
        row.sort(key=lambda i: before[i.id][0])
        run = [row[0]]
        for prev, cur in zip(row, row[1:]):
            px, pw = before[prev.id]
            if abs(before[cur.id][0] - (px + pw) - gap) <= tol:     # 원래 붙어 있던 이웃
                run.append(cur)
            else:
                _pack(run, before, gap)
                run = [cur]
        _pack(run, before, gap)


def _pack(run, before, gap):
    if len(run) < 2:
        return
    x = before[run[0].id][0]                                         # 줄의 원래 왼쪽 끝
    for it in run:
        it.pos = (x, it.pos[1])
        x += it.size[0] + gap
