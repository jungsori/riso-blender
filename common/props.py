# -*- coding: utf-8 -*-
"""common/props.py — 공용 속성: RISO Log(scene.riso_common) · 메인 패널 상태(window_manager.riso_main)."""
import bpy
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, IntProperty, PointerProperty

from .i18n import register_class as _i18n_register


class RISO_LogLine(bpy.types.PropertyGroup):
    # name(내장) = 로그 문장
    level: EnumProperty(items=[("INFO", "Info", ""), ("WARN", "Warn", ""), ("ERROR", "Error", "")], default="INFO")


class RISO_CommonSettings(bpy.types.PropertyGroup):
    log: CollectionProperty(type=RISO_LogLine)
    log_index: IntProperty()
    show_diag_log: BoolProperty(name="Show Diagnostic Log", default=False)


# 최상위 모듈 탭(A안) — 모듈을 붙이면 여기에 한 줄
MODULES = (("BODY", "Body Rig", 'OUTLINER_OB_ARMATURE'), ("RETARGET", "Retarget", 'ANIM'),
           ("PICKER", "Picker", 'RESTRICT_SELECT_OFF'))


class RISO_MainState(bpy.types.PropertyGroup):
    module: EnumProperty(name="Module", default='BODY',
                         items=[(k, n, "", ic, i) for i, (k, n, ic) in enumerate(MODULES)])
    log_open: BoolProperty(name="RISO Log", default=False)


classes = (RISO_LogLine, RISO_CommonSettings, RISO_MainState)


def register():
    for c in classes:
        _i18n_register(c)
    bpy.types.Scene.riso_common = PointerProperty(type=RISO_CommonSettings)
    bpy.types.WindowManager.riso_main = PointerProperty(type=RISO_MainState)


def unregister():
    del bpy.types.WindowManager.riso_main
    del bpy.types.Scene.riso_common
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
