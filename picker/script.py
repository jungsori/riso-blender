# -*- coding: utf-8 -*-
"""picker/script.py — 스크립트 버튼(P5): 실행 · IK/FK 전환 · 만들기·편집(Text Editor) · 파일 알림.

· 피커가 만든 IK/FK 맞추기 버튼(Python, template.match_code)도 같은 방식 — 역할·코드가 같을 때만 picker/match.py 실행.
· 피커가 만든 IK/FK 전환 버튼(MEL)은 Maya판 _is_generated_ikfk 판정 그대로 — 코드가 만들어 둔 전환 코드와
  글자 하나까지 같을 때만 Blender에서 같은 뜻(Set_CTRL.IKFK 0 ↔ 1)으로 직접 실행. 템플릿·JSON은 Maya판 그대로.
· 사용자 Python은 bpy · rig · ns로 실행, MEL·Maya 명령은 실행하지 않고 안내.
· 편집: 코드를 텍스트(RISO Script: 이름)로 Text Editor에 열고, 머리줄의 "버튼에 적용"으로 버튼에 넣는다
  (Blender 입력 창은 한 줄뿐이라 여러 줄 코드는 Text Editor가 맡음).
"""
import json

import bpy

from . import bridge, session
from .core import model as pmodel
from .i18n import tr as ptr
from .riso import template as rtemplate
from ..common.i18n import tr
from ..common.log import log

SCRIPT_COLOR = "#5B5FA8"          # Maya판 main_window.SCRIPT_COLOR
TEXT_KEY = "riso_script"          # 텍스트 사용자 속성: 어느 탭·버튼의 스크립트인지
TEXT_PREFIX = "RISO Script: "
_NOTICED = set()                  # 스크립트 알림을 이미 띄운 파일(Blender 세션 동안 한 번)


def _info(msg, level="INFO"):
    try:
        log(bpy.context.scene, msg, level)
    except Exception:  # noqa: BLE001
        print("[RISO Picker]", msg)


def is_generated_ikfk(item):
    """피커가 만든 IK/FK 전환 버튼인지(Maya판 _is_generated_ikfk 그대로)."""
    if item.extra.get(rtemplate.ROLE_KEY) != rtemplate.ROLE_IKFK:
        return False
    script = item.extra.get("script") or {}
    expected = rtemplate.ikfk_code(item.extra.get("switch"))
    return expected is not None and script.get("lang") == "mel" and script.get("code") == expected


def is_generated_match(item):
    """피커가 만든 IK/FK 맞추기 버튼인지 — 역할과 코드가 template.match_code와 글자 하나까지 같을 때만."""
    if item.extra.get(rtemplate.ROLE_KEY) != rtemplate.ROLE_MATCH:
        return False
    script = item.extra.get("script") or {}
    expected = rtemplate.match_code(item.extra.get("limb"), item.extra.get("match"))
    return (expected is not None and script.get("lang") == "python" and script.get("code") == expected
            and isinstance(item.extra.get("limb_ctrls"), dict))


def _run_match(tab, item):
    from . import match
    rig = bridge.rig_object(tab.armature)
    if rig is None:
        return "%s — not found" % (tab.armature or "-")
    err, msg = match.run(rig, item.extra.get("limb_ctrls") or {}, item.extra.get("match"))
    if err is None:
        bridge._undo("RISO Picker " + (item.label or "Match"))
        _info(msg)
        for win in bpy.context.window_manager.windows:
            for a in win.screen.areas:
                if a.type in ('VIEW_3D', 'PROPERTIES'):
                    a.tag_redraw()
    return err


def is_generated(item):
    """피커가 만든 스크립트 버튼(IK/FK 전환·맞추기) — 파일 알림에서 빼고 내부 기능으로 실행."""
    return is_generated_ikfk(item) or is_generated_match(item)


def run_item(tab, item):
    """스크립트 버튼을 눌렀을 때. 오류는 RISO Log에(피커는 멈추지 않음)."""
    if is_generated_ikfk(item):
        err = bridge.toggle_switch(tab.armature, item.extra.get("switch"))
    elif is_generated_match(item):
        err = _run_match(tab, item)
    else:
        script = item.extra.get("script") or {}
        lang, code = script.get("lang") or "python", script.get("code") or ""
        if not code.strip():
            return
        if bridge.maya_only(lang, code):
            _info(tr("'{p0}' 스크립트는 Maya 전용(MEL 또는 Maya 명령)이라 Blender에서 실행하지 않습니다",
                     p0=item.label or item.id), "WARN")
            return
        err = bridge.run_script(tab.armature, lang, code)
    if err:
        _info(ptr("script_failed", label=item.label or item.id), "ERROR")
        for line in str(err).rstrip().splitlines():
            _info(line, "ERROR")


def notice_scripts(doc, path):
    """스크립트 버튼이 든 피커 파일을 처음 열 때 한 번 알림(남이 준 파일의 코드도 누르면 실행되므로)."""
    if not path or path in _NOTICED:
        return
    n = sum(1 for i in doc.all_items() if i.action == "script" and not is_generated(i))
    if not n:
        return
    _NOTICED.add(path)
    msg = ptr("script_notice", n=n, path=path)
    _info(msg, "WARN")
    if bpy.app.background:
        return                                    # 배경 실행엔 창이 없음 — 로그만
    bpy.app.timers.register(lambda: _popup(msg), first_interval=0.2)   # 파일을 여는 도중엔 창 문맥이 없어 잠깐 뒤에


def _popup(msg):
    """창 문맥을 붙여 안내 팝업(파일 열기·불러오기 도중 바로 띄우면 Blender가 멈출 수 있음)."""
    try:
        wm = bpy.context.window_manager
        win = bpy.context.window or (wm.windows[0] if wm.windows else None)
        if win is None:
            return None

        def draw(self, _ctx):
            for line in msg.splitlines():
                if line.strip():
                    self.layout.label(text=line)
        with bpy.context.temp_override(window=win, screen=win.screen):
            wm.popup_menu(draw, title=ptr("script_notice_title"), icon='INFO')
    except Exception:  # noqa: BLE001
        pass
    return None


# ── 편집(Text Editor) ─────────────────────────────────────────────────
def _tab_uid(tab):
    if not hasattr(tab, "uid"):
        tab.uid = "%x" % id(tab)
    return tab.uid


def _find_tab(uid):
    return next((t for t in session.TABS if _tab_uid(t) == uid), None)


def open_editor(context, tab, item=None, pos=None):
    """버튼(없으면 새 스크립트 버튼 자리)의 코드를 텍스트로 만들어 Text Editor에 연다."""
    script = (item.extra.get("script") or {}) if item is not None else {}
    label = item.label if item is not None else ptr("script_default_name")
    name = TEXT_PREFIX + label
    text = bpy.data.texts.get(name) or bpy.data.texts.new(name)
    text.clear()
    text.write(script.get("code") or "")
    text[TEXT_KEY] = json.dumps({"tab": _tab_uid(tab), "item": item.id if item is not None else None,
                                 "pos": list(pos) if pos else None, "lang": script.get("lang") or "python"})
    if _show_text(context, text):
        _info(tr("스크립트를 Text Editor에 열었습니다. 고친 뒤 머리줄의 '버튼에 적용'을 누르십시오 — {p0}", p0=name))
    return text


_TEXT_WIN = [0]        # RISO가 띄운 스크립트 창(as_pointer) — 열려 있으면 다시 씀


def _single_text_area(context, win):
    """새 창의 영역을 가장 큰 것 하나만 남기고 닫은 뒤 Text Editor로. → 영역"""
    keep = max(win.screen.areas, key=lambda a: a.width * a.height)
    for _ in range(12):                         # 닫으면 목록이 바뀌므로 다시 찾으며
        others = [a for a in win.screen.areas if a.as_pointer() != keep.as_pointer()]
        if not others:
            break
        try:
            with context.temp_override(window=win, screen=win.screen, area=others[0]):
                bpy.ops.screen.area_close()
        except RuntimeError:
            break
    keep.type = 'TEXT_EDITOR'
    return keep


def _show_text(context, text):
    """스크립트를 **Text Editor 하나짜리 새 창**에 연다(화면의 기존 영역은 건드리지 않음).
    RISO가 띄운 스크립트 창이 열려 있으면 그 창을 다시 쓴다. 실패하면 이유를 로그에."""
    import traceback
    wm = context.window_manager
    win = next((w for w in wm.windows if w.as_pointer() == _TEXT_WIN[0]), None)
    area = next((a for a in win.screen.areas if a.type == 'TEXT_EDITOR'), None) if win else None
    if area is None:
        main = next((w for w in wm.windows if not w.screen.is_temporary), None)
        if main is None:
            _info(tr("Text Editor 창을 열지 못했습니다 — 화면 영역 하나를 Text Editor로 바꾼 뒤 다시 눌러 주십시오"), "WARN")
            return False
        before = {w.as_pointer() for w in wm.windows}
        try:
            with context.temp_override(window=main, screen=main.screen, area=main.screen.areas[0]):
                bpy.ops.wm.window_new()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        new = [w for w in wm.windows if w.as_pointer() not in before]
        _info("[Text Editor] 새 창: %d개" % len(new))
        if not new:
            _info(tr("Text Editor 창을 열지 못했습니다 — 화면 영역 하나를 Text Editor로 바꾼 뒤 다시 눌러 주십시오"), "WARN")
            return False
        win = new[0]
        area = _single_text_area(context, win)
        _TEXT_WIN[0] = win.as_pointer()
    sp = area.spaces.active
    sp.text = text
    for attr, val in (("show_line_numbers", True), ("show_syntax_highlight", True)):
        if hasattr(sp, attr):
            setattr(sp, attr, val)
    area.tag_redraw()
    return True


def apply_text(text):
    """'버튼에 적용' — 텍스트의 코드를 버튼에(새 스크립트면 버튼을 만듦). → (탭, 버튼) 또는 (None, 오류 문구)"""
    from . import edit
    try:
        info = json.loads(text.get(TEXT_KEY) or "{}")
    except ValueError:
        info = {}
    tab = _find_tab(info.get("tab"))
    if tab is None:
        return None, tr("이 스크립트의 피커 탭이 닫혔습니다")
    code = text.as_string()
    lang = info.get("lang") or "python"
    page = tab.current_page
    item = next((i for p in tab.doc.pages for i in p.items if i.id == info.get("item")), None)
    edit.record(tab)
    if item is not None:
        item.extra["script"] = {"lang": lang, "code": code}
    else:
        if page is None:
            page = pmodel.PickerPage(pmodel.DEFAULT_PAGE_NAME)
            tab.doc.pages.append(page)
        x, y = info.get("pos") or (0.0, 0.0)
        x, y = edit._snap(x), edit._snap(y)
        item = pmodel.PickerItem(tab.doc.next_item_id(), label=ptr("script_default_name"), targets=[],
                                 pos=(x - 12, y - 9), size=(24, 18), color=SCRIPT_COLOR, action="script",
                                 extra={"script": {"lang": lang, "code": code}}, user=True)
        edit.fit_width(item)
        page.items.append(item)
        info["item"] = item.id
        text[TEXT_KEY] = json.dumps(info)
    edit.changed(tab)
    return tab, item


class RISO_OT_pk_apply_script(bpy.types.Operator):
    bl_idname = "riso.pk_apply_script"
    bl_label = "Apply to Button"
    bl_description = "이 텍스트의 코드를 피커 스크립트 버튼에 넣습니다"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        st = context.space_data
        return st is not None and getattr(st, "text", None) is not None and TEXT_KEY in st.text.keys()

    def execute(self, context):
        tab, item = apply_text(context.space_data.text)
        if tab is None:
            self.report({'WARNING'}, item)
            return {'CANCELLED'}
        self.report({'INFO'}, tr("스크립트를 버튼 '{p0}'에 적용했습니다", p0=item.label or item.id))
        return {'FINISHED'}


def _text_header(self, context):
    st = context.space_data
    if st is not None and getattr(st, "text", None) is not None and TEXT_KEY in st.text.keys():
        self.layout.operator("riso.pk_apply_script", text=tr("버튼에 적용"), icon='CHECKMARK')


classes = (RISO_OT_pk_apply_script,)


def register():
    from ..common.i18n import register_class
    for c in classes:
        register_class(c)
    bpy.types.TEXT_HT_header.append(_text_header)


def unregister():
    try:
        bpy.types.TEXT_HT_header.remove(_text_header)
    except (ValueError, AttributeError):
        pass
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
