# -*- coding: utf-8 -*-
"""common/panel.py — RISO 메인 패널: 최상위 모듈 탭(Body Rig · Retarget …) + 고른 모듈 화면 + RISO Log(공용).
모듈을 붙이면 common/props.py MODULES에 한 줄, 아래 _DRAW에 그리는 함수 하나."""
import bpy

from .i18n import tr


class RISO_UL_log(bpy.types.UIList):
    _ICON = {"INFO": 'INFO', "WARN": 'ERROR', "ERROR": 'CANCEL'}

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        layout.label(text=item.name, icon=self._ICON.get(item.level, 'INFO'))


def draw_log(layout, context):
    """RISO Log — 패널 안의 접는 줄(하위 패널은 바탕이 한 단계 어두운 상자가 생겨서)."""
    ui = context.window_manager.riso_main
    cm = context.scene.riso_common
    head = layout.row(align=True)
    arrow = head.row(align=True)
    arrow.alignment = 'LEFT'
    arrow.prop(ui, "log_open", text="RISO Log", emboss=False, icon='DOWNARROW_HLT' if ui.log_open else 'RIGHTARROW')
    if not ui.log_open:
        return
    layout.template_list("RISO_UL_log", "", cm, "log", cm, "log_index", rows=5)
    row = layout.row(align=True)
    row.operator("riso.save_log", text=tr("로그 저장"), icon='EXPORT')
    row.operator("riso.clear_log", text=tr("로그 비우기"), icon='TRASH')


def _draw_body(context, layout):
    from ..body_rig.ui.panels import BodyUI
    BodyUI().draw(context, layout)


def _draw_retarget(context, layout):
    from ..retarget.ui import draw
    draw(context, layout)


def _draw_picker(context, layout):
    from ..picker.ui import draw
    draw(context, layout)


_DRAW = {"BODY": _draw_body, "RETARGET": _draw_retarget, "PICKER": _draw_picker}


class RISO_PT_main(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "RISO"
    bl_label = "RISO Rig"

    def draw(self, context):
        layout = self.layout
        ui = context.window_manager.riso_main
        top = layout.row()
        top.scale_y = 1.2
        top.prop(ui, "module", expand=True)               # 최상위 모듈 탭(A안)
        layout.separator(factor=0.5)
        _DRAW[ui.module](context, layout)
        layout.separator(factor=0.8)
        draw_log(layout, context)


classes = (RISO_UL_log, RISO_PT_main)


def register():
    from .i18n import register_class
    for c in classes:
        register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
