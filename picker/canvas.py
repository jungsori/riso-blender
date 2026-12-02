# -*- coding: utf-8 -*-
"""picker/canvas.py — 피커 영역(이미지 에디터 영역 하나를 피커 전용으로): gpu·blf 그리기 + 모달 입력.

P1: 배경·버튼(사각·원·글자) 그리기, 피커 탭·페이지 탭, 휠 확대 · 가운데 버튼 이동 · 자동 전체 보기 · F/Home.
그리기 규칙은 Maya판 ui/item.py · ui/canvas.py(값은 view.py). 계산은 view.py(순수), 여기는 Blender 쪽만.
핸들러·모달 안의 예외는 삼키지 않고 콘솔에 남긴다(Maya판 교훈: 조용히 삼키면 원인을 못 찾음).
"""
import os
import traceback

import blf
import bpy
import gpu
from bpy.app.handlers import persistent
from gpu_extras.batch import batch_for_shader

from . import bridge, resources, session
from .core import selection_rules as SR
from . import view as V
from ..common.i18n import tr
from .i18n import tr as ptr_

_HANDLE = [None]
_TEX = {}                     # 배경 그림 경로 → (bpy 이미지 이름)
_SVG = {}                     # SVG 리소스 이름 → (viewBox, [(rgb, [다각형 점], [삼각형 인덱스])]) — 한 번만 계산
_SHADERS = {}


def _shader(name):
    sh = _SHADERS.get(name)
    if sh is None:
        sh = _SHADERS[name] = gpu.shader.from_builtin(name)
    return sh


def _ui_scale():
    try:
        return bpy.context.preferences.system.ui_scale
    except AttributeError:
        return 1.0


# ── 그리기 도구 ───────────────────────────────────────────────────────
def _fill(points, rgb, alpha=1.0):
    if len(points) < 3:
        return
    gpu.state.blend_set('ALPHA')                 # 글자(blf)를 그린 뒤 섞기가 꺼져 있을 수 있음 — 매번 다시 켬
    sh = _shader('UNIFORM_COLOR')
    tris = [(0, i, i + 1) for i in range(1, len(points) - 1)]
    batch = batch_for_shader(sh, 'TRIS', {"pos": points}, indices=tris)
    sh.uniform_float("color", (rgb[0], rgb[1], rgb[2], alpha))
    batch.draw(sh)


def _outline(points, rgb, width=1.0, alpha=1.0, closed=True):
    if len(points) < 2:
        return
    gpu.state.blend_set('ALPHA')
    sh = _shader('POLYLINE_UNIFORM_COLOR')
    pts = list(points) + ([points[0]] if closed else [])
    batch = batch_for_shader(sh, 'LINE_STRIP', {"pos": pts})
    vp = gpu.state.viewport_get()
    sh.uniform_float("viewportSize", (vp[2], vp[3]))
    sh.uniform_float("lineWidth", width)
    sh.uniform_float("color", (rgb[0], rgb[1], rgb[2], alpha))
    batch.draw(sh)


def _rect(x, y, w, h):
    return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]


def _text(s, x, y, size, rgb, center=True, max_w=None):
    """글자 — center면 (x, y)를 가운데로. max_w를 넘으면 뒤를 …로 줄임(Maya elidedText)."""
    fid = 0
    blf.size(fid, size)
    if max_w is not None and blf.dimensions(fid, s)[0] > max_w:
        while s and blf.dimensions(fid, s + "…")[0] > max_w:
            s = s[:-1]
        s = (s + "…") if s else ""
    w, h = blf.dimensions(fid, s or "M")
    hh = blf.dimensions(fid, "M")[1]
    blf.position(fid, x - w * 0.5 if center else x, y - hh * 0.5 if center else y, 0)
    blf.color(fid, rgb[0], rgb[1], rgb[2], 1.0)
    blf.draw(fid, s)


def _text_w(s, size):
    blf.size(0, size)
    return blf.dimensions(0, s)[0]


def _image_for(path):
    """배경 PNG → GPU 텍스처. bpy 이미지는 사용자 0이라 파일에 저장되지 않는다."""
    name = _TEX.get(path)
    img = bpy.data.images.get(name) if name else None
    if img is None:
        try:
            img = bpy.data.images.load(path, check_existing=True)
        except RuntimeError:
            return None
        _TEX[path] = img.name
        _raw_colorspace(img)
    try:
        return gpu.texture.from_image(img)
    except Exception:  # noqa: BLE001
        return None


def _raw_colorspace(img):
    """파일 색 그대로 — sRGB로 읽으면 GPU 텍스처가 선형 값이 되고, 피커는 그 값을 화면에 그대로 칠해서
    중간 밝기가 어둡게 나옴(되돌리는 단계가 없음). 변환 없이(Non-Color) 읽어 파일 색 그대로 그린다."""
    for name in ("Non-Color", "Raw", "Generic Data"):
        try:
            img.colorspace_settings.name = name
            return
        except TypeError:
            continue


def _draw_image(path, rect_px, opacity):
    tex = _image_for(path)
    if tex is None:
        return False
    gpu.state.blend_set('ALPHA')
    x, y, w, h = rect_px
    sh = _shader('IMAGE_COLOR')
    batch = batch_for_shader(sh, 'TRI_FAN', {"pos": _rect(x, y, w, h),
                                            "texCoord": [(0, 0), (1, 0), (1, 1), (0, 1)]})
    sh.uniform_sampler("image", tex)
    sh.uniform_float("color", (1.0, 1.0, 1.0, opacity))
    batch.draw(sh)
    return True


# ── 레이아웃(영역 안 위치) ─────────────────────────────────────────────
def layout(region):
    """→ dict: 영역 크기, 탭 줄 두 개(+ 알림 띠)의 아래쪽 y, 캔버스 높이(픽셀)."""
    from .ui import banner_text
    s = _ui_scale()
    th = V.TAB_H * s
    W, H = region.width, region.height
    text, can = banner_text(session.active_tab())
    bh = th if text else 0.0
    return dict(W=W, H=H, s=s, th=th, char_y=H - th, page_y=H - 2 * th - 1, banner_y=H - 2 * th - 1 - bh,
                bh=bh, banner=text, can_rebuild=can, ch=max(1.0, H - 2 * th - 1 - bh))


def _rebuild_rect(L):
    """알림 띠의 '다시 만들기' 자리(x, 너비) — 오른쪽 끝."""
    from .i18n import tr as ptr
    w = _text_w(ptr("banner_rebuild"), 11.0 * L["s"]) + 2 * V.TAB_PAD_X * L["s"]
    return L["W"] - w - 4 * L["s"], w


def _tab_label_size(s):
    return 11.0 * s


def char_rects(L):
    size = _tab_label_size(L["s"])
    return V.tab_rects([t.title() for t in session.TABS], lambda t: _text_w(t, size), 0.0, L["s"], close=True)


def page_rects(L, tab):
    from .settings import visible_pages
    size = _tab_label_size(L["s"])
    return V.tab_rects([tab.doc.pages[i].name for i in visible_pages(tab)], lambda t: _text_w(t, size), 0.0, L["s"])


# ── 그리기 ────────────────────────────────────────────────────────────
def _draw_tabs(L, labels, rects, sel, y, close=False):
    size = _tab_label_size(L["s"])
    cw = V.TAB_CLOSE_W * L["s"] if close else 0.0
    _fill(_rect(0, y, L["W"], L["th"]), V.hex_rgb(V.TAB_BG))
    for i, ((x, w), lab) in enumerate(zip(rects, labels)):
        on = i == sel
        col = V.hex_rgb(V.TAB_SEL_TEXT if on else V.TAB_TEXT)
        _fill(_rect(x, y, w, L["th"]), V.hex_rgb(V.TAB_SEL if on else V.TAB))
        _text(lab, x + (w - cw) * 0.5, y + L["th"] * 0.5, size, col)
        if close:                                                  # ✕(Maya판: 모든 탭 ✕로 닫기)
            _text("×", x + w - cw * 0.6, y + L["th"] * 0.5, size, col)


def _svg_cached(resource):
    """기본 배경 SVG → (viewBox, [(rgb, [윤곽], [사다리꼴])]) — nonzero 채우기(겹치는 윤곽도 정확), 한 번만 계산."""
    hit = _SVG.get(resource)
    if hit is not None:
        return hit
    path = resources.path(resource)
    out = (None, [])
    if path:
        try:
            vb, shapes = V.svg_shapes(open(path, encoding="utf-8").read())
            out = (vb, [(V.hex_rgb(col), polys, V.fill_trapezoids(polys)) for col, polys in shapes])
        except (OSError, ValueError):
            traceback.print_exc()
    _SVG[resource] = out
    return out


def _draw_svg(sh, tab, L):
    """기본 배경 그림을 벡터로 — 채움 + 가장자리를 매끄러운 선으로 한 번 더(확대해도 깨지지 않음).
    불투명도는 바탕색과 미리 섞은 색으로 칠해, 가장자리 선이 겹쳐도 진해지지 않는다."""
    vb, parts = _svg_cached(sh.get("resource", ""))
    r = V.shape_rect(sh)
    if vb is None or not parts or r is None or vb[2] <= 0 or vb[3] <= 0:
        return False
    v, W, ch = tab.view, L["W"], L["ch"]
    kx, ky = r[2] / vb[2], r[3] / vb[3]
    op = float(sh.get("opacity", 1.0))

    def scr(pt):
        return v.to_screen(r[0] + (pt[0] - vb[0]) * kx, r[1] + (pt[1] - vb[1]) * ky, W, ch)
    bg = V.hex_rgb(V.BG)
    for rgb, polys, traps in parts:
        col = V.mix(bg, rgb, op)
        pts, idx = [], []
        for x0a, x1a, ya, x0b, x1b, yb in traps:
            n = len(pts)
            pts += [scr((x0a, ya)), scr((x1a, ya)), scr((x1b, yb)), scr((x0b, yb))]
            idx += [(n, n + 1, n + 2), (n, n + 2, n + 3)]
        sh_ = _shader('UNIFORM_COLOR')
        batch = batch_for_shader(sh_, 'TRIS', {"pos": pts}, indices=idx)
        sh_.uniform_float("color", (col[0], col[1], col[2], 1.0))
        batch.draw(sh_)
        for poly in polys:
            _outline([scr(p) for p in poly], col, 1.2)
    return True


def refresh_tab(tab):
    """대상 이름 해석 + 컨트롤러 색 다시 읽기(Maya판: 마우스가 피커로 들어올 때)."""
    tab.resolved, tab.colors = {}, {}
    for page in tab.doc.pages:
        for it in page.items:
            names = bridge.resolve(tab.armature, it.targets)
            tab.resolved[it.id] = names
            if it.color_link and len(names) == 1:
                c = bridge.control_color(tab.armature, names[0])
                if c:
                    tab.colors[it.id] = c


def _fit_labels(tab):
    """Maya fit_to_label — 사각 버튼 폭을 실제 글꼴 폭에 맞춤(가운데 고정, anchor: left면 왼쪽 끝 고정). 탭마다 한 번."""
    if getattr(tab, "labels_fitted", False):
        return
    size = V.LABEL_POINT_SIZE * 96.0 / 72.0                     # 배율 1의 글자 크기(픽셀 = 장면 단위)
    from .riso import template as rtemplate
    for page in tab.doc.pages:
        before = {it.id: (it.pos[0], it.size[0]) for it in page.items}
        for it in page.items:
            if it.shape == "circle" or not it.label:
                continue
            width = V.fit_label_width(it.label, _text_w(it.label, size), script=(it.action == "script"))
            w, h = it.size
            if abs(width - w) < 0.5:
                continue
            x = it.pos[0] if it.extra.get("anchor") == "left" else it.pos[0] + w / 2.0 - width / 2.0
            it.size = (width, h)
            it.pos = (x, it.pos[1])
        if page.name != rtemplate.BODY_PAGE:
            V.repack_rows(page.items, before)                       # 흘려 놓은 줄(디폼·Addbone)은 다시 붙여 놓기
    tab.labels_fitted = True


def _vis(tab):
    """버튼이 보이는지(Addbone 표시) — 그리기·찾기·박스·전체 보기 공용."""
    from .settings import visible
    return lambda it: visible(tab, it)


def _draw_background(tab, page, L):
    # SVG·이미지 배경을 하나라도 그렸으면 fallback 실루엣은 그리지 않음(Maya판 ui/item.py와 같은 규칙).
    # fallback 도형은 끝까지 미뤘다가, 그린 배경이 없을 때만 그린다.
    v, W, ch = tab.view, L["W"], L["ch"]
    drawn, deferred = False, []
    for sh in page.background:
        kind = sh.get("type")
        r = V.shape_rect(sh)
        if r is None:
            continue
        x0, y1 = v.to_screen(r[0], r[1], W, ch)                  # 장면 왼쪽 위 → 화면 왼쪽 위
        x1, y0 = v.to_screen(r[0] + r[2], r[1] + r[3], W, ch)
        px = (x0, y0, x1 - x0, y1 - y0)
        if kind == "svg":
            if _draw_svg(sh, tab, L):
                drawn = True
                continue
            png = resources.path(os.path.splitext(sh.get("resource", ""))[0] + ".png")
            if png and _draw_image(png, px, float(sh.get("opacity", 1.0))):
                drawn = True
                continue
        elif kind == "image":
            from .settings import image_file
            f = image_file(sh)
            if f and _draw_image(f, px, float(sh.get("opacity", 1.0))):
                drawn = True
            continue
        if sh.get("fallback"):
            if kind not in ("svg", "image"):
                deferred.append((sh, px))
            continue
        _draw_plain_shape(sh, px, v, W, ch)
    if not drawn:
        for sh, px in deferred:
            _draw_plain_shape(sh, px, v, W, ch)


def _draw_plain_shape(sh, px, v, W, ch):
    """원·둥근 사각형·선 실루엣(회색, 반투명)."""
    kind = sh.get("type")
    col = (160 / 255.0, 160 / 255.0, 160 / 255.0)
    if kind == "circle":
        _fill(V.circle_points(px[0] + px[2] * 0.5, px[1] + px[3] * 0.5, px[2] * 0.5, px[3] * 0.5), col, 58 / 255.0)
    elif kind == "rect":
        _fill(V.rounded_rect_points(*px, float(sh.get("radius", 0)) * v.z), col, 58 / 255.0)
    elif kind == "line":
        (ax, ay), (bx, by) = sh["p1"], sh["p2"]
        _outline([v.to_screen(ax, ay, W, ch), v.to_screen(bx, by, W, ch)], col,
                 max(1.0, float(sh.get("width", 1)) * v.z), 58 / 255.0, closed=False)


def _draw_items(tab, page, L):
    v, W, ch = tab.view, L["W"], L["ch"]
    selected = set(bridge.current_selection(tab.armature))
    hover = session.STATE.get("hover")
    font = V.LABEL_POINT_SIZE * 96.0 / 72.0 * v.z                # 7.5pt → 픽셀(96dpi), 장면 배율을 따라감
    from .settings import visible
    for it in page.items:
        if not visible(tab, it):
            continue                                              # Addbone 표시를 끄면 숨김(지우지 않음)
        x0, y1 = v.to_screen(it.pos[0], it.pos[1], W, ch)
        x1, y0 = v.to_screen(it.pos[0] + it.size[0], it.pos[1] + it.size[1], W, ch)
        w, h = x1 - x0, y1 - y0
        if x1 < 0 or x0 > W or y1 < 0 or y0 > ch:
            continue
        base = V.soften(V.hex_rgb(tab.colors.get(it.id) or it.color))
        state = SR.coverage_state(tab.resolved.get(it.id, it.targets), selected)
        fill = V.lighter(base, 160) if state == SR.FULL else V.lighter(base, 125) if state == SR.PARTIAL else base
        if hover == it.id:
            fill = V.lighter(fill, 112)
        if it.shape == "circle":
            pts = V.circle_points(x0 + w * 0.5, y0 + h * 0.5, w * 0.5, h * 0.5, 24)
        else:
            pts = V.rounded_rect_points(x0, y0, w, h, V.CORNER * v.z)
        _fill(pts, fill)
        if state == SR.FULL:
            _outline(pts, (1.0, 1.0, 1.0), 2.0)                   # 모두 선택: 흰 테두리
        elif state == SR.PARTIAL:
            _outline(pts, (1.0, 1.0, 1.0), 1.5, alpha=0.7)       # 일부 선택: 옅은 흰 테두리
        else:
            _outline(pts, V.darker(base, 170), 1.0)
        base = fill
        label = it.label
        script = it.action == "script"
        tx0 = x0 + (8.0 * v.z if (script and it.shape != "circle") else 0.0)
        if script and it.shape != "circle":
            m = y0 + h * 0.5
            _fill([(x0 + 4 * v.z, m - 3.5 * v.z), (x0 + 9 * v.z, m), (x0 + 4 * v.z, m + 3.5 * v.z)], V.text_rgb(base))
        if label and it.size[1] >= 11 and (it.shape != "circle" or it.size[0] >= 24) and font >= 5.0:
            _text(label, (tx0 + x1) * 0.5, y0 + h * 0.5, font, V.text_rgb(base), max_w=(x1 - tx0) - 6 * v.z)


def _draw_banner(L):
    from .i18n import tr as ptr
    s, y = L["s"], L["banner_y"]
    _fill(_rect(0, y, L["W"], L["bh"]), (0.45, 0.33, 0.12) if L["can_rebuild"] else (0.45, 0.16, 0.16))
    right = L["W"]
    if L["can_rebuild"]:
        x, w = _rebuild_rect(L)
        _fill(_rect(x, y + 2 * s, w, L["bh"] - 4 * s), V.hex_rgb(V.TAB_SEL))
        _text(ptr("banner_rebuild"), x + w * 0.5, y + L["bh"] * 0.5, 11.0 * s, (1, 1, 1))
        right = x - 6 * s
    _text(L["banner"], 8 * s, y + L["bh"] * 0.5 - 5 * s, 11.0 * s, (1, 0.95, 0.85), center=False, max_w=right - 8 * s)


def _draw_grid(tab, L):
    """이동 모드 배경 격자(Maya판: 16 간격, 흰색 14/255)."""
    v, W, ch = tab.view, L["W"], L["ch"]
    step = 16.0
    if step * v.z < 6:
        return
    sx0, sy1 = v.to_scene(0, 0, W, ch)
    sx1, sy0 = v.to_scene(W, ch, W, ch)
    pts = []
    x = (int(sx0 // step)) * step
    while x <= sx1:
        px, _ = v.to_screen(x, 0, W, ch)
        pts += [(px, 0), (px, ch)]
        x += step
    y = (int(sy0 // step)) * step
    while y <= sy1:
        _, py = v.to_screen(0, y, W, ch)
        pts += [(0, py), (W, py)]
        y += step
    if pts:
        gpu.state.blend_set('ALPHA')
        sh = _shader('UNIFORM_COLOR')
        batch = batch_for_shader(sh, 'LINES', {"pos": pts})
        sh.uniform_float("color", (1.0, 1.0, 1.0, 14 / 255.0))
        batch.draw(sh)


def _draw_picked(tab, page, L):
    """이동 모드에서 골라 둔 버튼 — 주황 테두리."""
    v, W, ch = tab.view, L["W"], L["ch"]
    picked = session.STATE.get("picked") or set()
    for it in page.items:
        if it.id not in picked:
            continue
        x0, y1 = v.to_screen(it.pos[0], it.pos[1], W, ch)
        x1, y0 = v.to_screen(it.pos[0] + it.size[0], it.pos[1] + it.size[1], W, ch)
        pad = 2.0
        _outline(_rect(x0 - pad, y0 - pad, x1 - x0 + 2 * pad, y1 - y0 + 2 * pad), (1.0, 0.62, 0.15), 2.0)


def _draw_move_hint(L):
    """이동 모드 안내(Maya move_banner) — 캔버스 위쪽 반투명 띠."""
    import re as _re
    from .i18n import tr as ptr
    s = L["s"]
    lines = [_re.sub(r"<[^>]+>", "", t).strip() for t in ptr("move_banner").split("<br>")]
    h = (len(lines) * 14 + 8) * s
    y0 = L["ch"] - h
    _fill(_rect(0, y0, L["W"], h), (0.12, 0.2, 0.32), 0.85)
    for k, line in enumerate(lines):
        _text(line, 8 * s, L["ch"] - (k + 1) * 14 * s, 11.0 * s, (0.92, 0.95, 1.0), center=False, max_w=L["W"] - 16 * s)


def _draw_status(tab, page, L):
    s = L["s"]
    _text(tr("확대 {p0:.2f} · 버튼 {p1}개{p2}", p0=tab.view.z, p1=len(page.items),
             p2=(" · " + tr("자동 맞춤")) if tab.view.auto_fit else ""),
          8 * s, 6 * s, 10.0 * s, (0.6, 0.6, 0.6), center=False)


def _draw_empty(L):
    _text(tr("Picker 탭에서 리그를 고르고 '피커 열기'를 누르십시오"), L["W"] * 0.5, L["ch"] * 0.5,
          12.0 * L["s"], (0.7, 0.7, 0.7))


def draw_callback():
    ctx = bpy.context
    area, region = ctx.area, ctx.region
    if area is None or region is None or area.as_pointer() not in session.AREAS:
        return
    try:
        L = layout(region)
        gpu.state.blend_set('ALPHA')
        _fill(_rect(0, 0, L["W"], L["H"]), V.hex_rgb(V.BG))
        tab = session.active_tab()
        if tab is None or tab.current_page is None:
            _draw_empty(L)
            return
        page = tab.current_page
        _fit_labels(tab)
        key = (tab.page, int(L["W"]), int(L["ch"]))
        if tab.view.auto_fit and tab.fitted_for != key:
            tab.view.fit(V.page_rect(page, _vis(tab)), L["W"], L["ch"])
            tab.fitted_for = key
        if session.STATE.get("move"):
            _draw_grid(tab, L)
        _draw_background(tab, page, L)
        _draw_items(tab, page, L)
        if session.STATE.get("move"):
            _draw_picked(tab, page, L)
            _draw_move_hint(L)
        mq = session.STATE.get("marquee")
        if mq and mq[0] == area.as_pointer():
            x0, y0, x1, y1 = mq[1:]
            box = _rect(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0))
            _fill(box, (1.0, 1.0, 1.0), 0.08)
            _outline(box, (1.0, 1.0, 1.0), 1.0, alpha=0.8)
        _draw_status(tab, page, L)
        _draw_tabs(L, [t.title() for t in session.TABS], char_rects(L), session.STATE["active"], L["char_y"], close=True)
        if L["banner"]:
            _draw_banner(L)
        from .settings import visible_pages
        vis = visible_pages(tab)
        _draw_tabs(L, [tab.doc.pages[i].name for i in vis], page_rects(L, tab),
                   vis.index(tab.page) if tab.page in vis else 0, L["page_y"])
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    finally:
        gpu.state.blend_set('NONE')


# ── 영역 찾기 ─────────────────────────────────────────────────────────
def _prune_all(context):
    """닫힌 창·종류가 바뀐 영역은 피커 목록에서 뺀다(모든 창 기준)."""
    alive = {a.as_pointer() for w in context.window_manager.windows for a in w.screen.areas
             if a.type == 'IMAGE_EDITOR'}
    session.AREAS.intersection_update(alive)
    live_w = {w.as_pointer() for w in context.window_manager.windows}
    session.MODAL_WINDOWS.intersection_update(live_w)


def _under(screen, mx, my):
    """창 좌표(mx, my) 아래의 피커 영역과 그 WINDOW 영역(region)."""
    for a in screen.areas:
        if a.as_pointer() not in session.AREAS:
            continue
        for r in a.regions:
            if r.type == 'WINDOW' and r.x <= mx < r.x + r.width and r.y <= my < r.y + r.height:
                return a, r
    return None, None


def redraw_all():
    for win in bpy.context.window_manager.windows:
        for a in win.screen.areas:
            if a.as_pointer() in session.AREAS:
                a.tag_redraw()


# ── 입력(모달) ────────────────────────────────────────────────────────
class RISO_OT_pk_canvas(bpy.types.Operator):
    # 피커 영역의 마우스·키 입력(피커 밖의 입력은 그대로 Blender로 넘김).
    bl_description = ""          # 툴팁 없음(개발 메모가 툴팁으로 새지 않게)
    bl_idname = "riso.pk_canvas"
    bl_description = '피커 화면의 마우스·키 입력'
    bl_label = "RISO Picker Canvas"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        wp = context.window.as_pointer()
        if wp in session.MODAL_WINDOWS:
            return {'CANCELLED'}
        session.MODAL_WINDOWS.add(wp)
        self._win = wp
        self._pan = None
        self._press = None                    # 왼쪽 버튼 누른 자리(창 좌표, 영역 포인터)
        self._move = None                     # 이동 모드 끌기(시작 장면 점, 원래 자리들, 버튼 종류)
        self._inside = False
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _finish(self):
        session.MODAL_WINDOWS.discard(getattr(self, "_win", None))
        return {'FINISHED'}

    def modal(self, context, event):
        try:
            return self._modal(context, event)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            return {'PASS_THROUGH'}

    def _modal(self, context, event):
        screen = context.window.screen if context.window else None
        _prune_all(context)
        if not any(a.as_pointer() in session.AREAS for a in (screen.areas if screen else ())):
            return self._finish()
        area, region = _under(screen, event.mouse_x, event.mouse_y)
        if self._pan is not None:                                # 가운데 버튼 끌기 중
            if event.type == 'MOUSEMOVE':
                tab = session.active_tab()
                if tab is not None:
                    tab.view.pan(event.mouse_x - self._pan[0], event.mouse_y - self._pan[1])
                self._pan = (event.mouse_x, event.mouse_y)
                redraw_all()
                return {'RUNNING_MODAL'}
            if event.type == 'MIDDLEMOUSE' and event.value == 'RELEASE':
                self._pan = None
                return {'RUNNING_MODAL'}
        if self._move is not None and event.type in ('MOUSEMOVE', 'LEFTMOUSE', 'MIDDLEMOUSE'):
            return self._move_drag(context, event)
        if self._press is not None and event.type in ('MOUSEMOVE', 'LEFTMOUSE'):
            return self._drag(context, event)
        if area is None:
            if self._inside:
                self._inside = False
                if session.STATE.get("hover") is not None:
                    session.STATE["hover"] = None
                    redraw_all()
            return {'PASS_THROUGH'}
        L = layout(region)
        mx, my = event.mouse_x - region.x, event.mouse_y - region.y
        tab = session.active_tab()
        if not self._inside:                                      # 피커로 들어옴 — 컨트롤러 색 다시 읽기(Maya판)
            self._inside = True
            if tab is not None:
                refresh_tab(tab)
                area.tag_redraw()
        if event.type == 'MOUSEMOVE' and tab is not None:
            hid = None
            if my < L["ch"]:
                it = V.item_at(tab.current_page, *tab.view.to_scene(mx, my, L["W"], L["ch"]), visible=_vis(tab))
                hid = it.id if it is not None else None
            if hid != session.STATE.get("hover"):
                session.STATE["hover"] = hid
                area.tag_redraw()
            return {'PASS_THROUGH'}
        if event.type in ('WHEELUPMOUSE', 'WHEELDOWNMOUSE') and tab is not None and my < L["ch"]:
            tab.view.zoom_at(1 if event.type == 'WHEELUPMOUSE' else -1, mx, my, L["W"], L["ch"])
            area.tag_redraw()
            return {'RUNNING_MODAL'}
        if event.type == 'MIDDLEMOUSE' and event.value == 'PRESS' and my < L["ch"]:
            self._pan = (event.mouse_x, event.mouse_y)
            return {'RUNNING_MODAL'}
        if event.value == 'PRESS' and not session.STATE.get("move") and _forward_key(context, event):
            return {'RUNNING_MODAL'}                             # 변형·키 넣기 단축키는 3D 뷰로(Maya처럼)
        if event.type in ('F', 'HOME') and event.value == 'PRESS' and tab is not None:
            tab.view.fit(V.page_rect(tab.current_page, _vis(tab)), L["W"], L["ch"])
            tab.fitted_for = (tab.page, int(L["W"]), int(L["ch"]))
            area.tag_redraw()
            return {'RUNNING_MODAL'}
        if event.type == 'RIGHTMOUSE' and event.value == 'PRESS' and my < L["ch"] and tab is not None:
            return self._context_menu(context, area, region, L, mx, my)
        if event.type == 'RIGHTMOUSE' and event.value == 'PRESS' and my >= L["char_y"] and session.TABS:
            i = V.tab_at(char_rects(L), mx)                       # 탭 우클릭 — 이름 바꾸기 · 닫기(Maya판)
            if i is not None:
                session.STATE["active"] = i
                _sync_rig_field(context)
                area.tag_redraw()
                with context.temp_override(window=context.window, area=area, region=region):
                    bpy.ops.wm.call_menu(name="RISO_MT_pk_tab")
            return {'RUNNING_MODAL'}
        move = session.STATE.get("move")
        if move and tab is not None and event.value == 'PRESS':
            r = self._move_keys(context, event, area, region)
            if r is not None:
                return r
        if move and tab is not None and event.type in ('LEFTMOUSE', 'MIDDLEMOUSE') and event.value == 'PRESS' \
                and my < L["ch"]:
            it = V.item_at(tab.current_page, *tab.view.to_scene(mx, my, L["W"], L["ch"]), visible=_vis(tab))
            if it is not None:
                return self._start_move(tab, it, event, area, L, mx, my)
        if event.type == 'LEFTMOUSE' and event.value == 'PRESS' and my < L["ch"] and tab is not None:
            self._press = (event.mouse_x, event.mouse_y, area.as_pointer(), event.shift, event.ctrl)
            return {'RUNNING_MODAL'}
        if event.type == 'LEFTMOUSE':
            if event.value in ('PRESS', 'DOUBLE_CLICK') and my >= L["ch"]:   # 탭 줄 · 알림 띠
                if L["bh"] and L["banner_y"] <= my < L["banner_y"] + L["bh"]:
                    x, w = _rebuild_rect(L) if L["can_rebuild"] else (0, 0)
                    if L["can_rebuild"] and x <= mx <= x + w and event.value == 'PRESS':
                        with context.temp_override(window=context.window, area=area, region=region):
                            bpy.ops.riso.pk_rebuild('INVOKE_DEFAULT')
                    return {'RUNNING_MODAL'}
                if my >= L["char_y"]:
                    rects = char_rects(L)
                    i = V.tab_at(rects, mx)
                    if i is not None and event.value == 'PRESS' and mx >= rects[i][0] + rects[i][1] - V.TAB_CLOSE_W * L["s"]:
                        session.STATE["active"] = i                # ✕ — 그 탭 닫기(수정했으면 확인)
                        with context.temp_override(window=context.window, area=area, region=region):
                            bpy.ops.riso.pk_close_tab('INVOKE_DEFAULT')
                        _sync_rig_field(context)
                        area.tag_redraw()
                        return {'RUNNING_MODAL'}
                    if i is not None:
                        session.STATE["active"] = i
                        _sync_rig_field(context)
                        if event.value == 'DOUBLE_CLICK':
                            with context.temp_override(window=context.window, area=area, region=region):
                                bpy.ops.riso.pk_rename_tab('INVOKE_DEFAULT')
                elif tab is not None:
                    from .settings import visible_pages
                    i = V.tab_at(page_rects(L, tab), mx)
                    vis = visible_pages(tab)
                    if i is not None and i < len(vis) and vis[i] != tab.page:
                        tab.page = vis[i]
                        tab.view.auto_fit = True                 # 페이지가 바뀌면 맞춤(Maya판)
                tab = session.active_tab()
                if tab is not None and not tab.resolved:
                    refresh_tab(tab)
                area.tag_redraw()
            return {'RUNNING_MODAL'}                             # 캔버스 클릭은 선택(P2) — 이미지 에디터로 넘기지 않음
        return {'PASS_THROUGH'}


def _area_region(screen, ptr):
    for a in screen.areas:
        if a.as_pointer() == ptr:
            return a, next((r for r in a.regions if r.type == 'WINDOW'), None)
    return None, None


def _sync_rig_field(context):
    """탭을 바꾸면 사이드바 Armature 칸도 그 탭의 아마추어로(갱신 콜백은 막아서 다시 연결하지 않음)."""
    tab = session.active_tab()
    ui = context.window_manager.riso_pk_ui
    want = tab.armature if tab is not None else ""
    if ui.rig != want:
        session.STATE["syncing"] = True
        try:
            ui.rig = want
        except TypeError:
            pass
        finally:
            session.STATE["syncing"] = False
    for w in context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == 'VIEW_3D':
                a.tag_redraw()


def _drag(self, context, event):
    """왼쪽 버튼을 누른 뒤 — 조금이라도 끌면 박스 선택, 아니면 클릭(놓을 때 정함, Maya 뷰포트와 같음)."""
    x0, y0, ptr, shift, ctrl = self._press
    area, region = _area_region(context.window.screen, ptr)
    tab = session.active_tab()
    if area is None or region is None or tab is None:
        self._press, session.STATE["marquee"] = None, None
        return {'RUNNING_MODAL'}
    L = layout(region)
    moved = abs(event.mouse_x - x0) > 3 or abs(event.mouse_y - y0) > 3
    if event.type == 'MOUSEMOVE':
        if moved:
            session.STATE["marquee"] = (ptr, x0 - region.x, y0 - region.y,
                                        event.mouse_x - region.x, event.mouse_y - region.y)
            area.tag_redraw()
        return {'RUNNING_MODAL'}
    if event.value != 'RELEASE':
        return {'RUNNING_MODAL'}
    self._press, mq = None, session.STATE.get("marquee")
    session.STATE["marquee"] = None
    page = tab.current_page
    if session.STATE.get("move"):                                  # 이동 모드: 리그 선택이 아니라 버튼 고르기
        picked = set(session.STATE.get("picked") or set())
        if mq is not None:
            ax, ay = tab.view.to_scene(mq[1], mq[2], L["W"], L["ch"])
            bx, by = tab.view.to_scene(mq[3], mq[4], L["W"], L["ch"])
            lx, hx, ly, hy = min(ax, bx), max(ax, bx), min(ay, by), max(ay, by)
            hit = {it.id for it in page.items if _vis(tab)(it)
                   and it.pos[0] <= hx and it.pos[0] + it.size[0] >= lx and it.pos[1] <= hy and it.pos[1] + it.size[1] >= ly}
            picked = (picked ^ hit) if (shift or ctrl) else hit
        elif not (shift or ctrl):
            picked = set()
        session.STATE["picked"] = picked
        redraw_all()
        return {'RUNNING_MODAL'}
    mode = SR.mode_from_modifiers(shift, ctrl)
    current = bridge.current_selection(tab.armature)
    if mq is not None:                                            # 박스 — 걸친 버튼 모두
        ax, ay = tab.view.to_scene(mq[1], mq[2], L["W"], L["ch"])
        bx, by = tab.view.to_scene(mq[3], mq[4], L["W"], L["ch"])
        lx, hx, ly, hy = min(ax, bx), max(ax, bx), min(ay, by), max(ay, by)
        names = []
        for it in page.items:
            if it.action != "select" or not _vis(tab)(it):
                continue
            if it.pos[0] <= hx and it.pos[0] + it.size[0] >= lx and it.pos[1] <= hy and it.pos[1] + it.size[1] >= ly:
                names += tab.resolved.get(it.id, [])
        bridge.apply_plan(tab.armature, SR.plan_marquee(mode, names, current))
    else:
        it = V.item_at(page, *tab.view.to_scene(x0 - region.x, y0 - region.y, L["W"], L["ch"]), visible=_vis(tab))
        if it is None:
            if mode == SR.REPLACE:                                # 빈 곳 클릭 — 수정키 없으면 해제
                bridge.apply_plan(tab.armature, [("clear", [])])
        elif it.action == "select":
            from .settings import effective_targets
            names = effective_targets(tab, it, tab.resolved.get(it.id, []))   # All은 Addbone을 숨기면 빼고
            bridge.apply_plan(tab.armature, SR.plan_selection(mode, names, current))
        elif it.action == "script":
            from .script import run_item
            run_item(tab, it)                                     # IK/FK 전환 · 사용자 스크립트
    session.STATE["sel_sig"] = None
    redraw_all()
    return {'RUNNING_MODAL'}


RISO_OT_pk_canvas._drag = _drag


# ── 피커 위에서 누른 변형 단축키를 3D 뷰로(Blender는 마우스 아래 영역에 키를 보내므로) ──
_TRANSFORM = {'G': "translate", 'R': "rotate", 'S': "resize"}
_CLEAR = {'G': "loc_clear", 'R': "rot_clear", 'S': "scale_clear"}


def _main_view3d(context):
    """메인(임시 아닌) 창의 가장 큰 3D 뷰 → (창, 영역, WINDOW 영역) 또는 (None, None, None)."""
    best = None
    for w in context.window_manager.windows:
        if w.screen.is_temporary:
            continue
        for a in w.screen.areas:
            if a.type != 'VIEW_3D':
                continue
            r = next((x for x in a.regions if x.type == 'WINDOW'), None)
            if r is not None and (best is None or a.width * a.height > best[1].width * best[1].height):
                best = (w, a, r)
    return best or (None, None, None)


def _forward_key(context, event):
    """G·R·S → 3D 뷰에서 이동·회전·크기 시작(커서를 뷰포트 가운데로 옮겨 바로 끌 수 있게),
    I → 키 넣기, Alt+G·R·S → 위치·회전·크기 초기화. 처리했으면 True."""
    k = event.type
    if event.ctrl or event.oskey:
        return False
    if not ((k in _TRANSFORM) or (k == 'I' and not event.alt and not event.shift)):
        return False
    win, area, region = _main_view3d(context)
    if win is None:
        return False
    ov = dict(window=win, screen=win.screen, area=area, region=region)
    if event.alt and k in _CLEAR:
        with context.temp_override(**ov):
            getattr(bpy.ops.pose, _CLEAR[k])()
        area.tag_redraw()
        return True
    if k == 'I':
        with context.temp_override(**ov):
            try:
                bpy.ops.anim.keyframe_insert()
            except RuntimeError:
                traceback.print_exc()
        return True
    if event.shift or event.alt:
        return False
    win.cursor_warp(int(region.x + region.width / 2), int(region.y + region.height / 2))
    op = _TRANSFORM[k]

    def _start():
        try:
            with bpy.context.temp_override(**ov):
                getattr(bpy.ops.transform, op)('INVOKE_DEFAULT')
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        return None
    bpy.app.timers.register(_start, first_interval=0.05)       # 커서가 옮겨진 뒤 시작(첫 마우스 위치가 튀지 않게)
    return True


def _context_menu(self, context, area, region, L, mx, my):
    """우클릭 — 누른 버튼·자리를 기억하고 메뉴(Maya _on_context)."""
    tab = session.active_tab()
    sx, sy = tab.view.to_scene(mx, my, L["W"], L["ch"])
    it = V.item_at(tab.current_page, sx, sy, visible=_vis(tab)) if tab.current_page else None
    session.STATE["ctx_item"] = it.id if it is not None else None
    session.STATE["ctx_pos"] = (sx, sy)
    if session.STATE.get("move") and it is not None and it.id not in (session.STATE.get("picked") or set()):
        session.STATE["picked"] = {it.id}
    area.tag_redraw()
    with context.temp_override(window=context.window, area=area, region=region):
        bpy.ops.wm.call_menu(name="RISO_MT_pk_context")
    return {'RUNNING_MODAL'}


def _move_keys(self, context, event, area, region):
    """이동 모드 키 — Esc 끝내기, Delete/X 삭제, Ctrl+Z 되돌리기, Ctrl+Y·Ctrl+Shift+Z 다시 실행."""
    from . import edit
    tab = session.active_tab()
    if event.type == 'ESC':
        edit.set_move_mode(False)
        return {'RUNNING_MODAL'}
    if event.type in ('DEL', 'X') and not event.ctrl and session.STATE.get("picked"):
        session.STATE["ctx_item"] = None
        with context.temp_override(window=context.window, area=area, region=region):
            bpy.ops.riso.pk_delete('INVOKE_DEFAULT')
        return {'RUNNING_MODAL'}
    if event.ctrl and event.type == 'Z':
        edit.step(tab, back=not event.shift)
        return {'RUNNING_MODAL'}
    if event.ctrl and event.type == 'Y':
        edit.step(tab, back=False)
        return {'RUNNING_MODAL'}
    return None


def _start_move(self, tab, it, event, area, L, mx, my):
    """이동 모드에서 버튼을 누름 — Shift·Ctrl 클릭은 고르기 토글, 아니면 (골라 둔 것들과) 끌기 시작."""
    from . import edit
    picked = set(session.STATE.get("picked") or set())
    if event.type == 'LEFTMOUSE' and (event.shift or event.ctrl):
        picked ^= {it.id}
        session.STATE["picked"] = picked
        area.tag_redraw()
        return {'RUNNING_MODAL'}
    if it.id not in picked:
        picked = {it.id}
        session.STATE["picked"] = picked
    edit.record(tab)
    page = tab.current_page
    self._move = {"button": event.type, "start": tab.view.to_scene(mx, my, L["W"], L["ch"]),
                  "origins": {i.id: tuple(i.pos) for i in page.items if i.id in picked},
                  "area": area.as_pointer(), "moved": False}
    area.tag_redraw()
    return {'RUNNING_MODAL'}


def _move_drag(self, context, event):
    from . import edit
    m = self._move
    tab = session.active_tab()
    area, region = _area_region(context.window.screen, m["area"])
    if tab is None or area is None or region is None:
        self._move = None
        return {'RUNNING_MODAL'}
    L = layout(region)
    if event.type == 'MOUSEMOVE':
        sx, sy = tab.view.to_scene(event.mouse_x - region.x, event.mouse_y - region.y, L["W"], L["ch"])
        dx, dy = edit._snap(sx - m["start"][0]), edit._snap(sy - m["start"][1])   # 격자 4 단위
        for it in tab.current_page.items:
            o = m["origins"].get(it.id)
            if o is not None:
                it.pos = (o[0] + dx, o[1] + dy)
        m["moved"] = m["moved"] or bool(dx or dy)
        area.tag_redraw()
        return {'RUNNING_MODAL'}
    if event.type == m["button"] and event.value == 'RELEASE':
        self._move = None
        moved = any(tuple(it.pos) != m["origins"][it.id] for it in tab.current_page.items if it.id in m["origins"])
        if moved:
            edit.changed(tab)
        else:
            edit.drop_record(tab)
        area.tag_redraw()
    return {'RUNNING_MODAL'}


RISO_OT_pk_canvas._context_menu = _context_menu
RISO_OT_pk_canvas._move_keys = _move_keys
RISO_OT_pk_canvas._start_move = _start_move
RISO_OT_pk_canvas._move_drag = _move_drag


def _watch_selection():
    """피커가 열려 있을 때만 — 뷰포트에서 바꾼 선택을 피커 강조에 반영(선택 목록이 바뀌면 다시 그림)."""
    if not session.AREAS:
        _WATCH[0] = False
        return None
    try:
        tab = session.active_tab()
        sig = (tab.armature, tuple(bridge.current_selection(tab.armature))) if tab is not None else None
        if sig != session.STATE.get("sel_sig"):
            session.STATE["sel_sig"] = sig
            redraw_all()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    return 0.15


_WATCH = [False]


def _start_watch():
    if not _WATCH[0]:
        _WATCH[0] = True
        bpy.app.timers.register(_watch_selection, first_interval=0.15)


# ── 열기·닫기 ─────────────────────────────────────────────────────────
def _image_areas(screen):
    return [a for a in screen.areas if a.type == 'IMAGE_EDITOR']


def _find_picker_area(context, floating=False):
    """이미 피커인 영역(어느 창이든) → (떠 있는 창 방식일 때만) 지금 창의 이미지 에디터. → (창, 영역)"""
    for w in context.window_manager.windows:
        for a in w.screen.areas:
            if a.as_pointer() in session.AREAS:
                return w, a
    if floating:
        areas = _image_areas(context.window.screen)
        if areas:
            return context.window, max(areas, key=lambda a: a.width * a.height)
    return None, None


def dock_mode(context):
    """Window 메뉴에서 고른 도킹 위치(Maya판과 같이 기억) — CHANNEL · RIGHT · LEFT · FLOAT."""
    from ..common.ui import prefs
    p = prefs(context)
    return getattr(p, "picker_dock", "CHANNEL") if p is not None else "CHANNEL"


def place_picker(context, mode):
    """도킹 위치에 피커 영역을 만든다. → (창, 영역)
    CHANNEL: Properties 위 / PROPS_LEFT: Properties 열 바로 왼쪽(3D 뷰 오른쪽 조각) / FLOAT: 떠 있는 창."""
    if mode == "FLOAT":
        return _new_picker_window(context)
    if mode == "CHANNEL":
        w, a = _dock_split(context, 'PROPERTIES', 'HORIZONTAL', 0.5, keep_original_for_picker=True)
        if a is not None:
            return w, a
        mode = "PROPS_LEFT"
    return _dock_split(context, 'VIEW_3D', 'VERTICAL', 0.7, keep_original_for_picker=False)


def _main_area(context, kind):
    best = None
    for w in context.window_manager.windows:
        if w.screen.is_temporary:
            continue
        for a in w.screen.areas:
            if a.type == kind and (best is None or a.width * a.height > best[1].width * best[1].height):
                best = (w, a)
    return best or (None, None)


def _dock_split(context, kind, direction, factor, keep_original_for_picker):
    """메인 창의 kind 영역을 나눠 한 조각을 피커로(같은 창이라 운영체제 포커스가 옮겨 가지 않음).
    Blender 나누기 규칙: **원래 영역이 왼쪽(세로 나눔)·위쪽(가로 나눔)에 factor만큼 남고, 새 영역이
    오른쪽·아래쪽**. 나눈 직후엔 영역 좌표가 아직 갱신되지 않아 좌표로 고르지 않고 이 규칙으로 고른다.
    keep_original_for_picker: 원래 영역(왼쪽·위쪽)을 피커로. 닫을 때 그 영역을 닫아 다시 합침. → (창, 영역)"""
    win, src = _main_area(context, kind)
    if win is None:
        return None, None
    before = {a.as_pointer() for a in win.screen.areas}
    try:
        with context.temp_override(window=win, screen=win.screen, area=src):
            bpy.ops.screen.area_split(direction=direction, factor=factor)
    except RuntimeError:
        traceback.print_exc()
        return None, None
    new = [a for a in win.screen.areas if a.as_pointer() not in before]
    if not new:
        return None, None
    pick, other = (src, new[0]) if keep_original_for_picker else (new[0], src)
    other.type = kind                                      # 나머지 조각은 원래 편집기
    pick.type = 'IMAGE_EDITOR'
    session.DOCKED.add(pick.as_pointer())
    return win, pick


def close_picker_areas(context):
    """열려 있는 피커를 닫는다 — 붙여 연 영역은 닫아 다시 합치고, RISO가 띄운 떠 있는 창은 창째 닫음."""
    for w in list(context.window_manager.windows):
        for a in list(w.screen.areas):
            ptr = a.as_pointer()
            if ptr not in session.AREAS:
                continue
            session.AREAS.discard(ptr)
            try:
                if ptr in session.DOCKED:
                    session.DOCKED.discard(ptr)
                    with context.temp_override(window=w, screen=w.screen, area=a):
                        bpy.ops.screen.area_close()
                elif w.as_pointer() in session.FLOAT_WINDOWS:
                    session.FLOAT_WINDOWS.discard(w.as_pointer())
                    with context.temp_override(window=w):
                        bpy.ops.wm.window_close()
                else:
                    a.tag_redraw()
            except RuntimeError:
                traceback.print_exc()


def _new_picker_window(context):
    """이미지 에디터가 없으면 피커 전용 새 창 — 영역 하나짜리 창을 만드는 Blender 기본 기능(렌더 결과 창,
    표시 방식 '새 창')을 빌려 쓰고 사용자 설정은 바로 되돌린다. → (창, 영역) 또는 (None, None)"""
    prefs = context.preferences.view
    before = {w.as_pointer() for w in context.window_manager.windows}
    old = prefs.render_display_type
    try:
        prefs.render_display_type = 'WINDOW'
        bpy.ops.render.view_show('INVOKE_DEFAULT')
    except RuntimeError:
        traceback.print_exc()
    finally:
        prefs.render_display_type = old
    for w in context.window_manager.windows:
        if w.as_pointer() in before:
            continue
        areas = _image_areas(w.screen)
        if areas:
            session.FLOAT_WINDOWS.add(w.as_pointer())
            return w, areas[0]
    return None, None


class RISO_OT_pk_open(bpy.types.Operator):
    bl_idname = "riso.pk_open"
    bl_label = "Open Picker"
    bl_description = "이미지 에디터 영역을 피커 화면으로 씁니다(없으면 피커 전용 새 창). 고른 리그의 피커를 만들어 엽니다"
    bl_options = {'REGISTER'}

    def execute(self, context):
        _prune_all(context)
        mode = dock_mode(context)
        win, area = _find_picker_area(context, mode == "FLOAT")
        if area is None:
            win, area = place_picker(context, mode)
        if area is None:
            self.report({'WARNING'}, tr("이미지 에디터 영역이 없습니다. 영역 하나를 Image Editor로 바꾼 뒤 다시 눌러 주십시오."))
            return {'CANCELLED'}
        session.AREAS.add(area.as_pointer())
        sp = area.spaces.active
        for attr in ("show_region_toolbar", "show_region_ui", "show_region_tool_header"):
            if hasattr(sp, attr):
                setattr(sp, attr, False)
        from . import ops as pops
        if not session.TABS:
            pops.restore_session(context.scene)
        if not session.TABS:
            pops.new_tab(pops.armature_for_new_tab(context))
        tab = session.active_tab()
        if tab is not None:
            refresh_tab(tab)
        if win.as_pointer() not in session.MODAL_WINDOWS:
            with context.temp_override(window=win, area=area):
                bpy.ops.riso.pk_canvas('INVOKE_DEFAULT')
        _start_watch()
        area.tag_redraw()
        return {'FINISHED'}


class RISO_OT_pk_close(bpy.types.Operator):
    bl_idname = "riso.pk_close"
    bl_label = "Close Picker"
    bl_description = "피커 화면을 원래 이미지 에디터로 되돌립니다"
    bl_options = {'REGISTER'}
    choice: bpy.props.EnumProperty(items=[('SAVE', "Save", ""), ('DISCARD', "Discard", "")], default='SAVE',
                                   options={'SKIP_SAVE'})

    def invoke(self, context, event):
        dirty = [t for t in session.TABS if t.dirty]
        if not dirty:
            return self.execute(context)
        self._names = ", ".join(t.display_name() for t in dirty)
        return context.window_manager.invoke_props_dialog(self, title=ptr_("confirm_title"))

    def draw(self, context):
        from ..common.ui import wrap_lines
        col = self.layout.column(align=True)
        for line in wrap_lines(ptr_("confirm_unsaved", names=getattr(self, "_names", ""))):
            col.label(text=line)
        self.layout.prop(self, "choice", expand=True)

    def execute(self, context):
        if any(t.dirty for t in session.TABS):
            if self.choice == 'SAVE':
                from .ops import save_dirty_tabs
                _n, errs = save_dirty_tabs()
                if errs:
                    self.report({'WARNING'}, tr("피커를 저장하지 못한 탭: {p0}", p0=", ".join(errs)))
                    return {'CANCELLED'}                          # 저장 못 하면 닫기도 취소
            else:                                                 # 버리기 — 다시 열면 장면 기록·JSON에서 복원
                session.TABS.clear()
                session.STATE["active"] = 0
        close_picker_areas(context)
        return {'FINISHED'}


class RISO_OT_pk_dock(bpy.types.Operator):
    # Window 메뉴 — 피커 위치(Maya판 도킹). 열려 있으면 닫고 새 위치에 다시 엶(탭은 그대로).
    bl_description = '피커를 둘 위치를 바꿉니다(고른 위치를 기억합니다)'
    bl_idname = "riso.pk_dock"
    bl_label = "Dock Picker"
    bl_options = {'INTERNAL'}
    where: bpy.props.EnumProperty(items=[("CHANNEL", "Properties Top", ""), ("PROPS_LEFT", "Properties Left", ""),
                                         ("FLOAT", "Float", "")])

    def execute(self, context):
        from ..common.ui import prefs
        p = prefs(context)
        if p is not None:
            p.picker_dock = self.where
        was_open = bool(session.AREAS)
        close_picker_areas(context)
        if was_open:
            main = next((w for w in context.window_manager.windows if not w.screen.is_temporary), context.window)
            def _reopen():
                try:
                    with bpy.context.temp_override(window=main, screen=main.screen):
                        bpy.ops.riso.pk_open()
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
                return None
            bpy.app.timers.register(_reopen, first_interval=0.1)   # 닫힌 영역·창이 정리된 뒤 다시 엶
        return {'FINISHED'}


@persistent
def _on_load(_dummy):
    session.reset()


@persistent
def _on_save_post(_dummy):
    """.blend를 저장하면 수정된 피커 JSON도 함께 저장(Blender 기본 '저장 안 한 변경' 창에서 저장을 골랐을 때 포함)."""
    try:
        from .ops import save_dirty_tabs
        n, errs = save_dirty_tabs()
        if errs:
            from ..common.log import log
            from ..common.i18n import tr as _tr
            log(bpy.context.scene, _tr("피커를 저장하지 못한 탭: {p0}", p0=", ".join(errs)), "WARN")
        if n or errs:
            redraw_all()
    except Exception:  # noqa: BLE001
        traceback.print_exc()


@persistent
def _on_load_post(_dummy):
    """파일을 열면 그 장면에 기억된 탭을 복원(Maya판 _on_new_scene). 피커 화면은 '피커 열기'로."""
    try:
        from .ops import restore_session
        restore_session(bpy.context.scene)
    except Exception:  # noqa: BLE001
        traceback.print_exc()


classes = (RISO_OT_pk_canvas, RISO_OT_pk_open, RISO_OT_pk_close, RISO_OT_pk_dock)


def register():
    from ..common.i18n import register_class
    for c in classes:
        register_class(c)
    if _HANDLE[0] is None:
        _HANDLE[0] = bpy.types.SpaceImageEditor.draw_handler_add(draw_callback, (), 'WINDOW', 'POST_PIXEL')
    for h in list(bpy.app.handlers.load_pre):
        if getattr(h, "__name__", "") == "_on_load" and getattr(h, "__module__", "").endswith("picker.canvas"):
            bpy.app.handlers.load_pre.remove(h)
    bpy.app.handlers.load_pre.append(_on_load)
    for h in list(bpy.app.handlers.load_post):
        if getattr(h, "__name__", "") == "_on_load_post" and getattr(h, "__module__", "").endswith("picker.canvas"):
            bpy.app.handlers.load_post.remove(h)
    bpy.app.handlers.load_post.append(_on_load_post)
    for h in list(bpy.app.handlers.save_post):
        if getattr(h, "__name__", "") == "_on_save_post" and getattr(h, "__module__", "").endswith("picker.canvas"):
            bpy.app.handlers.save_post.remove(h)
    bpy.app.handlers.save_post.append(_on_save_post)


def unregister():
    if bpy.app.timers.is_registered(_watch_selection):
        bpy.app.timers.unregister(_watch_selection)
    _WATCH[0] = False
    if _HANDLE[0] is not None:
        bpy.types.SpaceImageEditor.draw_handler_remove(_HANDLE[0], 'WINDOW')
        _HANDLE[0] = None
    for hl, nm in ((bpy.app.handlers.load_pre, "_on_load"), (bpy.app.handlers.load_post, "_on_load_post"),
                   (bpy.app.handlers.save_post, "_on_save_post")):
        for h in list(hl):
            if getattr(h, "__name__", "") == nm and getattr(h, "__module__", "").endswith("picker.canvas"):
                hl.remove(h)
    session.reset()
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
