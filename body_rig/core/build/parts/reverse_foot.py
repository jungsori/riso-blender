# -*- coding: utf-8 -*-
"""
core/build/parts/reverse_foot.py — 리버스 풋 피벗 본 (Maya판 leg.py
_build_leg_reverse_foot_locators + _build_leg_forefoot_orient의 최종 결과).

구조(한쪽 발, 위 → 아래)
  foot_l_IK_CTRL
   └ MCH-Leg_IK_ball_l_local_null        (리프 뼈 위치, 앞발 조준 축)
      └ MCH-Leg_IK_l_heel_swivel_loc → toe_swivel → ball_swivel → bankOut → bankIn
         → heel → toe → ball(리프)
  ball 뼈가 없으면(thigh-calf-foot-toe) 리프 이름은 toe_match, toe_match_swivel(Maya판과 같음).

Maya판과 같게
  · ball·ball_swivel 위치 = ball 뼈(없으면 toe 뼈), heel·toe·bank = 가이드 위치에서 바닥 높이(월드 0),
    swivel 세 개 = 가이드 위치 그대로
  · 모든 피벗의 축 = 앞발 조준 축(Maya aimConstraint aim Z·up Y·scene up):
    Z = ball→toe(ball 없으면 toe→toe_end), Y = 월드 위쪽, X = Y × Z.
    좌우를 거울로 뒤집지 않는다(Maya판 동작 — L·R 같은 값이면 같은 월드 방향)
  · Maya 축 → Blender 본 축은 좌표 변환 그대로라 본 X·Y·Z 회전 = Maya rx·ry·rz
Maya판은 Forefoot Orient가 핵심 IK 뒤에 와서 연결 해제·재구속 보정이 필요했지만, 여기서는 축을
먼저 계산해 본을 만들므로 그 보정의 최종 결과만 같다. orient_null은 회전하지 않는 중간 그룹이라 만들지 않는다.
"""
from mathutils import Vector

from .. import naming
from ..guides import guide_name, side_position, _SIDE_SUFFIX_RE
from ..engine import tr

# 아래(리프) → 위. Maya판 파렌팅 체인 순서
CHAIN = ("ball", "toe", "heel", "bankIn", "bankOut", "ball_swivel", "toe_swivel", "heel_swivel")
GUIDE_OF = {"heel_swivel": "heel", "toe_swivel": "toe", "bankOut": "bankout", "bankIn": "bankin",
            "heel": "heel", "toe": "toe"}
GROUNDED = ("bankIn", "bankOut", "toe", "heel")


def _core(name):
    return _SIDE_SUFFIX_RE.sub("", name.split(":")[-1])


def _is_ball(name):
    from ...skeleton_analyzer import _BALL_PAT
    return bool(_BALL_PAT.match(_core(name)))


def _end_child(ebs, bone):
    """Maya판 _find_end_bone_child — 이름이 end 패턴인 첫 자식."""
    from ...skeleton_analyzer import _END_PAT, _END_CAMEL_PAT
    for c in ebs[bone].children:
        core = _core(c.name)
        if _END_PAT.search(core) or _END_CAMEL_PAT.search(core):
            return c.name
    return None


def _axis_projection_toward(eb, origin, target):
    """Maya판 _axis_projection_toward — 본의 세 축 중 origin→target과 가장 잘 맞는 축과 부호 있는 거리."""
    d = Vector(target) - Vector(origin)
    m = eb.matrix.to_3x3()
    best, best_dot = None, 0.0
    for i, lab in enumerate("XYZ"):
        v = m.col[i].normalized()
        dot = v.dot(d)
        if best is None or abs(dot) > abs(best_dot):
            best, best_dot = (lab, v), dot
    return best[0], best[1], best_dot


def layout(ctx, comp, side):
    """발 구조·리프·앞발 조준 끝점. 다리 컴포넌트가 4마디 미만이면 None."""
    j = comp["joints"]
    if len(j) < 4:
        return None
    ebs = ctx.arm.data.edit_bones
    has_ball = _is_ball(j[3])
    ball = j[3] if has_ball else None
    toe = (j[4] if len(j) >= 5 else None) if has_ball else j[3]
    return dict(side=side, foot=j[2], ball=ball, toe=toe, has_ball=has_ball, leaf=ball or toe,
                end_child=_end_child(ebs, toe) if (toe and not has_ball) else None)


def _grounded(arm, p):
    w = arm.matrix_world @ Vector(p)
    w.z = 0.0
    return arm.matrix_world.inverted() @ w


def _aim(ctx, lay, toe_loc_pos):
    """앞발 조준 시작·끝(아마추어 공간)과 합성 정보. Maya판 Forefoot Orient의 _start_ref/_end_ref."""
    ebs = ctx.arm.data.edit_bones
    if lay["has_ball"]:
        start = ebs[lay["ball"]].head.copy()
        if lay["toe"]:
            return start, ebs[lay["toe"]].head.copy(), None
        # ball만 있는 구조 — Maya판 _synthesize_leg_toe_copybone: toe 가이드를 ball 높이에서 수평으로
        target = Vector((toe_loc_pos.x, toe_loc_pos.y, start.z))
        lab, v, dist = _axis_projection_toward(ebs[lay["ball"]], start, target)
        src = "toe 가이드(수평)"
        if abs(dist) < 1e-6:
            # Blender판 안전장치: toe 가이드가 ball과 같은 수평 위치면(기본 위치 그대로) Maya판은 길이 0인 toe를
            # 만든다 — Blender는 길이 0 본을 지우므로 Maya판 '가이드 없음' 비율(foot~ball 거리의 50%, ball 뼈 방향)로
            eb = ebs[lay["ball"]]
            v = (eb.tail - eb.head).normalized()
            lab, dist = "Y", 0.5 * (start - ebs[lay["foot"]].head).length
            src = "비율(가이드 없음)"
            ctx.log(tr("Leg 핵심 IK: {p0}가 ball과 같은 수평 위치라 합성 toe 위치를 비율로 대신함",
                       p0=guide_name("leg", lay["side"], "toe")))
        return start, start + v * dist, dict(kind="toe", axis=lab, dist=dist, src=src)
    start = ebs[lay["toe"]].head.copy()
    if lay["end_child"]:
        return start, ebs[lay["end_child"]].head.copy(), None
    # toe만 있는 구조 — Maya판 _synthesize_leg_toe_end_copybone
    target = Vector((toe_loc_pos.x, toe_loc_pos.y, start.z))
    lab, v, dist = _axis_projection_toward(ebs[lay["toe"]], start, target)
    src = "toe 가이드(수평)"
    if abs(dist) < 1e-6:                       # Maya판 1e-4cm
        fp = ebs[lay["foot"]].head
        h = Vector((start.x - fp.x, start.y - fp.y, 0.0))
        h = h.normalized() if h.length > 1e-9 else Vector((0.0, -1.0, 0.0))
        tgt = start + h * (start - fp).length * 0.25
        lab, v, dist = _axis_projection_toward(ebs[lay["toe"]], start, tgt)
        src = "비율(가이드 없음)"
    return start, start + v * dist, dict(kind="toe_end", axis=lab, dist=dist, src=src)


def build_pivots(ctx, comp, side, ik_ctrl, length):
    """Edit 단계. 피벗 본을 만들고 정보 dict를 돌려준다(없으면 None)."""
    lay = layout(ctx, comp, side)
    if lay is None:
        return None
    A = ctx.arm
    ebs = A.data.edit_bones
    lr = side.lower()
    leaf_pos = ebs[lay["leaf"]].head.copy()
    real = {"ball": "ball" if lay["has_ball"] else "toe_match",
            "ball_swivel": "ball_swivel" if lay["has_ball"] else "toe_match_swivel"}
    names = {k: naming.mch(f"Leg_IK_{lr}_{real.get(k, k)}_loc") for k in CHAIN}

    # 위치(Maya판 1~3단계)
    pos = {"ball": leaf_pos.copy(), "ball_swivel": leaf_pos.copy()}
    for k, kind in GUIDE_OF.items():
        p = side_position(A, ctx.all_comps, "leg", side, kind)
        if p is None:
            ctx.log(tr("Leg Reverse Foot 로케이터: 가이드 {p0}를 찾지 못해 {p1} 위치 매치 건너뜀",
                       p0=guide_name("leg", side, kind), p1=names[k]))
            p = leaf_pos.copy()
        pos[k] = _grounded(A, p) if k in GROUNDED else p

    # 축(Maya판 Forefoot Orient 결과)
    start, end, synth = _aim(ctx, lay, pos["toe"])
    up = (A.matrix_world.to_3x3().inverted() @ Vector((0.0, 0.0, 1.0))).normalized()
    z = end - start
    if z.length < 1e-9 or abs(z.normalized().dot(up)) > 0.9999:
        z, frame_ok = Vector((0.0, -1.0, 0.0)), False        # 조준 불가 — 월드 축(앞 = −Y)
    else:
        frame_ok = True
    z = z.normalized()
    x = up.cross(z).normalized()
    y = z.cross(x).normalized()

    local_null = naming.mch(f"Leg_IK_ball_{lr}_local_null")
    ctx.new_bone_axes(local_null, leaf_pos, y, z, length, ik_ctrl, "MCH")
    parent = local_null
    for k in reversed(CHAIN):                                  # heel_swivel부터 아래로
        ctx.new_bone_axes(names[k], pos[k], y, z, length, parent, "MCH")
        parent = names[k]
    ctx.log(tr("빌드: Leg Reverse Foot 로케이터 체인 ({p0})", p0=side))
    return dict(lay, names=names, local_null=local_null, aim_start=start, aim_end=end, synth=synth,
                frame=(x, y, z), frame_ok=frame_ok)


def build_core(ctx, foot, mch_foot, side, length):
    """Edit 단계. Maya판 _build_leg_core_ik의 앞발 부분(SC 핸들 = Damped Track 목표).
      ball 있음: MCH-ball_IK(ball→toe, 없으면 합성 toe) + toe 핸들 목표(toe 피벗 밑, toe 위치)
      ball 없음: MCH-toe_IK(toe→toe_end, 없으면 합성 toe_end) + toe_end 핸들 목표(toe 피벗 밑)
    foot 마디(mch_foot)는 리프 피벗을, 앞발 마디는 핸들 목표를 조준한다(pose 단계)."""
    ebs = ctx.arm.data.edit_bones
    lr = side.lower()
    leaf = foot["leaf"]
    short = leaf.split(":")[-1]
    seg = naming.mch(f"{short}_IK")
    eb = ctx.new_bone(seg, foot["aim_start"], foot["aim_end"], 0.0, mch_foot, "MCH")
    eb.align_roll(ebs[leaf].z_axis)
    a_m, b_m = ebs[seg].matrix, ebs[leaf].matrix
    if all(abs(a_m[r][c] - b_m[r][c]) < 1e-5 for r in range(3) for c in range(3)):
        drv = seg
    else:
        drv = naming.mch(f"{short}_IK_def")
        ctx.copy_rest(drv, leaf, seg, "MCH")
    handle = naming.mch(f"{'toe' if foot['has_ball'] else 'toe_end'}_{lr}_ikHandle")
    # 핸들 = 앞발 마디 끝 위치, 방향은 앞발 마디 레스트(Maya SC 핸들의 회전이 마디 비틀림을 정함)
    sd = (foot["aim_end"] - foot["aim_start"]).normalized()
    ctx.new_bone(handle, foot["aim_end"], foot["aim_end"] + sd * length, ebs[seg].roll,
                 foot["names"]["toe"], "MCH")
    sy = foot["synth"]
    if sy and sy["kind"] == "toe":
        ctx.log(tr("Leg 핵심 IK: 실제 toe 본이 없어 {p0} 합성 (ball {p1}축, 거리 {p2:.3f}, 기준: {p3})",
                   p0=f"{seg} tail", p1=sy["axis"], p2=sy["dist"] * 100.0, p3=tr(sy["src"])))
    elif not foot["has_ball"]:
        if sy:
            desc = tr("toe {p0}축, 거리 {p1:.3f}, 기준: {p2}", p0=sy["axis"], p1=sy["dist"] * 100.0,
                      p2=tr(sy["src"]))
        else:
            desc = tr("실제 {p0} 위치", p0=foot["end_child"])
        ctx.log(tr("Leg 핵심 IK: {p0} 합성 ({p1})", p0=f"{seg} tail", p1=desc))
    ctx.log(tr("빌드: Leg 핵심 IK 체인 ({p0})", p0=side))
    ctx.log(tr("빌드: Leg Forefoot Orient (aimConstraint 기반) ({p0})", p0=side))
    foot.update(seg=seg, seg_drv=drv, handle=handle, mch_foot=mch_foot)


def pose_core(ctx, d):
    """Pose 단계. Maya SC 핸들 = 핸들 회전(비틀림)을 따르고 핸들 위치를 조준.
    → Copy Rotation(핸들 본, 레스트가 마디와 같음) 다음 Damped Track(조준점).
    foot 마디: 회전 = 다리 IK 목표(리프 밑), 조준 = 리프 피벗 / 앞발 마디: 회전·조준 = 핸들(toe 피벗 밑)."""
    A = ctx.arm
    foot = d["foot"]
    for bone, rot_t, aim_t in ((foot["mch_foot"], d["target"], foot["names"]["ball"]),
                               (foot["seg"], foot["handle"], foot["handle"])):
        cr = ctx.add_constraint(bone, 'COPY_ROTATION', "RISO_SCRot")
        cr.target, cr.subtarget = A, rot_t
        con = ctx.add_constraint(bone, 'DAMPED_TRACK', "RISO_SC")
        con.target, con.subtarget = A, aim_t


# Maya판 foot IK CTRL 속성(순서·범위·기본값). None = 구분선
FOOT_ATTRS = (("Foot_Roll", None), ("Toe_Heel_Roll", (-60, 60)), ("Ball_Roll", (0, 60)), ("Bank_Roll", (-60, 60)),
              ("Foot_Swivel", None), ("Toe_Swivel", (-60, 60)), ("Ball_Swivel", (-60, 60)),
              ("Heel_Swivel", (-60, 60)), ("Set", None))


def pose_attrs(ctx, d):
    """Pose 단계. foot IK CTRL 속성 + 피벗 회전 드라이버(Maya판 condition·connectAttr → 단순 수식).
      Toe_Heel_Roll > 0 → toe.rx, 그 외 → heel.rx      Ball_Roll → 리프.rx
      Bank_Roll > 0 → L bankIn·R bankOut .rz, 그 외 → 반대쪽   Swivel → 각 swivel.ry
    좌우 거울 처리 없음(Maya판 동작). 값은 도(Maya와 같은 숫자), 본 회전은 라디안."""
    A = ctx.arm
    foot, ik = d["foot"], d["ik"]
    n = foot["names"]
    for name, rng in FOOT_ATTRS:
        if rng is None:
            ctx.add_separator(ik, name)
        else:
            ctx.add_prop(ik, name, 0.0, min=rng[0], max=rng[1], soft_min=rng[0], soft_max=rng[1])
    for k in n.values():
        A.pose.bones[k].rotation_mode = 'XYZ'
    path = f'pose.bones["{ik}"]'

    def drv(bone, axis, expr, attr):
        ctx.add_driver(bone, "rotation_euler", axis, expr, [("v", f'{path}["{attr}"]')])

    drv(n["toe"], 0, "radians(max(v, 0))", "Toe_Heel_Roll")
    drv(n["heel"], 0, "radians(min(v, 0))", "Toe_Heel_Roll")
    drv(n["ball"], 0, "radians(v)", "Ball_Roll")
    pos_b, neg_b = ("bankIn", "bankOut") if d["side"] == "L" else ("bankOut", "bankIn")
    drv(n[pos_b], 2, "radians(max(v, 0))", "Bank_Roll")
    drv(n[neg_b], 2, "radians(min(v, 0))", "Bank_Roll")
    drv(n["ball_swivel"], 1, "radians(v)", "Ball_Swivel")
    drv(n["toe_swivel"], 1, "radians(v)", "Toe_Swivel")
    drv(n["heel_swivel"], 1, "radians(v)", "Heel_Swivel")


# ── Auto Rotate (M4 F4) ───────────────────────────────────
TWIST_SIGN = 1.0      # Maya twist(도) → Blender Pole Angle 더하는 방향(시험으로 확정)


def build_autorotate(ctx, foot, follow_ik, side, length):
    """Edit 단계. Maya판 Leg_IK_{lr}_foot_autoRotate_loc — IK CTRL의 부모 공간(offset_01 = follow 본)에서
    리프 로케이터를 오프셋 유지로 따라가는 월드 축 로케이터. 위치는 리프(Maya판 실제 결과 — 바닥으로
    내리는 코드는 동작하지 않음). Blender판은 리프 밑의 같은 레스트 본(ref)을 Copy Transforms로 받는다."""
    lr = side.lower()
    pos = ctx.arm.data.edit_bones[foot["leaf"]].head.copy()
    ar = naming.mch(f"Leg_IK_{lr}_foot_autoRotate_loc")
    ref = naming.mch(f"Leg_IK_{lr}_foot_autoRotate_ref")
    up, front = Vector((0.0, 0.0, 1.0)), Vector((0.0, 1.0, 0.0))
    # 본 축 = 월드 축(X·Y·Z) — Maya 로케이터 축(월드)과 같은 기준
    ctx.new_bone_axes(ar, pos, front, up, length, follow_ik, "MCH")
    ctx.new_bone_axes(ref, pos, front, up, length, foot["names"]["ball"], "MCH")
    foot.update(ar=ar, ar_ref=ref)


def pose_autorotate(ctx, d):
    foot = d["foot"]
    c = ctx.add_constraint(foot["ar"], 'COPY_TRANSFORMS', "RISO_AutoRotate")
    c.target, c.subtarget = ctx.arm, foot["ar_ref"]


def twist_driver(ctx, d, base):
    """finalize 단계(Pole Angle을 고른 뒤). Maya판: twist = −(autoRotate.rotateY) × Auto_Rotate
    (Lock_knee 블렌드: Lock_knee 1이면 0 — Lock_knee는 M5). Maya rotateY(xyz 순서)는 Blender 축으로
    XZY 순서의 Z 성분. Pole Angle = 고른 값 + TWIST_SIGN × twist."""
    foot = d["foot"]
    a = ("a", {"bone": foot["ar"], "type": "ROT_Z", "space": "LOCAL_SPACE", "mode": "XZY"})
    u = ("u", f'pose.bones["{d["set"]}"]["Auto_Rotate"]')
    vs = [a, u]
    lk = ""
    if "Lock_knee" in ctx.arm.pose.bones[d["ik"]].keys():
        # Maya판 autoRot_LockKnee_BC: Lock_knee 1이면 twist 0 (G3)
        vs.append(("k", f'pose.bones["{d["ik"]}"]["Lock_knee"]'))
        lk = " * (1 - k)"
    w = f"({base:.9f} {'-' if TWIST_SIGN > 0 else '+'} a * u{lk})"
    # Pole Angle 속성은 ±180°로 잘리므로 한 바퀴 안으로 감는다(큰 발 회전에서도 twist가 끊기지 않게)
    expr = f"{w} - 6.283185307 * floor(({w} + 3.141592654) / 6.283185307)"
    ctx.add_driver(d["mch"][1], 'constraints["RISO_IK"].pole_angle', -1, expr, vs)


# ── 볼(리프) 컨트롤 FK/IK 블렌드 (M4 F5) ──────────────────
def build_leaf_follow(ctx, foot):
    """Edit 단계. Maya판 _build_leg_fkik_prtcon_and_scale의 ball_offset_local(ball 없으면 toe_offset_local)
    parentConstraint: foot_FK_CTRL(1−IKFK) · ball(toe)__CopyBone_IK(IKFK), maintainOffset.
    → 리프 컨트롤 위에 숨김 오프셋 본(레스트 = 컨트롤)을 끼우고 pose 단계에서 Armature 컨스트레인트로 블렌드.
    IK 쪽 대상은 앞발 마디 중 DEF 리프와 레스트가 같은 본(seg_drv) — 앞발 마디는 핸들(toe 피벗 밑)을 조준하므로
    Ball_Roll·Toe_Heel_Roll에서도 발가락이 바닥을 따라간다. 실제 toe 컨트롤은 지금처럼 볼 컨트롤의 자식."""
    ebs = ctx.arm.data.edit_bones
    ctrl = ctx.def_ctrl.get(foot["leaf"])
    if not ctrl or ctrl not in ebs:
        return
    fol = naming.mch(f"{ctrl}_follow")
    ctx.copy_rest(fol, ctrl, None, "MCH")
    ebs[ctrl].use_connect = False
    ebs[ctrl].parent = ebs[fol]
    foot.update(leaf_ctrl=ctrl, leaf_follow=fol)


def pose_leaf_follow(ctx, d, k):
    foot = d["foot"]
    if not foot.get("leaf_follow"):
        return
    A = ctx.arm
    c = ctx.add_constraint(foot["leaf_follow"], 'ARMATURE', "RISO_LeafFollow")
    for i, (tgt, expr) in enumerate(((d["fk"][2], "1 - k"), (foot["seg_drv"], "k"))):
        t = c.targets.new()
        t.target, t.subtarget = A, tgt
        ctx.add_driver(foot["leaf_follow"], f'constraints["RISO_LeafFollow"].targets[{i}].weight', -1, expr, [k])
