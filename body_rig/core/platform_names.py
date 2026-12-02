# -*- coding: utf-8 -*-
"""core/platform_names.py — 오토 리깅 플랫폼(Tripo 등)이 내보내는 스켈레톤 이름을 RISO 이름으로.

① 계층 검사에서 스킨 본 접두사 정리 다음, root 본 추가 전에 쓴다. 이름 규칙을 알아보면 본 이름(+ 바인딩된 메시의
버텍스 그룹)을 RISO가 읽는 이름으로 바꿔 ②가 바로 몸 부위를 찾게 한다. 알아보는 규칙(2026-11, Tripo 오토 리깅 결과로 확인):

  · ActorCore(Reallusion CC) — BoneRoot · Hip · Pelvis · Waist · Spine01 · NeckTwist01 · L_Upperarm · L_Forearm …
      Hip은 상체·하체를 모두 거느려 COG, Pelvis는 다리만 거느려 골반. ShareBone(보정)·FacialBone·Eye는 그대로 —
      원래 이름일 때 ②가 보정 뼈·눈 묶음으로 바로 잡는다. CC_Base_ 접두가 붙은 이름도 같은 규칙.
  · VRM(VRoid) — Root · J_Bip_C_Hips · J_Bip_C_Spine/Chest/UpperChest · J_Bip_L_UpperArm … · J_Adj_L_FaceEye
      J_Sec_*(머리카락·치마 등 흔들림 뼈)는 그대로 — ②가 에드본으로 잡는다.
  · Unity Humanoid — Hips · Spine · Chest · UpperChest · Neck · Head · Left_UpperArm · Left_IndexProximal …
      root가 없어 ①의 root 본 추가가 이어서 만든다. Neck_Twist_A 같은 보조 뼈는 그대로.
  · VRM-Custom — VRM 휴머노이드 이름의 Blender식 표기(hips · upperChest · upper_arm.L · index_proximal.L …)

Mixamo 이름(mixamorig:)은 ②가 따로 정리하므로 여기서 다루지 않는다.

Tripo-Mixamo(Tripo가 Mixamo 이름으로 리깅한 결과)도 Blender판에서는 Mixamo로 둔다(2026-11-17 결정).
Maya판은 FBX를 가져오면 생기는 Armature 로케이터(X −90° 널)를 Tripo 단서로 써서 Tripo ③으로 보내지만,
Blender는 FBX를 가져오면 늘 아마추어 오브젝트가 생겨 그 단서로 Mixamo 사이트 FBX와 가를 수 없다. 이름도
둘 다 mixamorig:로 같고, Blender에서는 둘 다 Mixamo ③으로 정상 빌드되므로(가른다 해도 플랫폼 표시만 다름)
따로 판정하지 않는다. 아마추어 회전·스케일(사이트 FBX 90°·0.01 등)은 내보내기 설정에 따라 달라져 단서로 쓰지 않는다."""

import re
from typing import Callable, Dict, List, Optional, Tuple

from ...common.i18n import tr

LogFn = Callable[[str], None]

# 손가락 — 플랫폼 이름 → RISO 이름
_FINGER = {"thumb": "thumb", "index": "index", "mid": "middle", "middle": "middle", "ring": "ring",
           "pinky": "pinky", "little": "pinky"}


# ── ActorCore ────────────────────────────────────────────────
_AC_CENTER = {"BoneRoot": "root", "Hip": "COG", "Pelvis": "pelvis", "Waist": "spine_01", "Spine01": "spine_02",
              "Spine02": "spine_03", "NeckTwist01": "neck_01", "NeckTwist02": "neck_02", "Head": "head"}
_AC_SIDE = {"Clavicle": "clavicle", "Upperarm": "upperarm", "Forearm": "lowerarm", "Hand": "hand",
            "Thigh": "thigh", "Calf": "calf", "Foot": "foot", "ToeBase": "ball"}
_AC_TWIST = {"Upperarm": "upperarm", "Forearm": "lowerarm", "Thigh": "thigh", "Calf": "calf"}


def _ac_base(n):
    return n[len("CC_Base_"):] if n.startswith("CC_Base_") else n


def _ac_detect(names):
    base = {_ac_base(n) for n in names}
    return {"BoneRoot", "Hip", "Waist", "L_Upperarm", "L_Forearm"} <= base


def _ac_rename(n):
    b = _ac_base(n)
    if b in _AC_CENTER:
        return _AC_CENTER[b]
    m = re.match(r"^([LR])_(.+)$", b)
    if not m:
        return None
    s, rest = m.group(1).lower(), m.group(2)
    if rest in _AC_SIDE:
        return f"{_AC_SIDE[rest]}_{s}"
    t = re.match(r"^(Upperarm|Forearm|Thigh|Calf)Twist(\d+)$", rest)
    if t:
        return f"{_AC_TWIST[t.group(1)]}_twist_{int(t.group(2)):02d}_{s}"
    f = re.match(r"^(Thumb|Index|Mid|Ring|Pinky)(\d)$", rest)
    if f:
        return f"{_FINGER[f.group(1).lower()]}_{int(f.group(2)):02d}_{s}"
    return None                                   # ShareBone·Eye 등은 그대로


# ── VRM ──────────────────────────────────────────────────────
_VRM_CENTER = {"Hips": "pelvis", "Spine": "spine_01", "Chest": "spine_02", "UpperChest": "spine_03",
               "Neck": "neck_01", "Head": "head"}
_VRM_SIDE = {"Shoulder": "clavicle", "UpperArm": "upperarm", "LowerArm": "lowerarm", "Hand": "hand",
             "UpperLeg": "thigh", "LowerLeg": "calf", "Foot": "foot", "ToeBase": "ball", "FaceEye": "eye"}


def _vrm_detect(names):
    return "J_Bip_C_Hips" in names and any(n.startswith("J_Bip_L_") for n in names)


def _vrm_rename(n):
    if n == "Root":
        return "root"
    m = re.match(r"^J_(?:Bip|Adj)_([LRC])_(.+)$", n)
    if not m:
        return None
    s, rest = m.group(1).lower(), m.group(2)
    if s == "c":
        return _VRM_CENTER.get(rest)
    if rest in _VRM_SIDE:
        return f"{_VRM_SIDE[rest]}_{s}"
    f = re.match(r"^(Thumb|Index|Middle|Ring|Little)(\d)$", rest)
    if f:
        return f"{_FINGER[f.group(1).lower()]}_{int(f.group(2)):02d}_{s}"
    return None


# ── Unity Humanoid ───────────────────────────────────────────
_UN_CENTER = {"Hips": "pelvis", "Spine": "spine_01", "Chest": "spine_02", "UpperChest": "spine_03",
              "Neck": "neck_01", "Head": "head"}
_UN_SIDE = {"Shoulder": "clavicle", "UpperArm": "upperarm", "LowerArm": "lowerarm", "Hand": "hand",
            "UpperLeg": "thigh", "LowerLeg": "calf", "Foot": "foot", "Toes": "ball", "ToesEnd": "ball_end",
            "Eye": "eye"}
_UN_SEG = {"Proximal": "01", "Intermediate": "02", "Distal": "03"}


def _un_detect(names):
    return {"Hips", "Left_UpperArm", "Left_LowerArm", "Right_UpperLeg"} <= set(names)


def _un_rename(n):
    if n in _UN_CENTER:
        return _UN_CENTER[n]
    m = re.match(r"^(Left|Right)_(.+)$", n)
    if not m:
        return None
    s, rest = m.group(1)[0].lower(), m.group(2)
    if rest in _UN_SIDE:
        return f"{_UN_SIDE[rest]}_{s}"
    f = re.match(r"^(Thumb|Index|Middle|Ring|Little|Pinky)(Proximal|Intermediate|Distal|DistalEnd)$", rest)
    if f:
        fn = _FINGER[f.group(1).lower()]
        return f"{fn}_end_{s}" if f.group(2) == "DistalEnd" else f"{fn}_{_UN_SEG[f.group(2)]}_{s}"
    return None


# ── VRM-Custom ───────────────────────────────────────────────
# VRM 휴머노이드 이름을 Blender식으로 쓴 규칙 — root · hips · spine · chest · upperChest · neck · head ·
# shoulder.L · upper_arm.L · lower_arm.L · hand.L · index_proximal/intermediate/distal.L · little_* ·
# upper_leg.L · lower_leg.L · foot.L · toes.L · eye.L. 끝 본(*_end · *_end_end · *_CharakitEnd)과
# 흔들림 뼈(Ponytail_* · Skirt*_*)는 그대로 — ②가 End_Bone·에드본으로 잡는다.
_VC_CENTER = {"hips": "pelvis", "spine": "spine_01", "chest": "spine_02", "upperChest": "spine_03",
              "neck": "neck_01"}
_VC_SIDE = {"shoulder": "clavicle", "upper_arm": "upperarm", "lower_arm": "lowerarm", "hand": "hand",
            "upper_leg": "thigh", "lower_leg": "calf", "foot": "foot", "toes": "ball", "eye": "eye"}
_VC_SEG = {"proximal": "01", "intermediate": "02", "distal": "03"}


def _vc_detect(names):
    return {"hips", "upper_arm.L", "lower_arm.L", "upper_leg.L"} <= set(names)


def _vc_rename(n):
    if n in _VC_CENTER:
        return _VC_CENTER[n]
    m = re.match(r"^(.+)\.([LR])$", n)
    if not m:
        return None
    b, s = m.group(1), m.group(2).lower()
    if b in _VC_SIDE:
        return f"{_VC_SIDE[b]}_{s}"
    f = re.match(r"^(thumb|index|middle|ring|little)_(proximal|intermediate|distal)$", b)
    if f:
        return f"{_FINGER[f.group(1)]}_{_VC_SEG[f.group(2)]}_{s}"
    return None


# (id, 표시 이름, 감지, 이름 변환) — 앞에서부터 처음 맞는 것 하나
PROFILES: List[Tuple[str, str, Callable, Callable]] = [
    ("actorcore", "ActorCore", _ac_detect, _ac_rename),
    ("vrm", "VRM", _vrm_detect, _vrm_rename),
    ("unity", "Unity Humanoid", _un_detect, _un_rename),
    ("vrm_custom", "VRM-Custom", _vc_detect, _vc_rename),
]


def detect(names) -> Optional[Tuple[str, str, Callable, Callable]]:
    names = set(names)
    return next((p for p in PROFILES if p[2](names)), None)


def rename_plan(arm) -> Tuple[Optional[str], List[Tuple[str, str]]]:
    """(감지한 규칙 표시 이름, [(옛 이름, 새 이름)]) — 규칙을 못 알아보면 (None, [])."""
    names = [b.name for b in arm.data.bones]
    prof = detect(names)
    if prof is None:
        return None, []
    plan = []
    for n in names:
        new = prof[3](n)
        if new and new != n:
            plan.append((n, new))
    return prof[1], plan


def apply_platform_names(arm, log: LogFn = lambda m: None) -> Dict[str, str]:
    """이름 규칙을 알아보면 본 이름과 바인딩된 메시의 버텍스 그룹을 RISO 이름으로 바꾼다. {옛 이름: 새 이름}.
    애니메이션 경로·컨스트레인트 대상은 Blender가 본 이름을 바꿀 때 함께 바꾼다. Object Mode에서 호출."""
    from .normalizer import find_bound_meshes
    label, plan = rename_plan(arm)
    if not plan:
        return {}
    bones = arm.data.bones
    meshes = find_bound_meshes(arm)
    taken = {b.name for b in bones}
    done: Dict[str, str] = {}
    for old, new in plan:
        if new in taken:
            log(tr("플랫폼 이름 정리: {p0}이 이미 있어 {p1}은 그대로 둡니다", p0=new, p1=old))
            continue
        bones[old].name = new
        for ob in meshes:
            vg = ob.vertex_groups.get(old)
            if vg is not None and ob.vertex_groups.get(new) is None:
                vg.name = new
        taken.discard(old)
        taken.add(new)
        done[old] = new
    arm[MARK_PLATFORM_NAMES] = label
    log(tr("{p0} 스켈레톤으로 감지 — {p1}개 본 이름을 RISO 이름으로 정리했습니다", p0=label, p1=len(done)))
    return done


MARK_PLATFORM_NAMES = "riso_platform_names"     # 아마추어에 남기는 표시(어떤 규칙으로 바꿨는지)
ROOT_TO_ORIGIN = ("ActorCore", "VRM", "VRM-Custom")   # root 본이 원래 있는 규칙 — 원점(바닥)으로 옮긴다


def _has_weights(meshes, name):
    for ob in meshes:
        vg = ob.vertex_groups.get(name)
        if vg is None:
            continue
        i = vg.index
        if any(g.group == i and g.weight > 0.0 for v in ob.data.vertices for g in v.groups):
            return True
    return False


def root_to_origin(arm, root_name, log: LogFn = lambda m: None) -> bool:
    """Tripo(ActorCore·VRM) root 본을 원점(바닥)으로 — ActorCore BoneRoot는 골반 높이에 있어 root 컨트롤·엔진 root가
    공중에 뜬다. Maya판 Tripo 프로파일이 root 이동값을 0으로 만드는 것과 같은 처리. 방향·길이는 그대로, 자식 본은
    제자리(연결을 끊고 옮김). root에 웨이트가 있으면 메시가 움직이니 옮기지 않는다. Object Mode에서 호출(① 트랜스폼
    정규화 뒤 — 아마추어 공간 = 월드)."""
    import bpy
    from mathutils import Vector
    from .normalizer import find_bound_meshes
    if arm.get(MARK_PLATFORM_NAMES) not in ROOT_TO_ORIGIN:
        return False
    b = arm.data.bones.get(root_name)
    if b is None or b.parent is not None or b.head_local.length < 1e-4:
        return False
    if _has_weights(find_bound_meshes(arm), root_name):
        log(tr("{p0}에 웨이트가 있어 root 본을 원점으로 옮기지 않았습니다", p0=root_name))
        return False
    old = b.head_local.copy()
    prev = bpy.context.view_layer.objects.active
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        e = arm.data.edit_bones[root_name]
        for c in e.children:
            c.use_connect = False
        d = e.tail - e.head
        e.head = Vector((0.0, 0.0, 0.0))
        e.tail = d
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')
        bpy.context.view_layer.objects.active = prev
    log(tr("root 본을 원점(바닥)으로 옮겼습니다 (원래 위치 {p1})", p1="(%.3f, %.3f, %.3f)" % tuple(old)))
    return True
