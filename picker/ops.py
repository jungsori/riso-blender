# -*- coding: utf-8 -*-
"""picker/ops.py — 탭 흐름(Maya판 main_window의 _attach_rig · _new_tab · _load · _save · _rebuild_riso_tab ·
_close_tab · 탭 이름)과 사이드바 연산자. 문구는 Maya판 strings.py 키 그대로(ptr)."""
import os
import traceback

import bpy
from bpy.props import StringProperty
from bpy_extras.io_utils import ExportHelper, ImportHelper

from . import detector, session
from .core import fileio
from .i18n import tr as ptr
from .riso import sync as rsync
from .riso import template
from ..common.log import log


def _info(msg, level="INFO"):
    try:
        log(bpy.context.scene, msg, level)
    except Exception:  # noqa: BLE001
        print("[RISO Picker]", msg)


def redraw():
    from .canvas import redraw_all
    redraw_all()


# ── 리그 파일 · 리그 연결 ──────────────────────────────────────────────
def rig_blend_file(name):
    """피커 JSON 기준 파일 — 링크·오버라이드 리그면 원본 .blend, 장면 안 리그면 지금 .blend(곧 리그 파일)."""
    f = detector.rig_file(name)
    if f:
        return f
    ob = bpy.context.scene.objects.get(name) if name else None
    if ob is not None and bpy.data.filepath:
        return bpy.data.filepath
    return None


# ── 피커 JSON 이름(Blender판 전용) ────────────────────────────────────
# Maya판은 네임스페이스로 리그를 구분하지만 Blender는 한 .blend에 리그가 여럿일 수 있어
# '{파일}.riso_picker.json' 하나로는 서로 덮어쓴다 → '{파일}.{원본 리그 이름}.riso_picker.json'.
# 링크·오버라이드는 장면 이름(.001 등)이 아니라 원본 파일 안의 이름을 써서, 같은 캐릭터를
# 여러 번 불러와도 한 파일을 함께 쓴다. 코어(riso/sync.default_json_path)는 Maya판 그대로 둔다.
def rig_source_name(name):
    """리그의 원본 이름 — 오버라이드면 참조한 링크 원본의 이름, 아니면 오브젝트 이름."""
    ob = detector._get(name) if name else None
    if ob is None:
        return name or ""
    ol = ob.override_library
    if ol is not None and ol.reference is not None:
        return ol.reference.name
    return ob.name


def riso_json_path(name):
    """RISO 리그 피커 JSON 경로(리그 파일을 모르면 None)."""
    legacy = rsync.default_json_path(rig_blend_file(name))
    if not legacy:
        return None
    key = "".join(c if (c.isalnum() or c in "-_") else "_" for c in rig_source_name(name)) or "rig"
    return legacy[:-len(rsync.SUFFIX)] + "." + key + rsync.SUFFIX


def _legacy_json_for(name):
    """0.20.5까지의 이름('{파일}.riso_picker.json') — 있으면 그 경로."""
    p = rsync.default_json_path(rig_blend_file(name))
    return p if p and os.path.isfile(p) else None


def _fits_rig(doc, armature):
    """예전 이름 JSON이 이 리그 것인지 — 버튼 대상이 모두 이 리그에 있으면 그렇다고 봄
    (한 파일의 다른 리그 피커를 잘못 불러오지 않게)."""
    from . import bridge
    targets = {t for it in doc.all_items() for t in it.targets}
    return bool(targets) and all(bridge.resolve(armature, [t]) for t in targets)


def build_riso_doc(rig):
    """새 RISO 피커 — 마지막으로 쓴 Addbone 설정을 기본값으로(Maya판 _build_riso_doc)."""
    from .settings import default_addbone_visible
    doc = template.build_document(rig)
    doc.extra.setdefault("riso", {})["options"] = {"addbone_visible": default_addbone_visible(bpy.context)}
    return doc


def attach_rig(tab):
    """Maya판 _attach_rig — 탭의 아마추어에서 RISO 리그를 찾아 연결. 빈 탭이면 피커를 만들고
    (리그 파일 옆 JSON이 있으면 불러옴), 버튼이 이미 있으면 배치는 그대로 두고 리그와의 차이만 확인."""
    try:
        rig = detector.find_rig(tab.armature) if tab.armature else None
    except Exception:  # noqa: BLE001 — 판별 실패가 피커 전체를 막지 않게
        traceback.print_exc()
        rig = None
    riso_doc = bool(tab.doc.extra.get("riso"))
    tab.rig = rig
    tab.unsupported = bool(rig is not None and not rig.supported)
    tab.missing = rig is None and riso_doc
    tab.stale = []
    if rig is None or not rig.supported:
        return
    path = riso_json_path(rig.namespace)
    if not any(True for _ in tab.doc.all_items()):
        ns = rig.namespace or ptr("ns_none")
        src = path if (path and os.path.isfile(path)) else None
        legacy = None if src else _legacy_json_for(rig.namespace)
        if src or legacy:
            try:
                doc = fileio.load(src or legacy)
                if src is None and not _fits_rig(doc, rig.namespace):
                    doc = None                          # 같은 파일의 다른 리그 피커 — 쓰지 않음
                if doc is None:
                    tab.doc = build_riso_doc(rig)
                else:
                    tab.doc = doc
                    _info(ptr("riso_tab_loaded", ns=ns, path=src or legacy))
                    if src is None:
                        from ..common.i18n import tr
                        _info(tr("예전 이름의 피커 파일을 불러왔습니다. 저장하면 새 이름으로 저장됩니다: {p0}", p0=path))
                    from .script import notice_scripts
                    notice_scripts(tab.doc, src or legacy)
            except fileio.PickerFileError as exc:
                _info(ptr("riso_tab_load_failed", ns=ns, err=exc), "WARN")
                tab.doc = build_riso_doc(rig)
        else:
            tab.doc = build_riso_doc(rig)
        tab.page = 0
        tab.path = path                     # 아직 파일이 없어도 저장하면 여기에 씀
        tab.reset_view()
        from .edit import reset_history
        reset_history(tab)
    elif not tab.path:
        tab.path = path
    tab.stale = rsync.check(tab.doc, rig)


def new_tab(armature):
    tab = session.Tab(armature=armature)
    session.TABS.append(tab)
    attach_rig(tab)
    session.ensure_default_name(tab)
    session.STATE["active"] = len(session.TABS) - 1
    session.save_session(bpy.context.scene)
    return tab


def rebuild(tab):
    """알림 띠의 '다시 만들기' — 리그가 바뀌었을 때 배치를 새로(직접 만든 버튼·배경 이미지는 유지)."""
    if tab is None or tab.rig is None or tab.missing or tab.unsupported:
        return 0
    from .edit import record, ensure_history
    record(tab)                                             # 다시 만들기도 되돌릴 수 있게(Maya판)
    opts = dict((tab.doc.extra.get("riso") or {}).get("options") or {"addbone_visible": True})
    new_doc = template.build_document(tab.rig)
    new_doc.extra["riso"]["options"] = opts
    tab.doc, kept = session.carry_user_items(tab.doc, new_doc)
    tab.page, tab.stale = 0, []
    ensure_history(tab)
    tab.dirty = tab.state_id != tab.saved_id
    tab.reset_view()
    msg = ptr("riso_rebuilt", ns=tab.armature or ptr("ns_none"), n=sum(1 for _ in tab.doc.all_items()))
    _info(msg)
    return kept


def load_into(tab, path):
    """Maya판 _load — JSON을 탭에 불러오고 리그와 비교."""
    try:
        doc = fileio.load(path)
    except fileio.SchemaVersionError as exc:
        return ptr("err_schema", v=exc.found)
    except fileio.PickerFileError as exc:
        return ptr("err_load", err=exc)
    from .script import notice_scripts
    notice_scripts(doc, path)
    tab.doc, tab.path, tab.page, tab.dirty = doc, path, 0, False
    tab.reset_view()
    from .edit import reset_history
    reset_history(tab)
    attach_rig(tab)
    session.save_session(bpy.context.scene)
    _info(ptr("info_opened", path=path))
    return None


def save_to(tab, path):
    try:
        fileio.save(tab.doc, path)
    except (fileio.PickerFileError, OSError, IOError) as exc:
        return ptr("err_save", err=exc) + "\n" + ptr("err_save_hint")
    tab.path = path
    from .edit import mark_saved
    mark_saved(tab)                                         # 저장한 상태로 되돌아오면 * 가 사라지게
    session.save_session(bpy.context.scene)
    _info(ptr("info_saved", path=path))
    return None


def fallback_path(tab):
    """저장 위치가 없는 탭 — RISO 탭은 리그 파일 옆 기본 규칙, 일반 탭은 .blend 옆 '{탭 이름}.json'
    (탭 이름이 그대로 보이게). .blend도 저장 안 됐으면 None."""
    if tab.is_riso and tab.armature:
        p = riso_json_path(tab.armature)
        if p:
            return p
    if not bpy.data.filepath:
        return None
    safe = "".join(c if (c.isalnum() or c in "-_.") else "_" for c in (tab.display_name() or "picker"))
    return os.path.join(os.path.dirname(bpy.data.filepath), safe + ".json")


def save_dirty_tabs():
    """수정된 피커 탭을 모두 저장(저장 위치가 없으면 .blend 옆). → (저장한 수, 실패 문구들)"""
    n, errs = 0, []
    for tab in session.TABS:
        if not tab.dirty:
            continue
        path = tab.path or fallback_path(tab)
        if not path:
            errs.append(tab.display_name())
            continue
        err = save_to(tab, path)
        if err:
            errs.append("%s — %s" % (tab.display_name(), err))
        else:
            n += 1
    return n, errs


def restore_session(scene):
    """장면에 기억된 탭을 다시 연다(Maya판 _restore_session)."""
    for entry in session.load_session(scene):
        tab = session.Tab(armature=entry.get("armature") or "")
        tab.custom_name = entry.get("name") or None
        path = entry.get("path") or ""
        if path and os.path.isfile(path):
            try:
                tab.doc, tab.path = fileio.load(path), path
            except fileio.PickerFileError:
                pass
        session.TABS.append(tab)
        attach_rig(tab)
    for t in session.TABS:
        session.ensure_default_name(t)


def armature_for_new_tab(context):
    """New Tab 대상 — 사이드바 Armature 칸, 비어 있으면 활성 오브젝트(스킨 뼈대면 그 컨트롤 리그)."""
    name = context.window_manager.riso_pk_ui.rig
    if name:
        return name
    ob = context.active_object
    if ob is None or ob.type != 'ARMATURE':
        return ""
    if detector.is_rig(ob):
        return ob.name
    from ..common.link import rig_of
    rig = rig_of(ob)
    return rig.name if (rig is not None and detector.is_rig(rig)) else ob.name


# ── 연산자 ───────────────────────────────────────────────────────────
class RISO_OT_pk_new_tab(bpy.types.Operator):
    bl_idname = "riso.pk_new_tab"
    bl_label = "New Tab"
    bl_description = "Armature 칸(비어 있으면 활성 아마추어)으로 피커 탭을 만듭니다. RISO 리그면 피커를 자동으로 만듭니다"

    def execute(self, context):
        new_tab(armature_for_new_tab(context))
        redraw()
        return {'FINISHED'}


class RISO_OT_pk_close_tab(bpy.types.Operator):
    bl_idname = "riso.pk_close_tab"
    bl_description = '지금 피커 탭을 닫습니다'
    bl_label = "Close Tab"

    @classmethod
    def poll(cls, context):
        return bool(session.TABS)

    def invoke(self, context, event):
        tab = session.active_tab()
        if tab is not None and tab.dirty:
            return context.window_manager.invoke_confirm(self, event, title=ptr("confirm_title"),
                                                         message=ptr("confirm_close_tab"))
        return self.execute(context)

    def execute(self, context):
        i = session.STATE["active"]
        if 0 <= i < len(session.TABS):
            session.TABS.pop(i)
            session.STATE["active"] = max(0, min(i, len(session.TABS) - 1))
            session.save_session(context.scene)
        redraw()
        return {'FINISHED'}


class RISO_OT_pk_open_json(bpy.types.Operator, ImportHelper):
    bl_idname = "riso.pk_open_json"
    bl_description = '피커 파일(JSON)을 지금 탭에 엽니다'
    bl_label = "Open..."
    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    confirmed: bpy.props.BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})

    def invoke(self, context, event):
        tab = session.active_tab()
        if tab is not None and tab.dirty and not self.confirmed:        # Maya판 _confirm_discard
            return bpy.ops.riso.pk_open_json_confirm('INVOKE_DEFAULT')
        return ImportHelper.invoke(self, context, event)

    def execute(self, context):
        tab = session.active_tab() or new_tab(armature_for_new_tab(context))
        err = load_into(tab, self.filepath)
        if err:
            self.report({'ERROR'}, err)
            return {'CANCELLED'}
        redraw()
        return {'FINISHED'}


class RISO_OT_pk_open_json_confirm(bpy.types.Operator):
    bl_idname = "riso.pk_open_json_confirm"
    bl_label = "Discard Changes?"
    bl_description = "저장하지 않은 편집을 버리고 다른 피커 파일을 엽니다"
    bl_options = {'INTERNAL'}

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event, title=ptr("confirm_title"),
                                                     message=ptr("confirm_discard"))

    def execute(self, context):
        bpy.ops.riso.pk_open_json('INVOKE_DEFAULT', confirmed=True)
        return {'FINISHED'}


class RISO_OT_pk_save_as(bpy.types.Operator, ExportHelper):
    bl_idname = "riso.pk_save_as"
    bl_description = '피커를 다른 이름으로 저장합니다'
    bl_label = "Save As..."
    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return session.active_tab() is not None

    def invoke(self, context, event):
        tab = session.active_tab()
        if tab is not None and tab.path:
            self.filepath = tab.path
        elif tab is not None:
            self.filepath = (tab.display_name() or "picker") + ".json"
        return super().invoke(context, event)

    def execute(self, context):
        err = save_to(session.active_tab(), self.filepath)
        if err:
            self.report({'ERROR'}, err)
            return {'CANCELLED'}
        self.report({'INFO'}, ptr("info_saved", path=self.filepath))
        redraw()
        return {'FINISHED'}


class RISO_OT_pk_save(bpy.types.Operator):
    bl_idname = "riso.pk_save"
    bl_description = '피커를 저장합니다(RISO 리그면 리그 파일 옆)'
    bl_label = "Save"

    @classmethod
    def poll(cls, context):
        return session.active_tab() is not None

    def invoke(self, context, event):
        tab = session.active_tab()
        if not tab.path:
            return bpy.ops.riso.pk_save_as('INVOKE_DEFAULT')
        return self.execute(context)

    def execute(self, context):
        tab = session.active_tab()
        if not tab.path:
            self.report({'WARNING'}, ptr("err_save_hint"))
            return {'CANCELLED'}
        err = save_to(tab, tab.path)
        if err:
            self.report({'ERROR'}, err)
            return {'CANCELLED'}
        self.report({'INFO'}, ptr("info_saved", path=tab.path))
        redraw()
        return {'FINISHED'}


class RISO_OT_pk_rebuild(bpy.types.Operator):
    bl_idname = "riso.pk_rebuild"
    bl_label = "Rebuild"
    bl_description = "리그가 바뀌었을 때 RISO 피커 배치를 새로 만듭니다(직접 만든 버튼은 유지)"

    @classmethod
    def poll(cls, context):
        t = session.active_tab()
        return t is not None and t.rig is not None and not t.missing and not t.unsupported

    def invoke(self, context, event):
        if session.active_tab().dirty:
            return context.window_manager.invoke_confirm(self, event, title=ptr("confirm_title"),
                                                         message=ptr("confirm_discard"))
        return self.execute(context)

    def execute(self, context):
        rebuild(session.active_tab())
        redraw()
        return {'FINISHED'}


class RISO_OT_pk_rename_tab(bpy.types.Operator):
    bl_idname = "riso.pk_rename_tab"
    bl_description = '지금 피커 탭의 이름을 바꿉니다'
    bl_label = "Rename Tab"
    name: StringProperty(name="Name", options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return session.active_tab() is not None

    def invoke(self, context, event):
        self.name = session.active_tab().custom_name or ""
        return context.window_manager.invoke_props_dialog(self, title=ptr("picker_rename_tab"))

    def draw(self, context):
        self.layout.label(text=ptr("tab_rename_label"))
        self.layout.prop(self, "name", text="")

    def execute(self, context):
        tab = session.active_tab()
        tab.custom_name = self.name.strip() or None
        session.ensure_default_name(tab)
        session.save_session(context.scene)
        redraw()
        return {'FINISHED'}


def on_armature_changed(context):
    """Armature 칸을 바꿨을 때 — 빈 탭이면 이 탭에서 피커를 만들고(Maya판 _on_namespace_changed),
    버튼이 있는 탭이면 그 탭은 그대로 두고, 고른 리그의 탭이 있으면 그리로 · 없으면 새 탭으로(Blender판).
    (다른 리그를 버튼이 있는 탭에 물리면 배치가 어긋나고, 저장하면 원래 리그의 피커 파일을 덮어쓰기 때문)"""
    tab = session.active_tab()
    if tab is None or session.STATE.get("syncing"):
        return
    want = context.window_manager.riso_pk_ui.rig or ""
    if want == tab.armature:
        return
    if not any(True for _ in tab.doc.all_items()):
        tab.armature = want
        attach_rig(tab)
        session.ensure_default_name(tab)
        session.save_session(context.scene)
    elif want:
        from ..common.i18n import tr
        i = next((k for k, t in enumerate(session.TABS) if t.armature == want), None)
        if i is not None:
            session.STATE["active"] = i
            session.save_session(context.scene)
            _info(tr("{p0}: 이미 열린 탭으로 옮겼습니다", p0=want))
        else:
            new_tab(want)
            _info(tr("{p0}: 지금 탭과 다른 리그라 새 탭으로 열었습니다", p0=want))
    from .canvas import _sync_rig_field
    _sync_rig_field(context)                    # (None)을 골랐으면 칸을 지금 탭의 리그로 되돌림
    redraw()


classes = (RISO_OT_pk_new_tab, RISO_OT_pk_close_tab, RISO_OT_pk_open_json, RISO_OT_pk_open_json_confirm,
           RISO_OT_pk_save_as,
           RISO_OT_pk_save, RISO_OT_pk_rebuild, RISO_OT_pk_rename_tab)


def register():
    from ..common.i18n import register_class
    for c in classes:
        register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
