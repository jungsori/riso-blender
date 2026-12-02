# -*- coding: utf-8 -*-
"""picker/settings.py — Settings(P6): Addbone 보이기 · 배경 이미지 지정·지우기.
규칙은 Maya판 main_window(_opts · _effective_targets · _has_addbone · _toggle_addbone_visible ·
_bg_target_rect · _set_bg_image · _clear_bg_image) 그대로. 이미지 형식 처리는 core/background.py(Maya판 그대로)."""
import base64
import hashlib
import os
import tempfile

import bpy
from bpy.props import StringProperty
from bpy_extras.io_utils import ImportHelper

from . import session
from . import view as V
from .core import background as pbg
from .core import model as pmodel
from .i18n import tr as ptr
from .riso import template as rtemplate


# ── Addbone 보이기 ─────────────────────────────────────────────────────
def opts(tab):
    stored = ((tab.doc.extra.get("riso") or {}).get("options") or {}) if tab else {}
    return {"addbone_visible": bool(stored.get("addbone_visible", True))}


def set_opt(tab, key, value):
    riso = tab.doc.extra.setdefault("riso", {})
    riso.setdefault("options", {})[key] = bool(value)


def is_addbone(item):
    return item.extra.get(rtemplate.TAG_KEY) == rtemplate.TAG_ADDBONE


def visible(tab, item):
    """Addbone 표시를 끄면 Addbone 버튼은 숨김(지우지 않아 위치·색 유지)."""
    return not (is_addbone(item) and not opts(tab)["addbone_visible"])


def visible_pages(tab):
    """보이는 페이지 번호들 — Addbone 표시를 끄면 Addbone 페이지 탭도 숨김."""
    hide_ab = not opts(tab)["addbone_visible"]
    idx = [i for i, p in enumerate(tab.doc.pages) if not (hide_ab and p.name == rtemplate.ADDBONE_PAGE)]
    return idx or [0]


def effective_targets(tab, item, names):
    """All 버튼은 Addbone을 숨기면 Addbone 컨트롤을 빼고 선택."""
    if item.extra.get(rtemplate.ROLE_KEY) == rtemplate.ROLE_ALL and not opts(tab)["addbone_visible"]:
        hidden = set()
        for it in tab.doc.all_items():
            if is_addbone(it):
                hidden.update(tab.resolved.get(it.id, it.targets))
        return [t for t in names if t not in hidden]
    return names


def has_addbone(tab):
    if tab is None:
        return False
    if tab.rig is not None and (tab.rig.addbone or tab.rig.globals.get("addbone_set")):
        return True
    return any(is_addbone(i) for i in tab.doc.all_items())


def default_addbone_visible(context):
    """새 RISO 피커의 기본값 — 마지막으로 쓴 값(Maya판 optionVar)."""
    from ..common.ui import prefs
    p = prefs(context)
    return bool(getattr(p, "picker_addbone_visible", True)) if p is not None else True


class RISO_OT_pk_addbone_visible(bpy.types.Operator):
    bl_idname = "riso.pk_addbone_visible"
    bl_description = 'Addbone 버튼과 Addbone 페이지를 보이거나 숨깁니다(숨기면 All 버튼도 Addbone 컨트롤을 빼고 선택)'
    bl_label = "Addbone Visible"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return has_addbone(session.active_tab())

    def execute(self, context):
        from . import edit
        from ..common.ui import prefs
        tab = session.active_tab()
        on = not opts(tab)["addbone_visible"]
        edit.record(tab)
        set_opt(tab, "addbone_visible", on)
        p = prefs(context)
        if p is not None and hasattr(p, "picker_addbone_visible"):
            p.picker_addbone_visible = on
        pages = visible_pages(tab)
        if tab.page not in pages:
            tab.page = pages[0]
        tab.view.auto_fit = True
        session.STATE["picked"] = set()
        edit.changed(tab)
        return {'FINISHED'}


# ── 배경 이미지 ───────────────────────────────────────────────────────
def target_rect(tab, page):
    """새 이미지를 맞출 자리: 지금 배경(기본 그림)의 범위 → 버튼들의 범위(+20 여백) → 없음."""
    rect = None
    for sh in page.background or []:
        if sh.get("type") == "image":
            continue
        rect = V._union(rect, V.shape_rect(sh))
    if rect is None:
        for it in page.items:
            rect = V._union(rect, (it.pos[0], it.pos[1], it.size[0], it.size[1]))
        if rect is not None:
            rect = (rect[0] - 20, rect[1] - 20, rect[2] + 40, rect[3] + 40)
    return rect


def apply_image(tab, path):
    """→ 오류 문구 또는 None."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except (IOError, OSError) as exc:
        return ptr("bg_read_failed", err=exc)
    size = V.image_size(raw)
    if size is None:
        return ptr("bg_not_image", path=path)
    page = tab.current_page
    old = pbg.restore(page.background)                      # 이미 이미지가 있으면 원래 배경 기준
    target = target_rect(tab, pmodel.PickerPage(page.name, background=old)) or (0.0, 0.0, float(size[0]), float(size[1]))
    rect = pbg.fit_rect(size[0], size[1], target)
    from . import edit
    edit.record(tab)
    page.background = [pbg.make_entry(raw, path, rect, old)]
    edit.changed(tab)
    return None


def image_file(entry):
    """JSON 안 base64 이미지 → 임시 파일 경로(같은 내용이면 다시 쓰지 않음). 그리기용."""
    data = entry.get("data") or ""
    if not data:
        return None
    key = hashlib.sha1(data.encode("ascii")).hexdigest()[:16]
    ext = "jpg" if entry.get("format") == "jpg" else "png"
    path = os.path.join(bpy.app.tempdir or tempfile.gettempdir(), "riso_picker_bg_%s.%s" % (key, ext))
    if not os.path.isfile(path):
        try:
            with open(path, "wb") as f:
                f.write(base64.b64decode(data))
        except (OSError, ValueError):
            return None
    return path


class RISO_OT_pk_bg_set(bpy.types.Operator, ImportHelper):
    bl_idname = "riso.pk_bg_set"
    bl_description = '지금 페이지의 배경을 이미지(PNG·JPG)로 바꿉니다 — 이미지는 피커 파일 안에 함께 저장됩니다'
    bl_label = "Set Background Image"
    bl_options = {'INTERNAL'}
    filter_glob: StringProperty(default="*.png;*.jpg;*.jpeg", options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return session.active_tab() is not None

    def execute(self, context):
        path = self.filepath
        try:
            big = os.path.getsize(path) > pbg.SIZE_WARN_BYTES
        except OSError:
            big = False
        if big:                                              # 2MB가 넘으면 한 번 묻기
            bpy.ops.riso.pk_bg_apply('INVOKE_DEFAULT', filepath=path)
            return {'FINISHED'}
        err = apply_image(session.active_tab(), path)
        if err:
            self.report({'ERROR'}, err)
            return {'CANCELLED'}
        return {'FINISHED'}


class RISO_OT_pk_bg_apply(bpy.types.Operator):
    # 큰 이미지 확인 뒤 넣기.
    bl_description = ""          # 툴팁 없음(개발 메모가 툴팁으로 새지 않게)
    bl_idname = "riso.pk_bg_apply"
    bl_description = '큰 배경 이미지를 피커 파일에 넣습니다'
    bl_label = "Use Large Image"
    bl_options = {'INTERNAL'}
    filepath: StringProperty(options={'SKIP_SAVE'})

    def invoke(self, context, event):
        try:
            mb = "%.1f" % (os.path.getsize(self.filepath) / 1048576.0)
        except OSError:
            mb = "?"
        return context.window_manager.invoke_confirm(self, event, title=ptr("confirm_title"),
                                                     message=ptr("bg_too_big", mb=mb))

    def execute(self, context):
        err = apply_image(session.active_tab(), self.filepath)
        if err:
            self.report({'ERROR'}, err)
            return {'CANCELLED'}
        return {'FINISHED'}


class RISO_OT_pk_bg_clear(bpy.types.Operator):
    bl_idname = "riso.pk_bg_clear"
    bl_description = '지금 페이지의 배경 이미지를 지우고 원래 배경으로 되돌립니다'
    bl_label = "Clear Background Image"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        tab = session.active_tab()
        return tab is not None and tab.current_page is not None and pbg.image_entry(tab.current_page.background) is not None

    def execute(self, context):
        from . import edit
        tab = session.active_tab()
        page = tab.current_page
        edit.record(tab)
        page.background = pbg.restore(page.background)
        edit.changed(tab)
        return {'FINISHED'}


classes = (RISO_OT_pk_addbone_visible, RISO_OT_pk_bg_set, RISO_OT_pk_bg_apply, RISO_OT_pk_bg_clear)


def register():
    from ..common.i18n import register_class
    for c in classes:
        register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
