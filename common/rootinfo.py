# -*- coding: utf-8 -*-
"""common/rootinfo.py — 게임엔진에서 본 '루트'가 어디에 있는지.

Blender FBX 가져오기는 언리얼의 root 본을 본으로 만들지 않고 아마추어 오브젝트로 바꾸고, FBX 내보내기는
아마추어 오브젝트를 맨 위 노드로 써 넣는다(언리얼은 이름이 'Armature'인 맨 위 노드만 버림). 그래서
  · 골반 위에 본이 있으면            → "BONE"   (그 본이 루트)
  · 골반이 최상위 본이고 오브젝트 이름이 Armature가 아니면 → "OBJECT" (오브젝트가 엔진의 루트 본)
  · 골반이 최상위 본이고 오브젝트 이름이 Armature이면      → None     (엔진에서 골반이 맨 위 — 루트 없음)"""

HIPS_NAMES = ("Pelvis", "pelvis", "Hips", "hips")
NO_ROOT_OBJECT_NAMES = ("armature",)


def hips_bone(skel):
    B = skel.data.bones
    return next((n for n in HIPS_NAMES if n in B), None)


def skin_root_kind(skel):
    if skel is None or getattr(skel, "type", "") != 'ARMATURE':
        return None
    hips = hips_bone(skel)
    if hips is None:
        return None
    if skel.data.bones[hips].parent is not None:
        return "BONE"
    if skel.name.lower() in NO_ROOT_OBJECT_NAMES:
        return None
    return "OBJECT"


def object_root_frames(context, skel, rig, base_world, start, end):
    """오브젝트가 루트인 뼈대 — 프레임마다 루트 컨트롤(tier1)이 움직인 만큼 오브젝트에 줄 월드 행렬 목록.
    스킨 뼈대 본은 월드 기준 Copy Transforms로 리그를 따르므로 오브젝트를 옮겨도 본의 월드 자리는 그대로이고,
    본은 오브젝트 기준으로 그만큼 빠진다(엔진: root 본 이동 + 골반은 루트 기준). 루트 컨트롤에 키가 없으면 None."""
    from ..retarget.core.naming import tier_ctrls
    if rig is None:
        return None
    P = rig.pose.bones
    t1, _t2 = tier_ctrls(lambda n: n in P)
    if not t1:
        return None
    ad = rig.animation_data
    act = ad.action if ad else None
    if act is None:
        return None
    path = 'pose.bones["{}"].'.format(t1)
    try:
        from bpy_extras import anim_utils
        cb = anim_utils.action_get_channelbag_for_slot(act, ad.action_slot)
        fcs = list(cb.fcurves) if cb else []
    except Exception:  # noqa: BLE001
        fcs = list(getattr(act, "fcurves", []))
    if not any(fc.data_path.startswith(path) and len(fc.keyframe_points) for fc in fcs):
        return None
    scene = context.scene
    cur = scene.frame_current
    pb = P[t1]
    out = []
    for f in range(start, end + 1):
        scene.frame_set(f)
        M = rig.matrix_world @ pb.matrix
        B = M @ pb.matrix_basis.inverted()                   # 루트 컨트롤 값이 0일 때의 월드(기준 틀)
        out.append(M @ B.inverted() @ base_world)
    scene.frame_set(cur)
    return t1, out
