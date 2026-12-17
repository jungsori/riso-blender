# -*- coding: utf-8 -*-
"""
core/build/parts/limb_ik.py — 팔·다리 IK/FK (Maya판 builder/arm.py·leg.py의 core_ik, fkik_prtcon,
visibility, follow, pole_vector_curve, Set_CTRL 생성).

구조(한쪽 팔 예)
  MCH-upperarm_l_IK → MCH-lowerarm_l_IK → MCH-hand_l_IK      (DEF와 같은 레스트, IK 체인 2)
  hand_l_IK_CTRL  ← MCH-hand_l_IK_CTRL_follow (Armature 다중 타깃 = Follow)
     └ MCH-hand_l_IK_target (손 레스트) — IK 끝 MCH가 이 회전을 따라감(손 방향)
  hand_PV_l_IK_CTRL ← MCH-hand_PV_l_IK_CTRL_follow
  hand_l_Set_CTRL (DEF 손을 따라감) — IKFK, Arm_IK_visibility, Arm_FK_visibility, PoleVector_Curve
  hand_PV_l_IK_line (팔꿈치 → PV 선, Stretch To)
  DEF: FK 컨트롤 Copy Transforms(M2) 위에 IK MCH Copy Transforms, influence = IKFK

이름·크기·기본값은 Maya판(harin 출력으로 확인): IK cube 0.6·nu, PV octahedron 0.5·nu, Set cross 0.5·nu,
IK·PV·Set 축은 월드(R 손 IK만 거울), Follow 기본 1(root), IKFK 기본 0(FK).
어깨·팔꿈치 IK 컨트롤(Lock Elbow/Knee·스트레치용)과 리버스 풋은 M5·M4.
"""
import math

from mathutils import Vector

from .. import naming
from ..colors import default_color
from ..guides import guide_name, side_position
from .root import CTRL_SCALE_X, char_length, GLOBAL_SCALE_BONE
from ..engine import tr
from . import reverse_foot

UP, DOWN, FRONT = Vector((0, 0, 1)), Vector((0, 0, -1)), Vector((0, -1, 0))
PREFERRED_DEG = 5.0          # 숨김 IK 무릎·팔꿈치의 출발 굽힘(Maya판 preferredAngle 대응)
VIS_LABELS = ("Auto", "On", "Off")


def _short(j):
    return j.split(":")[-1]


class LimbIKPart:
    def __init__(self):
        self.limbs = []

    # ── 준비 ─────────────────────────────────────────────
    def _limbs(self, ctx):
        out = []
        for c in ctx.comps:
            if c["type"] == "limb" and c["name"] in ("arm", "leg") and len(c["joints"]) >= 3:
                out.append(c)
        return out

    def _follow_targets(self, ctx, limb, side, kind, follower=None):
        """Maya판 Follow 선택지 → (라벨, 따라갈 본 또는 None=World)."""
        o = ctx.opts
        master = o.get("hierarchy_naming") == "MASTER"
        tier1 = "Master" if master else "root"
        bones = ctx.arm.data.edit_bones
        world = naming.mch("global_scale") if naming.mch("global_scale") in bones else None
        rows = [("World", world), (tier1, ctx.top_driver)]
        if ctx.spine_parent and ctx.spine_parent != getattr(ctx, "pelvis_ctrl", None):
            rows.append(("root" if master else "COG", ctx.spine_parent))
        if limb == "arm":
            clav = next((c["joints"][0] for c in ctx.comps if c["type"] == "limb"
                         and c["name"] == "clavicle" and c["side"] == side and c["joints"]), None)
            rows.append(("Clav", ctx.flat_target(ctx.def_ctrl.get(clav), follower) if clav else None))
            if kind == "pv":
                rows.append(("hand", None))          # 손 IK — 자리만 잡고 아래에서 채움
        else:
            rows.append((ctx.pelvis_ctrl.replace("_CTRL", "") if getattr(ctx, "pelvis_ctrl", None) else "pelvis",
                         ctx.flat_target(getattr(ctx, "pelvis_ctrl", None), follower)))
            if kind == "pv":
                rows.append(("foot", None))
        return rows

    @staticmethod
    def _twists_of(ctx, j):
        """허벅지·종아리(위팔·아래팔)에 딸린 트위스트 뼈 — Maya판 _leg_twist_bones. 부모를 따라 올라가 j[0]·j[1]을 만나면."""
        ebs = ctx.arm.data.edit_bones
        out = {"upper": [], "lower": []}
        for c in ctx.all_comps:
            if c["type"] != "twist":
                continue
            for t in c["joints"]:
                b = ebs[t].parent if t in ebs else None
                while b is not None:
                    if b.name == j[0]:
                        out["upper"].append(t)
                        break
                    if b.name == j[1]:
                        out["lower"].append(t)
                        break
                    b = b.parent
        return out

    # ── Edit 단계 ────────────────────────────────────────
    def edit(self, ctx):
        L = char_length(ctx)
        nu = CTRL_SCALE_X["head_neck"] * L
        ebs = ctx.arm.data.edit_bones
        for c in self._limbs(ctx):
            side, limb = c["side"], c["name"]
            lr = side.lower()
            j = c["joints"][:3]
            prefix = "hand" if limb == "arm" else "foot"
            # Guide는 L만 — R은 L에서 거울(아마추어 공간 레스트 위치)
            # 가이드는 L에만 — R은 L에서 거울. L 섹션이 꺼져 있어도 L 컴포넌트로 계산(전체 목록)
            pv_pos = side_position(ctx.arm, ctx.all_comps, limb, side, "pv")
            set_pos = side_position(ctx.arm, ctx.all_comps, limb, side, "set")
            if pv_pos is None or set_pos is None:
                raise RuntimeError(tr("Guide Build를 먼저 실행해야 합니다."))
            a0, a2 = ebs[j[0]].head, ebs[j[2]].head
            axis = (a2 - a0)
            if axis.length > 1e-6:
                off = (pv_pos - a0) - axis.normalized() * (pv_pos - a0).dot(axis.normalized())
                if off.length < 0.02 * axis.length:
                    ctx.log(tr("경고: {p0} PV locator가 팔·다리 선 위에 있어 굽는 방향을 정할 수 없습니다 — "
                               "팔꿈치 뒤·무릎 앞으로 옮겨 주십시오", p0=guide_name(limb, side, "pv")))
            pv_pos = self._pv_on_bend_plane(ctx, limb, side, ebs[j[0]].head, ebs[j[1]].head, ebs[j[2]].head, pv_pos)
            # IK 체인(MCH) — 부모는 FK 체인 첫 마디와 같은 곳(쇄골·골반 쪽)
            root_parent = ebs[ctx.def_ctrl[j[0]]].parent.name if ebs[ctx.def_ctrl[j[0]]].parent else None
            # IK 체인(MCH) — 위 두 마디는 관절에서 다음 관절까지 정확히(IK는 본 꼬리로 계산), roll은
            # DEF와 맞춤. 가져온 뼈가 다음 관절을 향하지 않거나 길이가 모자라도 IK가 정확하다.
            # 그 방향이 DEF와 다르면 DEF와 같은 레스트의 자식 MCH를 끼워 DEF가 그걸 따라감(오프셋 유지).
            # 다리에 ball·toe가 있으면 foot 마디도 관절(foot)에서 리프(ball, 없으면 toe)까지 — Maya판 ball_ik(SC)는
            # foot→ball 방향을 조준한다(M4 F2)
            lay = reverse_foot.layout(ctx, c, side) if limb == "leg" else None
            # Thigh·Calf(M5 G2a) / UpperArm·LowerArm(H1) IK CTRL — Maya판 Plugin Setting 토글(기본 켬)
            twists = self._twists_of(ctx, j)
            no_twist = not (twists["upper"] or twists["lower"])
            thigh_on = bool(ctx.opts.get("thigh_ik_ctrl" if limb == "leg" else "upperarm_ik_ctrl", True))
            calf_on = bool(ctx.opts.get("calf_ik_ctrl" if limb == "leg" else "lowerarm_ik_ctrl", True))
            # 정렬: 다리는 항상 World. 팔은 Maya판 "UpperArm/LowerArm IK 컨트롤 정렬"(드롭다운이 없어 기본값
            # "뼈 방향 배치") — 위팔·아래팔 뼈 방향
            world_mid = limb == "leg"
            align_txt = tr("World Origin 정렬") if world_mid else tr("뼈 방향 배치")
            thigh_ik = calf_ik = calf_follow = None
            if thigh_on:
                # 위 마디 IK CTRL: 다리 부모(Pelvis)·팔 부모(쇄골)를 따라가고 IK 체인 시작을 구동
                thigh_ik = f"{_short(j[0])}_IK_CTRL"
                if world_mid:
                    ctx.new_bone_axes(thigh_ik, ebs[j[0]].head.copy(), UP, FRONT, 0.6 * nu, root_parent, "CTRL")
                else:
                    ctx.copy_rest(thigh_ik, j[0], root_parent, "CTRL", length=0.6 * nu)
                ctx.log(tr("빌드: {p0} (Lock_knee 대비 Thigh/UpperArm IK 컨트롤, 정렬={p1})",
                           p0=thigh_ik, p1=align_txt))
                ctx.request_flat(thigh_ik)             # Pelvis·쇄골 스케일은 받지 않음(Maya판 parentConstraint)
            mch, drv = [], []
            for i, b in enumerate(j):
                n = naming.mch(f"{_short(b)}_IK")
                parent = (thigh_ik or root_parent) if i == 0 else mch[-1]
                if i < 2 or (i == 2 and lay):
                    nxt = j[i + 1] if i < 2 else lay["leaf"]
                    h, t = ebs[b].head.copy(), ebs[nxt].head.copy()
                    eb = ctx.new_bone(n, h, t, 0.0, parent, "MCH")
                    eb.align_roll(ebs[b].z_axis)
                    if i == 0:
                        # 첫 마디 X축을 PV 쪽으로 — Pole Angle이 0 근처가 되어, Auto Rotate twist를 더해도
                        # Pole Angle 범위(±180°)에 걸리지 않는다(DEF와의 차이는 G1 오프셋이 흡수)
                        dv = (t - h).normalized()
                        pd = (pv_pos - h) - dv * (pv_pos - h).dot(dv)
                        if pd.length > 1e-9:
                            eb.align_roll(pd.normalized().cross(dv))
                    if i == 1:
                        # 경첩 축(X)을 엉덩이·무릎·발(어깨·팔꿈치·손) 평면의 법선으로 — 원래 뼈 roll이 평면과 조금
                        # 어긋나면 그만큼 옆으로 꺾인 채 굽어 무릎이 PV 평면을 벗어난다. Maya RP 솔버처럼 평면 체인으로
                        # (오프셋은 G1이 흡수). 거의 일직선이면 원래 뼈 축 그대로
                        nrm = (ebs[mch[0]].tail - ebs[mch[0]].head).cross(t - h)
                        if nrm.length > 1e-9 * max((t - h).length, 1e-6) ** 2:
                            nrm.normalize()
                            # 부호 기준 = DEF의 굽힘 축(③ 실험 옵션: +X면 X축, −X면 −X, +Z면 Z축, −Z면 −Z) —
                            # 어떤 옵션이든 IK 경첩 X가 +X 옵션과 같은 방향이 되게
                            from ...normalizer import bend_axis, bend_of
                            b_letter, b_sign, _bi = bend_axis(bend_of(ctx.skel))
                            ref = (ebs[b].z_axis if b_letter == "Z" else ebs[b].x_axis) * b_sign
                            if nrm.dot(ref) < 0:
                                nrm.negate()
                            eb.align_roll(nrm.cross((t - h).normalized()))
                else:
                    ctx.copy_rest(n, b, parent, "MCH")
                ebs[n].use_connect = False
                mch.append(n)
                # DEF가 따라갈 본(레스트 = DEF). 부모 없이 두고 pose 단계에서 Child Of로 IK 마디에 붙인다 —
                # finalize가 IK를 레스트로 푼 실제 포즈로 역행렬을 잡아 Maya판 parentConstraint(maintainOffset)처럼
                # 빌드 순간의 차이(뒤로 꺾인 무릎을 PV 쪽으로 접는 등)를 흡수한다(M5 G1)
                dn = naming.mch(f"{_short(b)}_IK_def")
                ctx.copy_rest(dn, b, None, "MCH")
                drv.append(dn)
            if not thigh_ik:
                ctx.request_flat(mch[0])               # IK 체인 시작이 Pelvis·쇄골을 직접 따라갈 때도 같게
            ik_src = list(mch)                       # DEF용 본(_IK_def)이 Child Of로 따라갈 IK 쪽 본
            subs = None
            if calf_on:
                # Maya판 calf_IK_CTRL: 오프셋이 calf IK 카피본을 따라감(빌드 순간 기준 — finalize에서 역행렬),
                # World 정렬. 무릎 위치를 IK 위에 덧붙여 옮기는 컨트롤
                calf_ik = f"{_short(j[1])}_IK_CTRL"
                calf_follow = naming.mch(f"{calf_ik}_follow")
                knee = ebs[j[1]].head.copy()
                if world_mid:
                    ctx.new_bone_axes(calf_follow, knee, UP, FRONT, 0.6 * nu, None, "MCH")
                    ctx.new_bone_axes(calf_ik, knee, UP, FRONT, 0.6 * nu, calf_follow, "CTRL")
                else:
                    ctx.copy_rest(calf_follow, j[1], None, "MCH", length=0.6 * nu)
                    ctx.copy_rest(calf_ik, j[1], calf_follow, "CTRL", length=0.6 * nu)
                ctx.log(tr("빌드: {p0} (Lock_knee 대비 Calf/LowerArm IK 컨트롤, 정렬={p1})",
                           p0=calf_ik, p1=align_txt))
                # 트위스트 본 없음 경로(Maya판 Sub_noTwist_1/2): 허벅지는 calf_IK_CTRL을, 종아리는 그 위치에서
                # 발을 조준하고 각자 거리 비율만큼 늘어난다 → Stretch To. 트위스트 본 있음 경로는 G5
                subs = []
                for k, m in enumerate(mch[:2]):
                    sn = naming.mch(f"{_short(j[k])}_IK_sub")
                    mb = ebs[m]
                    # 허벅지 Sub는 IK 허벅지를 복사(부모 없음), 종아리 Sub는 무릎 컨트롤의 자식 — Maya판
                    # parentConstraint(calf_IK_CTRL, Sub_noTwist_2) mo: 무릎 컨트롤 rotateY가 종아리만 비튼다(출력 확인)
                    ctx.new_bone(sn, mb.head.copy(), mb.tail.copy(), mb.roll, None if k == 0 else calf_ik, "MCH")
                    subs.append(sn)
                ik_src[0], ik_src[1] = subs
                # 트위스트 본이 있는 리그(Maya판 Sub_1/Sub_2 + 트위스트 시스템)도 허벅지·종아리 결과는 같다 —
                # 출력(트위스트 4개 리그)으로 확인. 트위스트 본 구동은 G5
                if limb == "leg":
                    if no_twist:
                        ctx.log(tr("빌드: Leg Sub_noTwist_1/Sub_noTwist_2 순수 카피본 ({p0})", p0=side))
                    else:
                        ctx.log(tr("빌드: Leg Sub_1/Sub_2 서브체인 ({p0})", p0=side))
                elif no_twist:
                    ctx.log(tr("빌드: Arm Sub_noTwist_1/Sub_noTwist_2 순수 카피본 ({p0})", p0=side))
                else:
                    ctx.log(tr("빌드: Arm Sub_1/Sub_2 서브체인 ({p0})", p0=side))
            elif limb == "leg":
                ctx.log(tr("Leg Sub 체인: Calf IK CTRL 생성이 꺼져 있어 건너뜀 ({p0})", p0=side))
                ctx.log(tr("Leg Sub_noTwist 체인: Calf IK CTRL 생성이 꺼져 있어 건너뜀 ({p0})", p0=side))
            else:
                ctx.log(tr("Arm Sub 체인: LowerArm(ForeArm) IK CTRL 생성이 꺼져 있어 건너뜀 ({p0})", p0=side))
                ctx.log(tr("Arm Sub_noTwist 체인: LowerArm(ForeArm) IK CTRL 생성이 꺼져 있어 건너뜀 ({p0})", p0=side))
            # IK 컨트롤 — hand는 Maya판 기본 "뼈 방향 배치"(hand 관절 방향), foot은 항상 World
            end_head = ebs[j[2]].head.copy()
            ik = f"{_short(j[2])}_IK_CTRL"
            ik_size = 0.6 * nu
            follow_ik = naming.mch(f"{ik}_follow")
            ik_lift = 0.0
            if limb == "arm":
                ctx.copy_rest(follow_ik, j[2], None, "MCH", length=ik_size)
                ctx.copy_rest(ik, j[2], follow_ik, "CTRL", length=ik_size)
            else:
                # Maya판 foot IK: 피벗을 바닥(월드 높이 0, foot의 X·Z 그대로)으로 내리고 셰이프는 발 높이에 둔다
                # (스케일·회전이 바닥 기준 — 발이 바닥을 뚫지 않음). 본 머리 = 피벗, 셰이프는 위로 띄움
                w = ctx.arm.matrix_world
                gw = w @ end_head
                gw.z = 0.0
                ground = w.inverted() @ gw
                ik_lift = (end_head - ground).length
                ctx.new_bone_axes(follow_ik, ground, UP, FRONT, ik_size, None, "MCH")
                ctx.new_bone_axes(ik, ground, UP, FRONT, ik_size, follow_ik, "CTRL")
            target = naming.mch(f"{_short(j[2])}_IK_target")
            if lay:
                # 다리 IK 목표 = Maya foot_ikHandle. 방향은 foot IK 마디의 레스트(SC 핸들처럼 회전을 넘겨줌)
                m = ebs[mch[2]]
                ctx.new_bone(target, m.head.copy(), m.tail.copy(), m.roll, ik, "MCH")
            else:
                ctx.copy_rest(target, j[2], ik, "MCH")
            # 리버스 풋 피벗(M4 F1) — Maya판처럼 foot IK CTRL을 만든 직후
            foot = reverse_foot.build_pivots(ctx, c, side, ik, 0.25 * nu) if lay else None
            if foot:
                # 핵심 IK(M4 F2) — 다리 IK 목표(Maya foot_ikHandle)는 리프 피벗 밑, 앞발 마디·조준 목표 생성
                ebs[target].parent = ebs[foot["names"]["ball"]]
                reverse_foot.build_core(ctx, foot, mch[2], side, 0.25 * nu)
                reverse_foot.build_autorotate(ctx, foot, follow_ik, side, 0.25 * nu)
            stretch = None
            if True:                                     # 다리(M5 G2b)·팔(H2) 공통
                # Stretch 측정(M5 G2b) — Maya판 thigh/foot orient·current 로케이터.
                # orient: 엉덩이와, 엉덩이에서 발 쪽으로 '뼈 길이 합'만큼 떨어진 점(A안) — Global Scale을 따라감
                # current: 엉덩이 쪽은 thigh_IK_CTRL(끄면 Pelvis를 따라가는 IK 첫 마디 머리), 발 쪽은 foot IK CTRL
                hip, kn, ft = ebs[j[0]].head.copy(), ebs[j[1]].head.copy(), ebs[j[2]].head.copy()
                chain = (kn - hip).length + (ft - kn).length
                straight = (ft - hip).length
                gs = GLOBAL_SCALE_BONE if GLOBAL_SCALE_BONE in ebs else None
                LB = "Leg" if limb == "leg" else "Arm"
                t_or = naming.mch(f"{LB}_IK_{lr}_{_short(j[0])}_orient_loc")
                f_or = naming.mch(f"{LB}_IK_{lr}_{_short(j[2])}_orient_loc")
                f_cur = naming.mch(f"{LB}_IK_{lr}_{_short(j[2])}_current_loc")
                ctx.new_bone_axes(t_or, hip, UP, FRONT, 0.25 * nu, gs, "MCH")
                dirv = (ft - hip).normalized() if straight > 1e-9 else Vector((0.0, 0.0, -1.0))
                ctx.new_bone_axes(f_or, hip + dirv * chain, UP, FRONT, 0.25 * nu, gs, "MCH")
                ctx.new_bone_axes(f_cur, ft, UP, FRONT, 0.25 * nu, ik, "MCH")
                t_cur = thigh_ik
                if not t_cur:
                    # Thigh/UpperArm IK CTRL을 끄면 엉덩이(어깨) 쪽 측정점 = 부모(Pelvis·쇄골)를 따라가는 숨김 본.
                    # IK 첫 마디를 직접 재면 그 마디 스케일 드라이버가 자기 위치를 다시 읽어 순환이 생겼다
                    t_cur = naming.mch(f"{LB}_IK_{lr}_{_short(j[0])}_current_loc")
                    ctx.new_bone_axes(t_cur, hip, UP, FRONT, 0.25 * nu, root_parent, "MCH")
                    ctx.request_flat(t_cur)
                ctx.log(tr("{p0} Stretch 기준 거리: 직선 {p1:.3f} → 뼈 길이 합 {p2:.3f}",
                           p0=f"{LB}({side})", p1=straight * 100.0, p2=chain * 100.0))
                stretch = dict(t_or=t_or, f_or=f_or, f_cur=f_cur, t_cur=t_cur,
                               chain=chain, lt=(kn - hip).length, lc=(ft - kn).length)
                # 늘어난 길이를 자식이 다시 늘이지 않게 — 부모 스케일을 같은 축에만 받는 ALIGNED로 두고 드라이버가 나눠 준다
                ebs[mch[1]].inherit_scale = 'ALIGNED'
                ebs[mch[2]].inherit_scale = 'ALIGNED'
            fk_space = []
            if True:                                     # 팔도 같은 구조(Maya판 FK offset = parentConstraint mo)
                # Maya판 FK: calf·foot FK offset이 부모 FK 컨트롤을 parentConstraint(mo)로 따라감 — 위치는 늘어난
                # 부모 끝을 따라가되 스케일은 물려받지 않는다(출력: FK 허벅지 Y 1.5에도 종아리 1.0).
                # 스케일을 끊는 숨김 본을 끼우고 Global Scale만 따로 받는다
                for b in j[1:3]:
                    cn = ctx.def_ctrl[b]
                    par = ebs[cn].parent
                    if par is None:
                        continue
                    spn = naming.mch(f"{cn}_space")
                    ctx.copy_rest(spn, cn, par.name, "MCH")
                    ebs[spn].inherit_scale = 'NONE'
                    ebs[cn].use_connect = False
                    ebs[cn].parent = ebs[spn]
                    fk_space.append(spn)
            fk_sq = None
            if ctx.opts.get("squash_enabled", False):
                # Squash 3단계(FK) — FK 컨트롤 밑에 DEF와 같은 레스트의 굵기용 본(Maya판 CopyBone_FK의 나머지 두 축)
                fk_sq = []
                for b in j[:2]:
                    fd = ctx.def_ctrl[b]
                    par = naming.mch(b) if naming.mch(b) in ebs else fd
                    sq = naming.mch(f"{_short(b)}_FK_sq")
                    ctx.copy_rest(sq, b, par, "MCH")
                    fk_sq.append(sq)
            # PV
            pv = f"{prefix}_PV_{lr}_IK_CTRL"
            follow_pv = naming.mch(f"{pv}_follow")
            ctx.new_bone_axes(follow_pv, pv_pos, UP, FRONT, 0.5 * nu, None, "MCH")
            ctx.new_bone_axes(pv, pv_pos, UP, FRONT, 0.5 * nu, follow_pv, "CTRL")
            # Set — 결과 손·발(DEF)을 따라감. hand Set은 Maya판처럼 항상 hand 관절 방향
            st = f"{prefix}_{lr}_Set_CTRL"
            # Maya판 Set Follow: Set의 오프셋이 IK CTRL(IKFK)·끝 FK CTRL(1−IKFK)을 오프셋 유지로 블렌드
            # (blendMatrix). 결과 뼈가 아니라 컨트롤을 따라가므로 Roll·Swivel에 Set이 끌려가지 않는다(M4 F4)
            follow_set = naming.mch(f"{st}_follow")
            if limb == "arm":
                hd = (ebs[j[2]].tail - ebs[j[2]].head).normalized()
                ctx.new_bone(follow_set, set_pos, set_pos + hd * 0.5 * nu, ebs[j[2]].roll, None, "MCH")
                ctx.new_bone(st, set_pos, set_pos + hd * 0.5 * nu, ebs[j[2]].roll, follow_set, "CTRL")
            else:
                ctx.new_bone_axes(follow_set, set_pos, UP, FRONT, 0.5 * nu, None, "MCH")
                ctx.new_bone_axes(st, set_pos, UP, FRONT, 0.5 * nu, follow_set, "CTRL")
            # PV 연결선 — 팔꿈치·무릎(IK 중간 마디 head)에서 PV로. Maya판 "PoleVector Visibility 활성화"
            # (기본 끔)가 켜졌을 때만 만든다
            line = None
            if ctx.opts.get("pv_curve_enabled", False):
                line = f"{prefix}_PV_{lr}_IK_line"
                mid_head = ebs[j[1]].head.copy()
                d = (pv_pos - mid_head)
                ctx.new_bone(line, mid_head, mid_head + (d if d.length > 1e-6 else Vector((0, 0, 0.01))), 0.0,
                             mch[0], "CTRL")
            # FK 체인 컨트롤에 붙어 있던 다른 컨트롤(손가락·볼·트위스트 등)은 결과 뼈(DEF)를 따라가게
            fk = [ctx.def_ctrl[b] for b in j]
            for eb in ebs:
                if eb.parent is not None and eb.parent.name in fk and eb.name not in fk \
                        and eb.name.endswith("_CTRL"):
                    eb.parent = ebs[j[fk.index(eb.parent.name)]]
            twist_space = None
            if calf_on and twists["upper"]:
                # Maya판 Sub_1(허벅지 트위스트 기준): 실제 허벅지를 따라가고 실제 종아리를 SC로 조준하는데, 핸들이
                # 실제 종아리를 parentConstraint(mo)로 따라가서 비틀림이 종아리 회전을 따른다(출력: 무릎 컨트롤
                # rotateY 30 → 허벅지 트위스트만 30° 비틀림). 종아리 트위스트(Sub_2)는 실제 종아리와 같아 그대로
                twist_space = naming.mch(f"{_short(j[0])}_twist_space")
                twist_ref = naming.mch(f"{_short(j[0])}_twist_ref")
                ctx.copy_rest(twist_space, j[0], None, "MCH")
                ctx.copy_rest(twist_ref, j[0], j[1], "MCH")
                for t in twists["upper"]:
                    tc = ctx.def_ctrl.get(t)
                    if tc and tc in ebs and ebs[tc].parent is not None and ebs[tc].parent.name == j[0]:
                        ebs[tc].parent = ebs[twist_space]
                twist_space = (twist_space, twist_ref)
            roll = None
            if True:
                # 다리: 발 FK 롤 / 팔: 손 IK·FK 롤을 IKFK로 블렌드(Maya판 _build_arm_twist C단계, blend_ikfk=True)
                # 발 FK 롤(Maya판 _build_limb_roll_pipeline) → 트위스트 본(트위스트 있는 구조, C단계) /
                # 종아리 AutoRotate(트위스트 없는 구조 _build_limb_autorotate_forroll, 또는 종아리에 웨이트가 있을 때)
                from ....ui.ctrl_layout import bone_has_weights
                rt = ctx.opts.get("twist_ratios", {}) or {}
                calf_w = no_twist or bone_has_weights(ctx.skel, j[1])   # 웨이트는 스킨 뼈대
                calf_r = float(rt.get(f"{j[1]}__roll", 1.0 if no_twist else 0.0)) if calf_w else 0.0
                rows = []
                tw_all = set(twists["upper"]) | set(twists["lower"])
                for part, lst in (("upper", twists["upper"]), ("lower", twists["lower"])):
                    for t in lst:
                        tc = ctx.def_ctrl.get(t)
                        if not tc or tc not in ebs:
                            continue
                        r_ = float(rt.get(t, 0.0 if part == "upper" else 1.0))
                        # 중첩 트위스트(트위스트의 부모가 트위스트 — 3ds Max Biped 등): 부모 트위스트가 이미 받은 롤을
                        # 물려받으므로 자기 비율 − 부모 비율만 더 돈다(형제 구조는 해당 없음)
                        ptw = ebs[t].parent.name if (t in ebs and ebs[t].parent is not None
                                                     and ebs[t].parent.name in tw_all) else None
                        if ptw:
                            r_ -= float(rt.get(ptw, 0.0 if part == "upper" else 1.0))
                        elif part == "lower" and calf_w:
                            r_ -= calf_r                         # 종아리가 먼저 받은 만큼 빼서 이중 롤 방지
                        rb = naming.mch(f"{_short(t)}_roll")
                        par = ebs[tc].parent
                        ctx.copy_rest(rb, tc, par.name if par else None, "MCH")
                        ebs[tc].use_connect = False
                        ebs[tc].parent = ebs[rb]
                        rows.append((rb, r_, t, part, ptw))
                calf_roll = None
                if calf_w:
                    # 종아리 자신도 calf_r만큼(Maya판 calf_Prt_loc_AutoRotate) — FK 쪽 DEF 원천 밑에 롤 본
                    src = (fk_sq[1] if fk_sq else (naming.mch(j[1]) if naming.mch(j[1]) in ebs else fk[1]))
                    calf_roll = naming.mch(f"{_short(j[1])}_FK_roll")
                    ctx.copy_rest(calf_roll, j[1], src, "MCH")
                    if twist_space:
                        # Maya판: 종아리 롤이 허벅지 트위스트로 새지 않게 Sub_1 핸들을 롤이 빠진 종아리 방향 널로.
                        # 허벅지 트위스트 기준 본을 종아리 밑 '롤 되돌림' 본 밑으로
                        nr = naming.mch(f"{_short(j[1])}_noroll")
                        ctx.copy_rest(nr, j[1], j[1], "MCH")
                        ebs[twist_space[1]].parent = ebs[nr]
                        calf_noroll = nr
                    else:
                        calf_noroll = None
                else:
                    calf_noroll = None
                rollsrc = rollsrc_ik = calf_roll_ik = None
                if rows or calf_roll:
                    # 롤 원천 = 끝 FK(·IK) 컨트롤 자신의 로컬 회전(쿼터니언) — 별도 본 없이 드라이버가 직접 읽음
                    rollsrc = fk[2]
                    if limb == "arm":
                        rollsrc_ik = ik
                        if calf_roll:
                            # 팔은 IK 쪽에도 손 롤이 있다 — DEF 아래팔이 IK로 따라가는 본 밑에 IK 롤 본
                            calf_roll_ik = naming.mch(f"{_short(j[1])}_IK_roll")
                            ctx.copy_rest(calf_roll_ik, j[1], drv[1], "MCH")
                    roll = dict(rows=rows, calf_roll=calf_roll, calf_r=calf_r, calf_w=calf_w, rollsrc=rollsrc,
                                rollsrc_ik=rollsrc_ik, calf_roll_ik=calf_roll_ik, noroll=calf_noroll)
            if foot:
                reverse_foot.build_leaf_follow(ctx, foot)          # M4 F5 — 볼(없으면 toe) 컨트롤 오프셋
            self.limbs.append(dict(side=side, limb=limb, joints=j, mch=mch, drv=drv, ik=ik, ik_lift=ik_lift, roll=roll, twist_space=twist_space, twists=twists, no_twist=no_twist, fk_space=fk_space, fk_sq=fk_sq, stretch=stretch, thigh_ik=thigh_ik, calf_ik=calf_ik, calf_follow=calf_follow, subs=subs, ik_src=ik_src, pv=pv, set=st, follow_set=follow_set, line=line,
                                   target=target, foot=foot, follow_ik=follow_ik, follow_pv=follow_pv, fk=fk, nu=nu,
                                   ik_rows=self._follow_targets(ctx, limb, side, "ik", follow_ik),
                                   pv_rows=self._follow_targets(ctx, limb, side, "pv", follow_pv)))

    # ── Pose 단계 ────────────────────────────────────────
    def pose(self, ctx):
        o = ctx.opts
        A = ctx.arm
        for d in self.limbs:
            side, limb = d["side"], d["limb"]
            s = side
            nu = d["nu"]
            Limb = "Arm" if limb == "arm" else "Leg"
            # 셰이프·색
            # Maya판 IK 셰이프 개별 지정: upperArm(thigh) · lowerArm(calf) · hand(foot) 행
            from ..keys import per_key, arm_ik_items, leg_ik_items
            ikm = f"{limb}_ik_{s}"
            items = (arm_ik_items if limb == "arm" else leg_ik_items)(d["joints"])
            ik_key = {"end": ctx.key_for(ikm, per_key(ikm, items[-1]) if items else None),
                      "up": ctx.key_for(ikm, per_key(ikm, d["joints"][0])),
                      "lo": ctx.key_for(ikm, per_key(ikm, d["joints"][1]) if len(d["joints"]) > 1 else None)}
            ctx.set_shape(d["ik"], ctx.shape_of(f"{limb}_ik_{s}", "cube"), key=ik_key["end"],
                          scale=(0.6 * nu,) * 3, color=ctx.color_of(f"{limb}_ik_{s}"),
                          translation=(0.0, d["ik_lift"], 0.0))         # foot: 피벗은 바닥, 셰이프는 발 높이
            ctx.set_shape(d["pv"], ctx.shape_of(f"{limb}_pv_{s}", "octahedron"), key=f"{limb}_pv_{s}",
                          scale=(0.5 * nu,) * 3, color=ctx.color_of(f"{limb}_pv_{s}"))
            set_key = f"{'hand' if limb == 'arm' else 'foot'}_set_{s}"
            # Maya판(harin 출력): foot Set 십자는 세로로 서서 정면을 봄, hand Set은 바닥과 나란함.
            # Set 본은 Y가 위·Z가 정면이라, 발은 위젯을 X로 90° 돌려 법선이 정면(본 Z)을 향하게
            if limb == "leg":
                set_rot = (math.radians(90), 0.0, 0.0)
            else:
                # hand Set(Maya판): 십자가 '뼈 방향 × 앞쪽 축' 평면에 놓임 — 위젯 X → 뼈, Z → 앞쪽, 법선 Y → 남은 축
                f, w = ctx.front_up_local(d["set"])
                set_rot = ctx.euler_from_axes(Vector((0.0, 1.0, 0.0)), w, f)
            ctx.set_shape(d["set"], ctx.shape_of(set_key, "cross"), scale=(0.5 * nu,) * 3,
                          rotation=set_rot, color=ctx.color_of(set_key), key=set_key)
            for b, part in ((d["thigh_ik"], "up"), (d["calf_ik"], "lo")):
                if b:
                    ctx.set_shape(b, ctx.shape_of(f"{limb}_ik_{s}", "cube"), key=ik_key[part],
                                  scale=(0.6 * nu,) * 3, color=ctx.color_of(f"{limb}_ik_{s}"))
            for b in (d["ik"], d["pv"], d["set"], d["thigh_ik"], d["calf_ik"]):
                if b:
                    A.pose.bones[b].use_custom_shape_bone_size = False
            if d["line"]:
                ctx.set_shape(d["line"], "pv_line", color=ctx.color_of(f"{limb}_pv_{s}"))
                A.pose.bones[d["line"]].use_custom_shape_bone_size = True
                A.data.bones[d["line"]].hide_select = True
            # 잠금(Maya판 채널 잠금: PV·Set은 회전·스케일, IK는 스케일)
            ctx.lock(d["pv"], rot=True, scale=True)
            ctx.lock(d["set"], loc=True, rot=True, scale=True)
            ctx.lock(d["ik"], scale=True)
            if d["thigh_ik"]:
                ctx.lock(d["thigh_ik"], rot=True, scale=True)        # Maya판: 이동만
            if d["calf_ik"]:
                # Maya판: 종아리는 Ry(World 위쪽 축)만, 아래팔은 주축(뼈 방향 = Blender Y)만 — 둘 다 Y
                ctx.lock(d["calf_ik"], rot=(True, False, True), scale=True)
            if d["line"]:
                ctx.lock(d["line"], loc=True, rot=True, scale=True, governed=False)   # 표시용 선
            for b in d["fk"] + [d["ik"], d["pv"], d["set"]] + [x for x in (d["thigh_ik"], d["calf_ik"]) if x]:
                ctx.set_link(b, d["set"])
            # IK
            ikc = ctx.add_constraint(d["mch"][1], 'IK', "RISO_IK")
            ikc.target, ikc.subtarget = A, d["ik"]
            ikc.pole_target, ikc.pole_subtarget = A, d["pv"]
            ikc.chain_count = 2
            ikc.use_stretch = False
            ikc.pole_angle = self._pole_angle(A, d["mch"][0], d["mch"][1], d["pv"])
            # Maya판 preferredAngle(경첩 축·굽는 방향)의 Blender판: 중간 뼈(종아리·아래팔)는 IK에서
            # X축(③의 굽힘 축)으로만 돈다(경첩). 어느 쪽으로 접히는지는 finalize가 PV 쪽으로 실제
            # 접히는 Pole Angle을 골라 정한다 — 레스트에서 무릎이 살짝 뒤·옆으로 굽어 있어도 PV 쪽.
            # IK 체인 MCH는 굽힘 축 옵션과 상관없이 항상 X 경첩(Blender IK Pole 정렬이 X 굽힘을 가정 — edit
            # 단계에서 경첩 X를 평면 법선으로 맞춤). 스킨·FK 쪽 roll 차이는 _IK_def(G1 오프셋)가 흡수
            mid = A.pose.bones[d["mch"][1]]
            mid.lock_ik_y = mid.lock_ik_z = True
            # IK는 본의 현재 포즈에서 풀기 시작하므로, 숨김 IK 무릎에 굽는 쪽으로 작은 각도를 주어
            # 출발점을 정한다(Maya판 preferredAngle 값의 역할). 목표에 맞춰 IK가 다시 풀기 때문에
            # 레스트 자세는 바뀌지 않는다.
            mid.rotation_mode = 'XYZ'
            mid.rotation_euler = (math.radians(-PREFERRED_DEG), 0.0, 0.0)
            if d["foot"]:
                ikc.subtarget = d["target"]              # Maya foot_ikHandle — 리프 피벗 밑
                reverse_foot.pose_core(ctx, d)
                reverse_foot.pose_attrs(ctx, d)          # Follow보다 먼저(Maya판 속성 순서)
            else:
                rot = ctx.add_constraint(d["mch"][2], 'COPY_ROTATION', "RISO_IKRot")
                rot.target, rot.subtarget = A, d["target"]
            if d.get("stretch"):
                self._pose_stretch(ctx, d, o, s)
            # Set_CTRL 속성 — Maya판 순서·이름·기본값
            int_type = o.get(f"{limb}_ik_type_{s}", "FLOAT") == "INTEGER"
            ctx.add_separator(d["set"], "Set")                     # Maya판 Set 구분선(IKFK 위)
            ikfk0 = 1 if limb == "leg" else 0                 # 다리는 빌드 직후 IK(요청), 팔은 FK
            ctx.add_prop(d["set"], "IKFK", ikfk0 if int_type else float(ikfk0), min=0, max=1,
                         description="0 = FK, 1 = IK")
            # Auto_Rotate — Maya판 IKFK와 같은 전환 속성 타입(손의 롤 연결은 H4)
            ctx.add_prop(d["set"], "Auto_Rotate", 0 if int_type else 0.0, min=0, max=1)
            if o.get("squash_enabled", False):
                ctx.add_prop(d["set"], "Squash", 0 if int_type else 0.0, min=0, max=1)   # Maya판: Auto_Rotate 바로 아래
            vis_names = (f"{Limb}_IK_visibility", f"{Limb}_FK_visibility") if limb == "arm" \
                else (f"{Limb}_FK_visibility", f"{Limb}_IK_visibility")
            for vn in vis_names:
                ctx.add_prop(d["set"], vn, 0, min=0, max=2, description="0 Auto · 1 On · 2 Off")
                ctx.set_enum_labels(d["set"], vn, VIS_LABELS)
            if limb == "leg":
                self._pose_foot_set(ctx, d)
            else:
                self._pose_hand_set(ctx, d)
            # Maya판 _build_leg/arm_channel_lock: 위·아래 마디 FK 스케일은 주축(뼈 방향 = Blender Y)만 열고,
            # 끝(foot·hand) FK는 전부 잠금(Foot_Scale·Hand_Scale이 구동)
            for b in d["fk"][:2]:
                ctx.lock(b, scale=(True, False, True))
            if limb == "arm":
                ctx.log(tr("빌드: Arm 컨트롤 채널 잠금 ({p0})", p0=side))
            if d["line"]:
                ctx.add_prop(d["set"], "PoleVector_Curve", 1, min=0, max=1)
            set_path = f'pose.bones["{d["set"]}"]'
            k = ("k", f'{set_path}["IKFK"]')
            # Set Follow — IK CTRL(IKFK) · 끝 FK CTRL(1−IKFK). Armature 컨스트레인트는 대상의 레스트 대비
            # 변화만 옮기므로 Maya판 parentConstraint(maintainOffset)와 같다
            sc = ctx.add_constraint(d["follow_set"], 'ARMATURE', "RISO_SetFollow")
            for i, (tgt, expr) in enumerate(((d["ik"], "k"), (d["fk"][2], "1 - k"))):
                t = sc.targets.new()
                t.target, t.subtarget = A, tgt
                ctx.add_driver(d["follow_set"], f'constraints["RISO_SetFollow"].targets[{i}].weight', -1, expr, [k])
            if d["foot"]:
                reverse_foot.pose_autorotate(ctx, d)
                reverse_foot.pose_leaf_follow(ctx, d, k)
            if d.get("stretch") and o.get("squash_enabled", False):
                self._pose_squash(ctx, d, o, s, k)
            if d.get("roll"):
                self._pose_twist_roll(ctx, d)
            for spn in d.get("fk_space") or []:
                self._global_scale_only(ctx, spn, keep_own=True)
            if d.get("twist_space"):
                sp_, _rf = d["twist_space"]
                j0, j1 = d["joints"][0], d["joints"][1]
                # 위 마디 트위스트 기준(Maya판 Sub_1 대체) — 회전은 위 마디(j0)에서, 아래 마디에서 가져오지 않는다.
                # 예전: 아래 마디를 따라 도는 기준(twist_ref)을 통째로 복사한 뒤 Damped Track으로 Y만 되돌렸는데,
                # 최단 호 되돌림은 굽힘의 역이 아니라서 레스트에서 팔꿈치·무릎이 굽어 있으면 굽힘 중 위 마디 축 방향
                # 성분이 트위스트로 샜다(Cosmo: 아래팔 FK X 90° → 위팔 트위스트 −30°).
                # 의도(팔꿈치·무릎 IK 컨트롤 rotateY → 위 마디 트위스트만 비틂)는 그 컨트롤의 로컬 Y 회전만 IK일 때
                # 위 마디 축 둘레로 더해서 지킨다. 순서: 위치 → 회전 → (IK 컨트롤 Y) → 조준 → 스케일
                for ctype, name, tgt in (('COPY_LOCATION', "RISO_TwistLoc", j0), ('COPY_ROTATION', "RISO_TwistRot", j0)):
                    c_ = ctx.add_constraint(sp_, ctype, name)
                    c_.target, c_.subtarget = A, tgt
                if d.get("calf_ik"):
                    cy = ctx.add_constraint(sp_, 'COPY_ROTATION', "RISO_TwistIKRoll")
                    cy.target, cy.subtarget = A, d["calf_ik"]
                    cy.use_x = cy.use_z = False
                    cy.mix_mode = 'AFTER'                       # 지금 방향(위 마디) 다음에 자기 Y축 둘레로
                    cy.target_space = cy.owner_space = 'LOCAL'
                    ctx.add_driver(sp_, 'constraints["RISO_TwistIKRoll"].influence', -1, "k", [k])   # IK일 때만
                for ctype, name, tgt in (('DAMPED_TRACK', "RISO_TwistAim", j1), ('COPY_SCALE', "RISO_TwistScale", j0)):
                    c_ = ctx.add_constraint(sp_, ctype, name)
                    c_.target, c_.subtarget = A, tgt
            # IK 마디 → DEF용 본: Child Of(역행렬은 finalize에서 레스트 풀이로)
            if d["calf_ik"]:
                cf = ctx.add_constraint(d["calf_follow"], 'CHILD_OF', "RISO_IKOffset")
                cf.target, cf.subtarget = A, d["mch"][1]
                # 스케일도 켜 둔다 — 레스트에서 흡수한 오프셋(역행렬) 위치가 Global Scale·IK 마디 스케일을 따라 커져야
                # Global Scale을 바꿔도 무릎·팔꿈치가 밀리지 않는다(Maya판 parentConstraint mo도 오프셋 위치는 대상 스케일을
                # 따라감). 본 자체의 스케일은 아래 RISO_GlobalScale(Copy Scale)이 Global만 남긴다
                self._global_scale_only(ctx, d["calf_follow"])                 # Global Scale만은 따라가게
                cf.inverse_matrix = (A.matrix_world @ A.data.bones[d["mch"][1]].matrix_local).inverted()
                B_ = A.data.bones
                s0, s1 = d["subs"]
                c0 = ctx.add_constraint(s0, 'COPY_TRANSFORMS', "RISO_Sub")
                c0.target, c0.subtarget = A, d["mch"][0]
                st0 = ctx.add_constraint(s0, 'STRETCH_TO', "RISO_SubStretch")
                st0.target, st0.subtarget = A, d["calf_ik"]
                st0.rest_length, st0.volume = B_[s0].length, 'NO_VOLUME'
                st1 = ctx.add_constraint(s1, 'STRETCH_TO', "RISO_SubStretch")
                st1.target, st1.subtarget = A, d["mch"][2]
                st1.rest_length, st1.volume = B_[s1].length, 'NO_VOLUME'
            for m, dn in zip(d["ik_src"], d["drv"]):
                co = ctx.add_constraint(dn, 'CHILD_OF', "RISO_IKOffset")
                co.target, co.subtarget = A, m
                co.inverse_matrix = (A.matrix_world @ A.data.bones[m].matrix_local).inverted()
            # DEF 블렌드: IK MCH Copy Transforms, influence = IKFK
            ci = (d.get("roll") or {}).get("calf_roll_ik")
            for b, m in zip(d["joints"], d["drv"]):
                if ci and b == d["joints"][1]:
                    m = ci                                   # 팔: IK 쪽 아래팔 롤(손 IK 롤 × 비율)
                con = ctx.add_constraint(b, 'COPY_TRANSFORMS', "RISO_IKBlend")
                con.target, con.subtarget = A, m
                ctx.add_driver(b, 'constraints["RISO_IKBlend"].influence', -1, "k", [k])
            # 사슬 잇기 — IK(늘림)·FK 사슬을 본마다 월드로 섞으면, IKFK 중간값에서 섞인 부모 끝과 섞인 자식 시작이
            # 서로 다른 점에 온다(팔꿈치 틈 최대 약 4cm — 길이가 다른 두 사슬의 위치·회전·스케일을 따로 섞기 때문).
            # 둘째 마디부터는 섞은 뒤 시작점을 섞인 부모의 끝에 붙인다(레스트에서 부모 끝 = 자식 시작인 경우만).
            # IKFK 0·1에서는 원래 붙어 있어 결과가 같고, 회전·스케일은 그대로 섞인 값.
            JB = A.data.bones
            for pj, b in zip(d["joints"], d["joints"][1:]):
                bb = JB.get(b)
                if bb is None or bb.parent is None or bb.parent.name != pj:
                    continue
                if (bb.head_local - bb.parent.tail_local).length > 1e-4 * max(bb.parent.length, 1e-6):
                    continue
                pin = ctx.add_constraint(b, 'COPY_LOCATION', "RISO_ChainPin")
                pin.target, pin.subtarget = A, pj
                pin.head_tail = 1.0
            # 표시 전환(Maya판 condition: Off 숨김 · On 보임 · Auto는 FK는 IKFK<1, IK는 IKFK>0일 때 보임)
            fkm = ("m", f'{set_path}["{Limb}_FK_visibility"]')
            ikm = ("m", f'{set_path}["{Limb}_IK_visibility"]')
            for b in d["fk"]:
                ctx.add_driver(b, "hide", -1, "m == 2 or (m == 0 and k >= 1)", [fkm, k])
            for b in [d["ik"], d["pv"]] + [x for x in (d["thigh_ik"], d["calf_ik"]) if x]:
                ctx.add_driver(b, "hide", -1, "m == 2 or (m == 0 and k <= 0)", [ikm, k])
            if d["line"]:
                ctx.add_driver(d["line"], "hide", -1, "m == 2 or (m == 0 and k <= 0) or c < 0.5",
                               [ikm, k, ("c", f'{set_path}["PoleVector_Curve"]')])
                stc = ctx.add_constraint(d["line"], 'STRETCH_TO', "RISO_PVLine")
                stc.target, stc.subtarget = A, d["pv"]
                stc.rest_length = A.data.bones[d["line"]].length
                stc.volume = 'NO_VOLUME'

            # Follow — 숨김 본에 Armature 컨스트레인트(타깃별 가중치 = Follow == i)
            for bone, ctrl, rows in ((d["follow_ik"], d["ik"], d["ik_rows"]),
                                     (d["follow_pv"], d["pv"], d["pv_rows"])):
                rows = [(lab, (d["ik"] if lab in ("hand", "foot") else tgt)) for lab, tgt in rows]
                ctx.add_prop(ctrl, "Follow", 1, min=0, max=len(rows) - 1,
                             description=" · ".join(f"{i} {lab}" for i, (lab, _t) in enumerate(rows)))
                ctx.set_enum_labels(ctrl, "Follow", [lab for lab, _t in rows])
                arm_c = ctx.add_constraint(bone, 'ARMATURE', "RISO_Follow")
                f = ("f", f'pose.bones["{ctrl}"]["Follow"]')
                for i, (lab, tgt) in enumerate(rows):
                    if tgt is None:
                        continue
                    t = arm_c.targets.new()
                    t.target, t.subtarget = A, tgt
                    ctx.add_driver(bone, f'constraints["RISO_Follow"].targets[{len(arm_c.targets) - 1}].weight',
                                   -1, f"f == {i}", [f])

    @staticmethod
    def _pose_stretch(ctx, d, o, s):
        """Maya판 _build_leg_stretch_softness_lockknee + _build_leg_length_offset(노드망을 식으로). 출력으로 확인:
        r = |thigh_current − foot_current| / |orient 두 점(뼈 길이 합)|, S = IK_Softness, D = Softness_Dir, K = Lock_knee
          소프트 값  Positive: 허벅지 = 종아리 = max(r, 1) + 0.01·S
                     Negative: 허벅지 = max(r − 0.005·S, 1 − 0.01·S), 종아리 = max(r + 0.005·S, 1)
          lockKnee_bc = K + (1 − K)·소프트                               (Squash 1단계 입력이기도 함)
          스트레치 배율 = 1 + Stretch·(lockKnee_bc − 1) + IKFK·(Length_offset − 1)   (Length Offset은 켰을 때만)
          Lock 길이 배율 = 1 + K·(|시작점 − PV| / 뼈 길이 − 1)
          최종 = 스트레치 배율 × Lock 길이 배율 → IK 허벅지·종아리 마디의 Y 스케일(종아리·발은 부모 배율로 나눔)"""
        A = ctx.arm
        ik, st = d["ik"], d["stretch"]
        side = d["side"]
        limb = d["limb"]
        LB = "Leg" if limb == "leg" else "Arm"
        LK = "Lock_knee" if limb == "leg" else "Lock_elbow"       # Maya판 속성 이름
        int_type = o.get(f"{limb}_ik_type_{s}", "FLOAT") == "INTEGER"
        lo_on = bool(o.get("ik_length_offset", False))
        vo_on = bool(o.get("ik_volume_offset", False)) and bool(o.get("squash_enabled", False))
        if limb == "arm":
            ctx.add_separator(ik, "Set")                 # Maya판 Hand IK: Set 구분선이 맨 위(발은 Foot_Roll·Swivel 다음)
        # 속성 — Maya판 순서: Length_offset → Volume_offset → Stretch → Softness_Dir → IK_Softness → Lock_knee
        for on, pre, key in ((lo_on, "Length_offset", "lo"), (vo_on, "Volume_offset", "vo")):
            if on:
                for part in ("upper", "lower"):
                    mn = float(o.get(f"{limb}_{key}_{part}_min_{s}", 0.1))
                    mx = float(o.get(f"{limb}_{key}_{part}_max_{s}", 2.0))
                    ctx.add_prop(ik, f"{pre}_{part}", 1.0, min=mn, max=mx, soft_min=mn, soft_max=mx)
        ctx.add_prop(ik, "Stretch", 0 if int_type else 0.0, min=0, max=1)
        ctx.add_prop(ik, "Softness_Dir", 0, min=0, max=1, description="0 Positive · 1 Negative")
        ctx.set_enum_labels(ik, "Softness_Dir", ("Positive", "Negative"))
        smax = float(o.get(f"{limb}_ik_softness_max_{s}", 20.0) or 20.0)
        ctx.add_prop(ik, "IK_Softness", 0.0, min=0.0, max=smax, soft_min=0.0, soft_max=smax)
        ctx.add_prop(ik, LK, 0 if int_type else 0.0, min=0, max=1)
        p = f'pose.bones["{ik}"]'
        sp = f'pose.bones["{d["set"]}"]'
        m0, m1 = d["mch"][0], d["mch"][1]
        # 1) lockKnee_bc(허벅지·종아리) — 숨김 속성
        vs = [("c", {"diff": (st["t_cur"], st["f_cur"])}), ("w", {"diff": (st["t_or"], st["f_or"])}),
              ("e", f'{p}["Softness_Dir"]'), ("q", f'{p}["IK_Softness"]'), ("k", f'{p}["{LK}"]')]
        thigh = "(max(c / w - 0.005 * q, 1 - 0.01 * q) if e > 0.5 else max(c / w, 1) + 0.01 * q)"
        calf = "(max(c / w + 0.005 * q, 1) if e > 0.5 else max(c / w, 1) + 0.01 * q)"
        for m, soft in ((m0, thigh), (m1, calf)):
            ctx.add_prop(m, "_riso_lkb", 1.0)
            ctx.add_driver(m, '["_riso_lkb"]', -1, f"k + (1 - k) * {soft}", vs)
        # 2) 길이 배율 — 숨김 속성
        for m, part, far, kk in ((m0, "upper", ("u", {"diff": (st["t_cur"], d["pv"])}), st["chain"] / st["lt"]),
                                 (m1, "lower", ("u", {"diff": (d["pv"], st["f_cur"])}), st["chain"] / st["lc"])):
            v2 = [("b", f'pose.bones["{m}"]["_riso_lkb"]'), ("t", f'{p}["Stretch"]'), ("k", f'{p}["{LK}"]'),
                  far, ("w", {"diff": (st["t_or"], st["f_or"])})]
            lo = ""
            if lo_on:
                v2 += [("g", f'{sp}["IKFK"]'), ("o", f'{p}["Length_offset_{part}"]')]
                lo = " + g * (o - 1)"
            ctx.add_prop(m, "_riso_len", 1.0)
            ctx.add_driver(m, '["_riso_len"]', -1, f"(1 + t * (b - 1){lo}) * (1 + k * (u * {kk:.9f} / w - 1))", v2)
        tv = ("a", f'pose.bones["{m0}"]["_riso_len"]')
        cv = ("b", f'pose.bones["{m1}"]["_riso_len"]')
        ctx.add_driver(m0, "scale", 1, "a", [tv])
        ctx.add_driver(m1, "scale", 1, "b / a", [tv, cv])
        # 끝 IK 마디: 아래 마디 배율을 나누고 Foot_Scale·Hand_Scale을 곱한다(Maya판 foot/hand_IK_CTRL.scale → 끝 카피본 IK)
        fs = ("f", f'pose.bones["{d["set"]}"]["{"Foot_Scale" if limb == "leg" else "Hand_Scale"}"]')
        ctx.add_driver(d["mch"][2], "scale", 1, "f / b", [cv, fs])
        for ax in (0, 2):
            ctx.add_driver(d["mch"][2], "scale", ax, "f", [fs])
        if limb == "leg":
            ctx.log(tr("빌드: Leg Stretch/Softness/LockKnee 계산 ({p0})", p0=side))
        else:
            ctx.log(tr("빌드: Arm Stretch/Softness/LockElbow 계산 ({p0})", p0=side))
        if lo_on:
            ctx.log(tr("빌드: {p0} IK Length Offset Upper/Lower ({p1})", p0=LB, p1=side))
        else:
            ctx.log(tr("{p0} Length Offset: 비활성화 상태 — 직결 연결로 대체 ({p1})", p0=LB, p1=side))
        k = ("k", f'{p}["{LK}"]')
        # LockKnee PV Scale Blend — Plugin Setting(기본 끔). Maya판은 PV 위 오프셋 그룹 스케일(PV 위치 그대로,
        # 셰이프만 커짐) → Blender판은 셰이프 크기 드라이버
        if o.get("lockknee_pv_scale", False):
            lk = "lockknee" if limb == "leg" else "lockelbow"
            f = float(o.get(f"{limb}_{lk}_scaleblend_factor_{s}", 2.0) or 2.0)
            pb = A.pose.bones[d["pv"]]
            for i in range(3):
                base = pb.custom_shape_scale_xyz[i]
                ctx.add_driver(d["pv"], "custom_shape_scale_xyz", i, f"{base:.9f} * (1 + k * {f - 1.0:.9f})", [k])
            if limb == "leg":
                ctx.log(tr("빌드: Leg LockKnee PV Scale ({p0})", p0=d["side"]))
            else:
                ctx.log(tr("빌드: Arm LockElbow PV Scale ({p0})", p0=d["side"]))
        elif limb == "leg":
            ctx.log(tr("Leg LockKnee/PV Scale Blend: 비활성화 상태라 건너뜀 ({p0})", p0=d["side"]))
        else:
            ctx.log(tr("Arm LockElbow/PV Scale Blend: 비활성화 상태라 건너뜀 ({p0})", p0=d["side"]))

    @staticmethod
    def _pose_hand_set(ctx, d):
        """Maya판 Hand Set CTRL 나머지 속성(Arm_FK_visibility 다음): Hand_Scale(0.1~3), Finger_CTRL 구분선, Finger(0/1,
        빌드 끝에 1). Hand_Scale → hand IK·FK CTRL 스케일(손목 기준), 손 IK 마디 스케일. Finger → 이 팔 쪽 손가락 컨트롤 표시."""
        A = ctx.arm
        st, side = d["set"], d["side"]
        sp = f'pose.bones["{st}"]'
        ctx.add_prop(st, "Hand_Scale", 1.0, min=0.1, max=3.0, soft_min=0.1, soft_max=3.0)
        ctx.add_separator(st, "Finger_CTRL")
        ctx.add_prop(st, "Finger", 1, min=0, max=1)
        fs = [("f", f'{sp}["Hand_Scale"]')]
        for b in (d["ik"], d["fk"][2]):              # 컨트롤 스케일 채널 자체를 구동(잠금 + 보라색)
            for ax in range(3):
                try:
                    A.driver_remove(f'pose.bones["{b}"].scale', ax)
                except TypeError:
                    pass
                ctx.add_driver(b, "scale", ax, "f", fs)
            A.pose.bones[b].lock_scale = (True, True, True)
        ctx.log(tr("빌드: {p0} — Hand Set 커스텀 어트리뷰트 8개 추가", p0=st))
        fingers = []
        for c in ctx.comps:
            if c["type"] == "finger" and c["side"] == side:
                fingers += [ctx.def_ctrl[j] for j in c["joints"] if j in ctx.def_ctrl]
        for n in dict.fromkeys(fingers):
            if n in A.pose.bones:
                ctx.add_driver(n, "hide", -1, "v < 0.5", [("v", f'{sp}["Finger"]')])
        ctx.log(tr("빌드: Arm IKFK ScaleBlend + Hand_Scale ({p0})", p0=side))
        ctx.log(tr("빌드: Arm Visibility + Finger Vis + Clavicle ({p0})", p0=side))

    @staticmethod
    def _pose_foot_set(ctx, d):
        """Maya판 Foot Set CTRL 나머지 속성(Leg_IK_visibility 다음): Foot_Scale(항상 float, 최소 0.1),
        Forefoot_CTRL 구분선, Ball·Toe(0/1, 빌드 끝에 1).
          Foot_Scale → foot FK·IK CTRL 스케일(IK는 바닥 피벗 기준으로 발 전체가 커짐), 발 IK 마디 스케일.
          ball·toe는 ball 컨트롤 Follow(Armature)가 foot FK·IK의 스케일 변화를 같이 옮겨 따라온다.
          Set CTRL 자신은 Set Follow가 대상 스케일을 옮기므로 따로 걸지 않는다(출력과 같은 결과).
          Ball → ball 컨트롤 표시, Toe → toe 컨트롤 + 개별 발가락 컨트롤 표시."""
        A = ctx.arm
        st, side = d["set"], d["side"]
        sp = f'pose.bones["{st}"]'
        foot = d.get("foot") or {}
        has_ball = bool(foot.get("has_ball"))
        ctx.add_prop(st, "Foot_Scale", 1.0, min=0.1, soft_min=0.1, soft_max=3.0)
        ctx.add_separator(st, "Forefoot_CTRL")
        if has_ball:                                     # ball 없는 구조(thigh-calf-foot-toe)엔 Ball 속성 없음
            ctx.add_prop(st, "Ball", 1, min=0, max=1)
        ctx.add_prop(st, "Toe", 1, min=0, max=1)
        fs = [("f", f'{sp}["Foot_Scale"]')]
        # Maya판처럼 foot IK·FK CTRL의 스케일 채널 자체를 Foot_Scale로 구동(잠금 + 보라색 = 직접 입력 불가)
        for b in (d["ik"], d["fk"][2]):
            for ax in range(3):
                try:
                    A.driver_remove(f'pose.bones["{b}"].scale', ax)       # 잠금 때 넣은 상수 1 드라이버
                except TypeError:
                    pass
                ctx.add_driver(b, "scale", ax, "f", fs)
            A.pose.bones[b].lock_scale = (True, True, True)
        ctx.log(tr("빌드: {p0} — Foot Set 커스텀 어트리뷰트 8개 추가", p0=st))
        # 표시 — ball·toe 컨트롤과 이 다리 쪽 개별 발가락 컨트롤
        ball_ctrls, toe_ctrls = [], []
        if foot.get("has_ball") and foot.get("leaf_ctrl"):
            ball_ctrls.append(foot["leaf_ctrl"])
        if foot.get("toe"):
            tc = ctx.def_ctrl.get(foot["toe"])
            if tc:
                toe_ctrls.append(tc)
        for c in ctx.comps:
            if c["type"] == "toe" and c["side"] == side:
                toe_ctrls += [ctx.def_ctrl[j] for j in c["joints"] if j in ctx.def_ctrl]
        for names, prop in ((ball_ctrls, "Ball"), (toe_ctrls, "Toe")):
            for n in dict.fromkeys(names):
                if n in A.pose.bones:
                    ctx.add_driver(n, "hide", -1, "v < 0.5", [("v", f'{sp}["{prop}"]')])
        ctx.log(tr("빌드: Leg Visibility ({p0})", p0=side))
        ctx.log(tr("빌드: Leg FK/IK PrtCon + IKFK Scale Blend + Foot_Scale 전파 ({p0})", p0=side))

    @staticmethod
    def _pose_twist_roll(ctx, d):
        """끝(발·손) 롤 = 끝 컨트롤 로컬 회전의 swing-twist 분해(COYOTE TA TIPS 02 "Quaternion을 쓴 Roll 성분 분해"의
        의도 — Bend(스윙)를 빼고 뼈 방향 비틀림만). 쿼터니언 q에서 뼈 방향(Blender Y) 비틀림
          롤 = 2·atan2(q.y, |q.w|)   (q.w < 0이면 q.y 부호 반전 — 같은 회전의 다른 표현)
        굽힘과 무관하게 일정하고 ±180°에서만 넘어간다. × Auto_Rotate(기사의 quatSlerp T)
          다리: × (1 − IKFK)(FK에서만) / 팔: IK 롤·FK 롤을 IKFK로 블렌드 → × 비율 → 롤 본의 Y 회전.
        (Maya판 현재 노드망은 Bend 계산 입력이 항등행렬 translate(0)라 Bend가 빠지지 않고 [제3][보조][주] 오일러
        분해가 되어, 제3축 굽힘이 90°를 넘으면 롤 부호가 뒤집혀 튄다 — Blender판은 swing-twist로 수정, Maya판은 별도 전달)"""
        A = ctx.arm
        roll, side, limb = d["roll"], d["side"], d["limb"]
        sp = f'pose.bones["{d["set"]}"]'
        # 컨트롤 회전 순서는 Maya판처럼 [제3][보조]Y(보조 = 월드 위쪽에 가까운 축 — 발 XZY, 손 ZXY). 롤 계산에는
        # 영향 없음(쿼터니언 기준) — 애니메이터가 보는 채널 순서만 Maya판과 같게
        rb = A.data.bones[d["joints"][2]].matrix_local.to_3x3()
        up = (A.matrix_world.to_3x3().inverted() @ Vector((0.0, 0.0, 1.0))).normalized()
        sec = "X" if abs(rb.col[0].dot(up)) > abs(rb.col[2].dot(up)) else "Z"
        third = "Z" if sec == "X" else "X"
        order = f"{third}{sec}Y"
        idx = {"xyz": 0, "yzx": 1, "zxy": 2, "xzy": 3, "yxz": 4, "zyx": 5}[order.lower()]
        srcs = [("f", roll["rollsrc"])]
        if roll.get("rollsrc_ik"):
            srcs.append(("i", roll["rollsrc_ik"]))
        vs = [("a", f'{sp}["Auto_Rotate"]'), ("g", f'{sp}["IKFK"]')]
        tw = {}
        for key, ctrl in srcs:
            A.pose.bones[ctrl].rotation_mode = order
            ctx.log(tr("{p0}/{p1}: 회전 순서 {p2}({p3}) 세팅 완료(rotate_joint={p4}, primary={p5}, secondary={p6})",
                       p0=f"{d['joints'][2]}_{'IK' if key == 'i' else 'FK'} roll", p1=ctrl, p2=order.lower(), p3=idx,
                       p4=d["joints"][2], p5="+Y", p6=f"+{sec}"))
            for comp in ("W", "Y"):
                vs.append((f"{key}{comp.lower()}", {"bone": ctrl, "type": f"ROT_{comp}", "space": "LOCAL_SPACE",
                                                    "mode": "QUATERNION"}))
            w, y = f"{key}w", f"{key}y"
            tw[key] = f"(2 * atan2({y} if {w} >= 0 else -{y}, abs({w})))"
        if "i" in tw:
            blend = f"(a * (g * {tw['i']} + (1 - g) * {tw['f']}))"
        else:
            blend = f"(a * {tw['f']} * (1 - g))"
        fk_only = f"(a * {tw['f']})"
        ik_only = f"(a * {tw['i']})" if "i" in tw else None
        # 롤 웨이트(R2): Master_Set_CTRL의 속성 {뼈}_Roll을 읽어 빌드 뒤에도 바로 조절(CTRL Build 칸 값은 초기값).
        # 아래 마디 트위스트는 아래팔·종아리가 먼저 받은 만큼 빼서 이중 롤 방지(식으로 유지). Master_Set을 끄면 숫자 그대로
        mid = d["joints"][1]
        ms = "Master_Set_CTRL" if "Master_Set_CTRL" in A.pose.bones else None
        rtab = ctx.opts.get("twist_ratios", {}) or {}
        pend = ctx.__dict__.setdefault("roll_props", [])
        mp = f'pose.bones["{ms}"]' if ms else None

        def rprop(bone, default):
            name = f"{_short(bone)}_Roll"
            if not any(n == name for n, _d in pend):
                pend.append((name, float(default)))
            i = next(k for k, (n, _d) in enumerate(pend) if n == name)
            return (f"r{i}", f'{mp}["{name}"]')
        calf_var = rprop(mid, roll["calf_r"]) if (ms and roll["calf_w"]) else None
        for rb, r_, t, part, ptw in roll["rows"]:
            A.pose.bones[rb].rotation_mode = 'XYZ'
            if ms:
                tv = rprop(t, float(rtab.get(t, 0.0 if part == "upper" else 1.0)))
                if ptw:                                  # 중첩 트위스트: 부모 트위스트 비율만큼 빼기
                    pv = rprop(ptw, float(rtab.get(ptw, 0.0 if part == "upper" else 1.0)))
                    extra, w = [tv, pv], f"({tv[0]} - {pv[0]})"
                else:
                    extra = [tv] + ([calf_var] if (part == "lower" and calf_var) else [])
                    w = f"({tv[0]} - {calf_var[0]})" if (part == "lower" and calf_var) else tv[0]
                ctx.add_driver(rb, "rotation_euler", 1, f"{blend} * {w}", vs + extra)
            else:
                ctx.add_driver(rb, "rotation_euler", 1, f"{blend} * {r_:.6f}", vs)
        cr_w, cvs = (calf_var[0], vs + [calf_var]) if calf_var else (f"{roll['calf_r']:.6f}", vs)
        if roll["calf_roll"]:
            cr = roll["calf_roll"]
            A.pose.bones[cr].rotation_mode = 'XYZ'
            # FK 쪽 원천에 FK 롤, (팔) IK 쪽 원천에 IK 롤 — IK/FK 블렌드가 (1 − IKFK)·IKFK를 곱해 준다
            # (Maya: 블렌드된 Prt_loc 밑 널에 블렌드된 롤)
            ctx.add_driver(cr, "rotation_euler", 1, f"{fk_only} * {cr_w}", cvs)
            con = A.pose.bones[mid].constraints.get("RISO_Follow")
            if con:
                con.subtarget = cr
            if roll.get("calf_roll_ik"):
                ci = roll["calf_roll_ik"]
                A.pose.bones[ci].rotation_mode = 'XYZ'
                ctx.add_driver(ci, "rotation_euler", 1, f"{ik_only} * {cr_w}", cvs)
                cb = A.pose.bones[mid].constraints.get("RISO_IKBlend")
                if cb:
                    cb.subtarget = ci
            if roll.get("noroll"):
                nr = roll["noroll"]
                A.pose.bones[nr].rotation_mode = 'XYZ'
                ctx.add_driver(nr, "rotation_euler", 1, f"-{blend} * {cr_w}", cvs)
            if d.get("no_twist"):
                ctx.log(tr("빌드: {p0} AutoRotate(ForRoll) ({p1})", p0="Leg" if limb == "leg" else "Arm", p1=side))
            elif limb == "leg":
                ctx.log(tr("Leg 종아리 롤({p0}): {p1}.rotate{p2} ← 발 롤 × {p3} = {p4} (종아리 트위스트는 그만큼 빼서 이중 롤 방지)",
                           p0=side, p1=cr, p2="Y", p3=f"twist_ratio_{mid}", p4=roll["calf_r"]))
            else:
                ctx.log(tr("Arm 아래팔 롤({p0}): {p1}.rotate{p2} ← 손 롤 × {p3} = {p4} (아래팔 트위스트는 그만큼 빼서 이중 롤 방지)",
                           p0=side, p1=cr, p2="Y", p3=f"twist_ratio_{mid}", p4=roll["calf_r"]))
        elif not d.get("no_twist"):
            if limb == "leg":
                ctx.log(tr("Leg 종아리 롤({p0}): {p1}에 스킨 웨이트가 없어 건너뜀", p0=side, p1=mid))
            else:
                ctx.log(tr("Arm 아래팔 롤({p0}): {p1}에 스킨 웨이트가 없어 건너뜀", p0=side, p1=mid))

    @staticmethod
    def _global_scale_only(ctx, bone, keep_own=False):
        """본의 스케일을 Global Scale(없으면 1)로 — 위치·회전은 그대로. keep_own이면 본 자신의 스케일(드라이버)을 곱해
        남긴다(스케일 상속을 끊은 space 본은 Global Scale이 없을 때 이미 1이라 컨스트레인트가 필요 없음)."""
        A = ctx.arm
        if keep_own and GLOBAL_SCALE_BONE not in A.pose.bones:
            return
        if GLOBAL_SCALE_BONE in A.pose.bones:
            cs = ctx.add_constraint(bone, 'COPY_SCALE', "RISO_GlobalScale")
            cs.target, cs.subtarget = A, GLOBAL_SCALE_BONE
            cs.use_offset = keep_own                   # 본 자신의 스케일(Foot_Scale 등) × Global Scale
        else:
            ls = ctx.add_constraint(bone, 'LIMIT_SCALE', "RISO_GlobalScale")
            ls.use_min_x = ls.use_min_y = ls.use_min_z = ls.use_max_x = ls.use_max_y = ls.use_max_z = True
            ls.min_x = ls.min_y = ls.min_z = ls.max_x = ls.max_y = ls.max_z = 1.0
            ls.owner_space = 'WORLD'

    @staticmethod
    def _pose_squash(ctx, d, o, s, kvar):
        """Maya판 Limb Squash(1·2·3단계) + IK Volume Offset. sq = 1 + Squash·(1/배율 − 1)을 뼈의 나머지 두 축(굵기)에.
          IK: 트위스트 없음 + Calf IK CTRL → Sub 비율(2단계), 그 외 → lockKnee_bc(1단계, Stretch 앞단)
              Volume Offset 켜짐이면 clamp(sq + IKFK·(Volume_offset − 1), 0.1, 10)
              → DEF가 따라가는 _IK_def 본의 자기 스케일 X·Z(Child Of가 곱해 줌)
          FK: FK 컨트롤의 뼈 방향 스케일 → 굵기용 본(_FK_sq) X·Z, DEF FK Follow를 그 본으로(3단계)"""
        A = ctx.arm
        side, ik = d["side"], d["ik"]
        p, sp = f'pose.bones["{ik}"]', f'pose.bones["{d["set"]}"]'
        vo_on = bool(o.get("ik_volume_offset", False))
        for i, part in ((0, "upper"), (1, "lower")):
            # Maya판 IK 쪽 스케일 소스: 트위스트 없음 + Calf IK CTRL → Sub_noTwist(2단계, 실제 늘어난 비율),
            # 그 외(트위스트 있음 또는 Calf 끔) → 카피본(1단계, lockKnee_bc — Stretch 앞단).
            # 1단계는 트위스트 4개 리그 출력으로 확인, 2단계는 트위스트 없는 리그 출력으로 확인 예정
            vs = [("q", f'{sp}["Squash"]')]
            if d.get("subs") and d.get("no_twist"):
                sb = d["subs"][i]
                vs += [("y", {"bone": sb, "type": "SCALE_Y", "space": "WORLD_SPACE"}),
                       ("x", {"bone": sb, "type": "SCALE_X", "space": "WORLD_SPACE"})]
                expr = "1 + q * (x / y - 1)"
            else:
                vs.append(("b", f'pose.bones["{d["mch"][i]}"]["_riso_lkb"]'))
                expr = "1 + q * (1 / b - 1)"
            if vo_on:
                vs += [("g", f'{sp}["IKFK"]'), ("v", f'{p}["Volume_offset_{part}"]')]
                expr = f"min(max({expr} + g * (v - 1), 0.1), 10)"
            for ax in (0, 2):
                ctx.add_driver(d["drv"][i], "scale", ax, expr, vs)
        LB = "Leg" if d["limb"] == "leg" else "Arm"
        ctx.log(tr("빌드: {p0} Squash 1단계(CopyBone_IK) 완료 ({p1})", p0=LB, p1=side))
        if d.get("subs") and d.get("no_twist"):
            ctx.log(tr("빌드: {p0} Squash 2단계(Sub_noTwist) 완료 ({p1})", p0=LB, p1=side))
        for i, sq in enumerate(d.get("fk_sq") or []):
            b = d["joints"][i]
            con = A.pose.bones[b].constraints.get("RISO_Follow")
            src = con.subtarget if con else d["fk"][i]
            if con:
                con.subtarget = sq
            vs = [("q", f'{sp}["Squash"]'),
                  ("y", {"bone": d["fk"][i], "type": "SCALE_Y", "space": "LOCAL_SPACE"})]
            for ax in (0, 2):
                ctx.add_driver(sq, "scale", ax, "1 + q * (1 / y - 1)", vs)
        ctx.log(tr("빌드: {p0} Squash 3단계(FK) 완료 ({p1})", p0=LB, p1=side))

    @staticmethod
    def _pv_on_bend_plane(ctx, limb, side, a, b, c, pv):
        """팔·다리가 레스트에서 실제로 굽어 있으면(굽은 거리 > 전체 길이 1%) PV를 굽는 면(어깨·팔꿈치·손) 위로 옮긴다 —
        가이드에서 면으로 수직으로 내린 점(면 위에서 가이드와 가장 가까운 곳). 면 안 어디든 IK 결과는 같으므로 IK를 켜도
        팔이 비틀리지 않고(Pole Angle 0 근처), 언리얼 빌더도 면 위 PV를 그 자리 그대로 쓴다. 내린 점이 굽은 쪽이 아니거나
        팔꿈치(무릎)에 너무 가까우면 팔꿈치(무릎)에서 굽은 방향(위 마디 축에 수직)으로.
        거의 펴져 있으면 가이드 그대로."""
        ac = c - a
        length = (b - a).length + (c - b).length
        if ac.length < 1e-9 or length < 1e-9:
            return pv
        t = (b - a).dot(ac) / ac.dot(ac)
        bend = b - (a + ac * t)
        if bend.length <= length * 0.01:
            return pv
        up = (b - a).normalized()
        d = bend - up * bend.dot(up)
        dist = (pv - b).length
        if d.length < 1e-9 or dist < 1e-6:
            return pv
        d.normalize()
        orig = pv - b
        oproj = orig - up * orig.dot(up)
        ang = math.degrees(oproj.angle(d)) if oproj.length > 1e-9 else 0.0
        nrm = (b - a).cross(c - b).normalized()
        off = (pv - a).dot(nrm)
        new = pv - nrm * off
        rel = new - a
        side_v = rel - up * rel.dot(up)
        if side_v.dot(d) <= 0 or (new - b).length <= 0.2 * length:
            # 내린 점을 쓸 수 없음 — 굽은 방향으로. 거리는 언리얼 빌더와 같은 규칙(전체 길이 20% 이하면 75%)
            new = b + d * (dist if dist > 0.2 * length else 0.75 * length)
        if ang > 90.0:
            ctx.log(tr("경고: {p0} PV 가이드가 실제로 굽은 방향의 반대쪽에 있습니다 — PV를 굽은 쪽으로 옮겼습니다. "
                       "의도한 방향이 아니면 Skeleton의 팔꿈치·무릎 굽힘을 확인해 주십시오", p0=guide_name(limb, side, "pv")))
        elif (new - pv).length > 0.002 * length:
            ctx.log(tr("빌드: {p0} PV를 굽는 면 위로 옮김 — 가이드에서 {p1} 이동(가이드와 면 사이 {p2})",
                       p0=guide_name(limb, side, "pv"), p1="%.3f" % (new - pv).length, p2="%.3f" % abs(off)))
        return new

    @staticmethod
    def _pole_angle(arm, base, mid, pv):
        """레스트에서 IK가 체인을 돌리지 않는 Pole Angle(Blender에서 흔히 쓰는 계산)."""
        B = arm.data.bones
        b, m = B[base], B[mid]
        root = b.head_local
        pole = B[pv].head_local
        chain_y = (m.tail_local - root)
        normal = chain_y.cross(pole - root)
        if normal.length < 1e-8:
            return 0.0
        projected = normal.cross(b.tail_local - root)
        x_axis = b.matrix_local.to_3x3().col[0]
        ang = x_axis.angle(projected)
        if x_axis.cross(projected).dot(b.tail_local - root) > 0:
            ang = -ang
        return ang

    # ── 마무리: 무릎·팔꿈치가 실제로 PV 쪽으로 굽는 Pole Angle을 고른다 ──
    def finalize(self, ctx):
        """IK 목표를 잠깐 뿌리 쪽으로 당겨 굽혀 보고, 중간 관절이 PV 쪽으로 가는 각도를 고른다.
        (레스트를 지키는 각도만 고르면, 레스트에서 무릎이 살짝 뒤·옆으로 굽은 리그는 그 방향으로
        접힌다 — Maya판은 preferredAngle과 PoleVector로 항상 PV 쪽으로 접힘)"""
        import bpy
        A = ctx.arm
        P, B = A.pose.bones, A.data.bones

        def evaluate():
            A.update_tag()
            bpy.context.view_layer.update()

        for d in self.limbs:
            con = P[d["mch"][1]].constraints["RISO_IK"]
            ik = P[d["ik"]]
            root = B[d["mch"][0]].head_local
            end = B[d["mch"][2]].head_local
            mid_rest = B[d["mch"][1]].head_local
            pv_dir = (B[d["pv"]].head_local - mid_rest).normalized()
            # 끝을 뿌리 쪽으로 25% 당긴 위치(IK 컨트롤 로컬 이동값)
            pull = ik.bone.matrix_local.to_3x3().inverted() @ ((root - end) * 0.25)
            a = con.pole_angle
            cands = [a, -a, a + math.pi, -a + math.pi] + [math.radians(k) for k in range(-180, 180, 15)]
            best = None
            for cand in cands:
                con.pole_angle = cand
                ik.location = pull
                evaluate()
                move = P[d["mch"][1]].head - mid_rest
                score = move.normalized().dot(pv_dir) if move.length > 1e-6 else -2.0
                if best is None or score > best[0]:
                    best = (score, cand)
            # 가장 좋은 각도 주변을 1° 단위로 다듬기
            base = best[1]
            for k in range(-15, 16):
                cand = base + math.radians(k)
                con.pole_angle = cand
                ik.location = pull
                evaluate()
                move = P[d["mch"][1]].head - mid_rest
                score = move.normalized().dot(pv_dir) if move.length > 1e-6 else -2.0
                if score > best[0]:
                    best = (score, cand)
            # 2단계: 굽는 평면을 PV 평면에 정확히 맞춘다(Maya RP 솔버 — 카피본 IK 무릎이 PV 평면 위,
            # 출력으로 확인). 레스트와의 차이는 G1 오프셋 흡수가 맡으므로 레스트 비틀림은 더 보지 않는다.
            # 당긴 자세에서 무릎의 축 수직 성분과 PV의 축 수직 성분 사이 부호 각도를 0으로(뉴턴법)
            def bend_score(cand):
                con.pole_angle = cand
                ik.location = pull
                evaluate()
                mv = P[d["mch"][1]].head - mid_rest
                return mv.normalized().dot(pv_dir) if mv.length > 1e-6 else -2.0

            def plane_err(cand):
                con.pole_angle = cand
                ik.location = pull
                evaluate()
                r0 = P[d["mch"][0]].head
                ax = (P[d["mch"][2]].head - r0).normalized()
                kp = P[d["mch"][1]].head - r0
                pp = P[d["pv"]].head - r0
                kp, pp = kp - ax * kp.dot(ax), pp - ax * pp.dot(ax)
                if kp.length < 1e-9 or pp.length < 1e-9:
                    return 0.0
                return math.atan2(ax.dot(kp.cross(pp)), kp.dot(pp))
            pick = best[1]
            for _it in range(6):
                e0 = plane_err(pick)
                if abs(e0) < 1e-7:
                    break
                h = 1e-4
                slope = (plane_err(pick + h) - e0) / h
                if abs(slope) < 1e-9:
                    break
                pick -= e0 / slope
            if bend_score(pick) < best[0] - 0.05:          # PV 반대쪽으로 넘어가면 1단계 값 유지
                pick = best[1]
            con.pole_angle = pick
            if d.get("foot") and d["foot"].get("ar"):
                reverse_foot.twist_driver(ctx, d, pick)
            ik.location = (0.0, 0.0, 0.0)
            evaluate()
            # 오프셋 흡수(Maya판 maintainOffset) — 레스트에서 풀린 IK 마디 포즈를 역행렬로
            moved = 0.0
            if d.get("calf_follow"):
                P[d["calf_follow"]].constraints["RISO_IKOffset"].inverse_matrix = \
                    (A.matrix_world @ P[d["mch"][1]].matrix).inverted()
                evaluate()
            for m, dn in zip(d["ik_src"], d["drv"]):
                pm = P[m].matrix.copy()
                moved = max(moved, (pm.translation - B[m].head_local).length,
                            max(abs(x) for r in (pm.to_3x3() - B[m].matrix_local.to_3x3()) for x in r))
                P[dn].constraints["RISO_IKOffset"].inverse_matrix = (A.matrix_world @ pm).inverted()
            d["rest_offset"] = moved
        if self.limbs:
            evaluate()
