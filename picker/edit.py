# -*- coding: utf-8 -*-
"""picker/edit.py — 편집(P4): 피커 전용 되돌리기 · 우클릭 메뉴 · 이동 모드 · 버튼 만들기·이름·색·대상·삭제.
규칙은 Maya판 main_window(_record · _step · _targets_for · _on_context · _add_from_selection · _rename ·
_change_color · _replace_targets · _print_targets · _delete_items) 그대로."""
import itertools
import json

import bpy
from bpy.props import FloatVectorProperty, StringProperty

from . import bridge, session
from . import view as V
from .core import model as pmodel
from .core import naming
from .core import selection_rules as SR
from .i18n import tr as ptr
from ..common.log import log

GRID = 4.0                 # Maya ui/item.GRID — 이동·만들기 격자
UNDO_LIMIT = 50            # 탭마다
GROUP_COLOR = "#7D7D7D"    # 사용자 묶음 버튼 기본 색
_IDS = itertools.count(1)


def _redraw():
    from .canvas import redraw_all
    redraw_all()


def _info(msg, level="INFO"):
    try:
        log(bpy.context.scene, msg, level)
    except Exception:  # noqa: BLE001
        print("[RISO Picker]", msg)


# ── 피커 전용 되돌리기(Maya _record · _drop_record · _reset_history · _step) ──
def ensure_history(tab):
    if not hasattr(tab, "undo"):
        tab.undo, tab.redo = [], []
        tab.state_id = next(_IDS)
        tab.saved_id = tab.state_id


def reset_history(tab):
    tab.undo, tab.redo = [], []
    tab.state_id = next(_IDS)
    tab.saved_id = tab.state_id


def mark_saved(tab):
    ensure_history(tab)
    tab.saved_id = tab.state_id
    tab.dirty = False


def record(tab):
    """바꾸기 직전 상태를 기록(다시 실행 기록은 지움)."""
    ensure_history(tab)
    tab.undo.append((json.dumps(tab.doc.to_dict()), tab.page, tab.state_id))
    del tab.undo[:-UNDO_LIMIT]
    tab.redo = []
    tab.state_id = next(_IDS)


def drop_record(tab):
    """끌었지만 제자리 — 방금 기록을 취소."""
    ensure_history(tab)
    if tab.undo:
        _snap, _page, tab.state_id = tab.undo.pop()


def mark_blend_dirty():
    """.blend를 "저장 안 됨"으로 — Blender가 파일 열기·새 파일·종료 때 기본 경고 창을 띄우게."""
    try:
        sc = bpy.context.scene
        sc.riso_picker_edits = (sc.riso_picker_edits + 1) % 1000000
    except (AttributeError, TypeError):
        pass


def changed(tab):
    """편집 뒤 — 수정 표시, 색·대상·글자 폭 다시 계산."""
    ensure_history(tab)
    tab.dirty = tab.state_id != tab.saved_id
    if tab.dirty:
        mark_blend_dirty()
    tab.colors, tab.resolved = {}, {}
    from .canvas import refresh_tab
    refresh_tab(tab)
    _redraw()


def step(tab, back):
    ensure_history(tab)
    src, dst = (tab.undo, tab.redo) if back else (tab.redo, tab.undo)
    if not src:
        return False
    dst.append((json.dumps(tab.doc.to_dict()), tab.page, tab.state_id))
    snap, page, tab.state_id = src.pop()
    tab.doc = pmodel.PickerDocument.from_dict(json.loads(snap))
    tab.page = page
    if tab.rig is not None and tab.rig.supported:
        from .riso import sync as rsync
        tab.stale = rsync.check(tab.doc, tab.rig)
    session.STATE["picked"] = set()
    tab.labels_fitted = True                    # 스냅숏은 맞춘 폭 그대로
    changed(tab)
    return True


# ── 대상 규칙 ─────────────────────────────────────────────────────────
def find_item(tab, item_id):
    page = tab.current_page
    return next((i for i in page.items if i.id == item_id), None) if page else None


def targets_for(tab, item):
    """삭제·색 변경을 함께 적용할 버튼들(Maya _targets_for).
    이동 모드: 골라 둔 버튼들(우클릭한 버튼이 그중 하나일 때) / 평소: 모두 선택으로 강조된 버튼들 —
    컨트롤 하나짜리를 우클릭했으면 묶음 버튼은 뺌 / 그 밖: 그 버튼 하나."""
    if item is None:
        return []
    page = tab.current_page
    picked = session.STATE.get("picked") or set()
    if session.STATE.get("move"):
        if item.id in picked:
            return [i for i in page.items if i.id in picked] or [item]
        return [item]
    selected = set(bridge.current_selection(tab.armature))
    full = lambda i: SR.coverage_state(tab.resolved.get(i.id, i.targets), selected) == SR.FULL  # noqa: E731
    if not full(item):
        return [item]
    single = len(item.targets) == 1
    from .settings import visible
    return [i for i in page.items if visible(tab, i) and full(i) and (not single or len(i.targets) == 1)] or [item]


def fit_width(item):
    """글자에 맞춰 폭(가운데 고정, anchor: left면 왼쪽 끝 고정) — 이름을 바꾸거나 새로 만들 때."""
    if item.shape == "circle":
        return
    from .canvas import _text_w
    w = V.fit_label_width(item.label, _text_w(item.label, V.LABEL_POINT_SIZE * 96.0 / 72.0),
                          script=(item.action == "script"))
    x = item.pos[0] if item.extra.get("anchor") == "left" else item.pos[0] + item.size[0] / 2.0 - w / 2.0
    item.size, item.pos = (w, item.size[1]), (x, item.pos[1])


def selection_from_scene(tab):
    """현재 선택(포즈 본) → (대상 이름들, 아마추어 이름). 탭의 리그 우선, 없으면 활성 아마추어."""
    names = bridge.current_selection(tab.armature) if tab.armature else []
    if names:
        return names, tab.armature
    ob = bpy.context.active_object
    if ob is not None and ob.type == 'ARMATURE':
        return [pb.name for pb in ob.pose.bones if pb.select], ob.name
    return [], ""


def _snap(v):
    return round(v / GRID) * GRID


# ── 우클릭 메뉴 ───────────────────────────────────────────────────────
class RISO_MT_pk_context(bpy.types.Menu):
    bl_idname = "RISO_MT_pk_context"
    bl_label = "RISO Picker"

    def draw(self, context):
        L = self.layout
        L.operator_context = 'INVOKE_DEFAULT'      # 입력 창·색 상자·확인 창을 먼저 띄우게(모달 안에서 열면 바로 실행되던 문제)
        tab = session.active_tab()
        L.operator("riso.pk_move_mode", text=ptr("move_mode"),
                   icon='CHECKBOX_HLT' if session.STATE.get("move") else 'CHECKBOX_DEHLT')
        L.separator()
        item = find_item(tab, session.STATE.get("ctx_item")) if tab else None
        if item is not None:
            script = item.action == "script"
            if script:
                L.operator("riso.pk_edit_script", text=ptr("menu_edit_script"))
            L.operator("riso.pk_rename", text=ptr("menu_rename"))
            L.operator("riso.pk_color", text=ptr("menu_color"))
            if not script:
                L.operator("riso.pk_replace_targets", text=ptr("menu_replace_targets"))
                L.operator("riso.pk_print_targets", text=ptr("menu_print_targets"))
            L.separator()
            L.operator("riso.pk_delete", text=ptr("menu_delete"))
        else:
            L.operator("riso.pk_make_button", text=ptr("menu_make_button"))
            L.operator("riso.pk_make_script", text=ptr("menu_make_script"))
            L.separator()
            L.operator("riso.pk_frame", text=ptr("menu_frame"))


# ── 연산자 ───────────────────────────────────────────────────────────
class _TabOp:
    @classmethod
    def poll(cls, context):
        return session.active_tab() is not None


class RISO_OT_pk_move_mode(_TabOp, bpy.types.Operator):
    bl_idname = "riso.pk_move_mode"
    bl_description = '버튼을 끌어 옮기는 이동 모드를 켜거나 끕니다'
    bl_label = "Move Mode"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        set_move_mode(not session.STATE.get("move"))
        return {'FINISHED'}


def set_move_mode(on):
    session.STATE["move"] = bool(on)
    session.STATE["picked"] = set()
    session.STATE["marquee"] = None
    _redraw()


class RISO_OT_pk_undo(_TabOp, bpy.types.Operator):
    bl_idname = "riso.pk_undo"
    bl_description = '피커 편집을 되돌립니다(자세는 그대로)'
    bl_label = "Undo"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        step(session.active_tab(), True)
        return {'FINISHED'}


class RISO_OT_pk_redo(_TabOp, bpy.types.Operator):
    bl_idname = "riso.pk_redo"
    bl_description = '피커 편집을 다시 실행합니다'
    bl_label = "Redo"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        step(session.active_tab(), False)
        return {'FINISHED'}


class RISO_OT_pk_rename(_TabOp, bpy.types.Operator):
    bl_idname = "riso.pk_rename"
    bl_description = '버튼 이름을 바꿉니다'
    bl_label = "Rename"
    bl_options = {'INTERNAL'}
    label: StringProperty(name="Name", options={'SKIP_SAVE'})
    _asked = False

    def invoke(self, context, event):
        self._asked = True
        item = find_item(session.active_tab(), session.STATE.get("ctx_item"))
        if item is None:
            return {'CANCELLED'}
        self.label = item.label
        return context.window_manager.invoke_props_dialog(self, title=ptr("rename_title"))

    def draw(self, context):
        self.layout.label(text=ptr("rename_label"))
        self.layout.prop(self, "label", text="")

    def execute(self, context):
        tab = session.active_tab()
        item = find_item(tab, session.STATE.get("ctx_item"))
        if item is None or not (self._asked or self.properties.is_property_set("label")):
            return {'CANCELLED'}                   # 입력 창 없이 불리면 빈 이름으로 덮어쓰지 않음
        record(tab)
        item.label = self.label
        fit_width(item)
        changed(tab)
        return {'FINISHED'}


class RISO_OT_pk_color(_TabOp, bpy.types.Operator):
    bl_idname = "riso.pk_color"
    bl_description = '버튼 색을 바꿉니다(고르면 컨트롤 색 따르기가 꺼집니다)'
    bl_label = "Change Color"
    bl_options = {'INTERNAL'}
    color: FloatVectorProperty(name="Color", subtype='COLOR_GAMMA', size=3, min=0.0, max=1.0,
                               options={'SKIP_SAVE'})
    _asked = False

    def invoke(self, context, event):
        self._asked = True
        tab = session.active_tab()
        item = find_item(tab, session.STATE.get("ctx_item"))
        if item is None:
            return {'CANCELLED'}
        self.color = V.hex_rgb(tab.colors.get(item.id) or item.color)
        return context.window_manager.invoke_props_dialog(self, title=ptr("menu_color"))

    def execute(self, context):
        tab = session.active_tab()
        item = find_item(tab, session.STATE.get("ctx_item"))
        if item is None or not (self._asked or self.properties.is_property_set("color")):
            return {'CANCELLED'}                   # 색 상자 없이 불리면 검정으로 덮어쓰지 않음
        hx = "#%02X%02X%02X" % tuple(int(round(c * 255)) for c in self.color)
        record(tab)
        for it in targets_for(tab, item):
            it.color, it.color_link = hx, False          # 직접 고른 색이 우선 — 컨트롤 색 따르기를 끔
        changed(tab)
        return {'FINISHED'}


class RISO_OT_pk_replace_targets(_TabOp, bpy.types.Operator):
    bl_idname = "riso.pk_replace_targets"
    bl_description = '이 버튼의 대상을 지금 선택한 컨트롤로 바꿉니다'
    bl_label = "Replace Targets with Selection"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        tab = session.active_tab()
        item = find_item(tab, session.STATE.get("ctx_item"))
        names, _arm = selection_from_scene(tab)
        if item is None or not names:
            self.report({'WARNING'}, ptr("warn_no_selection"))
            return {'CANCELLED'}
        record(tab)
        item.targets = names
        if len(names) != 1:
            item.color_link = False                      # 묶음이 되면 컨트롤 색 대신 버튼 색
        changed(tab)
        return {'FINISHED'}


class RISO_OT_pk_print_targets(_TabOp, bpy.types.Operator):
    bl_idname = "riso.pk_print_targets"
    bl_description = '이 버튼의 대상 컨트롤을 RISO Log에 출력합니다'
    bl_label = "Print Targets"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        item = find_item(session.active_tab(), session.STATE.get("ctx_item"))
        if item is None:
            return {'CANCELLED'}
        _info(ptr("info_targets", label=item.label or item.id, n=len(item.targets)))
        for t in item.targets:
            _info("    " + t)
        return {'FINISHED'}


class RISO_OT_pk_delete(_TabOp, bpy.types.Operator):
    bl_idname = "riso.pk_delete"
    bl_description = '버튼을 지웁니다'
    bl_label = "Delete"
    bl_options = {'INTERNAL'}

    def _items(self):
        tab = session.active_tab()
        if session.STATE.get("move") and session.STATE.get("ctx_item") is None:
            picked = session.STATE.get("picked") or set()
            return [i for i in tab.current_page.items if i.id in picked]
        return targets_for(tab, find_item(tab, session.STATE.get("ctx_item")))

    def invoke(self, context, event):
        n = len(self._items())
        if not n:
            return {'CANCELLED'}
        return context.window_manager.invoke_confirm(self, event, title=ptr("confirm_title"),
                                                     message=ptr("confirm_delete", n=n))

    def execute(self, context):
        tab = session.active_tab()
        items = self._items()
        if not items:
            return {'CANCELLED'}
        record(tab)
        for it in items:
            tab.current_page.remove(it.id)
        session.STATE["picked"] = set()
        changed(tab)
        return {'FINISHED'}


class RISO_OT_pk_make_button(_TabOp, bpy.types.Operator):
    bl_idname = "riso.pk_make_button"
    bl_description = '지금 선택한 컨트롤로 버튼을 만듭니다'
    bl_label = "Create Button from Selection"
    bl_options = {'INTERNAL'}
    label: StringProperty(name="Name", options={'SKIP_SAVE'})

    def invoke(self, context, event):
        tab = session.active_tab()
        names, _arm = selection_from_scene(tab)
        if not names:
            self.report({'WARNING'}, ptr("warn_no_selection"))
            return {'CANCELLED'}
        self.label = naming.leaf_name(names[0]) if len(names) == 1 else ptr("group_default")
        return context.window_manager.invoke_props_dialog(self, title=ptr("button_make_title"))

    def draw(self, context):
        self.layout.label(text=ptr("rename_label"))
        self.layout.prop(self, "label", text="")

    def execute(self, context):
        tab = session.active_tab()
        names, arm = selection_from_scene(tab)
        if not names:
            self.report({'WARNING'}, ptr("warn_no_selection"))
            return {'CANCELLED'}
        single = len(names) == 1
        label = self.label.strip() or (naming.leaf_name(names[0]) if single else ptr("group_default"))
        if arm and not tab.armature and not tab.is_riso:
            tab.armature = arm                         # 아직 대상을 안 정한 판이면 고른 대상의 아마추어로
        cx, cy = session.STATE.get("ctx_pos") or (0.0, 0.0)
        x, y = _snap(cx), _snap(cy)
        record(tab)
        if tab.current_page is None:
            tab.doc.pages.append(pmodel.PickerPage(pmodel.DEFAULT_PAGE_NAME))
        item = pmodel.PickerItem(tab.doc.next_item_id(), label=label, targets=names, pos=(x - 12, y - 9),
                                 size=(24, 18), color=pmodel.DEFAULT_COLOR if single else GROUP_COLOR,
                                 color_link=single, user=True)
        fit_width(item)
        tab.current_page.items.append(item)
        changed(tab)
        self.report({'INFO'}, ptr("status_button_made", label=label, n=len(names)))
        return {'FINISHED'}


class RISO_OT_pk_make_script(_TabOp, bpy.types.Operator):
    # 빈 곳 우클릭 > 스크립트 버튼 만들기 — 빈 스크립트를 Text Editor에 열고, '버튼에 적용'을 누르면 그 자리에 버튼.
    bl_description = "스크립트 버튼을 만듭니다 — 코드는 Text Editor에서 쓰고 '버튼에 적용'을 누릅니다"
    bl_idname = "riso.pk_make_script"
    bl_label = "Create Script Button"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        from .script import open_editor
        open_editor(context, session.active_tab(), None, session.STATE.get("ctx_pos"))
        return {'FINISHED'}


class RISO_OT_pk_edit_script(_TabOp, bpy.types.Operator):
    # 스크립트 버튼 우클릭 > 스크립트 편집 — 그 코드를 Text Editor에 엶.
    bl_description = '이 버튼의 스크립트를 Text Editor에서 엽니다'
    bl_idname = "riso.pk_edit_script"
    bl_label = "Edit Script"
    bl_options = {'INTERNAL'}

    def execute(self, context):
        from .script import open_editor
        tab = session.active_tab()
        item = find_item(tab, session.STATE.get("ctx_item"))
        if item is None:
            return {'CANCELLED'}
        open_editor(context, tab, item)
        return {'FINISHED'}


classes = (RISO_MT_pk_context, RISO_OT_pk_move_mode, RISO_OT_pk_undo, RISO_OT_pk_redo, RISO_OT_pk_rename,
           RISO_OT_pk_color, RISO_OT_pk_replace_targets, RISO_OT_pk_print_targets, RISO_OT_pk_delete,
           RISO_OT_pk_make_button, RISO_OT_pk_make_script, RISO_OT_pk_edit_script)


def register():
    from ..common.i18n import register_class
    for c in classes:
        register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
