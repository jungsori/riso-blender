# -*- coding: utf-8 -*-
"""
core/build/parts/spine.py — 척추 IK·Set·IKFK (Maya판 builder/spine.py _build_spine 흐름).

Maya판 순서: FK → IK → Set → 카피 본 → (IK면) 스플라인 → IKFK 네트워크. IK·Set은 척추 5마디 이상일 때만.
Blender 대응
  · IK 컨트롤 3개(첫·가운데·끝 관절) spine_01·02·03_IK_CTRL — 척추 부모(COG/Pelvis 계층 끝)의 자식
  · IK 카피 체인 → 숨김 MCH-{관절}_IK 체인(DEF와 같은 레스트)
  · 3차 커브 + 바인드 조인트 3개 스킨 → 관절을 지나는 Bezier 커브(Spine_ikHandle_Curve, 숨김) + 점마다 Hook →
    MCH 점 본, 점 본은 IK 컨트롤 3개를 위치 비율 가중치로 따라감(Armature 컨스트레인트 — 스킨 가중치 역할)
  · ikSplineHandle + arcLength 늘어남 → Spline IK(체인 = 관절 수, 길이 맞춤)
  · IKFK·표시 전환·Set 따라가기 → 팔다리와 같은 드라이버
로그 순서: FK 부위가 척추 FK 진단 로그를 내보낸 직후 ctx.after_spine_fk(ctx)를 부른다.
"""
from __future__ import annotations

import math

import bpy
from mathutils import Matrix, Vector

from ..colors import default_color
from ..engine import tr
from ..guides import SPINE_SET_GUIDE, MIN_SPINE_FOR_SET, NECK_UNIT, rest_position
from .root import CTRL_SCALE_X, char_length

SET_CTRL = "spine_Set_CTRL"
SET_LOCAL = "MCH-spine_Set_local"            # Maya판 spine_Set_local
CURVE = "Spine_ikHandle_Curve"               # Maya판 커브 이름
MEASURE = "MCH-spine_IK_measure"             # 커브 길이 측정용(Maya판 curveInfo.arcLength 역할)
MEASURE_SEG = 16                             # 측정 체인 마디 수 — 한 마디면 직선(현) 길이만 재서 휠 때 틀림
NO_GUIDE_BACK = 0.20                         # 가이드가 없을 때 뒤로(Maya판 translateZ −20, cm → m)
VIS_LABELS = ["Auto", "On", "Off"]
# 척추 IK 사전등록은 circle 하나 — circle이면 spine_01(아래)·spine_03(위)은 Maya판
# _apply_spine_ik_cv_shape 결과 모양, spine_02는 원
SPINE_IK_PRESETS = {"circle"}
SPINE_IK_PRESET_WIDGET = {1: "spine_ik_hip", 2: "circle", 3: "spine_ik_chest"}


def ik_name(n: int) -> str:
    return f"spine_{n:02d}_IK_CTRL"


class SpinePart:
    def __init__(self):
        self.set = None           # (Set, local, FK 가운데 컨트롤)
        self.ik = None            # dict: ctrls, mch, joints, points, cvb, weights, n
        self.switch = []          # [(오프셋 MCH, FK 마지막, IK 끝)] — 쇄골·첫 neck(Maya판 offset_local)

    # ── Edit 단계 ────────────────────────────────────────
    def edit(self, ctx):
        ctx.after_spine_fk = self._after_fk          # FK 부위가 척추 진단 로그 직후에 부른다

    def _after_fk(self, ctx):
        spine = next((c for c in ctx.comps if c["type"] == "spine" and c["joints"]), None)
        if spine is None:
            return
        joints = spine["joints"]
        n = len(joints)
        if n < MIN_SPINE_FOR_SET:
            ctx.log(tr("Spine IK: spine 체인 {p0}개 (최소 {p1}개 필요)이라 IK 컨트롤 빌드 건너뜀 - FK만 빌드합니다.",
                       p0=n, p1=MIN_SPINE_FOR_SET))
            ctx.log(tr("Spine Set: spine 체인 {p0}개 (최소 {p1}개 필요)이라 IK 및 Spine Set 건너뜀 - FK만 빌드합니다.",
                       p0=n, p1=MIN_SPINE_FOR_SET))
            ctx.log(tr("빌드: Spine copy bone FK 체인 ({p0}개 조인트)", p0=n))
            ctx.log(tr("Spine IKFK 네트워크: spine_Set_CTRL 없음(FK-only) — "
                       "IKFK/visibility 배선은 건너뛰고 scale 연결만 진행"))
            return
        self._build_ik_ctrls(ctx, joints)
        self._build_switch(ctx, joints)
        self._build_set(ctx, joints)
        ctx.log(tr("빌드: Spine copy bone FK 체인 ({p0}개 조인트)", p0=n))
        self._build_ik_chain(ctx, joints)
        ctx.log(tr("빌드: Spine copy bone IK 체인 ({p0}개 조인트)", p0=n))
        ctx.log(tr("빌드: Spine IK Spline 셈업 ({p0}개 조인트 기준)", p0=n))
        ctx.log(tr("빌드: Spine IKFK 네트워크 ({p0}개 조인트 기준)", p0=n))
        ctx.log(tr("빌드: spine_Set_CTRL IK Stretch & Squash attribute 추가 완료"))
        ctx.log(tr("빌드: IK Stretch & Squash 설정 완료: drive 연결 완료"))

    def _build_ik_ctrls(self, ctx, joints):
        """Maya판 _build_spine_ik: 첫·가운데·끝 관절에 IK 컨트롤 3개, 척추 부모를 따라감."""
        o = ctx.opts
        world = o.get("spine_align", "BONE") == "WORLD"
        ebs = ctx.arm.data.edit_bones
        parent = ctx.spine_parent or ctx.top_driver
        idx = [0, len(joints) // 2, len(joints) - 1]
        ctrls = []
        for k, i in enumerate(idx, start=1):
            name = ik_name(k)
            if world:
                h = ebs[joints[i]].head.copy()
                ctx.new_bone(name, h, h + Vector((0.0, 0.0, ebs[joints[i]].length)), 0.0, parent, "CTRL")
            else:
                ctx.copy_rest(name, joints[i], parent, "CTRL")
            key = self._ik_key(ctx, k)
            shape = ctx.shape_name(key, "circle")
            ctx.log(tr("Spine IK({p0}) 분기 진단: shape='{p1}' ({p2}), 정렬={p3}", p0=name, p1=shape,
                       p2=tr("사전등록") if shape in SPINE_IK_PRESETS else tr("사용자지정"),
                       p3=tr("World Origin 정렬" if world else "뼈 방향 배치")))
            ctx.prepare_custom(name, key, "WORLD" if world else "B")
            ctx.request_flat(name)                   # 부모가 Pelvis(COG 없음)면 Pelvis 스케일을 받지 않게
            ctrls.append(name)
        ctx.log(tr("빌드: spine IK ({p0}개 컨트롤)", p0=len(ctrls)))
        self.ik = {"ctrls": ctrls, "idx": idx, "joints": list(joints)}

    def _build_switch(self, ctx, joints):
        """Maya판 clavicle_{lr}_offset_local · 첫 neck offset의 parentConstraint 두 대상
        (척추 FK 마지막 W0 = 1 − IKFK, IK 끝 W1 = IKFK). 쇄골을 따라 팔 FK·팔 IK 체인·hand IK Follow(Clav)도,
        첫 neck을 따라 목·머리 전체도 척추 FK/IK 전환을 따라간다. 대상은 이름 고정이 아니라 실제 척추 끝."""
        ebs = ctx.arm.data.edit_bones
        fk_last = ctx.def_ctrl.get(joints[-1])
        ik_end = self.ik["ctrls"][-1]
        if not fk_last:
            return
        followers = []
        for c in ctx.comps:
            if c["type"] == "limb" and c["name"] == "clavicle" and c["joints"]:
                followers.append(ctx.def_ctrl.get(c["joints"][0]))
            elif c["type"] == "head" and len(c["joints"]) >= 2:
                followers.append(ctx.def_ctrl.get(c["joints"][0]))     # 첫 neck(목이 없으면 Head Follow의 Chest가 대신)
        for ctrl in followers:
            if not ctrl or ctrl not in ebs:
                continue
            off = f"MCH-{ctrl}_offset_local"
            ctx.new_bone(off, ebs[ctrl].head.copy(), ebs[ctrl].tail.copy(), ebs[ctrl].roll, None, "MCH")
            ebs[ctrl].parent = ebs[off]
            # FK 마지막 컨트롤의 스케일은 옮기지 않는다(Maya판 parentConstraint — 위치·회전만)
            self.switch.append((off, ctx.flat_target(fk_last, off), ik_end))

    @staticmethod
    def _ik_key(ctx, k):
        """셰이프 개별 지정(사용자 지정 전용): spine_ik_0k 칸에 오브젝트가 있으면 그것, 비었으면 공용 칸."""
        per = f"spine_ik_{k:02d}"
        return per if ctx.custom_of(per) is not None else "spine_ik"

    def _build_set(self, ctx, joints):
        """Maya판 _build_spine_set_ctrl: 가이드 위치(없으면 가운데 관절 + 뒤로 20cm), 월드 축."""
        A = ctx.arm
        mid = joints[len(joints) // 2]
        pos = rest_position(A, SPINE_SET_GUIDE)
        if pos is not None:
            ctx.log(tr("빌드: spine_Set_local 에서 guide locator 위치 읽기 ({p0})에서 위치 읽기 성공: {p1}",
                       p0=SPINE_SET_GUIDE, p1=[round(v * 100.0, 4) for v in pos]))
        else:
            pos = A.data.edit_bones[mid].head.copy()
            ctx.log(tr("빌드: spine_Set_local 에서 mid 위치 연산 ({p0}) 위치 읽기 성공: {p1}",
                       p0=mid, p1=[round(v * 100.0, 4) for v in pos]))
            pos = pos + Vector((0.0, NO_GUIDE_BACK, 0.0))      # Maya판: 가이드가 없으면 뒤로
        up = Vector((0.0, 0.0, CTRL_SCALE_X["spine"] * char_length(ctx)))
        ctx.new_bone(SET_LOCAL, pos, pos + up, 0.0, None, "MCH")
        ctx.new_bone(SET_CTRL, pos, pos + up, 0.0, SET_LOCAL, "CTRL")      # 월드 축(위·좌우·앞)
        self.set = (SET_CTRL, SET_LOCAL, ctx.flat_target(ctx.def_ctrl.get(mid), SET_LOCAL))
        ctx.prepare_custom(SET_CTRL, "spine_set", "A")
        ctx.log(tr("빌드: spine_Set_CTRL"))

    def _build_ik_chain(self, ctx, joints):
        """IK 카피 체인(MCH) + 커브 점 본(커브 Hook 대상, IK 컨트롤 3개를 위치 비율로 따라감)."""
        ebs = ctx.arm.data.edit_bones
        parent = ctx.spine_parent or ctx.top_driver
        mch = []
        for j in joints:
            name = f"MCH-{j}_IK"
            ctx.copy_rest(name, j, mch[-1] if mch else parent, "MCH")
            mch.append(name)
        ctx.request_flat(mch[0])                     # 부모가 Pelvis(COG 없음)면 Pelvis 스케일을 받지 않게
        # 커브 점: 각 관절 머리 + 마지막 관절 꼬리
        points = [ebs[j].head.copy() for j in joints] + [ebs[joints[-1]].tail.copy()]
        dist = [0.0]
        for a, b in zip(points, points[1:]):
            dist.append(dist[-1] + (b - a).length)
        t = [d / dist[-1] for d in dist]
        idx = self.ik["idx"]
        tc = [t[i] for i in idx]                     # IK 컨트롤 3개의 위치 비율
        cvb, weights = [], []
        L = 0.05 * char_length(ctx)
        for i, p in enumerate(points):
            name = f"MCH-spine_IK_cv_{i:02d}"
            ctx.new_bone(name, p, p + Vector((0.0, 0.0, L)), 0.0, None, "MCH")
            cvb.append(name)
            ti = t[i]
            if ti <= tc[1]:
                f = (ti - tc[0]) / max(tc[1] - tc[0], 1e-9)
                w = [(0, 1.0 - f), (1, f)]
            elif ti <= tc[2]:
                f = (ti - tc[1]) / max(tc[2] - tc[1], 1e-9)
                w = [(1, 1.0 - f), (2, f)]
            else:
                w = [(2, 1.0)]
            weights.append([(c, max(0.0, min(1.0, v))) for c, v in w if v > 1e-6])
        # 측정용 체인 — 처음→끝을 16마디로 나눈 숨김 체인. 커브 전체에 맞춰 늘어나며(마디마다 같은 비율)
        # 그 비율이 '지금 커브 길이 ÷ 체인 길이'가 된다(마디가 많아 휜 커브의 길이도 따라감)
        prev = None
        for si in range(MEASURE_SEG):
            a = points[0].lerp(points[-1], si / MEASURE_SEG)
            b = points[0].lerp(points[-1], (si + 1) / MEASURE_SEG)
            nm = f"{MEASURE}_{si:02d}"
            eb = ctx.new_bone(nm, a, b, 0.0, prev, "MCH")
            if prev:
                eb.use_connect = True
            prev = nm
        self.ik.update(mch=mch, points=points, cvb=cvb, weights=weights, n=len(joints))

    # ── Pose 단계 ────────────────────────────────────────
    def pose(self, ctx):
        if self.set:
            self._pose_set(ctx)
        if self.ik and "mch" in self.ik:
            self._pose_ik(ctx)
        k = ("k", f'pose.bones["{SET_CTRL}"]["IKFK"]')
        for off, fk_last, ik_end in self.switch:        # 척추 FK ↔ IK 전환 따라가기
            con = ctx.add_constraint(off, 'ARMATURE', "RISO_SpineSwitch")
            for ti, (b, e) in enumerate(((fk_last, "1 - k"), (ik_end, "k"))):
                tg = con.targets.new()
                tg.target, tg.subtarget = ctx.arm, b
                ctx.add_driver(off, f'constraints["RISO_SpineSwitch"].targets[{ti}].weight', -1, e, [k])

    def _pose_set(self, ctx):
        set_ctrl, local, fk_mid = self.set
        L = char_length(ctx)
        s = 0.5 * NECK_UNIT * L            # 팔·다리 Set과 같은 크기
        color = ctx.color_of("spine_set") or default_color("spine_set", "C")
        ctx.set_shape(set_ctrl, ctx.shape_of("spine_set", "cross"), scale=(s, s, s),
                      rotation=(math.radians(90.0), 0.0, 0.0), color=color, key="spine_set", family="A")
        ctx.arm.pose.bones[set_ctrl].use_custom_shape_bone_size = False
        ctx.lock(set_ctrl, loc=True, rot=True, scale=True)
        o = ctx.opts
        int_type = o.get("spine_ik_type", "FLOAT") == "INTEGER"
        ctx.add_prop(set_ctrl, "IKFK", 0 if int_type else 0.0, min=0, max=1, description="0 = FK, 1 = IK")
        for vn in ("Spine_FK_visibility", "Spine_IK_visibility"):
            ctx.add_prop(set_ctrl, vn, 0, min=0, max=2, description="0 Auto · 1 On · 2 Off")
            ctx.set_enum_labels(set_ctrl, vn, VIS_LABELS)
        if self.ik:
            # Maya판: 세기 0~1(전환 속성 타입을 따름, 빌드 시 1) · 모드 Both/Stretch/Squash
            ctx.add_prop(set_ctrl, "IK_Stretch_AND_Squash_Intensity", 1 if int_type else 1.0, min=0, max=1)
            ctx.add_prop(set_ctrl, "IK_Stretch_AND_Squash", 0, min=0, max=2,
                         description="0 Both · 1 Stretch · 2 Squash")
            ctx.set_enum_labels(set_ctrl, "IK_Stretch_AND_Squash", ["Both", "Stretch", "Squash"])
        # Set 따라가기 — FK 가운데(1 − IKFK) · IK 가운데(IKFK)
        con = ctx.add_constraint(local, 'ARMATURE', "RISO_SetFollow")
        k = ("k", f'pose.bones["{set_ctrl}"]["IKFK"]')
        targets = [fk_mid] + ([self.ik["ctrls"][1]] if self.ik else [])
        for ti, b in enumerate(targets):
            if not b:
                continue
            tg = con.targets.new()
            tg.target, tg.subtarget = ctx.arm, b
            ctx.add_driver(local, f'constraints["RISO_SetFollow"].targets[{ti}].weight', -1,
                           "1 - k" if ti == 0 else "k", [k])

    def _pose_ik(self, ctx):
        A = ctx.arm
        P = A.pose.bones
        d = self.ik
        o = ctx.opts
        world = o.get("spine_align", "BONE") == "WORLD"
        L = char_length(ctx)
        sz = CTRL_SCALE_X["spine"] * L
        color = ctx.color_of("spine_ik") or default_color("spine_ik", "C")
        base = ctx.shape_of("spine_ik", "circle")
        for k, c in enumerate(d["ctrls"], start=1):
            P[c].use_custom_shape_bone_size = False
            shape = SPINE_IK_PRESET_WIDGET[k] if base == "circle" else base
            ctx.set_shape(c, shape, scale=(sz, sz, sz), color=color,
                          key=self._ik_key(ctx, k), family="WORLD" if world else "B")
            ctx.lock(c, scale=True)                  # Maya판: IK 컨트롤은 스케일 잠금(회전·이동 자유)
        # 커브 점 본: IK 컨트롤 3개를 위치 비율로 따라감
        for b, ws in zip(d["cvb"], d["weights"]):
            con = ctx.add_constraint(b, 'ARMATURE', "RISO_CvFollow")
            for ci, w in ws:
                tg = con.targets.new()
                tg.target, tg.subtarget, tg.weight = A, d["ctrls"][ci], w
        # 커브 오브젝트(아마추어의 자식, 점마다 Hook)
        cu = bpy.data.curves.new(CURVE, 'CURVE')
        cu.dimensions = '3D'
        sp = cu.splines.new('BEZIER')
        sp.bezier_points.add(len(d["points"]) - 1)
        for bp, p in zip(sp.bezier_points, d["points"]):
            bp.co = p
            bp.handle_left_type = bp.handle_right_type = 'AUTO'
        ob = bpy.data.objects.new(CURVE, cu)
        for col in A.users_collection:
            col.objects.link(ob)
            break
        ob.parent = A
        ob.matrix_parent_inverse = Matrix.Identity(4)
        ob.hide_viewport = ob.hide_render = True
        ob.hide_select = True
        ctx.add_object(ob)
        bpy.context.view_layer.update()
        for i, b in enumerate(d["cvb"]):
            m = ob.modifiers.new(f"RISO_Hook_{i:02d}", 'HOOK')
            m.object, m.subtarget = A, b
            m.center = d["points"][i]
            m.matrix_inverse = A.data.bones[b].matrix_local.inverted()
            m.vertex_indices_set([i * 3, i * 3 + 1, i * 3 + 2])
        # Spline IK — 마지막 IK 카피 본에서 체인 전체
        sik = ctx.add_constraint(d["mch"][-1], 'SPLINE_IK', "RISO_SplineIK")
        sik.target = ob
        sik.chain_count = d["n"]
        sik.use_even_divisions = False
        sik.use_chain_offset = False
        # 늘어남·두께는 첫 IK 본 스케일(드라이버)로 — Spline IK는 본 자체 스케일을 그대로 쓴다
        sik.y_scale_mode = 'BONE_ORIGINAL'
        sik.xz_scale_mode = 'BONE_ORIGINAL'
        sik.use_curve_radius = False
        mes = ctx.add_constraint(f"{MEASURE}_{MEASURE_SEG - 1:02d}", 'SPLINE_IK', "RISO_Measure")
        mes.target = ob
        mes.chain_count = MEASURE_SEG
        mes.y_scale_mode = 'FIT_CURVE'
        mes.xz_scale_mode = 'NONE'
        mes.use_curve_radius = False
        # 표시 전환 (DEF의 IKFK 블렌드는 finalize에서 — FK 부위의 Follow보다 뒤에 와야 IK가 이긴다)
        set_ctrl = SET_CTRL
        k = ("k", f'pose.bones["{set_ctrl}"]["IKFK"]')
        fkm = ("m", f'pose.bones["{set_ctrl}"]["Spine_FK_visibility"]')
        ikm = ("m", f'pose.bones["{set_ctrl}"]["Spine_IK_visibility"]')
        for j in d["joints"]:
            fk = ctx.def_ctrl.get(j)
            if fk:
                ctx.add_driver(fk, "hide", -1, "m == 2 or (m == 0 and k >= 1)", [fkm, k])
        for c in d["ctrls"]:
            ctx.add_driver(c, "hide", -1, "m == 2 or (m == 0 and k <= 0)", [ikm, k])
        for c in d["ctrls"]:
            ctx.set_link(c, set_ctrl)
        for j in d["joints"]:
            if ctx.def_ctrl.get(j):
                ctx.set_link(ctx.def_ctrl[j], set_ctrl)

    # ── 마무리: 모든 부위의 Pose 단계 뒤 ─────────────────
    def finalize(self, ctx):
        """DEF 척추에 IK 카피 Copy Transforms(influence = IKFK). FK 부위의 RISO_Follow보다 뒤에 붙어야
        IKFK = 1에서 IK가 이긴다(Maya판 parentConstraint 두 대상의 가중치 블렌드와 같은 결과)."""
        if not (self.ik and "mch" in self.ik):
            return
        A = ctx.arm
        self._stretch_squash(ctx)
        k = ("k", f'pose.bones["{SET_CTRL}"]["IKFK"]')
        for j, m in zip(self.ik["joints"], self.ik["mch"]):
            con = ctx.add_constraint(j, 'COPY_TRANSFORMS', "RISO_IKBlend")
            con.target, con.subtarget = A, m
            ctx.add_driver(j, 'constraints["RISO_IKBlend"].influence', -1, "k", [k])

    def _stretch_squash(self, ctx):
        """Maya판 IK Stretch & Squash: s = arcLength ÷ (휴식 arcLength × Global_Scale), 두께 = 1/s,
        모드(Both/Stretch/Squash)·세기(0~1)로 첫 IK 본 스케일(Y = 늘어남, X·Z = 두께)에. 아래 본들이 이어받음."""
        A = ctx.arm
        A.update_tag()
        bpy.context.view_layer.update()
        mb = f"{MEASURE}_00"
        r0 = A.pose.bones[mb].matrix.to_3x3().col[1].length            # 레스트의 커브 길이 비율
        first = self.ik["mch"][0]
        sp = f'pose.bones["{SET_CTRL}"]'
        vars_ = [("m", {"bone": mb, "type": 'SCALE_Y', "space": 'WORLD_SPACE'}),
                 ("md", f'{sp}["IK_Stretch_AND_Squash"]'),
                 ("i", f'{sp}["IK_Stretch_AND_Squash_Intensity"]')]
        if ctx.top_ctrl:
            vars_.append(("g", f'pose.bones["{ctx.top_ctrl}"]["Global_Scale"]'))
            s = f"(m / ({r0:.6f} * g))"
        else:
            s = f"(m / {r0:.6f})"
        stretch = f"1 + (({s} if md != 2 else 1) - 1) * i"
        squash = f"1 + ((1 / {s} if md != 1 else 1) - 1) * i"
        ctx.add_driver(first, "scale", 1, stretch, vars_)          # 뼈 방향(Y) = 늘어남
        ctx.add_driver(first, "scale", 0, squash, vars_)           # 두께
        ctx.add_driver(first, "scale", 2, squash, vars_)
