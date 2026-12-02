# -*- coding: utf-8 -*-
"""retarget/run.py — Mixamo FBX → RISO Body Rig 컨트롤(Maya판 core/retarget.py run()의 Blender판).

Maya판과 같은 수식, 장면 다루는 방식만 Blender식:
  · 자세 맞춤: 소스 휴식 자세를 행렬로만 복사해 계산(장면의 소스는 그대로) — 오프셋 O = S_맞춤⁻¹ · C_바인드
    (Maya판: 소스 뼈를 실제로 돌린 뒤 orientConstraint(maintainOffset) — 애니메이션이 다시 이어지면 같은 결과)
  · 연결: 소스 뼈(또는 보간 도우미)의 자식 빈 오브젝트(월드 = 소스 · O) → 컨트롤 Copy Rotation,
          엉덩이 이동은 월드 오프셋 Copy Location(Maya pointConstraint처럼 오프셋이 회전하지 않음)
  · 굽기: 시각 키(bake_action) — 프레임마다 한 번 평가
대상은 스킨 뼈대의 컨트롤 리그(*_RIG). 타깃 뼈 위치·방향은 스킨 뼈대 레스트, 컨트롤 바인드는 리그의 현재(기본값) 자세.
"""
import math
import re
import time
import traceback

import bpy
from mathutils import Matrix, Quaternion, Vector

from ...common.i18n import tr
from . import backup as _backup
from . import naming as nm
from .fbxinfo import fbx_frame_rate
from .logic import cog_bone_rule, fps_from_key_spacing, tracking_error
from .mathutil import (IK_REACH, LOCK_BLEND, LOCK_MIN_FRAMES, LOCK_SPEED, STRETCH_MAX, bend_dir, foot_lock_plan,
                       ground_offset, ik_targets, m4_inv, m4_mul, m4_point, polyline_point, reachable_lock,
                       shortest_arc, twist_about, unwind_turns)

PREFIX = "RISO_RT_"
GRP_NAME = "RISO_RT_SRC_GRP"
REST_WARN_DEG = 10.0
GROUND_WARN = 0.3
LIMB_ATTRS = ("Foot_Roll", "Toe_Heel_Roll", "Ball_Roll", "Bank_Roll", "Foot_Swivel", "Toe_Swivel", "Ball_Swivel",
              "Heel_Swivel", "Stretch", "IK_Softness", "Lock_knee", "Lock_elbow", "Length_offset_upper",
              "Length_offset_lower", "Volume_offset_upper", "Volume_offset_lower", "Auto_Rotate")
REST_PAIRS = ((("LeftArm", "LeftForeArm"), ("upperArm_l", "foreArm_l")),
              (("RightArm", "RightForeArm"), ("upperArm_r", "foreArm_r")),
              (("LeftForeArm", "LeftHand"), ("foreArm_l", "hand_l")),
              (("RightForeArm", "RightHand"), ("foreArm_r", "hand_r")),
              (("LeftUpLeg", "LeftLeg"), ("thigh_l", "calf_l")),
              (("RightUpLeg", "RightLeg"), ("thigh_r", "calf_r")))
_NECK_RE = re.compile(r"(?i)^neck(_\d+)?$")
_FINGERS = ("Thumb", "Index", "Middle", "Ring", "Pinky")
_LABEL_SUB_RE = re.compile(r"^(.*?)\((\d+)/\d+\)$")
_SPINE_IDX = {"Spine": 0, "Spine1": 1, "Spine2": 2}


class RetargetAbort(Exception):
    """사용자에게 알릴 이유로 멈춤(오류 로그 한 줄)."""


# ── 행렬 도우미(mathutil은 3×3 목록 · 열벡터 회전 R·v — Blender Matrix와 같은 관례) ─────
def _r3(m):
    return [[m[i][j] for j in range(3)] for i in range(3)]


def _m3(r):
    return Matrix(r)


def _angle(a, b):
    a, b = Vector(a), Vector(b)
    if a.length < 1e-9 or b.length < 1e-9:
        return 0.0
    return math.degrees(a.angle(b))


def _rot_angle(m3):
    return math.degrees(m3.to_quaternion().angle)


class _Job:
    def __init__(self):
        self.new_objects = []          # 가져온 오브젝트(소스)
        self.temp = []                 # 빈 오브젝트(구동·보간·그룹)
        self.cons = []                 # (포즈 본, 컨스트레인트 이름)
        self.snapshot = {}             # (본, 속성, 인덱스) → 값
        self.unlocked = []             # (본, 축, 잠금, 드라이버 식) — 잠긴 회전 축 풀기
        self.unlocked_loc = []         # (본, 축) — 몸통에 받기(Pelvis)로 푼 이동 축(실패 때 다시 잠금)
        self.grp = None
        self.coll = None               # 임시 컬렉션(장면 바로 아래) — 소스·빈 오브젝트를 여기 둠
        self.src_arm = None
        self.baked = set()             # 이번 실행이 키를 넣는(지운) 컨트롤 — 취소 때 정리
        self.nla_mute = []             # (NLA 트랙, 원래 mute) — 굽는 동안 아래 스트립이 섞이지 않게 잠시 끔
        self.prev_action = None        # 모션마다 새 액션: (원래 액션, 슬롯) — 실패 때 되돌림
        self.nla_track = None          # 모션마다 새 액션: 원래 액션을 내린 NLA 트랙
        self.new_action = None         # 모션마다 새 액션: 이번에 만든 액션


def _rigid(m):
    """행렬의 위치·회전만(크기 제외)."""
    loc, rot, _sc = m.decompose()
    return Matrix.Translation(loc) @ rot.to_matrix().to_4x4()


# ── 타깃(리그) ──────────────────────────────────────────────────────────
class Target:
    """스킨 뼈대(뼈 이름·레스트) + 컨트롤 리그(컨트롤)."""
    def __init__(self, skel):
        from ...common.link import rig_of
        self.skel = skel
        self.rig = rig_of(skel)
        if self.rig is None or self.rig is skel:
            raise RetargetAbort(tr("리타겟: 빌드된 컨트롤 리그가 없습니다. Body Rig에서 리그를 먼저 빌드해 주십시오."))
        self.B = skel.data.bones
        self.P = self.rig.pose.bones
        # tier1(root/Master) 컨트롤이 레스트에서 옮겨지거나 돌아간 만큼(위치·회전만, 크기 제외).
        # 소스는 tier1의 지금 자리(T1)에 놓이므로, 스킨 뼈대 레스트에서 읽는 기준값도 같은 만큼 옮겨 쓴다.
        self.D = Matrix.Identity(4)

    def bone(self, n):
        return n in self.B

    def ctrl(self, n):
        return n in self.P

    def pos(self, n):
        return self.D @ (self.skel.matrix_world @ self.B[n].head_local)

    def parent(self, n):
        p = self.B[n].parent
        return p.name if p else None

    def rest_matrix(self, n):
        """뼈의 레스트 월드 행렬(tier1이 옮겨진 만큼 함께)."""
        return self.D @ self.skel.matrix_world @ self.B[n].matrix_local

    def rest_rot(self, n):
        return self.rest_matrix(n).to_3x3().normalized()

    def ctrl_world(self, n):
        return self.rig.matrix_world @ self.P[n].matrix


def _tier(T):
    t1, t2 = nm.tier_ctrls(T.ctrl)
    if not t2:
        raise RetargetAbort(tr("리타겟: COG 컨트롤을 찾지 못했습니다(COG_CTRL / Pelvis_CTRL / Master 아래 root_CTRL). "
                               "RISO Rig로 빌드한 리그인지 확인해 주십시오."))
    hips = nm.target_hips(T.bone)
    if not hips:
        raise RetargetAbort(tr("리타겟: Pelvis(Hips) 뼈가 없습니다. RISO Rig ①~③으로 정리한 리그인지 확인해 주십시오."))
    return t1, t2, hips


def _neck_chain(T):
    if not T.bone("head"):
        return []
    chain, p = [], T.parent("head")
    while p and _NECK_RE.match(p):
        chain.insert(0, p)
        p = T.parent(p)
    return chain


def _spine_chain(T):
    out = []
    for b in T.B:
        m = re.match(r"(?i)^spine_(\d+)$", b.name)
        if m:
            out.append((int(m.group(1)), b.name))
    return [n for _i, n in sorted(out)]


def _tnode(T, n):
    return nm.resolve_bone(T.bone, "", n)


def _tchild(T, bone, preferred):
    if not bone:
        return None
    pref = nm.resolve_bone(T.bone, "", preferred)
    if pref:
        return pref
    kids = [c.name for c in T.B[bone].children]
    return kids[0] if len(kids) == 1 else None


def _target_cog_bone(T, t_hips, spines):
    sp = T.parent(spines[0]) if spines else None
    th = _tnode(T, "thigh_l") or _tnode(T, "thigh_r")
    tp = T.parent(th) if th else None
    return cog_bone_rule(sp, tp, t_hips)


def _bone_for_label(T, label, t_hips, neck_chain, spines):
    m = _LABEL_SUB_RE.match(label)
    base, i = (m.group(1), int(m.group(2)) - 1) if m else (label, None)
    if base == "Hips":
        return t_hips
    if base == "Neck" and neck_chain:
        return neck_chain[i if i is not None else 0]
    if base == "Spine" and i is not None and i < len(spines):
        return spines[i]
    if base in _SPINE_IDX and len(spines) == 3:
        return spines[_SPINE_IDX[base]]
    return nm.resolve_bone(T.bone, "", nm.target_bone_for(base)) or ""


# ── 채널(잠금 · 구동) ───────────────────────────────────────────────────
def _driven(rig, bone, prop, idx):
    ad = rig.animation_data
    if not ad:
        return None
    path = f'pose.bones["{bone}"].{prop}'
    return next((fc for fc in ad.drivers if fc.data_path == path and fc.array_index == idx), None)


def _rot_prop(pb):
    return {"QUATERNION": "rotation_quaternion", "AXIS_ANGLE": "rotation_axis_angle"}.get(pb.rotation_mode,
                                                                                        "rotation_euler")


def _free_rot(T, ctrl, job, unlock, log):
    """옮길 회전 축(0·1·2). 잠기고 상수 드라이버로 고정된 축은 unlock이면 풀고 기록(매핑 확인·실패 때 되돌림)."""
    pb = T.P[ctrl]
    if pb.rotation_mode != 'XYZ' and _rot_prop(pb) != "rotation_euler":
        return [0, 1, 2]
    free, opened, locked = [], [], []
    for i in range(3):
        fc = _driven(T.rig, ctrl, "rotation_euler", i)
        if fc is not None and fc.driver.variables:            # 다른 본이 구동 — 옮기지 않음
            locked.append("XYZ"[i])
            continue
        if pb.lock_rotation[i] or fc is not None:
            if unlock and job is not None:
                job.unlocked.append((ctrl, i, bool(pb.lock_rotation[i]), fc.driver.expression if fc else None))
                if fc is not None:
                    T.rig.driver_remove(f'pose.bones["{ctrl}"].rotation_euler', i)
                pb.lock_rotation[i] = False
                opened.append("XYZ"[i])
                free.append(i)
            else:
                locked.append("XYZ"[i])
            continue
        free.append(i)
    if opened:
        log(tr("리타겟 {p0}: 회전 {p1} 잠금 해제", p0=ctrl, p1="".join(opened)), "진단")
    if locked:
        log(tr("리타겟 {p0}: 회전 {p1} 잠김 — 그 축은 옮기지 않습니다", p0=ctrl, p1="".join(locked)), "진단")
    return free


def _free_loc(T, ctrl, job=None, unlock=False):
    """옮길 이동 축. unlock이면 잠긴 축(드라이버 없는)을 풀고 기록 — Pelvis 컨트롤이 골반 이동을 받을 때."""
    pb = T.P[ctrl]
    out = []
    for i in range(3):
        if _driven(T.rig, ctrl, "location", i) is not None:
            continue
        if pb.lock_location[i]:
            if not (unlock and job is not None):
                continue
            pb.lock_location[i] = False
            job.unlocked_loc.append((ctrl, i))
        out.append(i)
    return out


def _relock(T, job):
    for ctrl, i in reversed(job.unlocked_loc):
        pb = T.P.get(ctrl)
        if pb is not None:
            pb.lock_location[i] = True
    job.unlocked_loc = []
    for ctrl, i, lk, expr in reversed(job.unlocked):
        pb = T.P.get(ctrl)
        if pb is None:
            continue
        pb.lock_rotation[i] = lk
        if expr is not None:
            fc = T.rig.driver_add(f'pose.bones["{ctrl}"].rotation_euler', i)
            fc.driver.type = 'SCRIPTED'
            fc.driver.expression = expr
    job.unlocked = []


def _build_pairs(T, src, t2, neck_chain, log, job, unlock):
    """[(표시 이름, 소스 스펙, 컨트롤, 회전 축, 이동 축)] — Maya판 _build_pairs와 같은 규칙."""
    pairs, skipped = [], []
    spines = _spine_chain(T)
    specs = nm.spine_specs(len(spines)) if spines else []
    need = set(x for sp in specs for x in ((sp,) if isinstance(sp, str) else sp[:2]))
    use_chain = bool(spines) and need.issubset(src)
    if use_chain:
        n = len(spines)
        for i, (sb, spec) in enumerate(zip(spines, specs), 1):
            ctrl = next((c for c in nm.ctrl_candidates(sb) if T.ctrl(c)), None)
            if ctrl is None:
                skipped.append(tr("Spine: 컨트롤 없음({p0}_FK_CTRL)", p0=sb))
                continue
            rot = _free_rot(T, ctrl, job, unlock, log)
            if rot:
                lab = spec if (n == 3 and isinstance(spec, str)) else "Spine({}/{})".format(i, n)
                pairs.append((lab, spec, ctrl, rot, []))
    elif not spines:
        skipped.append(tr("Spine: 대상 스파인 뼈 없음(spine_01 …)"))
    for k in sorted(src):
        bone = nm.target_bone_for(k)
        if bone is None:
            continue
        if k in ("Spine", "Spine1", "Spine2") and (use_chain or not spines):
            continue
        if k == "Neck":
            n = len(neck_chain)
            if not n:
                skipped.append(tr("{p0}: 대상 목 뼈 없음(head 위의 neck / neck_01 …)", p0=k))
                continue
            for i, nb in enumerate(neck_chain, 1):
                ctrl = next((c for c in nm.ctrl_candidates(nb) if T.ctrl(c)), None)
                if ctrl is None:
                    skipped.append(tr("{p0}: 컨트롤 없음({p1}_CTRL)", p0=k, p1=nb))
                    continue
                spec = k if (i == n or "Spine2" not in src) else ("Spine2", k, float(i) / n)
                rot = _free_rot(T, ctrl, job, unlock, log)
                if rot:
                    pairs.append((k if n == 1 else "{}({}/{})".format(k, i, n), spec, ctrl, rot, []))
            continue
        if bone == "Hips":
            ctrl = t2
        else:
            found = nm.resolve_bone(T.bone, "", bone)
            if not found:
                skipped.append(tr("{p0}: 대상 뼈 {p1} 없음", p0=k, p1=bone))
                continue
            bone = found
            ctrl = next((c for c in nm.ctrl_candidates(bone) if T.ctrl(c)), None)
            if ctrl is None:
                skipped.append(tr("{p0}: 컨트롤 없음({p1}_FK_CTRL / {p1}_CTRL)", p0=k, p1=bone))
                continue
        rot = _free_rot(T, ctrl, job, unlock, log)
        trn = _free_loc(T, ctrl, job, unlock=True) if bone == "Hips" else []
        if not rot and not trn:
            skipped.append(tr("{p0}: {p1} 채널이 모두 잠김", p0=k, p1=ctrl))
            continue
        pairs.append((k, k, ctrl, rot, trn))
    for s in skipped:
        log(tr("리타겟 건너뜀 — {p0}", p0=s), "경고")
    return pairs


# ── 소스(FBX) ───────────────────────────────────────────────────────────
def _action_of(ob):
    ad = ob.animation_data
    return ad.action if ad else None


def _fcurves(ob):
    act = _action_of(ob)
    if act is None:
        return []
    try:
        from bpy_extras import anim_utils
        cb = anim_utils.action_get_channelbag_for_slot(act, ob.animation_data.action_slot)
        return list(cb.fcurves) if cb else []
    except Exception:  # noqa: BLE001
        return list(getattr(act, "fcurves", []))


TMP_COLL = "RISO_Retarget_TMP"


def _tmp_collection(context, job):
    """임시 오브젝트용 컬렉션 — 리그 컬렉션이 레퍼런스(오버라이드)면 오브젝트를 넣을 수 없어 장면 바로 아래에 따로."""
    if job.coll is None:
        job.coll = bpy.data.collections.new(TMP_COLL)
        context.scene.collection.children.link(job.coll)
    return job.coll


def _layer_coll(lc, coll):
    if lc.collection == coll:
        return lc
    for ch in lc.children:
        hit = _layer_coll(ch, coll)
        if hit is not None:
            return hit
    return None


def _import_source(context, job, fbx, log):
    """Maya판 _import_source — FBX FPS를 가져오기 전에 읽어 장면을 먼저 맞춘다. 키는 0프레임부터(Maya판과 같게)."""
    scene = context.scene
    fps_file = fbx_frame_rate(fbx)
    if fps_file:
        if abs(scene.render.fps / scene.render.fps_base - fps_file) > 1e-3:
            scene.render.fps, scene.render.fps_base = (round(fps_file), round(fps_file) / fps_file)
    before = set(bpy.data.objects)
    vl = context.view_layer
    prev = vl.active_layer_collection
    lc = _layer_coll(vl.layer_collection, _tmp_collection(context, job))
    try:
        if lc is not None:
            vl.active_layer_collection = lc          # FBX를 임시 컬렉션으로(활성 컬렉션이 레퍼런스여도)
        bpy.ops.import_scene.fbx(filepath=fbx, anim_offset=0.0, use_anim=True)
    except RuntimeError as e:
        raise RetargetAbort(tr("리타겟: FBX를 가져오지 못했습니다 — {p0}", p0=e))
    finally:
        try:
            vl.active_layer_collection = prev
        except (ReferenceError, TypeError):
            pass
    job.new_objects = [o for o in bpy.data.objects if o not in before]
    arms = [o for o in job.new_objects if o.type == 'ARMATURE']
    if not arms:
        raise RetargetAbort(tr("리타겟: FBX에 조인트가 없습니다."))
    arm = max(arms, key=lambda a: len(a.data.bones))
    src = {}
    for b in arm.data.bones:
        k = nm.mixamo_key(b.name)
        src.setdefault(k, b.name)
    if "Hips" not in src:
        raise RetargetAbort(tr("리타겟: FBX에서 Mixamo Hips를 찾지 못했습니다. Mixamo에서 받은 FBX인지 확인해 주십시오."))
    for o in job.new_objects:
        if o.type == 'MESH':
            o.hide_set(True)
    job.src_arm = arm
    return arm, src, fps_file


def _source_range(arm):
    times = [k.co.x for fc in _fcurves(arm) for k in fc.keyframe_points]
    if not times:
        raise RetargetAbort(tr("리타겟: FBX에 애니메이션 키가 없습니다."))
    return int(math.floor(min(times))), int(math.ceil(max(times))), times


# ── 소스 휴식 자세(행렬로만) — 자세 맞춤용 가상 계층 ─────────────────────
class SrcRest:
    """소스 뼈의 휴식 자세 월드 행렬(그룹 배치 포함)을 들고, 자세 맞춤·골반 이동을 행렬로만 적용한다."""
    def __init__(self, arm, src, G):
        self.arm, self.src = arm, src
        W = G @ arm.matrix_basis
        self.M = {k: W @ arm.data.bones[n].matrix_local for k, n in src.items()}
        self.raw = {k: m.copy() for k, m in self.M.items()}
        kid = {}
        for k, n in src.items():
            p = arm.data.bones[n].parent
            if p is not None:
                pk = nm.mixamo_key(p.name)
                kid.setdefault(pk, []).append(k)
        self.kids = kid

    def pos(self, k):
        return self.M[k].translation.copy()

    def subtree(self, k):
        out, st = [], [k]
        while st:
            x = st.pop()
            out.append(x)
            st.extend(self.kids.get(x, []))
        return out

    def rotate(self, k, R3):
        p = self.pos(k)
        T = Matrix.Translation(p) @ R3.to_4x4() @ Matrix.Translation(-p)
        for x in self.subtree(k):
            self.M[x] = T @ self.M[x]

    def translate(self, k, d):
        T = Matrix.Translation(d)
        for x in self.subtree(k):
            self.M[x] = T @ self.M[x]


def _match_plan(T, S, t_hips, neck_chain, log):
    """Maya판 _match_plan — [(소스 키, 소스 자식 키, 타깃 점·이름, 타깃 자식, 보조)] 몸통 → 끝 순서."""
    src = S.src
    plan = []
    tpt = lambda x: (x, T.pos(x)) if isinstance(x, str) else x    # noqa: E731 — (이름, 점)

    def add(sk, sck, tb, tc, sec=None):
        if sk in src and sck in src and tb and tc:
            if sec and not (sec[0] in src and sec[1] in src and sec[2] and sec[3]):
                sec = None
            plan.append((sk, sck, tpt(tb), tpt(tc), (sec[0], sec[1], tpt(sec[2]), tpt(sec[3])) if sec else None))

    N = lambda n: _tnode(T, n)  # noqa: E731
    spines = _spine_chain(T)
    neck0 = neck_chain[0] if neck_chain else None
    legs = ("LeftUpLeg", "RightUpLeg", N("thigh_l"), N("thigh_r"))
    if "Neck" in src and neck0:
        add("Hips", "Neck", t_hips, neck0, legs)
    elif spines:
        add("Hips", "Spine", t_hips, spines[0], legs)
    if len(spines) == 3:
        add("Spine", "Spine1", spines[0], spines[1])
        add("Spine1", "Spine2", spines[1], spines[2])
        add("Spine2", "Neck", spines[2], neck0)
    elif spines and neck0 and all(k in src for k in ("Spine", "Spine1", "Spine2", "Neck")):
        sk = ("Spine", "Spine1", "Spine2", "Neck")
        sp = [S.pos(k) for k in sk]
        sl = [(sp[i + 1] - sp[i]).length for i in range(3)]
        tot = sum(sl) or 1.0
        fr = [0.0, sl[0] / tot, (sl[0] + sl[1]) / tot, 1.0]
        tp = [list(T.pos(x)) for x in spines + [neck0]]
        for j in range(3):
            add(sk[j], sk[j + 1], ("spine({}/3)".format(j + 1), Vector(polyline_point(tp, fr[j]))),
                ("", Vector(polyline_point(tp, fr[j + 1]))))
    else:
        log(tr("리타겟 자세 맞춤: 스파인을 찾지 못해 건너뜁니다"), "경고")
    add("Neck", "Head", neck0, N("head"))
    add("Head", "HeadTop_End", N("head"), N("head_end"))
    for Sd, s in (("Left", "_l"), ("Right", "_r")):
        add(Sd + "Shoulder", Sd + "Arm", N("clavicle" + s), N("upperArm" + s))
        add(Sd + "Arm", Sd + "ForeArm", N("upperArm" + s), N("foreArm" + s))
        add(Sd + "ForeArm", Sd + "Hand", N("foreArm" + s), N("hand" + s))
        add(Sd + "Hand", Sd + "HandMiddle1", N("hand" + s), N("middle" + s + "_01"),
            (Sd + "HandIndex1", Sd + "HandPinky1", N("index" + s + "_01"), N("pinky" + s + "_01")))
        for f in _FINGERS:
            fl = f.lower()
            for i in (1, 2, 3):
                tb = N("{}{}_{:02d}".format(fl, s, i))
                tc = N("{}{}_{:02d}".format(fl, s, i + 1)) if i < 3 else _tchild(T, tb, fl + s + "_end")
                add(Sd + "Hand" + f + str(i), Sd + "Hand" + f + str(i + 1), tb, tc)
        add(Sd + "UpLeg", Sd + "Leg", N("thigh" + s), N("calf" + s))
        add(Sd + "Leg", Sd + "Foot", N("calf" + s), N("foot" + s))
        add(Sd + "Foot", Sd + "ToeBase", N("foot" + s), N("toe" + s))
        add(Sd + "ToeBase", Sd + "Toe_End", N("toe" + s), _tchild(T, N("toe" + s), "toe" + s + "_end"))
    return plan


def _match_pose(S, plan, log):
    """Maya판 _match_pose — 소스 뼈를 몸통부터 돌려 타깃 바인드 방향에 맞춘다(행렬로만)."""
    worst, wname, moved = 0.0, "-", 0
    for sk, sck, tb, tc, sec in plan:
        tdir = tc[1] - tb[1]
        rot = shortest_arc(list(S.pos(sck) - S.pos(sk)), list(tdir))
        if sec:
            sv = Matrix(rot) @ (S.pos(sec[0]) - S.pos(sec[1]))
            tv = sec[2][1] - sec[3][1]
            rot = [list(r) for r in (Matrix(twist_about(list(tdir), list(sv), list(tv))) @ Matrix(rot))]
        R = Matrix(rot)
        ang = _rot_angle(R)
        if ang > 0.01:
            S.rotate(sk, R)
            moved += 1
        if ang > 5.0:
            log(tr("리타겟 자세 맞춤 {p0}: {p1:.1f}° 보정", p0=tb[0], p1=ang), "진단")
        if ang > worst:
            worst, wname = ang, tb[0]
    log(tr("리타겟 자세 맞춤: 뼈 {p0}개 중 {p1}개 보정, 최대 {p2:.1f}°({p3})", p0=len(plan), p1=moved, p2=worst, p3=wname))


def _align_hips(T, S, log):
    """Maya판 _align_hips — 소스 양 허벅지 중점을 타깃 양 허벅지 중점에 겹치게 소스 Hips(와 자식)를 옮긴다."""
    sk = [k for k in ("LeftUpLeg", "RightUpLeg") if k in S.src]
    tk = [t for t in (_tnode(T, "thigh_l"), _tnode(T, "thigh_r")) if t]
    if len(sk) != 2 or len(tk) != 2:
        log(tr("리타겟 골반 맞춤: 허벅지 뼈를 찾지 못해 Pelvis 기준으로 둡니다"), "경고")
        return None
    sm = (S.pos(sk[0]) + S.pos(sk[1])) * 0.5
    tm = (T.pos(tk[0]) + T.pos(tk[1])) * 0.5
    d = tm - sm
    S.translate("Hips", d)
    log(tr("리타겟 골반 맞춤: 허벅지 중점 차이 {p0:.2f} (높이 {p1:+.2f}) — 장면 단위", p0=d.length, p1=d.z))
    return d


def _check_rest(T, S, log, neck_chain):
    worst, name = 0.0, ""
    pairs = [((sa, sb), (_tnode(T, ta), _tnode(T, tb))) for (sa, sb), (ta, tb) in REST_PAIRS]
    spines = _spine_chain(T)
    if spines and neck_chain:
        pairs.append((("Spine", "Neck"), (spines[0], neck_chain[0])))
    for (sa, sb), (ta, tb) in pairs:
        if sa in S.src and sb in S.src and ta and tb:
            d = _angle(S.pos(sb) - S.pos(sa), T.pos(tb) - T.pos(ta))
            if d > worst:
                worst, name = d, ta
    lvl = "경고" if worst > REST_WARN_DEG else "정보"
    log(tr("리타겟 자세 맞춤 후 남은 차이: 최대 {p0:.1f}°({p1})", p0=worst, p1=name or "-"), lvl)
    if worst > REST_WARN_DEG:
        log(tr("리타겟: 자세를 맞춘 뒤에도 차이가 큽니다. 뼈 이름이나 계층이 예상과 다를 수 있습니다. 로그를 붙여 주십시오."), "경고")
    return worst


# ── 타깃 기본값 ────────────────────────────────────────────────────────
def _prop_default(pb, name):
    try:
        return float(pb.id_properties_ui(name).as_dict().get("default", 0.0))
    except Exception:  # noqa: BLE001
        return 0.0


def _snap(job, pb, attr, idx=None):
    key = (pb.name, attr, idx)
    if key in job.snapshot:
        return
    v = pb[attr] if idx is None and attr not in ("location", "rotation_euler") else getattr(pb, attr)[idx]
    job.snapshot[key] = v


def _reset_target(T, pairs, job, log, tier1=None):
    """Maya판 _reset_target — 매핑된 채널을 기본값(0)으로, 팔다리 속성 기본값, IKFK는 FK(0). 시작 값은 기록."""
    mapped = set()
    for _k, _s, c, rot, trn in pairs:
        pb = T.P[c]
        for i in rot:
            _snap(job, pb, "rotation_euler", i)
            pb.rotation_euler[i] = 0.0
            mapped.add((c, "r", i))
        if pb.rotation_mode == 'QUATERNION':
            pb.rotation_quaternion = (1, 0, 0, 0)
        for i in trn:
            _snap(job, pb, "location", i)
            pb.location[i] = 0.0
            mapped.add((c, "t", i))
    n_attr = ikfk = 0
    for pb in T.P:
        if not pb.name.endswith("_CTRL"):
            continue
        for a in list(pb.keys()):
            if a.startswith("_"):
                continue
            if a in LIMB_ATTRS:
                d = _prop_default(pb, a)
                if abs(float(pb[a]) - d) > 1e-6:
                    _snap(job, pb, a)
                    pb[a] = type(pb[a])(d)
                    n_attr += 1
            elif a.endswith("IKFK"):
                _snap(job, pb, a)
                pb[a] = type(pb[a])(0)
                ikfk += 1
    if n_attr:
        log(tr("리타겟: 팔다리 속성 {p0}개를 기본값으로 두었습니다(Stretch·Roll·Auto_Rotate 등)", p0=n_attr))
    dirty, moved_tier1 = [], False
    for pb in T.P:
        if not pb.name.endswith("_CTRL"):
            continue
        if pb.name == tier1:
            # tier1(root/Master)은 리타겟이 그 위치·방향을 기준으로 맞추므로(T.D) 경고 대상이 아님 — 안내만
            moved_tier1 = any(abs(v) > 1e-4 for v in tuple(pb.location) + tuple(pb.rotation_euler))
            continue
        for i in range(3):
            if (pb.name, "r", i) not in mapped and not pb.lock_rotation[i] and abs(pb.rotation_euler[i]) > 1e-4:
                dirty.append(pb.name)
                break
            if (pb.name, "t", i) not in mapped and not pb.lock_location[i] and abs(pb.location[i]) > 1e-4:
                dirty.append(pb.name)
                break
    if moved_tier1:
        log(tr("리타겟: {p0}의 지금 위치·방향을 기준으로 리타겟합니다(바인드 자세가 아니어도 됩니다).", p0=tier1))
    if dirty:
        log(tr("리타겟: 기본값이 아닌 컨트롤 {p0}개 — 바인드 자세가 아니면 결과가 어긋날 수 있습니다: {p1}",
               p0=len(dirty), p1=", ".join(sorted(dirty)[:8]) + (" …" if len(dirty) > 8 else "")), "경고")
    return ikfk


def _restore_snapshot(T, job):
    for (b, attr, idx), v in job.snapshot.items():
        pb = T.P.get(b)
        if pb is None:
            continue
        if idx is None:
            pb[attr] = v
        else:
            getattr(pb, attr)[idx] = v
    job.snapshot = {}


# ── 연결 · 굽기 ────────────────────────────────────────────────────────
def _new_empty(job, name, coll):
    e = bpy.data.objects.new(PREFIX + name, None)
    e.empty_display_size = 0.02
    coll.objects.link(e)
    e.hide_viewport = False
    job.temp.append(e)
    return e


def _slerp3(a, b, f):
    return a.to_quaternion().slerp(b.to_quaternion(), f).to_matrix()


def _drive_objects(context, T, S, job, pairs, t_hips_match, coll):
    """컨트롤마다 구동 빈 오브젝트(월드 = 소스 · O). 엉덩이 이동은 월드 오프셋 빈 오브젝트."""
    arm = S.arm
    drives = {}
    blends = {}
    context.view_layer.update()
    for lab, spec, ctrl, rot, trn in pairs:
        C0 = T.ctrl_world(ctrl)
        if isinstance(spec, tuple):
            pk, k, f = spec
            key = (pk, k, round(f, 6))
            h = blends.get(key)
            if h is None:
                h = _new_empty(job, "blend_" + k, coll)
                for kk, infl in ((pk, 1.0), (k, f)):
                    c = h.constraints.new('COPY_ROTATION')
                    c.target, c.subtarget, c.influence = arm, S.src[kk], infl
                blends[key] = h
            matched = _slerp3(S.M[pk].to_3x3().normalized(), S.M[k].to_3x3().normalized(), f)
            parent_ob, parent_bone = h, None
            raw_world = None                              # 아래에서 평가 뒤 읽음
        else:
            matched = S.M[spec].to_3x3().normalized()
            parent_ob, parent_bone = arm, S.src[spec]
        O = matched.inverted() @ C0.to_3x3().normalized()
        d = _new_empty(job, "drv_" + ctrl, coll)
        d.parent = parent_ob
        if parent_bone:
            d.parent_type, d.parent_bone = 'BONE', parent_bone
        drives[ctrl] = (d, O, parent_ob, parent_bone)
    context.view_layer.update()
    for ctrl, (d, O, parent_ob, parent_bone) in drives.items():
        if parent_bone:
            pw = parent_ob.matrix_world @ parent_ob.pose.bones[parent_bone].matrix
        else:
            pw = parent_ob.matrix_world
        R = pw.to_3x3().normalized() @ O
        d.matrix_world = Matrix.Translation(pw.translation) @ R.to_4x4()
    context.view_layer.update()
    loc = None
    hips_pairs = [p for p in pairs if p[4]]
    if hips_pairs:
        ctrl = hips_pairs[0][2]
        loc = _new_empty(job, "loc_" + ctrl, coll)
        c = loc.constraints.new('COPY_LOCATION')
        c.target, c.subtarget, c.use_offset = arm, S.src["Hips"], True
        loc.location = T.ctrl_world(ctrl).translation - t_hips_match
    context.view_layer.update()
    return drives, loc


def _constrain_ctrls(T, job, pairs, drives, loc):
    for lab, spec, ctrl, rot, trn in pairs:
        pb = T.P[ctrl]
        d = drives[ctrl][0]
        if rot:
            c = pb.constraints.new('COPY_ROTATION')
            c.name = PREFIX + "rot"
            c.target = d
            job.cons.append((ctrl, c.name))
        if trn and loc is not None:
            c = pb.constraints.new('COPY_LOCATION')
            c.name = PREFIX + "loc"
            c.target = loc
            c.use_x, c.use_y, c.use_z = (0 in trn), (1 in trn), (2 in trn)
            job.cons.append((ctrl, c.name))


def _remove_cons(T, job):
    for ctrl, name in job.cons:
        pb = T.P.get(ctrl)
        c = pb.constraints.get(name) if pb else None
        if c is not None:
            pb.constraints.remove(c)
    job.cons = []


def _keyed_count(T, ctrls):
    """매핑 컨트롤의 위치·회전 곡선 중 키가 있는 것의 수."""
    return sum(1 for fc in _fcurves(T.rig)
               if (m := re.match(r'pose\.bones\["([^"]+)"\]\.(location|rotation_euler|rotation_quaternion)$', fc.data_path))
               and m.group(1) in ctrls and len(fc.keyframe_points))


def _editable_action(T, log):
    """리그의 액션이 링크 원본(레퍼런스 파일 안의 액션)이면 편집할 수 없어 키가 반영·저장되지 않는다 →
    이 파일 안의 복사본('{리그}_Retarget')을 만들어 바꿔 끼움(다른 채널 키는 복사본에 그대로)."""
    rig = T.rig
    ad = rig.animation_data
    act = ad.action if ad else None
    if act is None or act.library is None:
        return
    slot = ad.action_slot.identifier if ad.action_slot else ""
    new = act.copy()
    new.name = rig.name + "_Retarget"
    ad.action = new
    hit = next((s for s in new.slots if s.identifier == slot), None)
    if hit is not None:
        ad.action_slot = hit
    log(tr("리타겟: 리그의 액션 '{p0}'은 원본 파일에서 링크된 것이라 고칠 수 없어, 이 파일의 복사본 '{p1}'에 굽습니다.",
           p0=act.name, p1=new.name))


def _action_has_keys(act, slot):
    from bpy_extras import anim_utils
    if act is None:
        return False
    cb = anim_utils.action_get_channelbag_for_slot(act, slot) if slot is not None else None
    return bool(cb is not None and len(cb.fcurves))


def _mute_nla(T, job):
    """굽는 동안 NLA 트랙을 잠시 끈다 — 아래 스트립의 IKFK·손가락 등이 섞여 들면 결과가 틀어진다."""
    ad = T.rig.animation_data
    if ad is None:
        return
    for t in ad.nla_tracks:
        job.nla_mute.append((t, t.mute))
        t.mute = True


def _unmute_nla(job):
    for t, m in job.nla_mute:
        try:
            t.mute = m
        except ReferenceError:
            pass
    job.nla_mute = []


def _new_motion_action(T, fbx, job, log):
    """모션마다 새 액션 — 리그에 걸린 액션(키가 있으면)은 NLA 트랙으로 내리고, FBX 이름의 새 액션을 걸어
    거기에 굽는다. NLA 에디터에서 모션들을 겹쳐 블렌드할 수 있다."""
    import os
    rig = T.rig
    ad = rig.animation_data_create()
    prev, prev_slot = ad.action, ad.action_slot
    job.prev_action = (prev, prev_slot.identifier if prev_slot else "")
    if prev is not None and _action_has_keys(prev, prev_slot):
        names = {t.name for t in ad.nla_tracks}
        tname, i = prev.name, 1
        while tname in names:
            i += 1
            tname = "{} {}".format(prev.name, i)
        track = ad.nla_tracks.new()
        track.name = tname
        ad.action = None                                     # 내리기 전에 떼야 스트립이 같은 액션을 쓸 수 있다
        strip = track.strips.new(prev.name, int(prev.frame_range[0]), prev)
        if prev_slot is not None:
            hit = next((x for x in prev.slots if x.identifier == prev_slot.identifier), None)
            if hit is not None:
                try:
                    strip.action_slot = hit
                except Exception:  # noqa: BLE001
                    pass
        job.nla_track = track
        log(tr("리타겟: 리그에 있던 액션 '{p0}'을 NLA 트랙 '{p1}'으로 내렸습니다", p0=prev.name, p1=tname))
    else:
        ad.action = None
    name = os.path.splitext(os.path.basename(fbx))[0] or (rig.name + "_Retarget")
    act = bpy.data.actions.new(name)
    ad.action = act
    job.new_action = act
    log(tr("리타겟: 새 액션 '{p0}'에 굽습니다", p0=act.name))


def _undo_motion_action(T, job):
    """실패·취소 — 새 액션을 지우고 내렸던 액션을 다시 건다."""
    ad = T.rig.animation_data
    if ad is None or job.prev_action is None:
        return
    prev, slot = job.prev_action
    new = job.new_action
    if job.nla_track is not None:
        try:
            ad.nla_tracks.remove(job.nla_track)
        except (ReferenceError, RuntimeError):
            pass
    ad.action = prev
    if prev is not None and slot:
        hit = next((x for x in prev.slots if x.identifier == slot), None)
        if hit is not None:
            ad.action_slot = hit
    if new is not None:
        try:
            if new.users - int(new.use_fake_user) == 0:
                bpy.data.actions.remove(new)
        except ReferenceError:
            pass
    job.prev_action = job.nla_track = job.new_action = None


def _clear_keys(T, ctrls):
    """매핑 컨트롤의 기존 위치·회전 키 지우기."""
    from bpy_extras import anim_utils
    rig = T.rig
    ad = rig.animation_data
    if not ad or not ad.action:
        return 0
    cb = anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot)
    if cb is None:
        return 0
    n = 0
    for fc in list(cb.fcurves):
        m = re.match(r'pose\.bones\["([^"]+)"\]\.(location|rotation_euler|rotation_quaternion)$', fc.data_path)
        if m and m.group(1) in ctrls:
            cb.fcurves.remove(fc)
            n += 1
    return n


def _bake(context, T, pairs, start, end, prog=None):
    """시각 키로 굽기 — 매핑된 컨트롤만(위치는 엉덩이만 남김). 프레임마다 진행을 내보냄."""
    return (yield from _bake_names(context, T, {c for _l, _s, c, _r, _t in pairs},
                                   {c for _l, _s, c, _r, t in pairs if t}, start, end, prog))


def _bake_names(context, T, names, keep_loc, start, end, prog=None):
    from bpy_extras import anim_utils
    rig = T.rig
    names = set(names)
    sel = {pb.name: pb.select for pb in rig.pose.bones}
    for pb in rig.pose.bones:
        pb.select = pb.name in names
    if rig.animation_data is None:
        rig.animation_data_create()
    act = rig.animation_data.action or bpy.data.actions.new(rig.name + "_Retarget")
    opts = anim_utils.BakeOptions(only_selected=True, do_pose=True, do_object=False, do_visual_keying=True,
                                  do_constraint_clear=False, do_parents_clear=False, do_clean=False,
                                  do_location=True, do_rotation=True, do_scale=False, do_bbone=False,
                                  do_custom_props=False)
    it = anim_utils.bake_action_objects_iter([(rig, act)], bake_options=opts)    # 프레임 단위로(진행 막대)
    it.send(None)
    n = max(1, end - start + 1)
    for f in range(start, end + 1):
        it.send(f)
        if prog is not None and (f - start) % 4 == 0:
            yield prog((f - start + 1) / n, f - start + 1, n)
    act, = it.send(None)
    if rig.animation_data.action is not act:
        rig.animation_data.action = act
    for pb in rig.pose.bones:
        pb.select = sel.get(pb.name, False)
    # 위치 키는 keep_loc만(FK는 엉덩이 줄만) — 나머지는 위치 채널을 굽지 않은 것과 같게
    cb = anim_utils.action_get_channelbag_for_slot(act, rig.animation_data.action_slot)
    for fc in list(cb.fcurves):
        m = re.match(r'pose\.bones\["([^"]+)"\]\.location$', fc.data_path)
        if m and m.group(1) in names and m.group(1) not in keep_loc:
            cb.fcurves.remove(fc)
    return act


def _unwind(T, act, pairs, log):
    """[공회전 정리] Maya판 _unwind_rotations — 곡선 전체가 360°의 배수만큼 떠 있으면 내림."""
    from bpy_extras import anim_utils
    cb = anim_utils.action_get_channelbag_for_slot(act, T.rig.animation_data.action_slot)
    names = {c for _l, _s, c, _r, _t in pairs}
    n_curves = 0
    for fc in cb.fcurves:
        m = re.match(r'pose\.bones\["([^"]+)"\]\.rotation_euler$', fc.data_path)
        if not m or m.group(1) not in names:
            continue
        n = unwind_turns([math.degrees(k.co.y) for k in fc.keyframe_points])
        if n:
            sh = math.radians(360.0 * n)
            for k in fc.keyframe_points:
                k.co.y -= sh
                k.handle_left.y -= sh
                k.handle_right.y -= sh
            fc.update()
            n_curves += 1
    if n_curves:
        log(tr("리타겟 공회전 정리: 곡선 {p0}개", p0=n_curves))
    return n_curves


def _measure_tracking(context, T, S, pairs, bone_of, start, end, samples=60, prog=None):
    """Maya판 _measure_tracking — 휴식 자세 대비 회전 변화가 소스·타깃에서 얼마나 다른지(라벨별 최대, 도).
    소스 = 구동 기준(뼈 또는 보간 도우미의 원래 휴식 자세), 타깃 = 스킨 뼈대 뼈."""
    arm, skel = S.arm, T.skel
    items = []
    for lab, spec, ctrl, _r, _t in pairs:
        b = bone_of.get(lab)
        if not b or b not in skel.pose.bones:
            continue
        items.append((lab, spec, b))
    if not items:
        return {}

    def src_rot(spec, rest=False):
        def one(k):
            if rest:                                   # Maya판과 같게 — 자세 맞춤 뒤 휴식 자세가 기준
                return S.M[k].to_3x3().normalized()
            return (arm.matrix_world @ arm.pose.bones[S.src[k]].matrix).to_3x3().normalized()
        if isinstance(spec, tuple):
            return _slerp3(one(spec[0]), one(spec[1]), spec[2])
        return one(spec)
    row = lambda m: [list(r) for r in m.transposed()]          # noqa: E731 — Maya 행 관례로 넘김
    rs0 = {lab: row(src_rot(spec, True)) for lab, spec, _b in items}
    rt0 = {lab: row(T.rest_rot(b)) for lab, _s, b in items}
    n = max(1, end - start)
    frames = sorted({start + int(round(i * n / max(1, samples - 1))) for i in range(samples)})
    worst = {}
    for fi, f in enumerate(frames):
        context.scene.frame_set(f)
        if prog is not None and fi % 6 == 0:
            yield prog((fi + 1) / len(frames), fi + 1, len(frames))
        for lab, spec, b in items:
            rs = row(src_rot(spec))
            rt = row((skel.matrix_world @ skel.pose.bones[b].matrix).to_3x3().normalized())
            e = tracking_error(rs0[lab], rs, rt0[lab], rt)
            if e > worst.get(lab, -1):
                worst[lab] = e
    return worst


# ── IK (Maya판 _discover_ik · _capture_ik · _bake_ik — 수식은 mathutil 그대로, 행 관례로 넘김) ──────
TARGET_FPS = 30.0


def _to_m4(M):
    """Blender 열 관례 4×4 → mathutil 행 관례 (A, t) — 점 p' = p·A + t."""
    return ([list(r) for r in M.to_3x3().transposed()], list(M.translation))


def _from_m4(m):
    a, t = m
    M = Matrix(a).transposed().to_4x4()
    M.translation = Vector(t)
    return M


def _yup(p):        # Blender(Z 위) → Maya식(Y 위) — foot_lock_plan은 [1]을 높이로 봄
    return [p[0], p[2], -p[1]]


def _zup(p):
    return [p[0], -p[2], p[1]]


def _discover_ik(T, log):
    limbs = []
    for s, Sd in (("l", "Left"), ("r", "Right")):
        for kind, bones, end, skeys in (("leg", ("thigh", "calf", "foot"), "foot", ("UpLeg", "Leg", "Foot")),
                                        ("arm", ("upperArm", "foreArm", "hand"), "hand", ("Arm", "ForeArm", "Hand"))):
            label = "{}_{}".format(kind, s)
            chain = [_tnode(T, b + "_" + s) for b in bones]
            ik, pv, setc = end + "_" + s + "_IK_CTRL", end + "_PV_" + s + "_IK_CTRL", end + "_" + s + "_Set_CTRL"
            if not all(chain) or not (T.ctrl(ik) and T.ctrl(pv)):
                log(tr("리타겟 IK {p0}: 컨트롤을 찾지 못해 건너뜁니다({p1} / {p2})", p0=label, p1=ik, p2=pv), "경고")
                continue
            pi, pp = T.P[ik], T.P[pv]
            L = {"label": label, "kind": kind, "chain": chain, "ik": ik, "pv": pv,
                 "set": setc if T.ctrl(setc) else None, "src": [Sd + k for k in skeys],
                 "rot": [i for i in range(3) if not pi.lock_rotation[i]],
                 "trn": [i for i in range(3) if not pi.lock_location[i]],
                 "pvt": [i for i in range(3) if not pp.lock_location[i]]}
            if not (L["rot"] or L["trn"]):
                log(tr("리타겟 IK {p0}: {p1} 채널이 모두 잠겨 건너뜁니다", p0=label, p1=ik), "경고")
                continue
            limbs.append(L)
            log(tr("리타겟 IK {p0}: {p1} · {p2}", p0=label, p1=ik, p2=pv), "진단")
    return limbs


def _enable_leg_stretch(T, limbs, job, log):
    """다리 IK 컨트롤의 Stretch를 1로(매핑 확인 뒤에도 유지 — Maya판과 같음)."""
    for L in limbs:
        L["stretch"] = False
        if L["kind"] != "leg":
            continue
        pb = T.P[L["ik"]]
        if "Stretch" not in pb.keys():
            continue
        old = float(pb["Stretch"])
        if old < 1.0:
            pb["Stretch"] = type(pb["Stretch"])(1)
            log(tr("리타겟 IK {p0}: {p1}.Stretch {p2:g} → 1", p0=L["label"], p1=L["ik"], p2=old))
        job.snapshot.pop((pb.name, "Stretch", None), None)
        L["stretch"] = True


def _capture_ik(T, S, limbs, log):
    """바인드(타깃)·맞춘 휴식 자세(소스)에서 IK 계산에 쓸 값. 다리 = 소스 발 기준, 팔 = 타깃 FK 결과 기준."""
    for L in limbs:
        r, m, e = (list(T.pos(x)) for x in L["chain"])
        l1 = (Vector(m) - Vector(r)).length
        l2 = (Vector(e) - Vector(m)).length
        L["len"] = l1 + l2
        L["frac"] = l1 / (l1 + l2) if l1 + l2 > 1e-9 else 0.5
        L["mode"] = "source" if (L["kind"] == "leg" and all(k in S.src for k in L["src"])) else "fk"
        c = _to_m4(T.ctrl_world(L["ik"]))
        ref = S.M[L["src"][2]] if L["mode"] == "source" else T.rest_matrix(L["chain"][2])
        L["end_local"] = m4_point(e, m4_inv(c))
        L["ankle_bind"] = e
        L["off"] = m4_mul(c, m4_inv(_to_m4(ref)))
        mid = [r[i] + (e[i] - r[i]) * L["frac"] for i in range(3)]
        pvp = list(T.ctrl_world(L["pv"]).translation)
        L["pv_dist"] = max((Vector(pvp) - Vector(mid)).length, L["len"] * 0.5)
        L["bend"] = bend_dir(r, m, e, list((Vector(pvp) - Vector(mid)).normalized()), L["len"] * 1e-3)
        log(tr("리타겟 IK {p0}: {p1} 기준", p0=L["label"], p1=tr("소스 발 위치") if L["mode"] == "source" else tr("FK 결과")),
            "진단")


def _bake_ik(context, T, S, job, limbs, start, end, T1, log, foot_lock=True, coll=None, prog=None):
    """IK 목표를 프레임마다 계산 → (다리) 발 고정 → 임시 빈 오브젝트에 키 → IK 컨트롤에 걸고 시각 키로 굽기."""
    scene = context.scene
    arm, skel = S.arm, T.skel
    w1 = _to_m4(T1)
    inv1 = m4_inv(w1)
    to_l = lambda p: _yup(m4_point(p, inv1))          # noqa: E731 — tier1 공간(Y 위로 바꿔 순수 함수에)
    to_w = lambda p: m4_point(_zup(p), w1)            # noqa: E731
    frames = list(range(start, end + 1))
    for L in limbs:
        for key, nm_ in (("loc_e", "ik_"), ("loc_p", "pv_")):
            e = _new_empty(job, nm_ + L["label"], coll)
            e.rotation_mode = 'QUATERNION'
            L[key] = e
        L.update(n_clamp=0, n_flat=0, frames=[], n_clamp_lock=0, n_slide=0, n_stretch=0, max_over=0.0)
    # 1단계: 목표(끝 행렬·뿌리·굽힘 방향)를 모은다 — FK가 구워진 상태(IKFK 0)
    nf = max(1, len(frames))
    for fi, f in enumerate(frames):
        scene.frame_set(f)
        if prog is not None and fi % 4 == 0:
            yield prog(0.4 * (fi + 1) / nf, fi + 1, nf)
        for L in limbs:
            root = list(skel.matrix_world @ skel.pose.bones[L["chain"][0]].head)
            if L["mode"] == "source":
                ref = _to_m4(arm.matrix_world @ arm.pose.bones[S.src[L["src"][2]]].matrix)
                bp = [list(arm.matrix_world @ arm.pose.bones[S.src[k]].head) for k in L["src"]]
            else:
                ref = _to_m4(skel.matrix_world @ skel.pose.bones[L["chain"][2]].matrix)
                bp = [root] + [list(skel.matrix_world @ skel.pose.bones[x].head) for x in L["chain"][1:]]
            nb = bend_dir(bp[0], bp[1], bp[2], None, (Vector(bp[2]) - Vector(bp[0])).length * 0.02 + 1e-6)
            if nb is None:
                nb = L["bend"]
                L["n_flat"] += 1
            L["bend"] = nb
            em = m4_mul(L["off"], ref)
            if L["mode"] == "source":
                ank = bp[2]
                p = [L["end_local"][0] * em[0][0][j] + L["end_local"][1] * em[0][1][j] + L["end_local"][2] * em[0][2][j]
                     for j in range(3)]
                em = (em[0], [ank[0] - p[0], ank[1] - p[1], ank[2] - p[2]])
            L["frames"].append((root, em, nb))
    # 2단계: 다리 발 고정
    fps = scene.render.fps / scene.render.fps_base
    for L in limbs:
        L["lock"] = None
        if not (foot_lock and L["kind"] == "leg" and L["mode"] == "source"):
            continue
        ank = [to_l(m4_point(L["end_local"], em)) for _r, em, _b in L["frames"]]
        leg_l = L["len"] / (Vector(w1[0][0]).length or 1.0)
        k = TARGET_FPS / (fps or TARGET_FPS)
        wts, tgs, nseg = foot_lock_plan(ank, to_l(L["ankle_bind"])[1], leg_l, v_ratio=LOCK_SPEED * k,
                                        min_frames=max(2, int(round(LOCK_MIN_FRAMES / k))),
                                        blend=max(1, int(round(LOCK_BLEND / k))))
        L["lock"] = (wts, [to_w(t) if t else None for t in tgs])
        log(tr("리타겟 발 고정 {p0}: 접지 구간 {p1}개, {p2}프레임 고정", p0=L["label"], p1=nseg,
               p2=sum(1 for w in wts if w >= 1.0)))
    # 3단계: 고정·당김 제한·폴벡터 → 임시 빈 오브젝트에 키
    for i, f in enumerate(frames):
        if prog is not None and i % 8 == 0:
            yield prog(0.4 + 0.2 * (i + 1) / nf, i + 1, nf)
        for L in limbs:
            root, em, nb = L["frames"][i]
            rs = (1.0 + STRETCH_MAX) if L.get("stretch") else IK_REACH
            locked = bool(L["lock"] and L["lock"][0][i] > 0.0)
            if locked:
                w, goal = L["lock"][0][i], L["lock"][1][i]
                ank0 = m4_point(L["end_local"], em)
                want = [ank0[c] + (goal[c] - ank0[c]) * w for c in range(3)]
                want, slid = reachable_lock(root, want, ank0, L["len"] * rs)
                L["n_slide"] += int(slid)
                em = (em[0], [em[1][c] + want[c] - ank0[c] for c in range(3)])
            em, pv, cl, over = ik_targets(em, L["end_local"], root, L["len"], L["frac"], nb, L["pv_dist"],
                                          clamp=L["mode"] == "source", reach_scale=rs)
            L["n_clamp"] += int(cl)
            L["n_clamp_lock"] += int(cl and locked)
            L["max_over"] = max(L["max_over"], over)
            if L.get("stretch") and (Vector(m4_point(L["end_local"], em)) - Vector(root)).length > L["len"] * IK_REACH:
                L["n_stretch"] += 1
            e, pe = L["loc_e"], L["loc_p"]
            M = _from_m4(em)
            loc, q, sc = M.decompose()
            e.location, e.rotation_quaternion, e.scale = loc, q, sc
            pe.location = Vector(pv)
            for path in ("location", "rotation_quaternion", "scale"):
                e.keyframe_insert(path, frame=f)
            pe.keyframe_insert("location", frame=f)
    # IK 컨트롤에 걸고 굽기
    names = []
    for L in limbs:
        pb = T.P[L["ik"]]
        if L["trn"]:
            c = pb.constraints.new('COPY_LOCATION')
            c.name, c.target = PREFIX + "ik_loc", L["loc_e"]
            c.use_x, c.use_y, c.use_z = (0 in L["trn"]), (1 in L["trn"]), (2 in L["trn"])
            job.cons.append((pb.name, c.name))
        if L["rot"]:
            c = pb.constraints.new('COPY_ROTATION')
            c.name, c.target = PREFIX + "ik_rot", L["loc_e"]
            job.cons.append((pb.name, c.name))
        names.append(pb.name)
        if L["pvt"]:
            pp = T.P[L["pv"]]
            c = pp.constraints.new('COPY_LOCATION')
            c.name, c.target = PREFIX + "pv_loc", L["loc_p"]
            c.use_x, c.use_y, c.use_z = (0 in L["pvt"]), (1 in L["pvt"]), (2 in L["pvt"])
            job.cons.append((pp.name, c.name))
            names.append(pp.name)
    context.view_layer.update()
    yield from _bake_names(context, T, names, set(names), start, end,
                           (lambda fr, d, t: prog(0.6 + 0.4 * fr, d, t)) if prog is not None else None)
    _remove_cons(T, job)
    for L in limbs:
        lvl = "경고" if L["n_clamp"] else "정보"
        log(tr("리타겟 IK {p0}: 굽기 완료 — 당김 제한 {p1}프레임(발 고정 중 {p2}), 최대 초과 {p3:.2f}(장면 단위), "
               "고정 미끄러짐 {p4}프레임, 늘림 사용 {p5}프레임, 폴벡터 유지 {p6}프레임",
               p0=L["label"], p1=L["n_clamp"], p2=L["n_clamp_lock"], p3=L["max_over"],
               p4=L["n_slide"], p5=L["n_stretch"], p6=L["n_flat"]), lvl)
    return names


def _anim_bones(ob):
    """액션에 키가 있는 본 이름."""
    out = set()
    for fc in _fcurves(ob):
        m = re.match(r'pose\.bones\["([^"]+)"\]', fc.data_path)
        if m:
            out.add(m.group(1))
    return out


ROOT_SMOOTH_SEC = 0.2                                      # 루트 궤적 자동 스무딩 반폭(초)


def _smooth(vals, w):
    """가운데 이동 평균(창 2w+1). 가장자리에서는 창을 양쪽 같게 줄인다(첫·끝 프레임은 원래 값) —
    한쪽만 있는 만큼 평균하면 빠른 이동에서 루트가 골반보다 뒤처진다(Fast Run 17프레임에서 끝 0.9m)."""
    n = len(vals)
    if w <= 0 or n < 3:
        return list(vals)
    out = []
    for i in range(n):
        h = min(w, i, n - 1 - i)
        a, b = i - h, i + h + 1
        seg = vals[a:b]
        out.append(sum(seg, vals[0] * 0) / len(seg))
    return out


def _root_motion_pass(context, T, arm, src, job, R, targets, t_hips, start, end, yaw_on, log, coll,
                      prog=None):
    """루트에 받기 — 굽기(FK·IK·발 고정)가 다 끝난 뒤. 루트 궤적으로 R(tier1)에 키를 넣고, R 바로 아래 키 있는
    컨트롤(COG·Pelvis·IK·PV)은 월드가 그대로 되게 다시 굽는다(스킨 뼈대 결과는 그대로, 이동만 루트로 옮겨 담음).
    궤적: 소스 Hips 위에 애니메이션된 루트 본이 있으면 그 궤적(S2), 없으면 타깃 골반 궤적을 바닥에 투영(S1).
    높이는 몸통에 남기고(점프는 몸이 뜨는 것), 시작 프레임의 루트는 지금 자리(기준 자리)."""
    import math
    from mathutils import Vector
    scene = context.scene
    rig, P = T.rig, T.P
    if not R or R not in P:
        log(tr("리타겟 루트 모션: 루트 컨트롤이 없어 몸통에 받기로 둡니다"), "경고")
        return
    # 다시 구울 컨트롤 = 이번에 키를 넣은 컨트롤 전부(R 제외). 뼈 부모뿐 아니라 Follow 공간 컨스트레인트로도
    # 루트를 따라가는 컨트롤(IK 손·발, 팔·머리 FK의 월드 공간 등)이 있어, 모두 월드 그대로 다시 굽는다.
    # 위치 키는 원래 위치 키가 있던 컨트롤만(COG·IK·PV) — 나머지는 회전만
    tops = sorted(n for n in set(targets) if n in P and n != R)
    loc_keyed = set()
    for fc in _fcurves(rig):
        m = re.match(r'pose\.bones\["([^"]+)"\]\.location$', fc.data_path)
        if m:
            loc_keyed.add(m.group(1))
    hb = arm.data.bones.get(src.get("Hips", ""))
    sroot = hb.parent.name if hb is not None and hb.parent is not None else None
    use_src = bool(sroot and sroot in _anim_bones(arm))
    log(tr("리타겟 루트 모션: 궤적 = {p0}, 다시 굽는 컨트롤 {p1}개", p0=(tr("소스 루트 본 {p0}", p0=sroot) if use_src
                                                                else tr("골반 궤적(바닥 투영)")), p1=len(tops)))
    SK, W = T.skel.pose.bones, T.skel.matrix_world
    th_l, th_r = _tnode(T, "thigh_l"), _tnode(T, "thigh_r")
    rec = {n: [] for n in tops}
    pos, yaw = [], []
    axis_i = None
    n_fr = max(1, end - start + 1)
    for f in range(start, end + 1):
        scene.frame_set(f)
        for n in tops:
            rec[n].append(rig.matrix_world @ P[n].matrix)
        if use_src:
            M = arm.matrix_world @ arm.pose.bones[sroot].matrix
            M3 = M.to_3x3()
            if axis_i is None:                               # 수평에 가장 가까운 본 축(첫 프레임 기준, 끝까지 같은 축)
                axis_i = min(range(3), key=lambda i: abs(M3.col[i].normalized().z))
            p, fwd = M.translation.copy(), M3.col[axis_i]
        else:
            p = W @ SK[t_hips].head
            lr = ((W @ SK[th_l].head) - (W @ SK[th_r].head)) if th_l and th_r else Vector((1.0, 0.0, 0.0))
            fwd = lr.cross(Vector((0.0, 0.0, 1.0)))
        pos.append(Vector((p.x, p.y, 0.0)))
        a = math.atan2(fwd.y, fwd.x)
        if yaw:                                              # 이어지게(±π 넘김 정리)
            while a - yaw[-1] > math.pi:
                a -= 2 * math.pi
            while a - yaw[-1] < -math.pi:
                a += 2 * math.pi
        yaw.append(a)
        if prog is not None and (f - start) % 8 == 0:
            yield prog(0.4 * (f - start + 1) / n_fr, f - start + 1, n_fr)
    # 스무딩은 자동 — 골반 궤적(바닥 투영)일 때만, 앞뒤 약 0.2초. 걸음마다 골반이 좌우로 도는 것(달리기 ±10° 안팎)이
    # 루트에 지그재그로 들어가지 않게. 소스 루트 본 궤적은 이미 깨끗하므로 그대로
    fps = scene.render.fps / scene.render.fps_base
    smooth = 0 if use_src else max(1, int(round(ROOT_SMOOTH_SEC * fps)))
    pos, yaw = _smooth(pos, smooth), _smooth(yaw, smooth)
    # R에 키 — R의 '기본 자세 틀'(포즈 0일 때 월드)에서 이동·회전 차이로
    scene.frame_set(start)
    pbR = P[R]
    pbR.rotation_mode = pbR.rotation_mode if pbR.rotation_mode != 'QUATERNION' else 'XYZ'
    frame0 = rig.matrix_world @ pbR.matrix @ pbR.matrix_basis.inverted()
    F3i = frame0.to_3x3().inverted()
    up_l = (F3i @ Vector((0.0, 0.0, 1.0))).normalized()
    base_loc = pbR.location.copy()
    base_rot = pbR.rotation_euler.to_matrix()
    from mathutils import Matrix
    prev = None
    for i, f in enumerate(range(start, end + 1)):
        pbR.location = base_loc + F3i @ (pos[i] - pos[0])
        r = base_rot
        if yaw_on:
            r = Matrix.Rotation(yaw[i] - yaw[0], 3, up_l) @ base_rot
        e = r.to_euler(pbR.rotation_mode, prev) if prev is not None else r.to_euler(pbR.rotation_mode)
        pbR.rotation_euler = e
        prev = e.copy()
        pbR.keyframe_insert("location", frame=f)
        pbR.keyframe_insert("rotation_euler", frame=f)
    job.baked.add(R)
    # R 아래 컨트롤은 기록한 월드 그대로 — 빈 오브젝트에 키 → Copy Transforms → 시각 키로 다시 굽기
    cons = []
    for n in tops:
        e = _new_empty(job, "root_keep_" + n, coll)
        e.rotation_mode = 'QUATERNION'
        for i, f in enumerate(range(start, end + 1)):
            e.matrix_world = rec[n][i]
            e.keyframe_insert("location", frame=f)
            e.keyframe_insert("rotation_quaternion", frame=f)
            e.keyframe_insert("scale", frame=f)
        c = P[n].constraints.new('COPY_TRANSFORMS')
        c.name = PREFIX + "root_keep"
        c.target = e
        cons.append((n, c.name))
    context.view_layer.update()
    try:
        sub = None if prog is None else (lambda fr, a, b: prog(0.4 + 0.6 * fr, a, b))
        yield from _bake_names(context, T, set(tops), loc_keyed & set(tops), start, end, sub)
    finally:
        for n, cn in cons:
            c = P[n].constraints.get(cn)
            if c is not None:
                P[n].constraints.remove(c)
    log(tr("리타겟 루트 모션: {p0}에 루트 이동{p1}을 넣었습니다(프레임 {p2}~{p3}, 스무딩 {p4})",
           p0=R, p1=tr(" · 방향") if yaw_on else "", p2=start, p3=end, p4=smooth))


def _set_ikfk_defaults(T, limbs, leg_ik, log):
    """IKFK 기본값(다리 IK·팔 FK) — 값만 정하고 키는 넣지 않는다(Set 컨트롤의 IKFK는 애니메이터가 자유롭게
    바꾸는 값. 키가 없으면 NLA도 건드리지 않으니 모션마다 새 액션이어도 섞이지 않음)."""
    done = []
    for L in limbs:
        pb = T.P.get(L["set"]) if L["set"] else None
        if pb is not None and "IKFK" in pb.keys():
            v = 1 if (L["kind"] == "leg" and leg_ik) else 0
            pb["IKFK"] = type(pb["IKFK"])(v)
            done.append("{}={}".format(L["label"], "IK" if v else "FK"))
    if done:
        log(tr("리타겟 IKFK 기본값: {p0}", p0=", ".join(done)))


def _remove_with_action(ob):
    """오브젝트를 지우고, 그 오브젝트만 쓰던 액션(굽기용 빈 오브젝트·소스 아마추어의 키)도 지운다.
    FBX 가져오기가 액션에 가짜 사용자를 달아 두므로 그것은 빼고 센다."""
    ad = ob.animation_data
    act = ad.action if ad else None
    bpy.data.objects.remove(ob)
    if act is not None and act.library is None and act.users - int(act.use_fake_user) == 0:
        bpy.data.actions.remove(act)


def _cleanup(job, keep_source):
    for e in reversed(job.temp):
        try:
            _remove_with_action(e)
        except ReferenceError:
            pass
    job.temp = []
    if not keep_source:
        for o in job.new_objects:
            try:
                data = o.data
                _remove_with_action(o)
                if data is not None and data.users == 0:
                    if isinstance(data, bpy.types.Armature):
                        bpy.data.armatures.remove(data)
                    elif isinstance(data, bpy.types.Mesh):
                        bpy.data.meshes.remove(data)
            except ReferenceError:
                pass
        job.new_objects = []
    if job.grp is not None and not keep_source:
        try:
            _remove_with_action(job.grp)
        except ReferenceError:
            pass
    if job.coll is not None:
        try:
            if not job.coll.all_objects:                  # 소스를 남기면(Keep source) 컬렉션도 남김
                bpy.data.collections.remove(job.coll)
        except ReferenceError:
            pass
        job.coll = None


# ── 본체 ───────────────────────────────────────────────────────────────
# 진행 막대 — 단계별 비중(합 1.0). 단계 이름은 화면에 tr로 보임
STAGES = (("FBX 가져오기", 0.06), ("소스 분석", 0.08), ("매핑·자세 맞춤", 0.04), ("FK·COG 굽기", 0.42),
          ("오차 측정", 0.05), ("IK 굽기", 0.32), ("정리", 0.03))


def _stage_prog(name):
    """단계 안의 진행(0~1) → 전체 진행(0~1)과 표시 글자를 담은 튜플."""
    base = 0.0
    for n, w in STAGES:
        if n == name:
            return lambda fr, d=None, t=None: (base + w * max(0.0, min(1.0, fr)), n, d, t)
        base += w
    return lambda fr, d=None, t=None: (1.0, name, d, t)


def run(context, fbx, skel, **kw):
    """run_iter를 끝까지 돌린다(시험·스크립트용). 반환 = 성공 여부."""
    g = run_iter(context, fbx, skel, **kw)
    try:
        while True:
            next(g)
    except StopIteration as e:
        return e.value


def run_iter(context, fbx, skel, *, dry_run=False, keep_source=False, clear_keys=True, unlock=True, ground=True,
             set_timeline=True, unwind=True, do_ik=True, leg_ik=True, foot_lock=True, log=None, report=None,
             root_motion="BODY", body_ctrl="COG", root_base="CURRENT", root_yaw=True, new_action=False):
    """Mixamo FBX → RISO Body Rig FK·COG·팔다리 IK. dry_run이면 매핑·자세 맞춤까지 보고 되돌린다.
    진행을 (전체 0~1, 단계 이름, 지금, 전체 수)로 내보내는 제너레이터 — 연산자가 진행 막대에 쓴다.
    중간에 닫히면(Esc) 실패와 같게 정리한다."""
    rep = report if report is not None else {}
    counts = {"경고": 0, "오류": 0}

    def _log(msg, level="정보"):
        if level in counts:
            counts[level] += 1
        (log or (lambda m, l: print("[{}] {}".format(l, m))))(msg, level)
    job = _Job()
    lap = [time.perf_counter()]

    def _lap(name):
        now = time.perf_counter()
        _log(tr("리타겟 시간: {p0} {p1:.2f}초", p0=name, p1=now - lap[0]), "진단")
        lap[0] = now
    scene = context.scene
    cur = scene.frame_current
    ok = False
    T = None
    if context.object is not None and context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    try:
        if not fbx or not fbx.lower().endswith(".fbx"):
            raise RetargetAbort(tr("리타겟: FBX 파일을 선택해 주십시오."))
        yield _stage_prog("FBX 가져오기")(0.0)
        if skel is None:
            raise RetargetAbort(tr("리타겟: 리타겟할 RISO 리그를 고르거나 선택해 주십시오."))
        fps0 = scene.render.fps / scene.render.fps_base
        T = Target(skel)
        if _backup.take(context, T.rig):                   # 리타겟 초기화용 — 첫 리타겟 직전 상태(이미 있으면 그대로)
            _log(tr("리타겟: 초기화용으로 지금 리그 상태를 저장했습니다"), "진단")
        t1, t2, t_hips = _tier(T)
        # 받는 몸통 컨트롤 — RISO에서는 COG(몸 전체). body_ctrl="PELVIS" 경로는 남겨 두지만 화면에서는 쓰지 않음:
        # pelvis_CTRL은 COG 아래 골반 전용(척추는 COG를 따름)이라 골반 이동을 받으면 하체만 움직인다(시험으로 확인)
        cog_rest = None
        if body_ctrl == "PELVIS":
            pc = next((c for c in nm.ctrl_candidates(t_hips) if T.ctrl(c)), None)
            if pc and pc != t2:
                cog_rest, t2 = t2, pc
                _log(tr("리타겟 루트 모션: 골반 이동·회전을 {p0}가 받습니다({p1}는 레스트)", p0=pc, p1=cog_rest))
            elif not pc:
                _log(tr("리타겟 루트 모션: Pelvis 컨트롤을 찾지 못해 {p0}가 받습니다", p0=t2), "경고")
        from ...common.rootinfo import skin_root_kind
        if root_motion == "ROOT" and skin_root_kind(T.skel) is None:   # 막지 않음 — 엔진에서는 골반 이동으로 나감
            _log(tr("리타겟 루트 모션: 엔진에 root가 없는 뼈대라, 루트 컨트롤의 이동은 엔진에서 골반 이동으로 나갑니다"))
        _log(tr("리타겟 대상: tier1 {p0}, COG {p1}, 엉덩이 뼈 {p2}", p0=t1 or "-", p1=t2, p2=t_hips))
        rep["target"] = {"tier1": t1 or "", "cog": t2, "hips": t_hips}
        arm, src, fps_file = _import_source(context, job, fbx, _log)
        start, end, times = _source_range(arm)
        fps1 = scene.render.fps / scene.render.fps_base
        chk = fps_from_key_spacing(fps1, times)
        if chk and abs(chk - fps1) > 1e-3:
            _log(tr("리타겟: 키 간격으로 본 FBX FPS가 {p0}입니다 — 장면 {p1}fps와 다릅니다", p0=chk, p1=fps1), "경고")
        if abs(fps0 - fps1) < 1e-3:
            _log(tr("리타겟: 장면 FPS {p0} — FBX와 같습니다", p0="{:g}".format(fps1)))
        else:
            _log(tr("리타겟: 장면 FPS를 FBX에 맞췄습니다: {p0} → {p1}fps. 이 설정은 매핑 확인 뒤에도 유지됩니다.",
                    p0="{:g}".format(fps0), p1="{:g}".format(fps1)))
        _lap(tr("FBX 가져오기"))
        yield _stage_prog("FBX 가져오기")(1.0)
        _log(tr("리타겟 소스: 조인트 {p0}개, 프레임 {p1}~{p2}", p0=len(arm.data.bones), p1=start, p2=end))
        rep["source"] = {"joints": len(arm.data.bones), "start": start, "end": end}
        # 소스 발목 최저 높이(원래 월드, 위 = Z) — 그룹에 넣기 전에
        src_ankle_min = None
        if ground:
            vals = []
            feet = [src[k] for k in ("LeftFoot", "RightFoot") if k in src]
            pg = _stage_prog("소스 분석")
            for f in range(start, end + 1):
                scene.frame_set(f)
                if (f - start) % 8 == 0:
                    yield pg((f - start + 1) / max(1, end - start + 1), f - start + 1, end - start + 1)
                for n in feet:
                    vals.append((arm.matrix_world @ arm.pose.bones[n].head).z)
            src_ankle_min = min(vals) if vals else None
            scene.frame_set(start)
        neck_chain = _neck_chain(T)
        pairs = _build_pairs(T, src, t2, neck_chain, _log, job, unlock)
        spines = _spine_chain(T)
        t_cog, has_cog = _target_cog_bone(T, t_hips, spines)
        _log(tr("리타겟 COG: {p0}", p0=tr("COG 뼈 {p0}", p0=t_cog) if has_cog
                else tr("COG 뼈 없음 — {p0} 위치의 COG 컨트롤이 {p0}를 움직입니다", p0=t_hips)), "진단")
        bone_of = {lab: _bone_for_label(T, lab, t_cog, neck_chain, spines) for lab, _s, _c, _r, _t in pairs}
        rep["pairs"] = [(lab, c, "".join("XYZ"[i] for i in rot) + (" + T" if trn else ""), bone_of[lab])
                        for lab, _s, c, rot, trn in pairs]
        rep["unlocked"] = sorted({u[0] for u in job.unlocked})
        if not pairs:
            raise RetargetAbort(tr("리타겟: 짝지은 컨트롤이 없습니다."))
        _log(tr("리타겟 매핑: {p0}쌍", p0=len(pairs)))
        for k, _s, ctrl, rot, trn in pairs:
            _log("  {} → {} ({})".format(k, ctrl, ",".join("XYZ"[i] for i in rot) + (" + T" if trn else "")), "진단")
        limbs = _discover_ik(T, _log) if do_ik else []
        rep["ik"] = [(L["label"], L["ik"], L["pv"], L["chain"][2]) for L in limbs]
        ik_ctrls = {x for L in limbs for x in (L["ik"], L["pv"])}
        targets = {c for _l, _s, c, _r, _t in pairs} | ik_ctrls
        if cog_rest:
            targets |= {cog_rest}                           # 레스트로 두고 기존 키도 지움
        if not dry_run:
            job.baked = set(targets)
            if new_action:
                _new_motion_action(T, fbx, job, _log)   # 모션마다 새 액션 — 이전 액션은 NLA로
            else:
                _editable_action(T, _log)               # 레퍼런스 리그가 원본 액션을 쓰고 있으면 복사본으로
            _mute_nla(T, job)                           # 굽는 동안 NLA 스트립(방금 내린 것 포함)이 섞이지 않게
        if not clear_keys and not dry_run:
            n_keyed = _keyed_count(T, targets)
            if n_keyed:
                raise RetargetAbort(tr("리타겟: 대상 채널 {p0}개에 이미 키가 있습니다. '컨트롤에 있는 기존 키 지우기'를 켜거나 키를 정리해 주십시오.",
                                       p0=n_keyed))
        if clear_keys and not dry_run:
            n = _clear_keys(T, targets)
            if n:
                _log(tr("리타겟: 기존 키를 지웠습니다(채널 {p0}개)", p0=n))
        for L in limbs:                                     # IK 컨트롤도 기본값(바인드)으로 — 검사 전에(Maya판 순서)
            for nme, chans in ((L["ik"], ("location", "rotation_euler")), (L["pv"], ("location",))):
                pb = T.P[nme]
                for ch in chans:
                    for i in range(3):
                        _snap(job, pb, ch, i)
                        getattr(pb, ch)[i] = 0.0
        if cog_rest:                                         # Pelvis가 받을 때 COG는 레스트
            pb = T.P[cog_rest]
            for ch in ("location", "rotation_euler"):
                for i in range(3):
                    _snap(job, pb, ch, i)
                    getattr(pb, ch)[i] = 0.0
        if root_base == "ORIGIN" and t1:                    # 루트 기준 자리 = 원점(0,0,0)
            pb = T.P[t1]
            for ch in ("location", "rotation_euler"):
                for i in range(3):
                    _snap(job, pb, ch, i)
                    getattr(pb, ch)[i] = 0.0
            _log(tr("리타겟 루트 모션: {p0}를 원점에 두고 리타겟합니다", p0=t1))
        n_ikfk = _reset_target(T, pairs, job, _log, tier1=t1)
        _enable_leg_stretch(T, limbs, job, _log)
        if n_ikfk:
            _log(tr("리타겟: IKFK {p0}개를 FK(0)로 두었습니다", p0=n_ikfk))
        context.view_layer.update()
        # 다리 길이 비율 → 소스 그룹 배율(tier1을 따름)
        legs_t = [(_tnode(T, "thigh" + s), _tnode(T, "calf" + s), _tnode(T, "foot" + s)) for s in ("_l", "_r")]
        legs_s = [("LeftUpLeg", "LeftLeg", "LeftFoot"), ("RightUpLeg", "RightLeg", "RightFoot")]
        lt = [(T.pos(b) - T.pos(a)).length + (T.pos(c) - T.pos(b)).length for a, b, c in legs_t if a and b and c]
        rest_w = {k: arm.matrix_world @ arm.data.bones[n].head_local for k, n in src.items()}
        ls = [(rest_w[b] - rest_w[a]).length + (rest_w[c] - rest_w[b]).length
              for a, b, c in legs_s if all(x in src for x in (a, b, c))]
        ratio = (sum(lt) / len(lt)) / (sum(ls) / len(ls)) if lt and ls and sum(ls) > 1e-9 else 1.0
        if t1:
            pb1 = T.P[t1]
            T1 = T.rig.matrix_world @ pb1.matrix @ pb1.bone.matrix_local.inverted()
        else:
            T1 = T.rig.matrix_world.copy()
        # tier1이 레스트에서 움직인 만큼 — 스킨 레스트는 스킨 뼈대 오브젝트 기준이라 그 오브젝트를 기준으로
        # (리그 오브젝트만 따로 옮기거나 돌려도 맞게)
        T.D = _rigid(T1) @ _rigid(T.skel.matrix_world).inverted()
        s1 = T1.to_scale()[0]
        _log(tr("리타겟 다리 길이 비율: {p0:.3f}", p0=ratio))
        rep["ratio"] = ratio
        k = ratio / s1 if s1 > 1e-9 else ratio
        dz = 0.0
        t_ankles = [n for n in (_tnode(T, "foot_l"), _tnode(T, "foot_r")) if n]
        if ground and src_ankle_min is not None and t_ankles:
            t_ankle_y = sum((T1.inverted() @ T.pos(a)).z for a in t_ankles) / len(t_ankles)
            d = ground_offset(src_ankle_min, k, t_ankle_y)
            dz = -d
            rep["ground"] = -d * s1
            _log(tr("리타겟 접지 보정: {p0:+.2f} (소스 발목 최저 {p1:.2f} → 타깃 발목 {p2:.2f}, 장면 단위)",
                    p0=-d * s1, p1=k * src_ankle_min * s1, p2=t_ankle_y * s1))
            leg_local = (sum(lt) / len(lt)) / s1 if lt and s1 > 1e-9 else 0.0
            if leg_local and abs(d) > GROUND_WARN * leg_local:
                _log(tr("리타겟: 접지 보정량이 다리 길이의 {p0:.0f}%입니다. 발이 땅에 닿지 않는 애니메이션이면 "
                        "'발 접지 높이 보정'을 꺼 주십시오.", p0=abs(d) / leg_local * 100.0), "경고")
        elif ground:
            _log(tr("리타겟 접지 보정: 소스·타깃 발목을 찾지 못해 건너뜁니다"), "경고")
        coll = _tmp_collection(context, job)
        G = T1 @ Matrix.Translation((0.0, 0.0, dz)) @ Matrix.Scale(k, 4)
        job.grp = bpy.data.objects.new(GRP_NAME, None)
        coll.objects.link(job.grp)
        job.grp.matrix_world = G
        raw = arm.matrix_world.copy()
        arm.parent = job.grp
        arm.matrix_parent_inverse = Matrix.Identity(4)
        arm.matrix_basis = raw
        context.view_layer.update()
        # 휴식 자세 기준(소스 = 레스트), 소스 Hips를 타깃 Hips 자리에 → 자세 맞춤 → 골반 맞춤(행렬로만)
        S = SrcRest(arm, src, G)
        S.translate("Hips", T.pos(t_hips) - S.pos("Hips"))
        _match_pose(S, _match_plan(T, S, t_hips, neck_chain, _log), _log)
        rep["hips"] = _align_hips(T, S, _log)
        rep["residual"] = _check_rest(T, S, _log, neck_chain)
        yield _stage_prog("매핑·자세 맞춤")(1.0)
        context.view_layer.update()
        _capture_ik(T, S, limbs, _log)
        _lap(tr("매핑·자세 맞춤"))
        if dry_run:
            _log(tr("리타겟: 매핑 확인만 했습니다(굽지 않음). 장면은 원래대로 둡니다(FPS 설정 제외)."))
            ok = True
            return True
        # 연결 — 구동 빈 오브젝트(소스 휴식 자세에서 오프셋을 잡는다)
        arm.data.pose_position = 'REST'
        context.view_layer.update()
        drives, loc = _drive_objects(context, T, S, job, pairs, S.pos("Hips"), coll)
        arm.data.pose_position = 'POSE'
        _constrain_ctrls(T, job, pairs, drives, loc)
        context.view_layer.update()
        act = yield from _bake(context, T, pairs, start, end, _stage_prog("FK·COG 굽기"))
        rep["tracking"] = yield from _measure_tracking(context, T, S, pairs, bone_of, start, end,
                                                       prog=_stage_prog("오차 측정"))
        _remove_cons(T, job)
        if rep["tracking"]:
            wl = max(rep["tracking"], key=rep["tracking"].get)
            _log(tr("리타겟 오차: 최대 {p0:.1f}°({p1}), 10° 초과 {p2}개", p0=rep["tracking"][wl], p1=wl,
                    p2=sum(1 for v in rep["tracking"].values() if v > 10.0)))
        _lap(tr("FK·COG 굽기"))
        if limbs:
            yield from _bake_ik(context, T, S, job, limbs, start, end, T1, _log, foot_lock, coll,
                                prog=_stage_prog("IK 굽기"))
            rep["ik_stats"] = [(L["label"], L["n_clamp"], L["n_stretch"]) for L in limbs]
            _lap(tr("IK 굽기"))
            _set_ikfk_defaults(T, limbs, leg_ik, _log)
        if root_motion == "ROOT":
            yield from _root_motion_pass(context, T, arm, src, job, t1, targets, t_hips, start, end, root_yaw,
                                         _log, coll, prog=_stage_prog("루트 모션"))
            _lap(tr("루트 모션"))
        if unwind:
            rep["unwound"] = _unwind(T, act, pairs, _log)
        if set_timeline:
            scene.frame_start, scene.frame_end = start, end
        yield _stage_prog("정리")(1.0)
        _log(tr("리타겟 완료: FK·COG 컨트롤 {p0}개, IK 팔다리 {p1}개, 프레임 {p2}~{p3}",
                p0=len(pairs), p1=len(limbs), p2=start, p3=end))
        ok = True
        return True
    except RetargetAbort as e:
        _log(str(e), "오류")
        return False
    except GeneratorExit:                                 # Esc로 취소 — 실패와 같게 정리(finally)
        if T is not None and not dry_run and job.baked:
            _clear_keys(T, job.baked)                     # 이번 실행이 넣은 키는 지움(Ctrl+Z로 실행 전 키까지 복구)
        _log(tr("리타겟: 취소했습니다. 컨트롤 값을 시작 전으로 되돌렸습니다. 실행 전 키는 Ctrl+Z로 되돌릴 수 있습니다."), "경고")
        raise
    except Exception:  # noqa: BLE001
        _log(tr("리타겟: 예기치 못한 오류 — 아래 내용을 붙여 주십시오"), "오류")
        _log(traceback.format_exc(), "오류")
        return False
    finally:
        if T is not None:
            _remove_cons(T, job)
            _unmute_nla(job)
            if not ok or dry_run:
                _undo_motion_action(T, job)
            elif job.new_action is not None:                # 초기화 때 지울 수 있게 기록
                _backup.add_motion(T.rig, job.new_action.name,
                                   job.nla_track.name if job.nla_track is not None else "")
        if T is not None and ok and keep_source and not dry_run:   # 남긴 소스 — 초기화 때 지움
            try:
                _backup.add_sources(T.rig, job.coll.name if job.coll is not None else "",
                                    [o.name for o in job.new_objects] + ([job.grp.name] if job.grp else []))
            except ReferenceError:
                pass
        _cleanup(job, keep_source and not dry_run)
        if T is not None and (dry_run or not ok):
            _restore_snapshot(T, job)
            _relock(T, job)
        scene.frame_set(cur)
        _lap(tr("정리"))
        _log(tr("리타겟 요약: 경고 {p0} · 오류 {p1}", p0=counts["경고"], p1=counts["오류"]))
        rep.update(ok=ok, dry=dry_run, warnings=counts["경고"], errors=counts["오류"])
