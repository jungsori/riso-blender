# -*- coding: utf-8 -*-
"""
core/build/guides.py — Guide Build 로케이터 (Maya판 _on_guide_build, _on_export_guide_positions).

Maya판과 같게
  · L 쪽만 만든다. R은 CTRL Build 때 L에서 거울로 계산(L 위치가 L 뼈에서 떨어진 만큼을
    좌우 뒤집어 R 뼈에 적용 — 좌우 체형이 조금 달라도 각자 뼈를 기준으로 맞음)
  · 값은 기준 뼈 기준 상대 위치(Maya판 offset_local 그룹을 뼈에 맞춘 것과 같은 효과):
    로케이터를 기준 뼈에 본 부모로 붙이고, location이 뼈 머리에서 뼈 축으로 떨어진 양이 되게 한다
  · 크기는 Maya판 locator 스케일 15 → 15cm

Blender 쪽 사정
  · Empty는 오브젝트마다 색을 줄 수 없어(항상 테마 색) 눈에 띄는 색을 쓰려면 메시가 필요하다.
    Maya locator 모양(세 축 십자)의 얇은(측정용) 막대 메시에 민트 머티리얼 —
    기본 Solid 셰이딩이 머티리얼 색을 그대로 보여 준다. 렌더에서는 숨김, 메시 앞에 그림.
"""
from __future__ import annotations

import json
import os
import re
from typing import Dict, List, Optional, Tuple

import bpy
from mathutils import Matrix, Vector

GUIDE_COLLECTION = "RISO_Guides"
NECK_UNIT = 0.059878
LOCATOR_HALF = 0.15                  # Maya locator 스케일 15 (cm) → 0.15 m
BAR = 0.0015                         # 막대 굵기의 반 — 측정용으로 얇게(전체 3mm)
MESH_NAME = "RISO_GuideLocator_thin"
MINT = ("RISO_Guide_Mint", (0.24, 0.92, 0.76, 1.0))
# Maya판 follow_parent_axis: hand Set과 발 동작용(heel·toe·bank)은 뼈 축, PV·foot Set은 월드 축
FOOT_OP = ("heel", "toe", "bankout", "bankin")
FOLLOW_BONE_AXIS = {("arm", "set")} | {("leg", k) for k in FOOT_OP}


EYE_GUIDE = "eye_GUIDE"
SPINE_SET_GUIDE = "spine_set_GUIDE"
MIN_SPINE_FOR_SET = 5          # Maya판 _MIN_SPINE_JOINTS_FOR_IK_SPLINE — 미만이면 Spine Set·IK 없음
_SIDE_SUFFIX_RE = re.compile(r"(?i)(?:[_.](l|r)|(left|right))$")      # Maya판 find_all_in_joints와 같음


def _eye_joints(head_comp):
    """head 컴포넌트에 딸린 eye 뼈들(Maya판: sub_joints 중 _EYE_PAT에 맞는 것, 좌우 접미사는 빼고 비교)."""
    from ..skeleton_analyzer import _EYE_PAT
    out = []
    for j in head_comp.get("sub_joints", []) or []:
        core = _SIDE_SUFFIX_RE.sub("", j.split(":")[-1])
        if _EYE_PAT.match(core):
            out.append(j)
    return out


def guide_name(limb: str, side: str, kind: str) -> str:
    """limb 'arm'|'leg', kind 'pv'|'set'|'heel'|'toe'|'bankout'|'bankin'
    → hand_l_pv_GUIDE / foot_l_set_GUIDE / foot_l_heel_GUIDE (Maya판 이름)."""
    prefix = "hand" if limb == "arm" else "foot"
    return f"{prefix}_{side.lower()}_{kind}_GUIDE"


def _limb_comp(comps, limb, side):
    return next((c for c in comps if c["type"] == "limb" and c["name"] == limb
                 and c["side"] == side and len(c["joints"]) >= 3), None)


def guide_specs(comps) -> List[Tuple[str, str, str, str]]:
    """L 로케이터 (이름, 기준 뼈, limb, kind). 모두 필수(Maya판에서 체크 해제 불가).
    heel·toe·bankOut·bankIn은 ball 뼈(없으면 toe 뼈) 위치에 겹쳐 만든다 — 다리 컴포넌트 4번째 마디."""
    out = []
    leg = _limb_comp(comps, "leg", "L")
    if leg and len(leg["joints"]) >= 4:
        for k in FOOT_OP:
            out.append((guide_name("leg", "L", k), leg["joints"][3], "leg", k))
    for limb in ("leg", "arm"):
        c = _limb_comp(comps, limb, "L")
        if c:
            out.append((guide_name(limb, "L", "pv"), c["joints"][1], limb, "pv"))
    # Spine Set — 척추 가운데 관절, 월드 축. 5마디 미만이면 Spine Set 컨트롤이 없으므로 만들지 않음
    spine = next((c for c in comps if c["type"] == "spine" and c["joints"]), None)
    if spine and len(spine["joints"]) >= MIN_SPINE_FOR_SET:
        out.append((SPINE_SET_GUIDE, spine["joints"][len(spine["joints"]) // 2], "spine", "set"))
    for limb in ("leg", "arm"):
        c = _limb_comp(comps, limb, "L")
        if c:
            out.append((guide_name(limb, "L", "set"), c["joints"][2], limb, "set"))
    head = next((c for c in comps if c["type"] == "head" and c["joints"]), None)
    if head:
        out.append((EYE_GUIDE, head["joints"][-1], "head", "eye"))       # 기준 뼈 = head
    return out


def required_guides(comps) -> List[str]:
    return [n for n, _b, _l, _k in guide_specs(comps)]


def missing_guides(comps) -> List[str]:
    return [n for n in required_guides(comps) if bpy.data.objects.get(n) is None]


# ── 로케이터 모양·색 ───────────────────────────────────────
def _locator_mesh():
    me = bpy.data.meshes.get(MESH_NAME)
    if me is not None:
        return me
    h, t = LOCATOR_HALF, BAR
    verts, faces = [], []
    for ax in range(3):                                   # X·Y·Z 막대 세 개
        size = [t, t, t]
        size[ax] = h
        base = len(verts)
        for sx in (-1, 1):
            for sy in (-1, 1):
                for sz in (-1, 1):
                    verts.append((sx * size[0], sy * size[1], sz * size[2]))
        for f in ((0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)):
            faces.append(tuple(base + i for i in f))
    me = bpy.data.meshes.new(MESH_NAME)
    me.from_pydata(verts, [], faces)
    me.materials.append(None)                              # 슬롯 하나 — 색은 오브젝트 쪽에서
    me.update()
    return me


def _material(kind=None):
    name, rgba = MINT
    mat = bpy.data.materials.get(name)
    if mat is None:
        mat = bpy.data.materials.new(name)
        mat.diffuse_color = rgba                           # Solid 셰이딩이 보여 주는 색
    return mat


def _collection(scene):
    col = bpy.data.collections.get(GUIDE_COLLECTION)
    if col is None:
        col = bpy.data.collections.new(GUIDE_COLLECTION)
    if col.name not in scene.collection.children:
        scene.collection.children.link(col)
    return col


# ── 뼈 기준 상대 위치 ──────────────────────────────────────
def _attach(ob, arm, bone, local, world_axis):
    """ob를 bone에 본 부모로 붙이고 location = 뼈 머리에서 뼈 축으로 떨어진 양.
    world_axis면 회전을 뼈 회전의 역으로 두어 레스트에서 월드 축과 나란하게."""
    ob.parent = arm
    ob.parent_type = 'BONE'
    ob.parent_bone = bone
    ob.matrix_parent_inverse = Matrix.Translation((0.0, -arm.data.bones[bone].length, 0.0))
    ob.location = local
    _orient(ob, arm, bone, world_axis)


def _orient(ob, arm, bone, world_axis):
    ob.rotation_mode = 'XYZ'
    if world_axis:
        ob.rotation_euler = arm.data.bones[bone].matrix_local.to_3x3().inverted().to_euler()
    else:
        ob.rotation_euler = (0.0, 0.0, 0.0)


def _style(ob):
    """모양·색 — 새로 만들 때와, 예전 로케이터를 새 규칙으로 갱신할 때 같이 쓴다."""
    ob.data = _locator_mesh()
    if not ob.material_slots:
        ob.data.materials.append(None)
    ob.material_slots[0].link = 'OBJECT'
    ob.material_slots[0].material = _material()
    ob.color = MINT[1]
    ob.show_in_front = True
    ob.hide_render = True


def rest_position(arm, name: str) -> Optional[Vector]:
    """아마추어 공간 레스트 기준 위치(리그가 포즈 중이어도 레스트로 계산)."""
    ob = bpy.data.objects.get(name)
    if ob is None:
        return None
    if ob.parent == arm and ob.parent_type == 'BONE' and ob.parent_bone in arm.data.bones:
        return arm.data.bones[ob.parent_bone].matrix_local @ Vector(ob.location)
    return arm.matrix_world.inverted() @ ob.matrix_world.translation       # 예전 형식(부모 없음)


def side_position(arm, comps, limb: str, side: str, kind: str) -> Optional[Vector]:
    """빌드가 쓰는 위치. R은 L 위치가 L 뼈에서 떨어진 만큼을 좌우로 뒤집어 R 뼈에 적용."""
    lp = rest_position(arm, guide_name(limb, "L", kind))
    if side == "L" or lp is None:
        return lp
    cl, cr = _limb_comp(comps, limb, "L"), _limb_comp(comps, limb, "R")
    if not cl or not cr:
        return None
    # 기준 뼈 = 가이드 생성 기준(Maya판 그룹): PV는 calf·lowerarm, 발 동작(heel·toe·bank)은 ball(없으면 toe),
    # Set은 foot·hand
    idx = 1 if kind == "pv" else (3 if (limb == "leg" and kind in FOOT_OP) else 2)
    if len(cl["joints"]) <= idx or len(cr["joints"]) <= idx:
        return None
    B = arm.data.bones
    off = lp - B[cl["joints"][idx]].head_local
    return B[cr["joints"][idx]].head_local + Vector((-off.x, off.y, off.z))


def remove_guides() -> int:
    """RISO 가이드 로케이터를 모두 지운다(지금 것·예전 버전 것 모두)."""
    n = 0
    col = bpy.data.collections.get(GUIDE_COLLECTION)
    names = {o.name for o in col.objects} if col else set()
    names |= {o.name for o in bpy.data.objects if o.name.endswith("_GUIDE") and o.get("riso_ref_bone")}
    for pre in ("hand", "foot"):                         # 0.5.0의 R 로케이터
        for kind in ("pv", "set"):
            names.add(f"{pre}_r_{kind}_GUIDE")
    for name in names:
        ob = bpy.data.objects.get(name)
        if ob is not None:
            bpy.data.objects.remove(ob)
            n += 1
    return n


def _initial_local(arm, comps, bone, limb, kind, nu):
    """Maya판 초기 위치(뼈 기준 상대값)."""
    b = arm.data.bones[bone]
    rot_inv = b.matrix_local.to_3x3().inverted()
    if kind == "pv":
        # Maya판 Guide 없을 때 위치: 다리는 앞(Maya +Z = Blender −Y), 팔은 뒤
        return rot_inv @ Vector((0.0, -0.3 * nu if limb == "leg" else 0.3 * nu, 0.0))
    if kind == "eye":
        # 좌우는 head, 높이·앞뒤는 eye 뼈 평균(Maya판 Ty/Tz → Blender Z/Y), eye 뼈가 없으면 head
        head = next(c for c in comps if c["type"] == "head" and c["joints"])
        eyes = [arm.data.bones[j].head_local for j in _eye_joints(head) if j in arm.data.bones]
        if not eyes:
            return Vector((0.0, 0.0, 0.0))
        h = b.head_local
        avg_y = sum(e.y for e in eyes) / len(eyes)
        avg_z = sum(e.z for e in eyes) / len(eyes)
        return rot_inv @ (Vector((h.x, avg_y, avg_z)) - h)
    return Vector((0.0, 0.0, 0.0))                       # Set·heel·toe·bank는 뼈 위치 그대로


def build_guides(scene, arm, comps, char_len: float) -> int:
    """Maya판처럼 기존 로케이터를 모두 지우고 초기 위치로 새로 만든다. 만든 개수.
    옮겨 둔 위치는 위치 출력 스크립트나 가이드 프리셋으로 다시 불러올 수 있다."""
    remove_guides()
    col = _collection(scene)
    nu = NECK_UNIT * char_len
    made = 0
    for name, bone, limb, kind in guide_specs(comps):
        if bone not in arm.data.bones:
            continue
        world_axis = (limb, kind) not in FOLLOW_BONE_AXIS
        ob = bpy.data.objects.new(name, _locator_mesh())
        col.objects.link(ob)
        _style(ob)
        ob["riso_ref_bone"] = bone
        _attach(ob, arm, bone, _initial_local(arm, comps, bone, limb, kind, nu), world_axis)
        made += 1
    return made


# ── 위치 출력 ───────────────────────────────
def local_offsets(comps) -> Dict[str, List[float]]:
    out = {}
    for name, _b, _l, _k in guide_specs(comps):
        ob = bpy.data.objects.get(name)
        if ob is not None:
            out[name] = [round(v, 6) for v in ob.location]
    return out


def apply_offsets(offsets: Dict[str, List[float]]) -> int:
    n = 0
    for name, loc in offsets.items():
        ob = bpy.data.objects.get(name)
        if ob is not None:
            ob.location = loc
            n += 1
    return n


TEXT_NAME = "RISO_Guide_Positions.py"


def export_text(comps, header: List[str]) -> int:
    """복원용 Python을 Text 데이터에 쓴다(Maya판은 MEL setAttr). 출력한 로케이터 수."""
    offs = local_offsets(comps)
    lines = [f"# {h}" for h in header] + ["import bpy", ""]
    for name, (x, y, z) in offs.items():
        lines.append(f'ob = bpy.data.objects.get("{name}")')
        lines.append("if ob is not None:")
        lines.append(f"    ob.location = ({x:.6f}, {y:.6f}, {z:.6f})")
    t = bpy.data.texts.get(TEXT_NAME) or bpy.data.texts.new(TEXT_NAME)
    t.clear()
    t.write("\n".join(lines) + "\n")
    return len(offs)
