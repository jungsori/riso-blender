# -*- coding: utf-8 -*-
"""
core/build/parts/head.py — Head/Neck 마무리 (Maya판 builder/head.py _build_head · _build_head_follow).

  · 로그: Head/Neck 분기 진단(FK 부위가 관절마다) → 빌드: head/neck (N개 조인트) → 빌드: head_CTRL Follow 네트워크 완료
  · Head Follow: head_CTRL 위 숨김 오프셋(Maya판 {head}_offset_local)에 Armature 컨스트레인트 —
    Neck(바로 위 목 컨트롤) · root(sub 우선) · COG(없으면 Pelvis, sub 우선) · Chest(척추 FK 마지막, 척추 IK가 있으면
    IK 끝과 IKFK로 나눔). Follow 값(0 root · 1 COG · 2 Chest · 3 Neck)에 맞는 대상만 1, 기본 Neck.
로그 순서: FK 부위가 Head/Neck 진단 로그를 내보낸 직후 ctx.after_head_fk(ctx)를 부른다.
"""
from __future__ import annotations

from mathutils import Vector

from ..colors import default_color
from ..engine import tr
from ..guides import EYE_GUIDE, rest_position
from ..shapes import EYE_X
from .root import CTRL_SCALE_X, char_length
from .spine import SET_CTRL, ik_name

UP, FRONT = Vector((0.0, 0.0, 1.0)), Vector((0.0, -1.0, 0.0))
EYE_GRP = "MCH-Eye_CTRL_GRP"                 # Maya판 Eye_CTRL_GRP


def _label(ctrl: str) -> str:
    return ctrl.replace("_sub_CTRL", "").replace("_CTRL", "")


class HeadPart:
    def __init__(self):
        self.follow = None     # dict: head, off, targets
        self.eye = None        # dict: mode, ctrls, size, follow targets

    def edit(self, ctx):
        ctx.after_head_fk = self._after_fk

    def _after_fk(self, ctx):
        head = next((c for c in ctx.comps if c["type"] == "head" and c["joints"]), None)
        if head is None:
            return
        joints = head["joints"]
        ctx.log(tr("빌드: head/neck ({p0}개 조인트)", p0=len(joints)))
        ebs = ctx.arm.data.edit_bones
        head_ctrl = ctx.def_ctrl.get(joints[-1])
        if not head_ctrl or head_ctrl not in ebs:
            return
        if len(joints) >= 2:
            neck = ctx.def_ctrl.get(joints[-2])
        else:
            neck = ebs[head_ctrl].parent.name if ebs[head_ctrl].parent else None
        top = ctx.top_ctrl
        tier1 = f"{_label(top)}_sub_CTRL" if top and f"{_label(top)}_sub_CTRL" in ebs else top
        cog = ctx.spine_parent or ctx.top_driver
        self._build_eye(ctx, joints, head_ctrl, tier1, cog)
        spine = next((c for c in ctx.comps if c["type"] == "spine" and c["joints"]), None)
        chest_fk = ctx.def_ctrl.get(spine["joints"][-1]) if spine else None
        chest_ik = ik_name(3) if ik_name(3) in ebs else None
        if not (neck and tier1 and cog):
            ctx.log(tr("Head Follow: 필요 노드 부재로 건너뜀 — {p0}",
                       p0=[n for n, v in (("neck", neck), ("tier1", tier1), ("COG/Pelvis", cog)) if not v]))
            return
        off = f"MCH-{head_ctrl}_offset_local"
        ctx.new_bone(off, ebs[head_ctrl].head.copy(), ebs[head_ctrl].tail.copy(), ebs[head_ctrl].roll, None, "MCH")
        ebs[head_ctrl].parent = ebs[off]
        # Follow 대상의 스케일은 옮기지 않는다(Maya판 parentConstraint — 위치·회전만)
        self.follow = dict(head=head_ctrl, off=off, neck=ctx.flat_target(neck, off), tier1=tier1, cog=cog,
                           chest_fk=ctx.flat_target(chest_fk, off), chest_ik=chest_ik,
                           labels=[_label(tier1), _label(cog), "Chest", "Neck"])
        ctx.log(tr("빌드: head_CTRL Follow 네트워크 완료"))

    def _build_eye(self, ctx, joints, head_ctrl, tier1, cog):
        """Maya판 _build_head_eye_jaw: eye 가이드 위치·월드 축. eyes 사전 셰이프면 Eye_all + Eye_l·r(Eye_all을 따라감),
        Eye_CTRL_GRP는 Follow(root · COG · Head, 기본 Head). 사용자 지정이면 Eye_CTRL 하나(head 아래).
        눈 관절에는 연결하지 않는다(Maya판도 컨트롤만)."""
        ebs = ctx.arm.data.edit_bones
        pos = rest_position(ctx.arm, EYE_GUIDE)
        if pos is None:
            pos = ebs[joints[-1]].head.copy()
        s = CTRL_SCALE_X["head_main"] * char_length(ctx)
        if ctx.custom_of("head_eye") is not None:
            ctx.new_bone_axes("Eye_CTRL", pos, UP, FRONT, 0.5 * s, head_ctrl, "CTRL")
            ctx.prepare_custom("Eye_CTRL", "head_eye", "A")
            self.eye = dict(mode="single", ctrls=["Eye_CTRL"], size=s)
            ctx.log(tr("빌드: Eye_CTRL"))
            return
        ctx.new_bone_axes(EYE_GRP, pos, UP, FRONT, 0.5 * s, None, "MCH")
        ctx.new_bone_axes("Eye_all_CTRL", pos, UP, FRONT, 0.5 * s, EYE_GRP, "CTRL")
        for nm, sx in (("Eye_l_CTRL", 1.0), ("Eye_r_CTRL", -1.0)):
            ctx.new_bone_axes(nm, pos + Vector((sx * EYE_X * s, 0.0, 0.0)), UP, FRONT, 0.3 * s, "Eye_all_CTRL", "CTRL")
        self.eye = dict(mode="eyes", ctrls=["Eye_all_CTRL", "Eye_l_CTRL", "Eye_r_CTRL"], size=s,
                        head=ctx.flat_target(head_ctrl, EYE_GRP), tier1=tier1, cog=cog, labels=[_label(tier1), _label(cog), "Head"])
        ctx.log(tr("빌드: Eye_all_CTRL / Eye_l_CTRL / Eye_r_CTRL"))
        ctx.log(tr("빌드: Eye_all_CTRL Follow 네트워크 완료"))

    def _pose_eye(self, ctx):
        e = self.eye
        if not e:
            return
        A = ctx.arm
        s = e["size"]
        color = ctx.color_of("head_eye") or default_color("head_eye", "C")
        if e["mode"] == "single":
            A.pose.bones["Eye_CTRL"].use_custom_shape_bone_size = False
            ctx.set_shape("Eye_CTRL", ctx.shape_of("head_eye", "eyes"), scale=(s, s, s), color=color,
                          key="head_eye", family="A")
            return
        for c, w in zip(e["ctrls"], ("eyes_all", "eye_ring", "eye_ring")):
            A.pose.bones[c].use_custom_shape_bone_size = False
            ctx.set_shape(c, w, scale=(s, s, s), color=color, key="head_eye")
        # Eye Follow — root(0) · COG(1) · Head(2), 기본 Head
        ctx.add_prop("Eye_all_CTRL", "Follow", 2, min=0, max=2, description="0 root · 1 COG · 2 Head")
        ctx.set_enum_labels("Eye_all_CTRL", "Follow", e["labels"])
        fv = ("f", 'pose.bones["Eye_all_CTRL"]["Follow"]')
        con = ctx.add_constraint(EYE_GRP, 'ARMATURE', "RISO_EyeFollow")
        for ti, (tgt, expr) in enumerate(((e["head"], "1 if f == 2 else 0"), (e["tier1"], "1 if f == 0 else 0"),
                                          (e["cog"], "1 if f == 1 else 0"))):
            t = con.targets.new()
            t.target, t.subtarget = A, tgt
            ctx.add_driver(EYE_GRP, f'constraints["RISO_EyeFollow"].targets[{ti}].weight', -1, expr, [fv])

    def pose(self, ctx):
        self._pose_eye(ctx)
        f = self.follow
        if not f:
            return
        A = ctx.arm
        ctx.add_prop(f["head"], "Follow", 3, min=0, max=3, description="0 root · 1 COG · 2 Chest · 3 Neck")
        ctx.set_enum_labels(f["head"], "Follow", f["labels"])
        fv = ("f", f'pose.bones["{f["head"]}"]["Follow"]')
        rows = [(f["neck"], "1 if f == 3 else 0", [fv]),
                (f["tier1"], "1 if f == 0 else 0", [fv]),
                (f["cog"], "1 if f == 1 else 0", [fv])]
        if f["chest_fk"] and f["chest_ik"]:
            k = ("k", f'pose.bones["{SET_CTRL}"]["IKFK"]')
            rows += [(f["chest_fk"], "(1 - k) if f == 2 else 0", [fv, k]),
                     (f["chest_ik"], "k if f == 2 else 0", [fv, k])]
        elif f["chest_fk"]:
            rows.append((f["chest_fk"], "1 if f == 2 else 0", [fv]))
        con = ctx.add_constraint(f["off"], 'ARMATURE', "RISO_HeadFollow")
        for ti, (tgt, expr, vars_) in enumerate(rows):
            t = con.targets.new()
            t.target, t.subtarget = A, tgt
            ctx.add_driver(f["off"], f'constraints["RISO_HeadFollow"].targets[{ti}].weight', -1, expr, vars_)
