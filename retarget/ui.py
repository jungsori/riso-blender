# -*- coding: utf-8 -*-
"""retarget/ui.py — Retarget 모듈 화면(Maya판 RISO Retarget 탭: 설명서 · Retarget-Mixamo · Plugin Setting)."""
import bpy

from ..common.i18n import tr
from ..common.ui import draw_manual, wrap_lines

COLS = (0.27, 0.36, 0.27)          # 매핑 표 칸 폭(소스 · 컨트롤 · 타깃 뼈 · 나머지 = 오차) — 머리·행 공용
LIST_ROWS = 8                      # 매핑 표에 보이는 줄 수(넘으면 스크롤 막대)
HEAD_PAD_L = 0.5                   # 머리 줄 왼쪽 여백(목록 안쪽 여백, UI 칸 단위)
HEAD_PAD_R = 1.25                  # 머리 줄 오른쪽 여백(스크롤 막대 폭 포함)


def _cols(layout, fracs):
    """칸을 비율대로 나눈다(남은 폭이 마지막 칸) — 매핑 표 머리와 행이 같은 폭을 쓰게."""
    cols, rest, cur = [], 1.0, layout
    for f in fracs:
        sp = cur.split(factor=f / rest)
        cols.append(sp.row())
        cur = sp.row()
        rest -= f
    cols.append(cur)
    return cols


class RISO_UL_rt_rows(bpy.types.UIList):
    """매핑 표 — 소스 | 컨트롤 | 타깃 뼈 | 오차(10° 초과는 빨간색)."""
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        c = _cols(layout, COLS)
        c[0].label(text=item.name, translate=False)
        c[1].label(text=item.ctrl, translate=False)
        c[2].label(text=item.bone, translate=False)
        c[3].alert = item.err > 10.0
        c[3].label(text="-" if item.err < 0 else "{:.1f}°".format(item.err), translate=False)


def draw(context, layout):
    ui = context.window_manager.riso_rt_ui
    layout.row().prop(ui, "tab", expand=True)
    layout.separator()
    if ui.tab == "MANUAL":
        from .manual import MANUAL
        draw_manual(layout, MANUAL)
    elif ui.tab == "SETTING":
        draw_setting(context, layout)
    else:
        draw_mixamo(context, layout)


def _draw_root_motion(layout, st, skel, rig=None, running=False):
    """루트 모션 — 리타겟 실행 전에 고르는 값이라 Retarget-Mixamo 탭(FBX 칸 아래)에 둔다.
    '루트에 받기'는 리그에 루트(마스터) 컨트롤이 있으면 언제나 고를 수 있다. 엔진에 root가 없는 뼈대면
    고른 뒤 한 줄로 알림(엔진에서는 골반 이동으로 나감). 하위 옵션은 루트에 받기일 때만 보인다.
    리그 최상위가 Master_CTRL이면 '루트' 대신 '마스터'(전통 애니메이션 명칭) — 툴팁은 '루트(마스터)'로 공통."""
    from .ops import has_root_bone, has_root_ctrl, is_master_rig
    ctrl_ok = rig is None or has_root_ctrl(rig)
    engine_root = skel is None or has_root_bone(skel)
    master = is_master_rig(rig)
    on_root = ctrl_ok and st.root_motion == "ROOT"
    layout.label(text=tr("루트 모션"))
    b = layout.box().column()
    b.enabled = not running
    sp = b.split(factor=0.42)
    sp.label(text=tr("받는 곳"))
    r = sp.row(align=True)
    r.prop_enum(st, "root_motion", "BODY", text=tr("몸통에 받기"))
    rr = r.row(align=True)
    rr.enabled = ctrl_ok
    rr.prop_enum(st, "root_motion", "ROOT", text=tr("마스터에 받기") if master else tr("루트에 받기"))
    note = None
    if not ctrl_ok:
        note = tr("루트(마스터) 컨트롤이 없는 리그라 몸통에 받기만 됩니다")
    elif on_root and not engine_root:
        note = tr("엔진에 root가 없어 이 이동은 골반 이동으로 나갑니다(엔진 루트 모션 아님)")
    notes = [note] if note else []
    if on_root and skel is not None:
        from ..common.rootinfo import skin_root_kind
        if skin_root_kind(skel) != "BONE":          # ① root 본 강제 전에 빌드된 리그
            notes.append(tr("root 본 없이 빌드된 리그입니다 — ①부터 다시 빌드하면 root 본이 생깁니다"))
    for n in notes:
        info = b.row()
        info.active = False
        info.label(text=n, icon='INFO')
    sp = b.split(factor=0.42)
    sp.label(text=tr("마스터 기준 자리") if master else tr("루트 기준 자리"))
    sp.row(align=True).prop(st, "root_base", expand=True)
    if on_root:
        b.prop(st, "root_yaw", text=tr("진행 방향 회전도 마스터로 (Yaw)") if master else tr("진행 방향 회전도 루트로 (Yaw)"))


def draw_mixamo(context, layout):
    st = context.scene.riso_rt
    from .ops import target_object
    col = layout.column(align=True)
    col.prop(st, "target", text="")
    if st.target_name and target_object(context) is None:
        miss = col.row(align=True)
        miss.alert = True
        miss.label(text=tr("고른 리그를 이 장면에서 찾지 못했습니다: {p0}", p0=st.target_name), icon='ERROR',
                   translate=False)
    if not st.target_name:
        tgt = col.row(align=True)
        act = target_object(context)
        if act is None:
            tgt.alert = True
            tgt.label(text=tr("리타겟할 RISO 리그를 고르거나 선택해 주십시오."), icon='INFO')
        else:
            tgt.active = False
            tgt.label(text=tr("선택한 리그를 씁니다: {p0}", p0=act.name), icon='RESTRICT_SELECT_OFF', translate=False)
    # FBX 칸 — 칸 어디를 눌러도 파일 창(글자 입력 대신). 항상 활성 모양(빈 칸이면 "Mixamo FBX")
    import os
    name = os.path.basename(bpy.path.abspath(st.fbx)) if st.fbx else ""
    col.operator("riso.rt_pick_fbx", text=name or "Mixamo FBX", icon='FILEBROWSER')
    ui = context.window_manager.riso_rt_ui
    from .ops import target_skeleton
    _draw_root_motion(layout, st, target_skeleton(context), target_object(context), ui.running)
    if ui.running:                                 # 실행 중 — 진행 막대 + 단계 + Esc 안내
        bar = layout.row()
        bar.scale_y = 1.4
        bar.progress(factor=ui.progress, type='BAR',
                     text="{}  {}".format(tr(ui.stage) if ui.stage else "", ui.count).strip())
        hint = layout.row()
        hint.active = False
        hint.label(text=tr("Esc: 취소(컨트롤을 시작 전으로 되돌림)"), icon='CANCEL')
    else:
        r = layout.row(align=True)                 # 두 버튼을 붙여서(전체 리그 빌드와 같은 높이)
        r.scale_y = 1.4
        r.operator("riso.rt_run", text=tr("매핑 확인")).dry_run = True
        r.operator("riso.rt_run", text=tr("리타겟 실행")).dry_run = False
        rr = layout.row()
        rr.scale_y = 1.4                           # 매핑 확인·리타겟 실행과 같은 높이
        rr.operator("riso.rt_reset", text=tr("리타겟 초기화"), icon='LOOP_BACK')
    if len(st.issues):
        layout.label(text=tr("확인할 항목"))
        box = layout.box().column(align=True)
        for it in st.issues:
            warn = box.column(align=True)
            warn.alert = it.name.startswith("✖")
            for line in wrap_lines(it.name):
                warn.label(text=line, translate=False)
    if len(st.rows):
        layout.label(text=tr("매핑 표"))
        # 머리 줄 — 목록 행과 같은 폭이 되게 왼쪽 안쪽 여백·오른쪽 스크롤 막대 폭만큼 고정 여백을 둔다.
        # 바깥 상자는 두지 않음(목록이 자기 테두리를 그려 이중 상자가 됨)
        hr = layout.row(align=True)
        pad_l = hr.row()
        pad_l.ui_units_x = HEAD_PAD_L
        pad_l.label(text="")
        mid = hr.row()
        pad_r = hr.row()
        pad_r.ui_units_x = HEAD_PAD_R if len(st.rows) > LIST_ROWS else HEAD_PAD_L
        pad_r.label(text="")
        for c, t in zip(_cols(mid, COLS), (tr("소스"), tr("컨트롤"), tr("타깃 뼈"), tr("오차"))):
            c.active = False
            c.label(text=t)
        layout.template_list("RISO_UL_rt_rows", "", st, "rows", st, "index", rows=LIST_ROWS)


def draw_setting(context, layout):
    """Maya판 Plugin Setting: 언어 · 로그 출력(공용 — Body Rig와 같은 값) → 사전 설정 준비 / 다리 / 마무리(루트 모션은 Retarget-Mixamo 탭)."""
    st = context.scene.riso_rt
    from ..common.ui import draw_common_settings
    draw_common_settings(context, layout)

    def section(title):
        layout.separator(factor=1.2)                  # 구역 사이 여백(Body Rig Plugin Setting과 같게)
        head = layout.column(align=True)              # 제목과 상자를 붙여서(제목-상자 사이 여백 좁게)
        head.label(text=title)
        return head.box().column()
    b = section(tr("준비"))
    b.prop(st, "new_action", text=tr("모션마다 새 액션으로 받기 (NLA)"))
    ck = b.row()
    ck.active = not st.new_action                     # 새 액션이면 지울 키가 없음
    ck.prop(st, "clear_keys", text=tr("컨트롤에 있는 기존 키 지우기"))
    b.prop(st, "unlock", text=tr("FK 컨트롤의 잠긴 회전 축 풀기"))
    b = section(tr("다리"))
    b.prop(st, "ground", text=tr("발 접지 높이 보정 (FK·IK 모두)"))
    b.prop(st, "ik", text=tr("팔다리 IK 굽기"))
    ind = b.row()
    ind.separator(factor=1.6)
    sub = ind.column()
    sub.active = st.ik
    sub.prop(st, "foot_lock", text=tr("디딘 발 고정"))
    sub.prop(st, "leg_ik", text=tr("끝나면 다리를 IK로"))
    b = section(tr("마무리"))
    b.prop(st, "unwind", text=tr("컨트롤 공회전 정리"))
    b.prop(st, "timeline", text=tr("타임라인 맞추기"))
    b.prop(st, "keep_source", text=tr("리타겟 소스 남기기"))


classes = (RISO_UL_rt_rows,)


def register():
    from ..common.i18n import register_class
    for c in classes:
        register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
