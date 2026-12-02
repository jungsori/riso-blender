# -*- coding: utf-8 -*-
"""picker/match.py — IK/FK 맞추기(피커 스크립트 버튼 "Match IK to FK" · "Match FK to IK", 2026-11-18).

Maya 스크립트 match_IK_to_FK · match_Fk_to_IK와 같은 일을 RISO 리그 구조로 한다(임시 컨스트레인트 대신 행렬).
  · Match FK to IK — FK 컨트롤(어깨 → 팔꿈치 → 손 순서)을 지금 IK 결과 뼈(MCH-*_IK_def)에 맞춘 뒤 FK로 전환.
  · Match IK to FK — 구간 IK 컨트롤·발 롤 값을 0으로 돌리고, IK 손·발 컨트롤을 지금 FK 손·발에, PV를 FK
    팔꿈치·무릎 바깥으로 옮긴 뒤 IK로 전환.
짝 찾기: 블렌드 뼈(*_CopyBone)의 COPY_TRANSFORMS 두 개 — 첫째가 FK 컨트롤(또는 그 자식 _roll), 둘째가 IK 결과
(_roll이면 그 부모 _def). 레스트에서 두 쪽이 겹치므로 "지금 행렬 × 레스트 차이"로 옮긴다.
키: 자동 키(Auto Keying)가 켜져 있을 때만, 바뀐 컨트롤과 IKFK에 지금 프레임으로."""
import math

import bpy
from mathutils import Matrix, Vector

from .core import naming
from ..common.i18n import tr

FOOT_ROLL_PROPS = ("Toe_Heel_Roll", "Ball_Roll", "Bank_Roll", "Toe_Swivel", "Ball_Swivel", "Heel_Swivel")


def _name(P, n):
    if not n:
        return None
    if n in P:
        return n
    s = naming.strip_namespace(n)
    return s if s in P else None


def _update():
    bpy.context.view_layer.update()


def _pair(rig, fk_ctrl):
    """FK 컨트롤과 짝인 (IK 결과 뼈, 블렌드 뼈) 이름 — 블렌드 뼈의 두 번째 COPY_TRANSFORMS. 없으면 (None, None)."""
    P = rig.pose.bones
    for pb in P:
        cons = [c for c in pb.constraints if c.type == 'COPY_TRANSFORMS' and c.target == rig and c.subtarget]
        if len(cons) < 2:
            continue
        first = cons[0].subtarget
        fp = P.get(first)
        if first != fk_ctrl and not (fp is not None and fp.parent is not None and fp.parent.name == fk_ctrl):
            continue
        ik = cons[1].subtarget
        ib = P.get(ik)
        if ib is not None and ik.endswith("_roll") and ib.parent is not None:
            ik = ib.parent.name                      # 비틀림(roll) 전 뼈 — FK 컨트롤과 같은 레스트
        return ik, pb.name
    return None, None


def _keep_locked(pb, loc, rot, sca):
    """잠긴 채널은 지금 값 그대로(팔꿈치·무릎 경첩 축 등)."""
    for i in range(3):
        if pb.lock_location[i]:
            loc[i] = pb.location[i]
        if pb.lock_scale[i]:
            sca[i] = pb.scale[i]
        if pb.rotation_mode not in ('QUATERNION', 'AXIS_ANGLE') and pb.lock_rotation[i]:
            rot[i] = pb.rotation_euler[i]
    return loc, rot, sca


def set_pose(rig, pb, M, keep_loc=False):
    """포즈 본을 아마추어 공간 행렬 M에 맞춘다(부모·Follow 공간 반영, 오일러는 지금 값과 이어지게).
    keep_loc=True면 위치는 건드리지 않고 회전·스케일만(FK 컨트롤 — Maya 스크립트의 st=xyz와 같은 뜻)."""
    basis = rig.convert_space(pose_bone=pb, matrix=M, from_space='POSE', to_space='LOCAL')
    loc, q, sca = basis.decompose()
    loc, sca = Vector(loc), Vector(sca)
    if keep_loc:
        loc = pb.location.copy()
    mode = pb.rotation_mode
    if mode == 'QUATERNION':
        if q.dot(pb.rotation_quaternion) < 0:
            q.negate()
        for i in range(3):
            if pb.lock_location[i]:
                loc[i] = pb.location[i]
            if pb.lock_scale[i]:
                sca[i] = pb.scale[i]
        pb.rotation_quaternion = q
    elif mode == 'AXIS_ANGLE':
        axis, ang = q.to_axis_angle()
        pb.rotation_axis_angle = (ang, axis.x, axis.y, axis.z)
    else:
        e = q.to_euler(mode, pb.rotation_euler)
        loc, e, sca = _keep_locked(pb, loc, e, sca)
        pb.rotation_euler = e
    pb.location = loc
    pb.scale = sca


def _reset(pb):
    pb.location = (0.0, 0.0, 0.0)
    pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
    pb.rotation_euler = (0.0, 0.0, 0.0)
    pb.rotation_axis_angle = (0.0, 0.0, 1.0, 0.0)
    pb.scale = (1.0, 1.0, 1.0)


def _rest(rig, n):
    return rig.data.bones[n].matrix_local.copy()


def _key(pb, props=(), transforms=True):
    """자동 키가 켜져 있을 때만 지금 프레임에 키. transforms=False면 속성(props)만(Set 컨트롤의 IKFK)."""
    ts = bpy.context.scene.tool_settings
    if not ts.use_keyframe_insert_auto:
        return
    rot = {"QUATERNION": "rotation_quaternion", "AXIS_ANGLE": "rotation_axis_angle"}.get(pb.rotation_mode,
                                                                                           "rotation_euler")
    for path in (("location", rot, "scale") if transforms else ()):
        try:
            pb.keyframe_insert(path)
        except (RuntimeError, TypeError):
            pass
    for p in props:
        try:
            pb.keyframe_insert('["%s"]' % p)
        except (RuntimeError, TypeError):
            pass


def _set_switch(rig, switch, value):
    """IKFK 값(1 = IK, 0 = FK). → (포즈 본, 속성 이름) 또는 (None, None)"""
    ctrl, _, prop = (switch or "").partition(".")
    ctrl = _name(rig.pose.bones, ctrl)
    if ctrl is None or prop not in rig.pose.bones[ctrl].keys():
        return None, None
    pb = rig.pose.bones[ctrl]
    pb[prop] = type(pb[prop])(value)
    return pb, prop


def run(rig, limb, mode):
    """limb: {"fk": [3], "ik": [끝 IK], "pv": [PV], "switch": "Set.IKFK"}, mode: "fk_to_ik" | "ik_to_fk".
    → (오류 문자열 또는 None, 로그 문구)"""
    P = rig.pose.bones
    fk = [_name(P, n) for n in (limb.get("fk") or [])]
    if len(fk) < 3 or None in fk[:3]:
        return tr("FK 컨트롤을 찾지 못했습니다: {p0}", p0=", ".join(limb.get("fk") or [])), ""
    fk = fk[:3]
    pairs = [_pair(rig, n) for n in fk]
    ik_res = [p[0] for p in pairs]
    if None in ik_res:
        return tr("IK 결과 뼈를 찾지 못했습니다 — RISO 빌드 리그인지 확인해 주십시오 ({p0})",
                  p0=fk[ik_res.index(None)]), ""
    if mode not in ("fk_to_ik", "ik_to_fk"):
        return "unknown mode %r" % mode, ""
    P = rig.pose.bones
    blend = [p[1] for p in pairs]
    _update()
    before = [P[n].matrix.copy() for n in blend]     # 맞추기 전 실제 변형(블렌드 뼈) — 맞춘 뒤와 비교
    err, msg = (_fk_to_ik if mode == "fk_to_ik" else _ik_to_fk)(rig, limb, fk, ik_res)
    if err is None:
        _update()
        d = max((a.translation - P[n].matrix.translation).length for a, n in zip(before, blend))
        msg += tr(" — 변형 위치 차이 {p0}", p0="%.4f" % d)
    return err, msg


def _target(rig, fk_ctrl, ik_bone):
    """FK 컨트롤이 있어야 할 행렬 — 지금 IK 결과 × (레스트에서 IK 결과 → FK 컨트롤 차이)."""
    P = rig.pose.bones
    return P[ik_bone].matrix @ _rest(rig, ik_bone).inverted() @ _rest(rig, fk_ctrl)


def _aim_hinge(rig, mid, end_now, end_goal):
    """경첩(회전 X만 열린) 중간 뼈를 자기 X축으로 돌려 끝 관절이 목표 쪽을 보게 한다."""
    pb = rig.pose.bones[mid]
    if pb.rotation_mode in ('QUATERNION', 'AXIS_ANGLE') or not (pb.lock_rotation[1] and pb.lock_rotation[2]):
        return
    M = pb.matrix
    axis = M.col[0].to_3d().normalized()
    k = M.translation
    v, w = end_now - k, end_goal - k
    v -= axis * v.dot(axis)
    w -= axis * w.dot(axis)
    if v.length < 1e-9 or w.length < 1e-9:
        return
    ang = math.atan2(axis.dot(v.cross(w)), v.dot(w))
    e = pb.rotation_euler.copy()
    e[0] += ang
    pb.rotation_euler = e


def _swing(rig, top, end_now, end_goal):
    """위 뼈를 머리 기준으로 돌려 끝 관절을 목표 위치로(최소 회전)."""
    pb = rig.pose.bones[top]
    h = pb.head.copy()
    a, b = end_now - h, end_goal - h
    if a.length < 1e-9 or b.length < 1e-9:
        return
    q = a.rotation_difference(b)
    M = Matrix.Translation(h) @ q.to_matrix().to_4x4() @ Matrix.Translation(-h) @ pb.matrix
    set_pose(rig, pb, M, keep_loc=True)


def _fk_to_ik(rig, limb, fk, ik_res):
    """FK는 회전(늘어났으면 스케일 Y)만 — 위치값은 0. 무릎·팔꿈치는 경첩이라 IK 무릎의 굽힘 축과 조금 다를 수
    있어, 경첩을 IK 발목 쪽으로 겨누고 위 뼈를 살짝 돌려 발목(손목)을 IK 자리에 정확히 놓은 뒤 끝을 맞춘다."""
    P = rig.pose.bones
    top, mid, end = fk
    for n in fk:                                     # FK 컨트롤에는 위치값을 남기지 않는다
        if not any(P[n].lock_location):
            P[n].location = (0.0, 0.0, 0.0)
    _update()
    set_pose(rig, P[top], _target(rig, top, ik_res[0]), keep_loc=True)
    _update()
    set_pose(rig, P[mid], _target(rig, mid, ik_res[1]), keep_loc=True)
    _update()
    goal = _target(rig, end, ik_res[2]).translation   # 발목·손목이 있어야 할 곳
    for _ in range(4):                               # 경첩 겨누기 → 위 뼈 돌리기(몇 번이면 수렴)
        _aim_hinge(rig, mid, P[end].head.copy(), goal)
        _update()
        _swing(rig, top, P[end].head.copy(), goal)
        _update()
    set_pose(rig, P[end], _target(rig, end, ik_res[2]), keep_loc=True)
    _update()
    spb, prop = _set_switch(rig, limb.get("switch"), 0)
    _update()
    for c in fk:
        _key(P[c])
    if spb is not None:
        _key(spb, (prop,), transforms=False)
    return None, tr("Match FK to IK: FK 컨트롤 {p0}개를 IK 자세에 맞추고 FK로 전환했습니다", p0=len(fk))


def _ik_to_fk(rig, limb, fk, ik_res):
    P = rig.pose.bones
    end = _name(P, (limb.get("ik") or [None])[0])
    pv = _name(P, (limb.get("pv") or [None])[0])
    if end is None:
        return tr("IK 컨트롤을 찾지 못했습니다: {p0}", p0=", ".join(limb.get("ik") or [])), ""
    reset = []
    for c in fk[:2]:                                 # 구간 IK 컨트롤(upperarm·lowerarm·thigh·calf _IK_CTRL)
        seg = _name(P, c.replace("_FK_CTRL", "_IK_CTRL"))
        if seg and seg != end:
            _reset(P[seg])
            reset.append(seg)
    roll = [p for p in FOOT_ROLL_PROPS if p in P[end].keys()]
    for p in roll:                                   # 발 롤·스위블 — 0이어야 IK 발과 FK 발이 겹친다
        P[end][p] = type(P[end][p])(0)
    _update()
    # IK 끝 컨트롤: FK 끝(손·발)과 같은 곳에. 레스트에서 IK 결과 = FK 컨트롤이므로 그 관계를 그대로.
    M = P[fk[2]].matrix @ _rest(rig, fk[2]).inverted() @ _rest(rig, end)
    set_pose(rig, P[end], M)
    _update()
    if pv is not None:
        a, b, c = (P[n].head.copy() for n in fk)
        ac = c - a
        t = (b - a).dot(ac) / ac.length_squared if ac.length_squared > 1e-12 else 0.0
        proj = a + ac * t
        d = b - proj
        if d.length < 1e-4 * max((b - a).length, 1e-6):          # 거의 펴졌으면 지금 PV 쪽을 그대로
            d = P[pv].head - proj
        pos = b + d.normalized() * (b - a).length     # 팔꿈치·무릎에서 위팔·허벅지 길이만큼 바깥
        M = P[pv].matrix.copy()
        M.translation = pos
        set_pose(rig, P[pv], M)
        _update()
    spb, prop = _set_switch(rig, limb.get("switch"), 1)
    _update()
    for n in [end] + ([pv] if pv else []) + reset:
        _key(P[n], tuple(roll) if n == end else ())
    if spb is not None:
        _key(spb, (prop,), transforms=False)
    return None, tr("Match IK to FK: IK 컨트롤을 FK 자세에 맞추고 IK로 전환했습니다")
