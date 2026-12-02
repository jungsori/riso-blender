# -*- coding: utf-8 -*-
"""
ui/swatches.py — Maya판 ColorSelector의 '색깔 선택' 8칸 팔레트.
Blender 버튼은 색을 칠할 수 없어 색 정사각형 아이콘을 만들어 버튼에 붙인다.
"""
import bpy
import bpy.utils.previews

# Maya판 ColorSelector.COLORS / BLUE_COLORS / RED_COLORS 그대로
PALETTES = {
    "default": ["#ff1a05", "#ff4800", "#ffff00", "#00ff00", "#00ffff", "#0000ff", "#00003f", "#ff4fff"],
    "blue": ["#b3b3ff", "#8080ff", "#4d4dff", "#0000ff", "#0000d9", "#0000b3", "#00008c", "#00003f"],
    "red": ["#ffb3b0", "#ff807b", "#ff4d45", "#ff1a05", "#d91604", "#b31204", "#8c0e03", "#660a02"],
}
_pcoll = None
SIZE = 16
# 상자(box) 배경색(화면에서 실제로 잰 값, 0~255 → 0~1). 동그라미 바깥을 그 단계 상자 색으로
BOX_BG = {0: 37 / 255.0, 1: 33 / 255.0}       # 0: 최상위·묶음 섹션 상자, 1: 묶음 안 섹션 상자


def rgb(hexcode):
    h = hexcode.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def palette_for(side: str):
    return PALETTES["blue"] if side == "L" else PALETTES["red"] if side == "R" else PALETTES["default"]


def icon(hexcode) -> int:
    """색 정사각형 아이콘 id(없으면 만들어 둠)."""
    global _pcoll
    if _pcoll is None:
        _pcoll = bpy.utils.previews.new()
    if hexcode not in _pcoll:
        pv = _pcoll.new(hexcode)
        r, g, b = rgb(hexcode)
        pv.image_size = (SIZE, SIZE)
        pv.image_pixels_float = [r, g, b, 1.0] * (SIZE * SIZE)
    return _pcoll[hexcode].icon_id


def dot_icon(color, depth: int = 0) -> int:
    """섹션 머리의 작은 색 동그라미(그 섹션의 실제 색). color = (r, g, b) 0~1, depth = 상자 단계."""
    global _pcoll
    if _pcoll is None:
        _pcoll = bpy.utils.previews.new()
    g = BOX_BG.get(depth, BOX_BG[1])
    key = "dot%d_%02x%02x%02x" % ((depth,) + tuple(int(max(0.0, min(1.0, c)) * 255) for c in color[:3]))
    if key not in _pcoll:
        pv = _pcoll.new(key)
        n = 32
        pv.image_size = (n, n)
        r0 = n * 0.30                                   # 아이콘 칸보다 작게
        bg = (g, g, g)
        px = []
        for y in range(n):
            for x in range(n):
                d = ((x + 0.5 - n / 2) ** 2 + (y + 0.5 - n / 2) ** 2) ** 0.5
                a = max(0.0, min(1.0, r0 + 0.5 - d))   # 가장자리 부드럽게
                # 투명도가 무시돼도 동그라미로 보이게 바깥은 상자 배경색으로 섞는다
                px += [color[0] * a + bg[0] * (1 - a), color[1] * a + bg[1] * (1 - a),
                       color[2] * a + bg[2] * (1 - a), 1.0]
        pv.image_pixels_float = px
    return _pcoll[key].icon_id


def register():
    pass


def unregister():
    global _pcoll
    if _pcoll is not None:
        bpy.utils.previews.remove(_pcoll)
        _pcoll = None
