# -*- coding: utf-8 -*-
"""
ops/dev_ops.py — 리그 점검(동작 범위 시연). 리그 테스트 도구는 test_ops.py.
"""
import bpy

from ...common.i18n import tr


class RISO_OT_rig_check(bpy.types.Operator):
    """Maya판 리그 점검 — 1~9(측정) 뒤 10. 동작 범위 시연(뷰포트, Esc 취소). 끝나면 모든 컨트롤 값을 되돌린다."""
    bl_idname = "riso.rig_check"
    bl_label = "Rig Check"
    bl_description = ("빌드한 리그를 진단합니다(바인드 구동·자세, 손가락, 체인, 컨트롤 기본값, 스킨 영향, 사이클, "
                      "글로벌 스케일, IKFK) — 이어서 부위별 동작 범위를 뷰포트에서 보여 줍니다(Esc로 취소). 결과는 RISO Log")
    bl_options = {'REGISTER'}

    @classmethod
    def poll(cls, context):
        arm = context.scene.riso.armature
        return arm is not None and arm.type == 'ARMATURE'

    def _checks(self, context):
        from .analyze_ops import log
        from ..core import rig_checker as rc
        scene = context.scene
        log(scene, tr("########## 리그 점검 ##########"))
        self.results = rc.run(scene, active=True, log=lambda m: log(scene, m))

    def _finish(self, context, extra):
        from .analyze_ops import log
        from ..core import rig_checker as rc
        scene = context.scene
        if extra:
            no, title, st, summary, det = extra
            log(scene, tr("리그 점검 {p0}. {p1}: {p2} — {p3}", p0=no, p1=title, p2=tr(st), p3=summary))
            self.results.append(extra)
        c = rc.counts(self.results)
        msg = tr("리그 점검 끝 — 통과 {p0} / 주의 {p1} / 실패 {p2} / 건너뜀 {p3}",
                 p0=c[rc.PASS], p1=c[rc.WARN], p2=c[rc.FAIL], p3=c[rc.SKIP])
        log(scene, msg)
        self.report({'WARNING'} if c[rc.FAIL] else {'INFO'}, msg)

    def execute(self, context):
        """시연 없이 점검 1~9만(스크립트·배경 실행용)."""
        from ..core import rig_checker as rc
        self._checks(context)
        self._finish(context, (10, tr("동작 범위 — 시연"), rc.SKIP, tr("시연 없이 실행(모달이 아님)"), []))
        return {'FINISHED'}

    def invoke(self, context, event):
        import time
        from ..core import rig_checker as rc
        self._checks(context)
        from ..core.build import engine as _eng
        arm = _eng.view(context.scene.riso.armature)      # 분리 구조: 스킨 뼈대 + 컨트롤 리그
        infl = rc._infl(arm)
        self.phases, self.n_items = rc.rom_phases(arm, context.scene.riso, infl) if infl else ([], 0)
        if not self.phases or rc.VISUAL_SECONDS <= 0:
            self._finish(context, (10, tr("동작 범위 — 시연"), rc.SKIP, tr("시연할 컨트롤이 없습니다"), []))
            return {'FINISHED'}
        self.arm = arm
        self.snap = rc._snapshot(arm)
        self.ik = rc.ikfk_plugs(arm)
        self.per = rc.VISUAL_SECONDS / len(self.phases)
        self.cur = -1
        self.t0 = time.time()
        wm = context.window_manager
        self.timer = wm.event_timer_add(1.0 / 60.0, window=context.window)
        wm.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _end(self, context, cancelled):
        import time
        from ..core import rig_checker as rc
        context.window_manager.event_timer_remove(self.timer)
        rc._restore(self.arm, self.snap)
        try:
            context.workspace.status_text_set(None)
        except Exception:  # noqa: BLE001
            pass
        if cancelled:
            extra = (10, tr("동작 범위"), rc.SKIP, tr("Esc로 취소 — 모든 값을 되돌렸습니다"), [])
        else:
            extra = (10, tr("동작 범위 — 시연"), rc.PASS,
                     tr("컨트롤 {p0}개를 부위별로 움직여 보여줬습니다({p1:.1f}초, 원복 완료)",
                        p0=self.n_items, p1=time.time() - self.t0), [])
        self._finish(context, extra)
        for area in context.screen.areas if context.screen else ():
            area.tag_redraw()

    def modal(self, context, event):
        import time
        from ..core import rig_checker as rc
        if event.type == 'ESC':
            self._end(context, True)
            return {'CANCELLED'}
        if event.type != 'TIMER':
            return {'RUNNING_MODAL'}
        el = time.time() - self.t0
        i = int(el / self.per)
        if i >= len(self.phases):
            self._end(context, False)
            return {'FINISHED'}
        if i != self.cur:
            if self.cur >= 0:
                rc.rom_apply(self.arm, self.phases[self.cur], 0.0, self.ik)    # 앞 단계는 시작값으로
            self.cur = i
            try:
                context.workspace.status_text_set(tr("리그 점검 — {p0} (Esc: 취소)", p0=self.phases[i][0]))
            except Exception:  # noqa: BLE001
                pass
        u = (el - i * self.per) / self.per
        t = u * 2.0 if u < 0.5 else (1.0 - u) * 2.0
        rc.rom_apply(self.arm, self.phases[i], t, self.ik)
        for area in context.screen.areas if context.screen else ():
            if area.type == 'VIEW_3D':
                area.tag_redraw()
        return {'RUNNING_MODAL'}


classes = (RISO_OT_rig_check,)


from ...common.i18n import register_class as _i18n_register


def register():
    for c in classes:
        _i18n_register(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
