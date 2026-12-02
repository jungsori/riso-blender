# -*- coding: utf-8 -*-
"""retarget/ops.py — Retarget 모듈 연산자: 매핑 확인 / 리타겟 실행 (Maya판 Retarget-Mixamo 탭 버튼).
결과는 매핑 표(rows) · 확인할 항목(issues, 경고·오류) · RISO Log(공용)에."""
import os
import time

import bpy
from bpy.props import BoolProperty
from bpy_extras.io_utils import ImportHelper

from ..common.i18n import tr
from ..common.link import rig_of, skeleton_of
from ..common.log import diag_on, log

_LEVEL = {"정보": "INFO", "진단": "INFO", "경고": "WARN", "오류": "ERROR"}


def target_object(context):
    """리타겟 대상 컨트롤 리그 — Armature 칸에서 고른 리그, 비어 있으면 선택한(활성) RISO 리그나 그 스킨 뼈대의 리그.
    링크 원본·편집 불가 오버라이드는 쓰지 않음."""
    from .props import editable_rig
    scene = context.scene
    name = scene.riso_rt.target_name
    if name:
        ob = scene.objects.get(name)
        return ob if editable_rig(ob) else None
    act = context.active_object
    rig = rig_of(act) if (act is not None and act.type == 'ARMATURE') else None
    return rig if editable_rig(rig) else None


def has_root_bone(skel):
    """게임엔진에서 루트가 있는 뼈대인지 — 골반 위 root 본, 또는 오브젝트가 맨 위 노드(이름이 Armature가 아님)로
    나가는 경우. 없어도 '루트에 받기'는 막지 않고 안내만(엔진에서는 골반 이동으로 나감)."""
    from ..common.rootinfo import skin_root_kind
    return skin_root_kind(skel) is not None


def has_root_ctrl(rig):
    """루트(마스터) 컨트롤이 있는 리그인지 — 없으면 '루트에 받기'를 막는다."""
    if rig is None:
        return False
    from .core.naming import tier_ctrls
    P = rig.pose.bones
    return bool(tier_ctrls(lambda n: n in P)[0])


def is_master_rig(rig):
    """최상위 컨트롤이 Master_CTRL인 리그(Body Rig 계층 네이밍 Master-root) — 리타겟 화면에서 '루트' 대신 '마스터'.
    리타겟 계산이 루트 컨트롤을 고르는 규칙(tier_ctrls)과 같다."""
    if rig is None:
        return False
    from .core.naming import tier_ctrls
    P = rig.pose.bones
    t1, _t2 = tier_ctrls(lambda n: n in P)
    return bool(t1) and t1.endswith("Master_CTRL")


def target_skeleton(context):
    """대상의 스킨 뼈대(리그를 고르면 연결된 뼈대로)."""
    ob = target_object(context)
    return skeleton_of(ob) if ob is not None else None


def select_row_ctrl(context, st):
    """매핑 표에서 고른 행의 컨트롤을 포즈 모드에서 단독 선택·활성 본으로. 실행 중이거나 리그·컨트롤이 없으면 그냥 둠."""
    if context.window_manager.riso_rt_ui.running or not (0 <= st.index < len(st.rows)):
        return
    row = st.rows[st.index]
    rig = target_object(context)
    if rig is None or row.ctrl not in rig.pose.bones:
        log(context.scene, tr("매핑 표: 컨트롤 {p0}를 리그에서 찾지 못했습니다", p0=row.ctrl), "WARN")
        return
    from ..picker.bridge import _ensure_pose_mode, is_visible
    _ensure_pose_mode(rig)
    if rig.mode != 'POSE':
        return
    for pb in rig.pose.bones:
        pb.select = False
    rig.pose.bones[row.ctrl].select = True
    rig.data.bones.active = rig.data.bones[row.ctrl]
    if not is_visible(rig, row.ctrl):
        log(context.scene, tr("매핑 표: {p0}는 숨겨진 컨트롤입니다(선택은 됨)", p0=row.ctrl), "WARN")
    for win in context.window_manager.windows:
        for a in win.screen.areas:
            if a.type in ('VIEW_3D', 'GRAPH_EDITOR', 'DOPESHEET_EDITOR'):
                a.tag_redraw()


class RISO_OT_rt_run(bpy.types.Operator):
    bl_idname = "riso.rt_run"
    bl_label = "Run Retarget"
    bl_description = "Mixamo FBX의 애니메이션을 Body Rig 컨트롤에 옮겨 굽습니다(매핑 확인이면 굽지 않고 되돌림)"
    bl_options = {'REGISTER', 'UNDO'}

    dry_run: BoolProperty(default=False, options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return (target_skeleton(context) is not None and bool(context.scene.riso_rt.fbx)
                and not context.window_manager.riso_rt_ui.running)

    # ── 준비 · 마무리(한 번에 / 모달 공용) ──
    def _start(self, context):
        from .core import run as R
        scene = context.scene
        st = scene.riso_rt
        fbx = bpy.path.abspath(st.fbx)
        st.issues.clear()
        if not os.path.isfile(fbx):
            msg = tr("리타겟: FBX 파일을 찾지 못했습니다 — {p0}", p0=fbx)
            log(scene, msg, "ERROR")
            st.issues.add().name = "✖ " + msg
            self.report({'ERROR'}, msg)
            return None
        self._issues, self._rep = [], {}

        def _log(msg, level):
            if level == "진단" and not diag_on(scene):
                return
            for line in str(msg).splitlines() or [""]:
                log(scene, line, _LEVEL.get(level, "INFO"))
            if level in ("경고", "오류"):
                self._issues.append((level, str(msg).splitlines()[0] if msg else ""))
        tgt = target_object(context)
        if tgt is not None and not st.target_name:
            st.target_name = tgt.name                # 비어 있던 칸은 실제로 쓴 리그로 채움
        return R.run_iter(context, fbx, target_skeleton(context), dry_run=self.dry_run, keep_source=st.keep_source,
                          clear_keys=st.clear_keys, unlock=st.unlock, ground=st.ground, set_timeline=st.timeline,
                          unwind=st.unwind, do_ik=st.ik, leg_ik=st.leg_ik, foot_lock=st.foot_lock, log=_log,
                          report=self._rep, root_motion=st.root_motion,
                          root_base=st.root_base, root_yaw=st.root_yaw, new_action=st.new_action)

    def _finish(self, context, ok):
        from .core.naming import mapping_order_key
        st = context.scene.riso_rt
        st.rows.clear()
        st.index = -1                                # 아무 행도 고르지 않은 상태 — 첫 행도 누르면 바로 선택되게
        trk = self._rep.get("tracking") or {}
        for lab, ctrl, axes, bone in sorted(self._rep.get("pairs", []), key=lambda r: mapping_order_key(r[0])):
            r = st.rows.add()
            r.name, r.ctrl, r.axes, r.bone = lab, ctrl, axes, bone
            r.err = trk.get(lab, -1.0)
        for level, line in self._issues:
            st.issues.add().name = ("⚠ " if level == "경고" else "✖ ") + line
        st.done = ("dry" if self.dry_run else "run") if ok else ""
        if not ok:
            self.report({'ERROR'}, tr("리타겟 실패 — RISO Log를 확인해 주십시오"))
            return {'CANCELLED'}
        self.report({'INFO'}, tr("매핑 확인 완료") if self.dry_run else tr("리타겟 완료"))
        return {'FINISHED'}

    # ── 스크립트·배경 실행: 한 번에 끝까지 ──
    def execute(self, context):
        g = self._start(context)
        if g is None:
            return {'CANCELLED'}
        ok = False
        try:
            while True:
                next(g)
        except StopIteration as e:
            ok = bool(e.value)
        return self._finish(context, ok)

    # ── 화면에서 누름: 진행 막대 + Esc 취소(모달) ──
    def invoke(self, context, event):
        g = self._start(context)
        if g is None:
            return {'CANCELLED'}
        self._gen = g
        ui = context.window_manager.riso_rt_ui
        ui.running, ui.progress, ui.stage, ui.count = True, 0.0, "", ""
        wm = context.window_manager
        self._timer = wm.event_timer_add(0.01, window=context.window)
        wm.modal_handler_add(self)
        self._status(context)
        return {'RUNNING_MODAL'}

    def _status(self, context, clear=False):
        ui = context.window_manager.riso_rt_ui
        text = None if clear else "RISO Retarget — {} {:.0f}%  {}   (Esc: {})".format(
            tr(ui.stage) if ui.stage else "", ui.progress * 100.0, ui.count, tr("취소"))
        try:
            context.workspace.status_text_set(text)
        except Exception:  # noqa: BLE001
            pass
        for win in context.window_manager.windows:
            for area in win.screen.areas:
                if area.type in ('VIEW_3D', 'STATUSBAR'):
                    area.tag_redraw()

    def _end(self, context):
        wm = context.window_manager
        if getattr(self, "_timer", None) is not None:
            wm.event_timer_remove(self._timer)
            self._timer = None
        wm.riso_rt_ui.running = False
        self._status(context, clear=True)

    def modal(self, context, event):
        ui = context.window_manager.riso_rt_ui
        if event.type == 'ESC' and event.value == 'PRESS':
            self._gen.close()                       # 본체의 finally가 실패와 같게 되돌림
            self._end(context)
            self._finish(context, False)
            self.report({'WARNING'}, tr("리타겟을 취소했습니다"))
            return {'FINISHED'}                     # Undo 기록을 남겨 Ctrl+Z로 실행 전(기존 키 포함)으로
        if event.type != 'TIMER':
            return {'RUNNING_MODAL'}                # 굽는 동안 다른 입력은 막음(장면이 바뀌지 않게)
        t0 = time.perf_counter()
        try:
            while time.perf_counter() - t0 < 0.08:  # 한 번에 조금씩 — 사이사이 화면이 다시 그려짐
                frac, stage, d, t = next(self._gen)
                ui.progress, ui.stage = frac, stage
                ui.count = "{} / {}".format(d, t) if d and t else ""
        except StopIteration as e:
            self._end(context)
            return self._finish(context, bool(e.value))
        self._status(context)
        return {'RUNNING_MODAL'}


class RISO_OT_rt_pick_fbx(bpy.types.Operator, ImportHelper):
    """FBX 칸 어디를 눌러도 파일 창(Maya판: 빈 칸을 눌러도 불러오기)."""
    bl_idname = "riso.rt_pick_fbx"
    bl_label = "Select Mixamo FBX"
    bl_description = "Mixamo에서 받은 애니메이션 FBX를 고릅니다"
    bl_options = {'REGISTER', 'INTERNAL'}

    filename_ext = ".fbx"
    filter_glob: bpy.props.StringProperty(default="*.fbx", options={'HIDDEN'})

    def invoke(self, context, event):
        cur = bpy.path.abspath(context.scene.riso_rt.fbx)
        if cur:
            self.filepath = cur                     # 지난번 파일 폴더에서 시작
        return super().invoke(context, event)

    def execute(self, context):
        context.scene.riso_rt.fbx = self.filepath
        return {'FINISHED'}


class RISO_OT_rt_reset(bpy.types.Operator):
    bl_idname = "riso.rt_reset"
    bl_label = "Reset Retarget"
    bl_description = "첫 리타겟 직전 상태로 리그를 되돌립니다(키·포즈·잠금·FPS·프레임 범위·남긴 소스)"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        from .core import backup
        return backup.has(target_object(context)) and not context.window_manager.riso_rt_ui.running

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event, title=tr("리타겟 초기화"),
                                                     message=tr("첫 리타겟 직전 상태로 되돌립니다. 그 뒤에 넣은 키도 사라집니다."),
                                                     confirm_text=tr("초기화"), icon='WARNING')

    def execute(self, context):
        from .core import backup
        scene = context.scene
        st = scene.riso_rt
        rig = target_object(context)
        if context.object is not None and context.object.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        ok, n_src = backup.restore(context, rig)
        if not ok:
            msg = tr("리타겟 초기화: 저장해 둔 액션을 찾지 못해 되돌리지 않았습니다")
            log(scene, msg, "ERROR")
            self.report({'ERROR'}, msg)
            return {'CANCELLED'}
        st.issues.clear()
        st.rows.clear()
        st.index = -1
        st.done = ""
        msg = tr("리타겟 초기화: {p0}를 첫 리타겟 직전 상태로 되돌렸습니다", p0=rig.name)
        if n_src:
            msg += " " + tr("(남긴 소스 {p0}개 삭제)", p0=n_src)
        log(scene, msg, "INFO")
        self.report({'INFO'}, msg)
        return {'FINISHED'}


classes = (RISO_OT_rt_run, RISO_OT_rt_pick_fbx, RISO_OT_rt_reset)

from ..common.i18n import register_class as _i18n_register  # noqa: E402


def register():
    for c in classes:
        _i18n_register(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
