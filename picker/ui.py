# -*- coding: utf-8 -*-
"""picker/ui.py — Picker 모듈 사이드바: Armature 칸 · 지금 탭 정보 · 피커 열기/닫기.
탭 메뉴(File · Settings)는 피커 창 머리줄(header.py), 알림 띠는 피커 화면 위쪽(canvas.py).
banner_text는 캔버스 알림 띠가 쓴다(Maya판 _update_banner)."""
from . import session
from .i18n import tr as ptr
from ..common.i18n import tr


def banner_text(tab):
    """Maya판 _update_banner — (문구, 다시 만들기 가능)."""
    if tab is None:
        return "", False
    if tab.missing:
        return ptr("banner_missing", ns=tab.armature or ptr("ns_none")), False
    if tab.unsupported:
        return ptr("riso_unsupported", v=tab.rig.version if tab.rig else "?"), False
    if tab.stale:
        parts = []
        for reason in tab.stale:
            if reason[0] == "version":
                parts.append(ptr("banner_stale_version", old=reason[1], new=reason[2]))
            elif reason[0] == "new":
                parts.append(ptr("banner_stale_new", n=reason[1]))
        return " ".join(parts), True
    return "", False


def draw(context, layout):
    ui = context.window_manager.riso_pk_ui
    sub = layout.row()
    sub.prop_enum(ui, "tab", 'MANUAL', text=tr("설명서"), icon='HELP')
    sub.prop_enum(ui, "tab", 'PICKER', text="Picker", icon='RESTRICT_SELECT_OFF')
    layout.separator()
    if ui.tab == 'MANUAL':
        from ..common.ui import draw_manual
        from .manual import MANUAL
        draw_manual(layout, MANUAL)
        return
    col = layout.column(align=True)
    col.prop(ui, "rig", text="Armature")
    # 탭 메뉴(File · Settings)와 알림 띠는 피커 창 머리줄·위쪽에 있음 — 사이드바는 열기 전 준비만
    row = layout.row(align=True)
    row.scale_y = 1.4
    row.operator("riso.pk_open", text=tr("피커 열기"), icon='RESTRICT_SELECT_OFF')
    sub = row.row(align=True)
    sub.enabled = bool(session.AREAS)
    sub.operator("riso.pk_close", text=tr("피커 닫기"))
