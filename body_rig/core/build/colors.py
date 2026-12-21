# -*- coding: utf-8 -*-
"""
core/build/colors.py — 컨트롤 색 (Maya판 _DEFAULT_COLORS·_SIDE_COLORS 이식).

Maya판은 L 기준 색을 정해 두고 R은 빌드 때 따로 처리한다(인덱스 6=L 파랑, 13=R 빨강,
17=가운데 노랑). Blender판은 본 컬러의 커스텀 색(선택·활성은 밝게)으로 넣는다.
"""
from __future__ import annotations

from typing import Tuple

from .shape_data import DEFAULT_COLORS

RGB = Tuple[float, float, float]

# Maya 색 인덱스 → 색 (Maya 기본 팔레트)
MAYA_INDEX = {6: "#0000ff", 13: "#ff0000", 17: "#ffff00"}
SIDE_INDEX = {"L": 6, "R": 13, "C": 17}          # Maya판 builder/common._SIDE_COLORS


def hex_to_rgb(h: str) -> RGB:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def side_color(side: str) -> RGB:
    return hex_to_rgb(MAYA_INDEX[SIDE_INDEX.get(side, 17)])


# Maya판 _rebuild_ctrl_sections_impl가 섹션 안에서 직접 정하는 기본색(표에 없음, 좌우 구분 없음)
SECTION_COLORS = {"twist_fk": "#00ff00", "master_set": "#ffff00", "addbone_set": "#ffff00",
                  "prop": "#00ffff"}     # 프랍 — 애드본(초록)과 구분되는 하늘색
ADDBONE_COLOR = "#00ff00"       # 애드본 FK·IK


def default_color(preset_key: str, side: str) -> RGB:
    """부위 기본 색. 표에 있는 L 기준 파랑은 R이면 빨강으로(Maya판 R 처리와 같음)."""
    if preset_key in SECTION_COLORS:
        return hex_to_rgb(SECTION_COLORS[preset_key])
    if preset_key.startswith("addbone_"):
        return hex_to_rgb(ADDBONE_COLOR)
    h = DEFAULT_COLORS.get(preset_key)
    if h is None:
        return side_color(side)
    if side == "R" and h.lower() == "#0000ff":
        return side_color("R")
    return hex_to_rgb(h)


def apply_bone_color(pose_bone, rgb: RGB) -> None:
    """포즈 본 색을 커스텀 색으로. 선택·활성은 같은 색을 밝게."""
    c = pose_bone.color
    c.palette = 'CUSTOM'
    c.custom.normal = rgb
    c.custom.select = tuple(min(1.0, v * 0.6 + 0.4) for v in rgb)
    c.custom.active = tuple(min(1.0, v * 0.3 + 0.7) for v in rgb)
