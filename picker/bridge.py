# -*- coding: utf-8 -*-
"""picker/bridge.py — Blender 명령(Maya판 bridge/maya_bridge.py와 같은 함수 이름·역할).

Maya의 "컨트롤(노드)"은 Blender에서 **탭이 가리키는 컨트롤 리그 아마추어의 포즈 본**이다.
bpy 객체는 보관하지 않고 매번 이름으로 찾는다(되돌리기·파일 열기 뒤 ReferenceError 방지).
"""
import bpy

from .core import naming


def rig_object(armature):
    """탭의 아마추어 오브젝트(지금 장면에서 — 링크 원본과 이름이 같아도 장면 쪽)."""
    sc = bpy.context.scene
    return next((o for o in sc.objects if o.name == armature and o.type == 'ARMATURE'), None)


def resolve(armature, targets):
    """대상 이름 → 리그에 있는 포즈 본 이름(Maya에서 만든 JSON의 c1: 같은 접두는 떼고 찾음)."""
    rig = rig_object(armature)
    if rig is None:
        return []
    P = rig.pose.bones
    out = []
    for t in targets:
        n = t if t in P else naming.strip_namespace(t)
        if n in P and n not in out:
            out.append(n)
    return out


def current_selection(armature):
    rig = rig_object(armature)
    if rig is None:
        return []
    return [pb.name for pb in rig.pose.bones if pb.select]


def _ensure_pose_mode(rig):
    """리그를 활성 오브젝트로 하고 포즈 모드로(이미 그렇다면 아무것도 안 함)."""
    ctx = bpy.context
    vl = ctx.view_layer
    if ctx.mode == 'POSE' and rig.mode == 'POSE':
        if vl.objects.active != rig:
            vl.objects.active = rig
        return
    try:
        if ctx.object is not None and ctx.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        for o in ctx.selected_objects:
            if o != rig:
                o.select_set(False)
        rig.hide_set(False)
        rig.select_set(True)
        vl.objects.active = rig
        bpy.ops.object.mode_set(mode='POSE')
    except RuntimeError:
        pass


def is_visible(rig, name):
    """뷰포트에서 보이는(=변형할 수 있는) 본인지 — 본 숨김이 아니고, 속한 컬렉션 중 하나라도 보임(컬렉션이 없으면 보임)."""
    pb = rig.pose.bones.get(name)
    if pb is None:
        return False
    if getattr(pb, "hide", False) or getattr(rig.data.bones[name], "hide", False):
        return False
    cols = list(rig.data.bones[name].collections)
    if not cols:
        return True
    return any(getattr(c, "is_visible_effectively", c.is_visible) for c in cols)


def hidden_selected(armature):
    """선택돼 있지만 숨겨진 컨트롤 — Blender는 숨긴 본을 변형하지 않으므로(진단용)."""
    rig = rig_object(armature)
    if rig is None:
        return []
    return [pb.name for pb in rig.pose.bones if pb.select and not is_visible(rig, pb.name)]


def apply_plan(armature, plan):
    """selection_rules.plan_selection 결과를 실행하고 되돌리기 한 단계로 남긴다(Maya판 undo chunk)."""
    if not plan:
        return
    rig = rig_object(armature)
    if rig is None:
        return
    _ensure_pose_mode(rig)
    P, B = rig.pose.bones, rig.data.bones
    last = None
    for op, names in plan:
        if op in ("replace", "clear"):
            for pb in P:
                pb.select = False
        if op in ("replace", "add"):
            for n in names:
                if n in P:
                    P[n].select = True
                    last = n
        elif op == "deselect":
            for n in names:
                if n in P:
                    P[n].select = False
    if last is not None:
        B.active = B[last]
    hid = [n for op, names in plan if op in ("replace", "add") for n in names if n in P and not is_visible(rig, n)]
    if hid:
        try:
            from ..common.log import log
            log(bpy.context.scene, "[Picker] 숨겨진 컨트롤 %d개 선택(뷰포트에서 변형되지 않음): %s"
                % (len(hid), ", ".join(hid[:8]) + (" …" if len(hid) > 8 else "")), "WARN")
        except Exception:  # noqa: BLE001
            pass
    try:
        bpy.ops.ed.undo_push(message="RISO Picker Select")
    except RuntimeError:
        pass
    for win in bpy.context.window_manager.windows:
        for a in win.screen.areas:
            if a.type == 'VIEW_3D':
                a.tag_redraw()


def _rgb_hex(c):
    return "#%02X%02X%02X" % tuple(max(0, min(255, int(round(v * 255)))) for v in c[:3])


def control_color(armature, name):
    """컨트롤에 실제로 보이는 색(Maya판: 셰이프 색 먼저, 없으면 트랜스폼 색) —
    포즈 본 색 먼저, 기본값이면 본(아마추어 데이터) 색. 테마 색은 지금 테마의 색 묶음에서. 없으면 None."""
    rig = rig_object(armature)
    if rig is None or name not in rig.pose.bones:
        return None
    for col in (rig.pose.bones[name].color, rig.data.bones[name].color):
        pal = col.palette
        if pal == 'DEFAULT':
            continue
        if pal == 'CUSTOM':
            return _rgb_hex(col.custom.normal)
        try:
            i = int(pal.replace("THEME", "")) - 1
            return _rgb_hex(bpy.context.preferences.themes[0].bone_color_sets[i].normal)
        except (ValueError, IndexError, AttributeError):
            continue
    return None


# ── 스크립트 버튼(P5) ─────────────────────────────────────────────────
def _undo(msg):
    try:
        bpy.ops.ed.undo_push(message=msg)
    except RuntimeError:
        pass


def toggle_switch(armature, attr):
    """피커가 만든 IK/FK 전환(Maya MEL과 같은 뜻): "컨트롤.속성"을 0.5 이상이면 0, 아니면 1. → 오류 문자열 또는 None."""
    rig = rig_object(armature)
    ctrl, _, prop = (attr or "").partition(".")
    ctrl = naming.strip_namespace(ctrl)
    if rig is None or ctrl not in rig.pose.bones or prop not in rig.pose.bones[ctrl].keys():
        return "%s — not found on %s" % (attr, armature or "-")
    pb = rig.pose.bones[ctrl]
    cur = float(pb[prop])
    pb[prop] = type(pb[prop])(0 if cur >= 0.5 else 1)
    rig.update_tag()
    _undo("RISO Picker IK/FK")
    for win in bpy.context.window_manager.windows:
        for a in win.screen.areas:
            if a.type in ('VIEW_3D', 'PROPERTIES'):
                a.tag_redraw()
    return None


_MAYA_HINTS = ("import maya", "from maya", "cmds.", "mel.eval", "pymel")


def maya_only(lang, code):
    """Blender에서 실행할 수 없는 스크립트인지 — MEL이거나 Maya 모듈을 쓰는 Python."""
    return lang == "mel" or any(h in (code or "") for h in _MAYA_HINTS)


def run_script(armature, lang, code):
    """사용자 스크립트(Python) 실행 — 쓸 수 있는 이름: bpy, rig(탭의 컨트롤 리그 오브젝트), pb(이름)(포즈 본),
    ns(Maya판 호환, '').
    실행 전체를 되돌리기 한 단계로. → 오류가 없으면 None, 있으면 오류 내용."""
    import traceback
    rig = rig_object(armature)

    def pb(name):
        """포즈 본(이름) — 탭의 컨트롤 리그에서. 없으면 None."""
        return rig.pose.bones.get(name) if rig is not None else None
    env = {"__name__": "__riso_picker_script__", "bpy": bpy, "rig": rig, "pb": pb, "ns": ""}
    try:
        exec(compile(code, "<RISO Picker script>", "exec"), env)
        return None
    except Exception:  # noqa: BLE001 — 스크립트 오류가 피커를 멈추지 않게
        return traceback.format_exc()
    finally:
        _undo("RISO Picker script")
