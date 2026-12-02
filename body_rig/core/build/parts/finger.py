# -*- coding: utf-8 -*-
"""
core/build/parts/finger.py — 손가락·Cup 뼈·개별 발가락 (Maya판 finger.py I1 범위).

Maya판 구조                                      Blender판
  01 offset ← parentConstraint(손 릴레이/Cup CTRL)   손가락·Cup 컨트롤 위에 스케일을 끊는 space 본(inherit NONE)
  02·03 offset ← parentConstraint(앞 마디 CTRL)      + Global·Hand_Scale은 실제 손 스케일에서(Copy Scale)
  offset.scale = Hand_Scale                         → 앞 마디를 키워도 다음 마디 크기는 그대로, 위치만 따라감
  뼈 = point(Prt_loc) + orient(01·02는 다음        실제 손가락 01·02: 컨트롤을 따라간 뒤 다음 마디 컨트롤을
       Prt_loc을 조준하는 널)                        조준(Damped Track) — 마디를 옮기면 앞 마디가 그쪽을 향함
  뼈.scale = 컨트롤.scale × Hand_Scale              컨트롤 월드 스케일 그대로(space가 Hand_Scale을 줌)
  개별 발가락: offset ← toe CTRL, scale = Foot_Scale 같은 space(스케일은 실제 발에서)
"""
import math

from mathutils import Matrix, Vector

from .. import naming
from ..engine import tr
from .limb_ik import LimbIKPart, VIS_LABELS, UP, FRONT, GLOBAL_SCALE_BONE

FINGER_NAMES = ("thumb", "index", "middle", "ring", "pinky")        # Maya판 _FINGER_NAMES 순서
SPREAD_SHARE = {"index": -1.0, "middle": 0.0, "ring": 0.5, "pinky": 1.0}
SPREAD_V_SHARE = {"index": 1.0, "middle": 0.33, "ring": -0.33, "pinky": -1.0}
SEG_WEIGHT = (0.1, 0.3, 0.7)

# ── Blender판 조정(원복하기 쉽게 한곳에) ──
# Finger_Anim 위치: True = 실제 중지(기준 손가락) 끝 너머, 마지막 마디 방향으로 손가락에 닿지 않게 띄움
#                   False = Maya판 공식(손 주축 방향, 손→중지 투영 + 펴진 길이 + 여백 + 반지름)
FINGER_ANIM_AT_REAL_TIP = True
# 손가락 IK PV: 굽힘이 이 각도 미만이면 관절 위치의 미세 굽힘 대신 정해진 방향을 씀
#   (손가락 = 손등 쪽, 엄지 = 손바닥 중심에서 먼 쪽). Maya판: 위치 기반 바깥 거리 < 손가락 길이 × 1%만 일직선
#   원복하려면 None
FINGER_PV_STRAIGHT_DEG = 15.0


def _fname(comp_name):
    return comp_name.replace("finger_", "")


def _short_name(b):
    return b


class FingerPart:
    def __init__(self):
        self.rows = []          # (side, kind, cups, segs, scale_src)

    def edit(self, ctx):
        ebs = ctx.arm.data.edit_bones
        limbs = {(c["side"], c["name"]): c["joints"] for c in ctx.comps
                 if c["type"] == "limb" and c["name"] in ("arm", "leg")}
        for c in ctx.comps:
            if c["type"] not in ("finger", "toe"):
                continue
            side = c["side"]
            src_limb = limbs.get((side, "arm" if c["type"] == "finger" else "leg"))
            scale_src = src_limb[2] if src_limb and len(src_limb) > 2 else None      # 실제 손·발
            cups = [j for j in (c.get("sub_joints") or []) if j in ctx.def_ctrl]
            segs = [j for j in c["joints"] if j in ctx.def_ctrl]
            spaces = []
            for b in cups + segs:
                cn = ctx.def_ctrl[b]
                par = ebs[cn].parent
                if par is None:
                    continue
                sp = naming.mch(f"{cn}_space")
                ctx.copy_rest(sp, cn, par.name, "MCH")
                ebs[sp].inherit_scale = 'NONE'
                ebs[cn].use_connect = False
                ebs[cn].parent = ebs[sp]
                spaces.append(sp)
            sdks = {}
            if c["type"] == "finger":
                # Maya판 손가락 offset_local ▸ SDK_01 ▸ SDK_02 ▸ SDK_03 ▸ … ▸ CTRL — Finger Anim이 돌리는 층.
                # SDK_01은 모든 마디(FK_R × 마디 가중치), SDK_02·03은 01 마디(Spread_V·Spread)
                for i, b in enumerate(segs):
                    cn = ctx.def_ctrl[b]
                    par = ebs[cn].parent
                    chain = []
                    for k in ((1, 2, 3) if i == 0 else (1,)):
                        sn = naming.mch(f"{_short_name(b)}_offset_SDK_{k:02d}")
                        ctx.copy_rest(sn, cn, par.name if par else None, "MCH")
                        par = ebs[sn]
                        chain.append(sn)
                    ebs[cn].parent = par
                    sdks[b] = chain
            self.rows.append(dict(side=side, kind=c["type"], name=c["name"], cups=cups, segs=segs,
                                  spaces=spaces, scale_src=scale_src, sdks=sdks))
        self._edit_anim(ctx)
        self._edit_ik(ctx)

    def _edit_anim(self, ctx):
        """Maya판 _build_finger_anim_ctrl — hand_{lr}_Finger_CTRL 위치·방향(레스트에서 계산)."""
        ebs = ctx.arm.data.edit_bones
        o = ctx.opts
        self.anim = {}
        for side in ("L", "R"):
            rows = [r for r in self.rows if r["kind"] == "finger" and r["side"] == side and r["segs"]]
            if not rows:
                continue
            if not o.get(f"finger_anim_{side}", True):
                ctx.log(tr("Finger Anim CTRL({p0}): 생성 꺼짐 — 건너뜀", p0=side))
                continue
            hand = rows[0]["scale_src"]
            if not hand or hand not in ebs:
                continue
            segs = {_fname(r["name"]): r["segs"] for r in rows}
            ref = next((f for f in ("middle", "ring", "index") if f in segs), next(iter(segs)))
            chain = [ebs[b].head.copy() for b in segs[ref]]
            kids = [c for c in ebs[segs[ref][-1]].children if not c.name.startswith(("MCH-", "WGT"))
                    and not c.name.endswith("_CTRL")]
            if kids:
                chain.append(kids[0].head.copy())
            flen = max(sum((chain[i + 1] - chain[i]).length for i in range(len(chain) - 1)), 1e-5)
            p0 = chain[0]
            hp = ebs[hand].head.copy()
            pk = ebs[segs["pinky"][0]].head if "pinky" in segs else p0
            ix = ebs[segs["index"][0]].head if "index" in segs else p0
            across = (ix - pk).normalized() if (ix - pk).length > 1e-9 else Vector((0, 0, 0))
            fwd = (p0 - hp).normalized()
            palm = fwd.cross(across).normalized()
            if side == "R":
                palm = -palm
            radius = flen * 0.25
            gap = radius * 0.5
            hm = ebs[hand].matrix.to_3x3()
            hax = [hm.col[i].normalized() for i in range(3)]
            place = o.get(f"finger_anim_place_{side}", "HAND")
            st = f"hand_{side.lower()}_Set_CTRL"
            if place == "SET" and st in ebs:
                upr = -palm
                k = max(range(3), key=lambda i: abs(hax[i].dot(upr)))
                up = hax[k] if hax[k].dot(upr) >= 0 else -hax[k]
                ext = ebs[st].length                    # Set 셰이프 반지름(0.5 nu)만큼
                pos = ebs[st].head + up * (ext + gap + radius)
                where = tr("{p0} 위", p0=st)
            elif FINGER_ANIM_AT_REAL_TIP:
                # 실제 끝 = 기준 손가락 마지막 마디의 끝(끝 관절이 있으면 그 자리), 방향 = 마지막 마디 방향.
                # 그 너머로 여백 + 반지름만큼 띄우고, 기준 손가락 마디 어느 점과도 반지름 + 여백보다 가깝지 않게
                last = ebs[segs[ref][-1]]
                tip = chain[-1] if kids else last.tail.copy()
                d = (tip - (chain[-2] if len(chain) > 1 else hp)).normalized()
                pts = [ebs[b].head.copy() for b in segs[ref]] + [tip]
                pos = tip + d * (gap + radius)
                for _i in range(20):
                    near = min((pp - pos).length for pp in pts)
                    if near >= radius + gap - 1e-6:
                        break
                    pos = pos + d * (radius + gap - near)
                where = tr("중지 끝")
            else:
                to = p0 - hp
                k = max(range(3), key=lambda i: abs(hax[i].dot(to)))
                prim = hax[k] if hax[k].dot(to) >= 0 else -hax[k]
                reach = abs(to.dot(prim)) + flen
                pos = hp + prim * (reach + gap + radius)
                where = tr("중지 끝")
            ctrl = f"hand_{side.lower()}_Finger_CTRL"
            eb = ctx.new_bone(ctrl, pos, pos + hm.col[1].normalized() * radius, 0.0, hand, "CTRL")
            eb.align_roll(hm.col[2])
            # 사용자 지정 셰이프 + 손 기준 정렬: 손 앞·손등 프레임(T-pose에선 월드와 같음)
            x = fwd if side == "L" else -fwd
            z = (-palm).normalized()
            y = z.cross(x).normalized()
            x = y.cross(z).normalized()
            self.anim[side] = dict(ctrl=ctrl, hand=hand, segs=segs, across=across, palm=palm, radius=radius,
                                   where=where, ref=ref, frame=Matrix((x, y, z)).transposed())

    def _edit_ik(self, ctx):
        """Maya판 _build_finger_ik(옵션, 기본 끔) — 손가락마다(마디 3개):
          IK 체인(숨김) 01·02·03: 뿌리 = 마지막 Cup 컨트롤, 없으면 실제 손. Cup은 체인에 넣지 않음
          {f}_{lr}_IK_CTRL: 03 관절 위치·방향, 크기 = 손가락 길이 × 0.12. 핸들 01 → 03, 03 방향 ← IK 컨트롤
          {f}_PV_{lr}_IK_CTRL: 02에서 굽힘 바깥쪽(일직선이면 손등, 엄지 외엔 손등 쪽 고정), 거리 |01 − 손|
          Follow World / hand, 섞기 = Hand Set {f}_IKFK, 표시 Finger_IK/FK_visibility"""
        ebs = ctx.arm.data.edit_bones
        o = ctx.opts
        self.ik = {}
        for side in ("L", "R"):
            if not o.get(f"finger_ik_{side}", False):
                continue
            rows = [r for r in self.rows if r["kind"] == "finger" and r["side"] == side and len(r["segs"]) == 3]
            if not rows:
                ctx.log(tr("Finger IK({p0}): 마디 3개짜리 손가락(Prt_loc 포함)이 없어 건너뜀", p0=side))
                continue
            hand = rows[0]["scale_src"]
            segs = {_fname(r["name"]): r for r in rows}
            p0 = lambda f: ebs[segs[f]["segs"][0]].head
            ref = next((f for f in ("middle", "ring", "index") if f in segs), next(iter(segs)))
            across = (p0("index") - p0("pinky")).normalized() if ("index" in segs and "pinky" in segs) \
                else Vector((0.0, -1.0, 0.0))
            fwd = (p0(ref) - ebs[hand].head).normalized()
            palm = fwd.cross(across).normalized()
            if side == "R":
                palm = -palm
            back = -palm
            lr = side.lower()
            out_rows = []
            for f in FINGER_NAMES:
                if f not in segs:
                    continue
                r = segs[f]
                js = r["segs"]
                P_ = [ebs[b].head.copy() for b in js]
                flen = (P_[1] - P_[0]).length + (P_[2] - P_[1]).length
                rootp = ctx.def_ctrl[r["cups"][-1]] if r["cups"] else hand
                # IK 체인(카피본) — 01·02는 다음 관절까지, 03은 실제 뼈와 같은 레스트
                mch = []
                for i, b in enumerate(js):
                    n = naming.mch(f"{_short_name(b)}_IK")
                    par = rootp if i == 0 else mch[-1]
                    if i < 2:
                        eb = ctx.new_bone(n, P_[i], P_[i + 1], 0.0, par, "MCH")
                        eb.align_roll(ebs[b].z_axis)
                    else:
                        ctx.copy_rest(n, b, par, "MCH")
                    ebs[n].use_connect = False
                    mch.append(n)
                # 실제 뼈가 섞어 따라갈 본(레스트 = 실제 뼈) · 섞인 위치(조준 대상)
                drv, prt = [], []
                for i, b in enumerate(js):
                    dn = naming.mch(f"{_short_name(b)}_IK_def")
                    ctx.copy_rest(dn, b, mch[i], "MCH")
                    drv.append(dn)
                    pn = naming.mch(f"{_short_name(b)}_Prt")
                    ctx.copy_rest(pn, b, None, "MCH")
                    prt.append(pn)
                # IK 컨트롤(03 위치·방향) + follow
                ik = f"{f}_{lr}_IK_CTRL"
                fol = naming.mch(f"{ik}_follow")
                ctx.copy_rest(fol, js[2], None, "MCH", length=flen * 0.12)
                ctx.copy_rest(ik, js[2], fol, "CTRL", length=flen * 0.12)
                # PV
                line = (P_[2] - P_[0]).normalized()
                t = (P_[1] - P_[0]).dot(line)
                out = P_[1] - (P_[0] + line * t)
                bend = math.degrees((P_[1] - P_[0]).angle(P_[2] - P_[1]))
                straight = (FINGER_PV_STRAIGHT_DEG is not None and bend < FINGER_PV_STRAIGHT_DEG) \
                    or out.length < flen * 0.01
                if straight and f == "thumb":
                    # 곧은 엄지(Maya판과 같은 식): 02 뼈 축 중 뼈 방향과 가장 나란한 축을 빼고, 남은 둘 중
                    # 손바닥 법선과 가장 수직인 축(= 굽힘 평면 안의 옆 방향). 손바닥 중심에서 먼 쪽. 축 이름을 가정하지 않음
                    M2 = ebs[js[1]].matrix.to_3x3()
                    ax2 = [M2.col[i].normalized() for i in range(3)]
                    bone = (P_[2] - P_[1]).normalized()
                    kb = max(range(3), key=lambda i: abs(ax2[i].dot(bone)))
                    ks = min((i for i in range(3) if i != kb), key=lambda i: abs(ax2[i].dot(palm)))
                    others = [ebs[rr["segs"][0]].head for ff, rr in segs.items() if ff != "thumb"]
                    palm_c = sum(others, Vector()) / len(others) if others else ebs[hand].head
                    out = ax2[ks] if ax2[ks].dot(P_[1] - palm_c) >= 0 else -ax2[ks]
                elif straight:
                    out = back.copy()
                out.normalize()
                if f != "thumb" and out.dot(back) < 0:
                    out = -out
                dist = (P_[0] - ebs[hand].head).length
                pv_pos = P_[1] + out * dist
                pv = f"{f}_PV_{lr}_IK_CTRL"
                fpv = naming.mch(f"{pv}_follow")
                ctx.new_bone_axes(fpv, pv_pos, UP, FRONT, flen * 0.08, None, "MCH")
                ctx.new_bone_axes(pv, pv_pos, UP, FRONT, flen * 0.08, fpv, "CTRL")
                out_rows.append(dict(f=f, js=js, mch=mch, drv=drv, prt=prt, ik=ik, fol=fol, pv=pv, fpv=fpv,
                                     flen=flen, dist=dist, row=r))
            self.ik[side] = dict(hand=hand, rows=out_rows)

    def _pose_ik(self, ctx, side, d):
        A = ctx.arm
        P = A.pose.bones
        lr = side.lower()
        st = f"hand_{lr}_Set_CTRL"
        sp = f'pose.bones["{st}"]'
        has_set = st in P
        if has_set:
            ctx.add_separator(st, "Finger_IK")
            for r in d["rows"]:
                ctx.add_prop(st, f"{r['f']}_IKFK", 0.0, min=0.0, max=1.0)
            for nm in ("Finger_IK_visibility", "Finger_FK_visibility"):
                ctx.add_prop(st, nm, 0, min=0, max=2, description="0 Auto · 1 On · 2 Off")
                ctx.set_enum_labels(st, nm, VIS_LABELS)
        world = GLOBAL_SCALE_BONE if GLOBAL_SCALE_BONE in P else ctx.top_driver
        hs = (f'{sp}["Hand_Scale"]') if has_set and "Hand_Scale" in P[st] else None
        for r in d["rows"]:
            f, js, mch, drv, prt = r["f"], r["js"], r["mch"], r["drv"], r["prt"]
            # IK(체인 2, 대상 = IK 컨트롤 머리 = 03 관절, 폴 = PV) · 03 방향 ← IK 컨트롤(Maya판 orientConstraint mo)
            ikc = ctx.add_constraint(mch[1], 'IK', "RISO_IK")
            ikc.target, ikc.subtarget = A, r["ik"]
            ikc.pole_target, ikc.pole_subtarget = A, r["pv"]
            ikc.chain_count = 2
            ikc.use_stretch = False
            ikc.pole_angle = LimbIKPart._pole_angle(A, mch[0], mch[1], r["pv"])
            cr = ctx.add_constraint(mch[2], 'COPY_ROTATION', "RISO_IKRot")
            cr.target, cr.subtarget = A, r["ik"]
            # Follow(World / hand, 기본 hand) — 스케일은 Global만 받고 Hand_Scale은 컨트롤 스케일로
            fattr = f"{f.capitalize()}_follow"
            for bone, ctrl in ((r["fol"], r["ik"]), (r["fpv"], r["pv"])):
                ctx.add_prop(ctrl, fattr, 1, min=0, max=1, description="0 World · 1 hand")
                ctx.set_enum_labels(ctrl, fattr, ("World", "hand"))
                ac = ctx.add_constraint(bone, 'ARMATURE', "RISO_Follow")
                fv = ("v", f'pose.bones["{ctrl}"]["{fattr}"]')
                for i, tgt in enumerate((world, d["hand"])):
                    t = ac.targets.new()
                    t.target, t.subtarget = A, tgt
                    ctx.add_driver(bone, f'constraints["RISO_Follow"].targets[{i}].weight', -1, f"v == {i}", [fv])
                LimbIKPart._global_scale_only(ctx, bone)
                P[ctrl].use_custom_shape_bone_size = False
                if hs:
                    for ax in range(3):
                        ctx.add_driver(ctrl, "scale", ax, "h", [("h", hs)])
            ctx.set_shape(r["ik"], ctx.shape_of(f"finger_ik_{side}", "cube"), scale=(r["flen"] * 0.12,) * 3,
                          color=ctx.color_of(f"finger_ik_{side}"), key=f"finger_ik_{side}")
            ctx.set_shape(r["pv"], ctx.shape_of(f"finger_pv_{side}", "diamond"), scale=(r["flen"] * 0.08,) * 3,
                          color=ctx.color_of(f"finger_pv_{side}"), key=f"finger_pv_{side}")
            ctx.lock(r["ik"], scale=True)
            ctx.lock(r["pv"], rot=True, scale=True)
            if not has_set:
                continue
            k = ("k", f'{sp}["{f}_IKFK"]')
            # 섞기 — 실제 손가락·섞인 위치 본: FK(컨트롤) → IK 마디를 IKFK 비율로
            for i, b in enumerate(js):
                fk_ctrl = ctx.def_ctrl[b]
                pc = ctx.add_constraint(prt[i], 'COPY_TRANSFORMS', "RISO_FK")
                pc.target, pc.subtarget = A, fk_ctrl
                pi = ctx.add_constraint(prt[i], 'COPY_TRANSFORMS', "RISO_IKBlend")
                pi.target, pi.subtarget = A, drv[i]
                ctx.add_driver(prt[i], 'constraints["RISO_IKBlend"].influence', -1, "k", [k])
                bl = ctx.add_constraint(b, 'COPY_TRANSFORMS', "RISO_IKBlend")
                bl.target, bl.subtarget = A, drv[i]
                ctx.add_driver(b, 'constraints["RISO_IKBlend"].influence', -1, "k", [k])
                cons = P[b].constraints
                aim = cons.get("RISO_PrtAim")
                if aim is not None:
                    # 조준은 섞기 뒤, 대상은 다음 마디의 섞인 위치(Maya판 Prt_loc 조준 널)
                    cons.move(cons.find("RISO_IKBlend"), cons.find("RISO_PrtAim"))
                    aim.subtarget = prt[i + 1]
            # 표시: IK·PV ← Finger_IK_visibility(Auto = IKFK > 0), FK ← Finger 표시 + Finger_FK_visibility(Auto = IKFK < 1)
            mi = ("m", f'{sp}["Finger_IK_visibility"]')
            for c in (r["ik"], r["pv"]):
                ctx.add_driver(c, "hide", -1, "m == 2 or (m == 0 and k <= 0)", [mi, k])
            mf = ("m", f'{sp}["Finger_FK_visibility"]')
            fv = ("v", f'{sp}["Finger"]')
            for b in js:
                c = ctx.def_ctrl[b]
                try:
                    A.driver_remove(f'pose.bones["{c}"].hide')
                except TypeError:
                    pass
                ctx.add_driver(c, "hide", -1, "v < 0.5 or m == 2 or (m == 0 and k >= 1)", [fv, mf, k])
            ctx.log(tr("Finger IK({p0}) {p1}: 카피본 01~03, 핸들 01 → 03, {p2}(03 관절), {p3}(거리 {p4:.2f}), "
                       "Prt_loc 섞기 ← {p5}.{p6}_IKFK", p0=side, p1=f, p2=r["ik"], p3=r["pv"], p4=r["dist"] * 100.0,
                       p5=st, p6=f))

    def _pose_anim(self, ctx, side, a):
        A = ctx.arm
        ctrl, segs = a["ctrl"], a["segs"]
        key = f"finger_anim_{side}"
        if ctx.custom_of(key) is not None and ctx.opts.get(f"finger_anim_align_{side}", "WORLD") == "HAND":
            R = (A.matrix_world.to_3x3().normalized() @ A.data.bones[ctrl].matrix_local.to_3x3().normalized())
            ctx._custom_rot[ctrl] = (R.inverted() @ a["frame"]).to_euler()
        A.pose.bones[ctrl].use_custom_shape_bone_size = False     # 반지름 = 절대 크기(뼈 길이를 곱하지 않음)
        ctx.set_shape(ctrl, ctx.shape_of(key, "finger_anim"), scale=(a["radius"],) * 3,
                      color=ctx.color_of(key), key=key, family="A")
        ctx.lock(ctrl, loc=True, rot=True, scale=True, governed=False)     # Maya판: 이동·회전·스케일·표시 전부 잠금
        st = f"hand_{side.lower()}_Set_CTRL"
        if st in A.pose.bones:
            ctx.add_prop(st, "Finger_Anim", 1, min=0, max=1)
            ctx.add_driver(ctrl, "hide", -1, "v < 0.5", [("v", f'pose.bones["{st}"]["Finger_Anim"]')])
        # 속성(Maya판 순서)
        f4 = [f for f in ("index", "middle", "ring", "pinky") if f in segs]
        ctx.add_separator(ctrl, "Spread_Set")
        ctx.add_prop(ctrl, "Spread", 0.0, min=-10.0, max=10.0)
        for f in f4:
            ctx.add_prop(ctrl, f"Spread_{f}", SPREAD_SHARE[f], min=-2.0, max=2.0)
        ctx.add_separator(ctrl, "Spread_V_Set")
        ctx.add_prop(ctrl, "Spread_V", 0.0, min=-10.0, max=10.0)
        for f in f4:
            ctx.add_prop(ctrl, f"Spread_V_{f}", SPREAD_V_SHARE[f], min=-2.0, max=2.0)
        for f in FINGER_NAMES:
            if f not in segs:
                continue
            ctx.add_separator(ctrl, f"{f}_Set")
            for ax in "xyz":
                ctx.add_prop(ctrl, f"{f}_FK_R{ax}", 0.0, min=-180.0, max=180.0)
            for i in range(len(segs[f])):
                ctx.add_prop(ctrl, f"{f}_{i + 1:02d}_weight", SEG_WEIGHT[min(i, 2)], min=0.0, max=2.0)
        cp = f'pose.bones["{ctrl}"]'
        row_of = {_fname(r["name"]): r for r in self.rows if r["kind"] == "finger" and r["side"] == side}
        # SDK_01: 마디마다 FK_R{축} × 마디 가중치 — 속성 글자 = 그 마디의 Blender 로컬 축(FK_Rx → 로컬 X …).
        # 굽힘은 ③ 굽힘 축(기본 X)이라 기본은 FK_Rx로 굽는다. 회전 순서는 비틀기(Y) → 굽힘 → 옆
        # 굽힘 축 실험 옵션(③)이면 +X 기준의 X·Z가 다른 축·부호가 된다 → 대응표·회전 순서를 그에 맞춤
        from ...normalizer import fk_axmap
        AXMAP, rmode = fk_axmap(ctx.skel)
        for f, js in segs.items():
            for i, b in enumerate(js):
                sdk = row_of[f]["sdks"][b][0]
                A.pose.bones[sdk].rotation_mode = rmode
                for ax in "xyz":
                    k, sg = AXMAP[ax]
                    ctx.add_driver(sdk, "rotation_euler", k, f"r * w * {sg * 0.017453292519943295:.15f}",
                                   [("r", f'{cp}["{f}_FK_R{ax}"]'), ("w", f'{cp}["{f}_{i + 1:02d}_weight"]')])
        # SDK_02 Spread_V(세로, 손 가로 축, + = 손등 쪽) · SDK_03 Spread(가로, 손바닥 법선 축, + = 새끼 쪽) — 01 마디,
        # 엄지 제외. 축 = 마디 방향(Y)을 뺀 X·Z 중 기준 벡터와 가장 나란한 축(Maya판 _pick의 X 고정 버그를 고친 규칙)
        picks = []
        for attr, layer, ref, target in (("Spread_V", 1, a["across"], -a["palm"]), ("Spread", 2, a["palm"], -a["across"])):
            for f in f4:
                b = segs[f][0]
                sdk = row_of[f]["sdks"][b][layer]
                M = A.data.bones[sdk].matrix_local.to_3x3()
                ydir = M.col[1].normalized()
                axn = max((0, 2), key=lambda i: abs(M.col[i].normalized().dot(ref)))
                sgn = 1.0 if M.col[axn].normalized().cross(ydir).dot(target) >= 0 else -1.0
                A.pose.bones[sdk].rotation_mode = 'XYZ'
                ctx.add_driver(sdk, "rotation_euler", axn, f"v * m * {2.0 * sgn:.1f} * 0.017453292519943295",
                               [("v", f'{cp}["{attr}"]'), ("m", f'{cp}["{attr}_{f}"]')])
                picks.append(f"{attr} {f}: {'XYZ'[axn]}{'+' if sgn > 0 else '-'}")
        ctx.log(tr("빌드: {p0} — 손가락 {p1}개, Spread·Spread_V·손가락별 FK_R (위치: {p2}, 기준 {p3})",
                   p0=ctrl, p1=len(segs), p2=a["where"], p3=a["ref"]))
        ctx.log("  " + ", ".join(picks))

    def pose(self, ctx):
        A = ctx.arm
        done = set()
        for r in self.rows:
            for sp in r["spaces"]:
                if r["scale_src"] and r["scale_src"] in A.pose.bones:
                    cs = ctx.add_constraint(sp, 'COPY_SCALE', "RISO_HandScale")
                    cs.target, cs.subtarget = A, r["scale_src"]
            if r["kind"] == "finger":
                # 01·02 실제 뼈: 다음 마디 컨트롤을 조준(Maya판 Prt_loc 조준 널)
                for i, b in enumerate(r["segs"][:-1]):
                    dt = ctx.add_constraint(b, 'DAMPED_TRACK', "RISO_PrtAim")
                    dt.target, dt.subtarget = A, ctx.def_ctrl[r["segs"][i + 1]]
                lr = r["side"].lower()
                for cj in r["cups"]:
                    par = A.data.bones[ctx.def_ctrl[cj]].parent
                    pn = par.parent.name if par is not None and par.parent is not None else "-"
                    ctx.log(tr("Cup Bone({p0}) {p1}: FK 컨트롤 {p2} ← {p3}", p0=r["side"], p1=cj,
                               p2=ctx.def_ctrl[cj], p3=pn))
                ctx.log(tr("Finger Prt({p0}) {p1}: 마디 {p2}개 — Prt_loc·조준·구간 스케일",
                           p0=lr.upper(), p1=r["name"].replace("finger_", ""), p2=len(r["segs"])))
                done.add(("arm", r["side"]))
            else:
                done.add(("leg", r["side"]))
        for kind, side in sorted(done):
            if kind == "arm":
                ctx.log(tr("빌드: Arm Finger 처리 ({p0})", p0=side))
            else:
                toes = [b for r in self.rows if r["kind"] == "toe" and r["side"] == side for b in r["segs"]]
                ctx.log(tr("빌드: Leg Toe Fingers ({p0}) — {p1}", p0=side, p1=toes))
        # Maya판 순서: 손가락 처리 → Finger Anim → Finger IK
        for side, a in getattr(self, "anim", {}).items():
            self._pose_anim(ctx, side, a)
        for side, d in getattr(self, "ik", {}).items():
            self._pose_ik(ctx, side, d)
