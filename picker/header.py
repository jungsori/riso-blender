# -*- coding: utf-8 -*-
"""picker/header.py — 피커 영역의 머리줄을 Maya판 메뉴 막대처럼(File · Settings + Armature 칸).

이미지 에디터 머리줄(IMAGE_HT_header.draw)을 **피커 영역일 때만** 우리 그리기로 바꾸고, 그 밖의 이미지
에디터는 원래 머리줄 그대로 그린다. 애드온을 끄면 원래 함수로 되돌린다.
"""
import bpy

from . import session
from .i18n import tr as ptr
from ..common.i18n import tr

_KEY = "_riso_picker_orig_draw"          # 원래 머리줄 그리기 — 클래스에 보관(모듈을 다시 읽어도 잃지 않게)


def _is_picker(context):
    a = context.area
    return a is not None and a.as_pointer() in session.AREAS


class RISO_MT_pk_file(bpy.types.Menu):
    # Maya판 File: New Tab · Open / Undo · Redo / Save · Save As / Rename Tab · Close Tab / Frame All.
    bl_description = ""          # 툴팁 없음(개발 메모가 툴팁으로 새지 않게)
    bl_idname = "RISO_MT_pk_file"
    bl_label = "File"

    def draw(self, context):
        L = self.layout
        L.operator_context = 'INVOKE_DEFAULT'      # 파일 창·확인 창을 먼저 띄우게
        L.operator("riso.pk_new_tab", text=ptr("file_new_tab"))
        L.operator("riso.pk_open_json", text=ptr("file_open"))
        L.separator()
        L.operator("riso.pk_undo", text=ptr("menu_undo"))
        L.operator("riso.pk_redo", text=ptr("menu_redo"))
        L.separator()
        L.operator("riso.pk_save", text=ptr("file_save"))
        L.operator("riso.pk_save_as", text=ptr("file_save_as"))
        L.separator()
        L.operator("riso.pk_rename_tab", text=ptr("picker_rename_tab"))
        L.operator("riso.pk_close_tab", text=ptr("file_close_tab"))
        L.separator()
        L.operator("riso.pk_frame", text=ptr("menu_frame"))


class RISO_MT_pk_window(bpy.types.Menu):
    # Maya판 Window(도킹 위치, 고른 위치를 기억) — Blender판: Properties 위 · Properties 왼쪽 · 도킹 해제.
    bl_description = ""          # 툴팁 없음(개발 메모가 툴팁으로 새지 않게)
    bl_idname = "RISO_MT_pk_window"
    bl_label = "Window"

    def draw(self, context):
        from .canvas import dock_mode
        L = self.layout
        cur = dock_mode(context)
        for key, label in (("CHANNEL", tr("Properties 위에 도킹")), ("PROPS_LEFT", tr("Properties 왼쪽에 도킹")),
                           ("FLOAT", ptr("dock_float"))):
            L.operator("riso.pk_dock", text=label,
                       icon='RADIOBUT_ON' if cur == key else 'RADIOBUT_OFF').where = key


class RISO_MT_pk_settings(bpy.types.Menu):
    # Maya판 Settings: Addbone 보이기(체크) / 배경 이미지 지정 · 지우기(지금 페이지).
    bl_description = ""          # 툴팁 없음(개발 메모가 툴팁으로 새지 않게)
    bl_idname = "RISO_MT_pk_settings"
    bl_label = "Settings"

    def draw(self, context):
        from .settings import opts
        L = self.layout
        L.operator_context = 'INVOKE_DEFAULT'
        tab = session.active_tab()
        on = opts(tab)["addbone_visible"] if tab else True
        L.operator("riso.pk_addbone_visible", text=ptr("opt_addbone_visible"),
                   icon='CHECKBOX_HLT' if on else 'CHECKBOX_DEHLT')
        L.separator()
        L.operator("riso.pk_bg_set", text=ptr("menu_bg_set"))
        L.operator("riso.pk_bg_clear", text=ptr("menu_bg_clear"))


class RISO_MT_pk_tab(bpy.types.Menu):
    # 피커 탭 우클릭 — Maya판과 같이 이름 바꾸기 · 닫기(영어 고정 항목)
    bl_description = ""
    bl_idname = "RISO_MT_pk_tab"
    bl_label = "Tab"

    def draw(self, context):
        L = self.layout
        L.operator_context = 'INVOKE_DEFAULT'
        L.operator("riso.pk_rename_tab", text=ptr("picker_rename_tab"))
        L.operator("riso.pk_close_tab", text=ptr("file_close_tab"))


class RISO_MT_pk_language(bpy.types.Menu):
    # Maya판 Language — RISO 공용 언어(Plugin Setting 맨 위와 같은 값).
    bl_description = ""          # 툴팁 없음(개발 메모가 툴팁으로 새지 않게)
    bl_idname = "RISO_MT_pk_language"
    bl_label = "Language"

    def draw(self, context):
        from ..common.ui import prefs
        p = prefs(context)
        if p is not None:
            self.layout.props_enum(p, "language")


class RISO_OT_pk_frame(bpy.types.Operator):
    # 전체 보기(F · Home과 같음).
    bl_description = '버튼이 모두 보이게 맞춥니다(F · Home)'
    bl_idname = "riso.pk_frame"
    bl_label = "Frame All"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        from . import canvas, view as V
        tab = session.active_tab()
        if tab is None:
            return {'CANCELLED'}
        for w in context.window_manager.windows:
            for a in w.screen.areas:
                if a.as_pointer() in session.AREAS:
                    r = next((x for x in a.regions if x.type == 'WINDOW'), None)
                    if r is not None:
                        L = canvas.layout(r)
                        tab.view.fit(V.page_rect(tab.current_page), L["W"], L["ch"])
                        tab.fitted_for = (tab.page, int(L["W"]), int(L["ch"]))
                    a.tag_redraw()
        return {'FINISHED'}


def draw_picker_header(self, context):
    L = self.layout
    L.template_header()                                   # 편집기 종류(피커를 다른 편집기로 바꿀 때)
    L.menu("RISO_MT_pk_file", text="File")
    L.menu("RISO_MT_pk_window", text="Window")
    L.menu("RISO_MT_pk_settings", text="Settings")
    L.menu("RISO_MT_pk_language", text="Language")
    L.separator()
    L.prop(context.window_manager.riso_pk_ui, "rig", text="")
    L.separator_spacer()
    L.operator("riso.pk_close", text=tr("피커 닫기"), icon='X', emboss=False)


def _draw(self, context):
    if _is_picker(context):
        draw_picker_header(self, context)
        return
    orig = getattr(bpy.types.IMAGE_HT_header, _KEY, None)
    if orig is not None:
        orig(self, context)


classes = (RISO_MT_pk_file, RISO_MT_pk_window, RISO_MT_pk_settings, RISO_MT_pk_tab, RISO_MT_pk_language,
           RISO_OT_pk_frame)


def register():
    from ..common.i18n import register_class
    for c in classes:
        register_class(c)
    hdr = bpy.types.IMAGE_HT_header
    if not hasattr(hdr, _KEY):
        setattr(hdr, _KEY, hdr.draw)
    hdr.draw = _draw


def unregister():
    hdr = bpy.types.IMAGE_HT_header
    orig = getattr(hdr, _KEY, None)
    if orig is not None:
        hdr.draw = orig
        delattr(hdr, _KEY)
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
