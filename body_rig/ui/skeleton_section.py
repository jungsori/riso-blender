# -*- coding: utf-8 -*-
"""ui/skeleton_section.py — 설명서 '지원하는 스켈레톤' 섹션(그림·트리만, 장면은 건드리지 않음).

접는 패널(Blender 하위 패널과 같은 모양) 안에:
  이름 형식 토글(관절 / 구간) · 척추 개수(3 기본 / 5)
  그림(관절 원, skel_ring_{척추}) 왼쪽 · 계층 트리 오른쪽. 트리 줄을 누르면 그림의 그 관절 점이 밝게 강조된다.
그림·관절 좌표는 resources/manual/(애드온 밖 생성 도구가 만듦), 트리 원본은 core/standard_skeleton.TABLE.
"""
from ...common.i18n import tr
from ..core import standard_skeleton as sk
from . import manual_images

_ICON = {sk.OK: 'CHECKMARK', sk.LIMIT: 'INFO', sk.SKIP: 'CANCEL'}
_STYLE_LABELS = (("RECOMMENDED", "추천 네이밍"), ("JOINT", "관절 네이밍"), ("SEGMENT", "세그먼트 네이밍"))
_SPINE_LABELS = (("3", "spine 3개 (Only FK)"), ("5", "spine 5개 (IK+FK)"))
_PANEL_ID = "RISO_manual_supported_skeleton"
_IMG_FRAC = 0.50          # 그림 칸이 차지하는 패널 폭 비율
_NAME_FRAC = 0.56         # 트리에서 이름 상자 비율(나머지 = 설명 상자) — 두 상자가 맞닿은 테두리가 세로선
_INDENT = "  "            # 깊이 한 단계 들여쓰기(좁은 칸에서 이름이 잘리지 않게 짧게)


_ROW_H = 20.0 * 0.75     # 트리 한 줄 높이(UI 배율 1 기준) — _tree의 scale_y와 같게


def _tree_height(rows):
    """트리 상자 높이 추정(UI 배율 1 기준 픽셀) — 줄 + 상자 여백."""
    return len(rows) * _ROW_H + 10.0


def _image(context, layout, spines, sel, tree_h):
    """원 그림을 칸 폭에 맞춰. 고른 줄에 관절 점이 있으면 그 점을 강조한 그림으로."""
    name = "skel_ring_%d" % spines
    iid = None
    J = manual_images.joints(spines)
    pts = [(J[k][0], J[k][1], k.split("@")[0] in J.get("_ring", ())) for k in sk.dots_of(sel) if k in J]
    if pts:
        iid = manual_images.icon_marked(name, pts)
    if iid is None:
        iid = manual_images.icon(name)
    if iid is None:
        layout.label(text=tr("그림을 불러오지 못했습니다: {p0}", p0=name), icon='ERROR', translate=False)
        return
    ui_scale = context.preferences.system.ui_scale or 1.0
    width = context.region.width if context.region else 300
    scale = max(5.0, (width * _IMG_FRAC - 40) / (20.0 * ui_scale))
    # 세로 가운데: Blender 레이아웃엔 세로 정렬이 없어, 옆 트리 상자 높이(줄 수 × 줄 높이)와의 차이 절반만큼 위를 띄움
    pad = (tree_h - scale * 20.0) / 2.0
    if pad > 4.0:
        sp = layout.column()
        sp.scale_y = pad / 20.0
        sp.label(text="")
    layout.template_icon(icon_value=iid, scale=scale)


def _tree(layout, style, spines, ui):
    # 이름 상자 | 설명 상자 — 같은 줄 높이로 나란히 그려 줄이 맞고, 맞닿은 테두리가 위아래로 이어진 세로선이 된다
    split = layout.split(factor=_NAME_FRAC, align=True)
    names = split.box().column(align=True)
    notes = split.box().column(align=True)
    names.scale_y = notes.scale_y = _ROW_H / 20.0
    for depth, name, note, kind, is_finger_row, key in sk.rows(style, True, spines):
        row = names.row(align=True)
        row.alignment = 'LEFT'
        indent = _INDENT * depth + ("└ " if depth else "")
        if indent:
            row.label(text=indent, translate=False)
        if is_finger_row:                      # 손가락은 항상 펼침 — 이 줄을 누르면 손가락 전체 강조
            text = tr("손가락 5개")
        else:
            text = sk.case_name(name, ui.skel_case)
        op = row.operator("riso.manual_skel_pick", text=text, emboss=False, depress=(ui.skel_sel == key))
        op.key = key
        if note:
            notes.label(text=tr(note), icon=_ICON.get(kind, 'BLANK1'), translate=False)
        else:
            notes.label(text="")
    foot = layout.column(align=True)
    foot.scale_y = 0.8
    legend = foot.row(align=True)
    legend.label(text=tr("컨트롤 생성"), icon=_ICON[sk.OK], translate=False)
    legend.label(text=tr("조건부"), icon=_ICON[sk.LIMIT], translate=False)
    legend.label(text=tr("제외·특수 처리"), icon=_ICON[sk.SKIP], translate=False)


def draw_supported_skeleton(context, layout):
    ui = context.window_manager.riso_ui
    header, body = layout.panel(_PANEL_ID, default_closed=False)
    header.label(text=tr("지원하는 스켈레톤"), translate=False)
    if body is None:
        return
    style, spines = ui.skel_style, int(ui.skel_spines)
    # 토글 글자는 그릴 때 번역(prop_enum + tr) — 열거형 항목 이름은 등록 때 한 번만 번역돼, 언어를 바꿔도
    # 다시 시작 전까진 한국어로 남기 때문
    row = body.row(align=True)
    for ident, label in _STYLE_LABELS:
        row.prop_enum(ui, "skel_style", ident, text=tr(label))
    row = body.row(align=True)
    for ident, label in _SPINE_LABELS:
        row.prop_enum(ui, "skel_spines", ident, text=tr(label))
    # 표기 형식 — 트리 이름만 바꿔 보여 줌(분석기는 이 형식들을 모두 알아봄 — 좌우는 끝 토큰 _l/_L)
    body.prop(ui, "skel_case", text=tr("표기"))
    split = body.split(factor=_IMG_FRAC)
    _image(context, split.column(), spines, ui.skel_sel, _tree_height(sk.rows(style, True, spines)))
    _tree(split.column(), style, spines, ui)
