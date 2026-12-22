# -*- coding: utf-8 -*-
"""
core/normalizer.py — Blender판 정규화 모듈.

· normalize_transforms : ① 계층 검사 직전에 항상 실행되는 트랜스폼 강제 정규화.
  Armature와 바인딩된 메시를 "Z-up, 미터, 오브젝트 트랜스폼 없음" 상태로 만든다.
· mixamo_rename        : ② 컴포넌트 분석 직전에 Mixamo 리그일 때 자동 실행되는
  이름 변경(Maya판 rig_normalizers.mixamo_rename_rig + 분석기에 있던
  Hips→Pelvis 이름 변경을 합친 것).

③ 플랫폼 정규화(오리엔트 초기화)는 아직 이식하지 않았다.
"""
from __future__ import annotations

import re
from typing import Callable, Dict, List, Optional

import math

import bpy
from mathutils import Matrix


def tr(text, **kw):
    try:
        from ...common.i18n import tr as _tr
        return _tr(text, **kw)
    except Exception:  # noqa: BLE001
        try:
            return text.format(**kw) if kw else text
        except Exception:  # noqa: BLE001
            return text


LogFn = Callable[[str], None]


def _nolog(msg: str) -> None:
    pass


MARK_NORMALIZED = "riso_normalized"
MARK_PLATFORM = "riso_platform"          # "mixamo" 등
MARK_MIXAMO_RENAMED = "riso_mixamo_renamed"
MARK_MIXAMO_GENERALIZED = "riso_mixamo_generalized"
MARK_MIXAMO_RIG = "mixamoRig"            # 분석기가 읽는 마커(Maya판 루트 null의 mixamoRig와 같은 뜻)

_EPS = 1e-5


def _is_identity(m: Matrix) -> bool:
    ident = Matrix.Identity(4)
    return all(abs(m[i][j] - ident[i][j]) < _EPS for i in range(4) for j in range(4))


def find_bound_meshes(arm) -> List[bpy.types.Object]:
    """이 Armature를 Armature 모디파이어로 참조하거나, 자식으로 달린 메시."""
    out = []
    for ob in bpy.data.objects:
        if ob.type != 'MESH':
            continue
        uses_mod = any(m.type == 'ARMATURE' and m.object == arm for m in ob.modifiers)
        if uses_mod or ob.parent == arm:
            out.append(ob)
    return out


def is_mixamo_rig(arm) -> bool:
    """정규화 전에 Mixamo 리그인지 미리 판단(분석기와 같은 기준: 이름에 mixamorig)."""
    if arm.get(MARK_PLATFORM) == "mixamo":
        return True
    return any("mixamorig" in b.name.lower() for b in arm.data.bones)


def _is_posed(pb) -> bool:
    return (pb.location.length > _EPS or abs(pb.scale[0] - 1) > _EPS
            or abs(pb.scale[1] - 1) > _EPS or abs(pb.scale[2] - 1) > _EPS
            or pb.rotation_quaternion.angle > _EPS
            or any(abs(v) > _EPS for v in pb.rotation_euler)
            or abs(pb.rotation_axis_angle[0]) > _EPS)


def needs_transform_apply(arm) -> bool:
    if not _is_identity(arm.matrix_world):
        return True
    return any(not _is_identity(m.matrix_world) for m in find_bound_meshes(arm))


# ─────────────────────────────────────────────────────────────
#  트랜스폼 강제 정규화
# ─────────────────────────────────────────────────────────────
def normalize_transforms(arm, log: LogFn = _nolog, keep_pose: bool = False) -> Dict[str, object]:
    """Armature와 바인딩된 메시의 오브젝트 트랜스폼을 데이터에 적용한다.

    Object Mode에서 호출해야 한다(오퍼레이터가 보장).
    이미 정규화된 리그는 아무것도 바꾸지 않고 통과한다.

    keep_pose=True(Mixamo): 키로 잡혀 있던 T-pose를 초기화하지 않고 그대로 둔다
    (Maya판 mixamo_clear_keys가 키를 지운 뒤 값을 복원하는 것과 같은 효과).
    그 T-pose는 ③ Mixamo 스켈레톤 일반화(bake_pose_as_rest)에서 바인드 포즈로 굳힌다.
    """
    report = {"applied": False, "action_unlinked": False, "pose_reset": False,
              "made_single_user": 0, "warnings": [], "meshes": 0}
    meshes = find_bound_meshes(arm)
    report["meshes"] = len(meshes)

    # 1) 애니메이션 분리 — 액션은 지우지 않고 연결만 해제
    ad = arm.animation_data
    if ad is not None and ad.action is not None:
        _name = ad.action.name
        # 아무도 쓰지 않는 액션은 파일 저장 시 버려지므로 Fake User로 붙잡아 둔다
        ad.action.use_fake_user = True
        ad.action = None
        report["action_unlinked"] = True
        log(tr("애니메이션 액션 연결 해제: {p0} (액션 자체는 파일에 남아 있습니다)", p0=_name))

    # 2) 포즈 — 일반 리그는 레스트로 되돌리고, Mixamo는 T-pose를 유지한다
    _moved = sum(1 for pb in arm.pose.bones if _is_posed(pb))
    if keep_pose:
        report["pose_kept"] = _moved
        if _moved:
            log(tr("Mixamo T-pose 유지: {p0}개 본에 키로 잡혀 있던 포즈를 그대로 두었습니다. "
                   "③ 일반화에서 바인드 포즈로 굳힙니다", p0=_moved))
    else:
        for pb in arm.pose.bones:
            pb.location = (0.0, 0.0, 0.0)
            pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
            pb.rotation_euler = (0.0, 0.0, 0.0)
            pb.rotation_axis_angle = (0.0, 0.0, 1.0, 0.0)
            pb.scale = (1.0, 1.0, 1.0)
        if _moved:
            report["pose_reset"] = True
            log(tr("포즈 초기화: {p0}개 본을 레스트 상태로 되돌렸습니다", p0=_moved))

    if not needs_transform_apply(arm):
        arm[MARK_NORMALIZED] = True
        return report

    # 3) 경고 검사 — 음수·비균등 스케일
    for ob in [arm] + meshes:
        s = ob.matrix_world.to_scale()
        if ob.matrix_world.determinant() < 0:
            report["warnings"].append(ob.name)
            log(tr("경고: {p0}에 음수 스케일이 있습니다. 적용 후 본 roll이 뒤집혀 있을 수 있습니다", p0=ob.name))
        elif max(s) - min(s) > 1e-4 * max(abs(max(s)), 1e-8):
            report["warnings"].append(ob.name)
            log(tr("경고: {p0}에 비균등 스케일이 있습니다", p0=ob.name))

    # 4) 공유 데이터 분리 — 여러 오브젝트가 같은 데이터를 쓰면 적용이 다른 오브젝트까지 번진다
    if arm.data.users > 1:
        arm.data = arm.data.copy()
        report["made_single_user"] += 1
    for ob in meshes:
        if ob.data.users > 1:
            ob.data = ob.data.copy()
            report["made_single_user"] += 1
    if report["made_single_user"]:
        log(tr("공유 데이터 {p0}개를 단일 사용자로 분리했습니다", p0=report["made_single_user"]))

    # 5) 적용 — 월드 행렬을 먼저 모두 잡아 둔 뒤 데이터에 굽는다
    arm_world = arm.matrix_world.copy()
    mesh_world = {ob.name: ob.matrix_world.copy() for ob in meshes}

    arm.data.transform(arm_world)
    if keep_pose:
        # 포즈 본의 이동값은 본 로컬 공간 단위라, 아마추어를 0.01배 하면 같이 줄여야 자세가 유지된다
        s = abs(arm_world.to_3x3().determinant()) ** (1.0 / 3.0)
        if abs(s - 1.0) > _EPS:
            for pb in arm.pose.bones:
                pb.location = pb.location * s
    if arm.parent is not None:
        log(tr("{p0}의 부모 연결을 해제했습니다", p0=arm.name))
        arm.parent = None
    arm.matrix_world = Matrix.Identity(4)

    for ob in meshes:
        ob.data.transform(mesh_world[ob.name], shape_keys=True)
        if ob.parent is not None and ob.parent != arm:
            log(tr("{p0}의 부모 연결을 해제했습니다", p0=ob.name))
            ob.parent = None
        ob.matrix_parent_inverse = Matrix.Identity(4)
        ob.matrix_basis = Matrix.Identity(4)
        ob.data.update()

    arm[MARK_NORMALIZED] = True
    report["applied"] = True
    log(tr("트랜스폼 정규화 완료: Armature 1개, 메시 {p0}개", p0=len(meshes)))
    return report


# ─────────────────────────────────────────────────────────────
#  Mixamo 이름 변경 (② 직전 자동)
# ─────────────────────────────────────────────────────────────
MIXAMO_BASE_RENAME_MAP = {
    "Spine": "spine_01", "Spine1": "spine_02", "Spine2": "spine_03",
    "Neck": "neck", "Head": "head", "HeadTop_End": "head_end",
    "Shoulder": "clavicle", "Arm": "upperArm", "ForeArm": "foreArm", "Hand": "hand",
    "UpLeg": "thigh", "Leg": "calf", "Foot": "foot",
    "ToeBase": "toe", "Toe_End": "toe_end",
}
MIXAMO_FINGER_RE = re.compile(r"(?i)^Hand(Thumb|Index|Middle|Ring|Pinky)([1-4])$")
_SIDE_PREFIX_RE = re.compile(r"(?i)^(left|right)[_.]?")
_SIDE_SUFFIX_RE = re.compile(r"(?i)(?:[_.](l|r)|(left|right))$")


def _short(name: str) -> str:
    return name.split("|")[-1].split(":")[-1]


def mixamo_new_name(bone_name: str, guess_side: Callable[[str], str]) -> Optional[str]:
    """Maya판 mixamo_rename_rig와 같은 규칙으로 새 이름을 계산. 대상이 아니면 None."""
    short = _short(bone_name)
    if short == "Hips":
        return "Pelvis"   # Maya판에서는 분석기 check_hierarchy가 하던 처리
    side = guess_side(short)
    sfx = f"_{side.lower()}" if side in ("L", "R") else ""
    bare = _SIDE_PREFIX_RE.sub("", _SIDE_SUFFIX_RE.sub("", short))
    m = MIXAMO_FINGER_RE.match(bare)
    if m:
        finger, seg = m.group(1).lower(), int(m.group(2))
        return f"{finger}{sfx}_end" if seg == 4 else f"{finger}{sfx}_{seg:02d}"
    if bare in MIXAMO_BASE_RENAME_MAP:
        base = MIXAMO_BASE_RENAME_MAP[bare]
        return base if bare.startswith(("Spine", "Neck", "Head")) else f"{base}{sfx}"
    return None


def mixamo_rename(arm, guess_side: Callable[[str], str], log: LogFn = _nolog) -> Dict[str, str]:
    """Mixamo 본 이름을 우리 관례 이름으로 바꾼다. {옛 이름: 새 이름}을 반환.

    Object/Pose Mode에서 호출. 바인딩된 메시의 버텍스 그룹도 같은 이름으로 맞춘다
    (Blender가 이미 바꿨으면 건너뛴다).
    """
    bones = arm.data.bones
    plan = []
    for b in bones:
        new = mixamo_new_name(b.name, guess_side)
        if new and new != b.name:
            plan.append((b.name, new))

    meshes = find_bound_meshes(arm)
    done: Dict[str, str] = {}
    for old, new in plan:
        if new in bones:
            log(tr("Mixamo 리네이밍: {p0}이 이미 존재해 {p1} 건너뜀", p0=new, p1=old))
            continue
        bones[old].name = new
        for ob in meshes:
            vg = ob.vertex_groups.get(old)
            if vg is not None and ob.vertex_groups.get(new) is None:
                vg.name = new
        done[old] = new

    arm[MARK_PLATFORM] = "mixamo"
    arm[MARK_MIXAMO_RENAMED] = True
    if done:
        log(tr("Mixamo 리그 감지 — {p0}개 조인트 리네이밍", p0=len(done)))
    return done


# ─────────────────────────────────────────────────────────────
#  스킨 본 접두사(DEF- · Def_ · def. · Deform_ …) 정리 — ① 계층 검사 시작 시(Blender판 전용)
#  다른 리그에서 넘어온 뼈대는 스킨 본 이름 앞에 접두사가 붙어 골반(^pelvis$)·머리(^head$)를 못 찾고
#  엔진에도 접두사째 넘어간다. 뒤에 - _ . 이 붙은 것만(Default 같은 이름은 그대로).
# ─────────────────────────────────────────────────────────────
MARK_PREFIX_STRIPPED = "riso_prefix_stripped"
DEF_PREFIX_RE = re.compile(r"(?i)^(?:deform|def)[-_.]")
DEF_PREFIX_MIN_COUNT = 3          # 이만큼 이상 붙어 있고
DEF_PREFIX_MIN_SHARE = 0.30       # 전체의 이 비율 이상일 때만(어쩌다 하나 붙은 건 무시)


def def_prefix_plan(arm):
    """[(옛 이름, 새 이름)] — 조건이 안 되면 빈 목록."""
    names = [b.name for b in arm.data.bones]
    hits = [n for n in names if DEF_PREFIX_RE.match(n) and DEF_PREFIX_RE.sub("", n, count=1)]
    if len(hits) < DEF_PREFIX_MIN_COUNT or len(hits) < DEF_PREFIX_MIN_SHARE * max(len(names), 1):
        return []
    return [(n, DEF_PREFIX_RE.sub("", n, count=1)) for n in hits]


def strip_def_prefix(arm, log: LogFn = _nolog) -> Dict[str, str]:
    """스킨 본 접두사를 지운다(본 이름 + 바인딩된 메시의 버텍스 그룹). {옛 이름: 새 이름}.
    애니메이션 경로·컨스트레인트 대상은 Blender가 본 이름을 바꿀 때 함께 바꾼다. Object Mode에서 호출."""
    plan = def_prefix_plan(arm)
    if not plan:
        return {}
    bones = arm.data.bones
    meshes = find_bound_meshes(arm)
    done: Dict[str, str] = {}
    for old, new in plan:
        if new in bones:
            log(tr("접두사 정리: {p0}이 이미 있어 {p1}은 그대로 둡니다", p0=new, p1=old))
            continue
        bones[old].name = new
        for ob in meshes:
            vg = ob.vertex_groups.get(old)
            if vg is not None and ob.vertex_groups.get(new) is None:
                vg.name = new
        done[old] = new
    prefixes = sorted({DEF_PREFIX_RE.match(o).group(0) for o in done})
    arm[MARK_PREFIX_STRIPPED] = ", ".join(prefixes)
    if done:
        log(tr("스킨 본 접두사 {p0} 감지 — {p1}개 본 이름 정리", p0=" · ".join("'%s'" % p for p in prefixes), p1=len(done)))
    return done


# ─────────────────────────────────────────────────────────────
#  root 본 강제 — ① 계층 검사(Blender판). Maya판이 골반만 있을 때 root 널을 만들던 것과 같은 자리.
#  골반(또는 COG)이 최상위 본이면, 월드 원점에 웨이트 없는 'root' 본을 만들고 최상위 본들을 그 아래로.
#  엔진(언리얼 마네킹 구조 root → pelvis)에서 루트 모션이 늘 root 본에 담기게 한다.
# ─────────────────────────────────────────────────────────────
ROOT_BONE = "root"
ROOT_BONE_LEN = 0.25              # 골반 높이 × 이 비율(최소 5cm)


def root_bone_plan(arm):
    """[다시 부모를 줄 최상위 본] — 골반·COG 패턴의 최상위 본이 없거나 이미 'root'가 있으면 None."""
    from .skeleton_analyzer import _COG_PAT, _PELVIS_PAT, SkeletonAnalyzer
    short = SkeletonAnalyzer._short_name
    bones = arm.data.bones
    tops = [b for b in bones if b.parent is None]
    if not any(_PELVIS_PAT.match(short(b.name)) or _COG_PAT.match(short(b.name)) for b in tops):
        return None
    if ROOT_BONE in bones:
        return None
    return [b.name for b in tops]


def ensure_root_bone(arm, log: LogFn = _nolog):
    """골반이 최상위 본이면 root 본을 만든다(웨이트 없음, 원점·회전 0, +Y 방향). 만든 본 이름 또는 None.
    Object Mode에서 호출(① 트랜스폼 정규화 뒤 — 아마추어 공간 = 월드)."""
    tops = root_bone_plan(arm)
    if not tops:
        return None
    import bpy
    hz = max((arm.data.bones[t].head_local.z for t in tops), default=0.0)
    length = max(0.05, hz * ROOT_BONE_LEN)
    prev = bpy.context.view_layer.objects.active
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        E = arm.data.edit_bones
        rb = E.new(ROOT_BONE)
        rb.head, rb.tail, rb.roll = (0.0, 0.0, 0.0), (0.0, length, 0.0), 0.0
        rb.use_deform = True                     # 스킨 뼈대 본(웨이트는 넣지 않음) — 엔진에 함께 나간다
        for t in tops:
            E[t].use_connect = False
            E[t].parent = rb
        cols = [c for t in tops for c in arm.data.edit_bones[t].collections][:1]
        for c in cols:
            c.assign(rb)
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')
        bpy.context.view_layer.objects.active = prev
    arm[MARK_ROOT_ADDED] = True
    log(tr("root 본 추가: 골반이 최상위 본이라 원점에 웨이트 없는 '{p0}' 본을 만들고 {p1}개 본을 그 아래로 옮겼습니다",
           p0=ROOT_BONE, p1=len(tops)))
    return ROOT_BONE


MARK_ROOT_ADDED = "riso_root_added"


# ─────────────────────────────────────────────────────────────
#  ③ Mixamo 스켈레톤 일반화 — 현재 포즈(T-pose)를 바인드 포즈로 굳힌다
# ─────────────────────────────────────────────────────────────
class GeneralizeError(RuntimeError):
    pass


def _armature_mods(ob, arm):
    return [m for m in ob.modifiers if m.type == 'ARMATURE' and m.object == arm]


def _evaluated_coords(ob, depsgraph):
    ev = ob.evaluated_get(depsgraph)
    me = ev.to_mesh()
    try:
        co = [0.0] * (len(me.vertices) * 3)
        me.vertices.foreach_get("co", co)
        return co
    finally:
        ev.to_mesh_clear()


def _bake_mesh(ob, arm, log: LogFn) -> int:
    """메시 하나에 지금 아마추어 변형을 굽는다. 셰이프 키도 키마다 따로 굽는다.

    Armature 모디파이어를 '적용'하지 않고(셰이프 키가 있으면 Blender가 막음),
    이 아마추어의 변형만 켠 상태로 평가한 정점 위치를 메시와 각 셰이프 키에 써 넣는다.
    위상(정점 수)이 바뀌는 모디파이어가 Armature보다 앞에 있으면 굽지 않는다.
    """
    mods = list(ob.modifiers)
    arm_mods = _armature_mods(ob, arm)
    if not arm_mods:
        return 0
    first = mods.index(arm_mods[0])
    saved = [(m, m.show_viewport) for m in mods]
    saved_sk = (ob.show_only_shape_key, ob.active_shape_key_index)
    n_vert = len(ob.data.vertices)
    try:
        # 이 아마추어 변형(과 그 앞의 변형)만 켠다 — 뒤쪽 모디파이어는 굽지 않는다
        for i, m in enumerate(mods):
            m.show_viewport = (i <= first) and (m.type != 'ARMATURE' or m.object == arm)
        keys = ob.data.shape_keys.key_blocks if ob.data.shape_keys else None
        results = []
        if keys:
            ob.show_only_shape_key = True     # 키 하나만 값 1로 보이게 해서 키마다 평가
            for i in range(len(keys)):
                ob.active_shape_key_index = i
                bpy.context.view_layer.update()
                results.append(_evaluated_coords(ob, bpy.context.evaluated_depsgraph_get()))
        else:
            bpy.context.view_layer.update()
            results.append(_evaluated_coords(ob, bpy.context.evaluated_depsgraph_get()))
        for co in results:
            if len(co) != n_vert * 3:
                raise GeneralizeError(tr("{p0}: Armature 앞에 정점 수를 바꾸는 모디파이어가 있어 굽지 못했습니다",
                                         p0=ob.name))
    finally:
        for m, v in saved:
            m.show_viewport = v
        ob.show_only_shape_key, ob.active_shape_key_index = saved_sk

    ob.data.vertices.foreach_set("co", results[0])
    if keys:
        for kb, co in zip(keys, results):
            kb.data.foreach_set("co", co)
    ob.data.update()
    return len(keys) - 1 if keys else 0   # Basis 제외


def bake_pose_as_rest(arm, log: LogFn = _nolog) -> Dict[str, int]:
    """현재 포즈를 새 레스트(바인드) 포즈로 만든다. Maya판 mixamo_fix_orient의
    "현재 자세로 메시를 굽고 재바인딩"에 해당한다.

      1) 바인딩된 메시마다 현재 변형을 정점(과 셰이프 키)에 굽는다
      2) Apply Pose as Rest Pose — 본의 레스트를 현재 포즈로, 포즈는 0으로
    Armature 모디파이어와 버텍스 그룹(웨이트)은 그대로 남는다. 새 레스트에서 포즈가
    0이므로 화면상 자세는 바뀌지 않는다. Object Mode에서 호출.
    """
    meshes = [ob for ob in find_bound_meshes(arm) if _armature_mods(ob, arm)]
    posed = sum(1 for pb in arm.pose.bones if _is_posed(pb))
    report = {"meshes": len(meshes), "shape_keys": 0, "posed": posed}

    for ob in meshes:
        report["shape_keys"] += _bake_mesh(ob, arm, log)

    view_layer = bpy.context.view_layer
    prev_active = view_layer.objects.active
    view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='POSE')
    try:
        bpy.ops.pose.armature_apply(selected=False)
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')
        if prev_active is not None:
            view_layer.objects.active = prev_active

    arm[MARK_MIXAMO_GENERALIZED] = True
    log(tr("Mixamo 스켈레톤 일반화 완료: 포즈가 걸린 본 {p0}개를 바인드 포즈로 굳혔습니다 "
           "(메시 {p1}개, 셰이프 키 {p2}개)", p0=posed, p1=len(meshes), p2=report["shape_keys"]))
    return report


# ─────────────────────────────────────────────────────────────
#  ③ 오리엔트 규칙 (Maya판 mixamo_fix_orient의 재오리엔트 목록 + 손가락 손 기준)
#
#  대응 원칙(결정 사항):
#   · Blender 본은 Y가 뼈 방향으로 고정 → Maya 규칙의 "굽힘 축"(Preferred Angle Y)을
#     Blender의 X로 옮긴다. 그래서 팔꿈치·무릎·손가락·발목이 모두 X 회전으로 굽는다.
#     축 대응: Blender X = Maya Y, Blender Y = Maya X(뼈 방향), Blender Z = −Maya Z.
#   · 좌우는 Blender식 거울 대칭(Symmetrize와 같은 결과): 왼쪽 규칙을 정하고,
#     오른쪽은 X 목표 = −(X축 반사), Z 목표 = (X축 반사).
#   · 본의 head·tail(뼈 방향)은 건드리지 않고 roll만 바꾼다 → 포즈가 0이면 메시 불변.
#  Blender 월드: Z 위, 캐릭터 정면 −Y, 캐릭터 왼쪽 +X.
# ─────────────────────────────────────────────────────────────
from mathutils import Vector

MARK_ORIENTED = "riso_orient_rules"
# 오리엔트 규칙 버전 — 규칙을 바꾸면 1 올린다. 리그에 적힌 값이 이보다 작으면 ③이 다시
# 켜져서 새 규칙만 다시 적용할 수 있다(굽기는 반복하지 않음). 0.1.11 = 1(True)
#   2: 엄지 Z 목표를 아래로 뒤집음(실제 Mixamo 캐릭터에서 반대로 확인)
#   3: 엄지도 다른 손가락처럼 X로 굽게 — 2에서 Z가 보던 손바닥 쪽을 X가 맡음
#   4: ③에 바닥 맞추기·본에 붙은 오브젝트 보호 추가(규칙 자체는 같음)
#   5: 손은 하박(foreArm)과 같은 방향·roll — Maya판 hand orientJoint none(부모 축 상속)
ORIENT_RULES_VERSION = 5


def orient_done(arm) -> bool:
    """Mixamo 기준 완료 여부(예전 호출 호환). 플랫폼별은 orient_done_for."""
    return orient_done_for(arm, "mixamo")

_HAND_TILT_MIN_DEG = 10.0     # Maya판 _MIXAMO_HAND_REL_MIN_DEG와 같은 값


def _reflect_x(v: Vector) -> Vector:
    return Vector((-v.x, v.y, v.z))


def _side_target(axis: str, left_target: Vector, side: str) -> Vector:
    """왼쪽 기준 목표 방향을 그 쪽의 목표로. 오른쪽은 Blender 거울 대칭 규칙."""
    if side != "r":
        return left_target
    r = _reflect_x(left_target)
    return -r if axis == "X" else r


def _align_axis(eb, axis: str, target: Vector) -> bool:
    """본의 Y(뼈 방향)는 그대로 두고, X 또는 Z가 target 쪽을 보도록 roll만 정한다."""
    y = (eb.tail - eb.head)
    if y.length < 1e-9:
        return False
    y.normalize()
    t = target - y * target.dot(y)
    if t.length < 1e-6:          # 목표가 뼈 방향과 평행 — 정할 수 없음
        return False
    t.normalize()
    z = t.cross(y) if axis == "X" else t     # X = t 이면 Z = X × Y
    eb.align_roll(z)
    return True


def _hand_frame(eb_map, side):
    """손의 (앞, 가로) 실제 방향. 앞 = 손 → 중지 첫마디, 가로 = 새끼 → 검지 첫마디."""
    hand = eb_map.get(f"hand_{side}")
    mid = eb_map.get(f"middle_{side}_01")
    idx = eb_map.get(f"index_{side}_01")
    pky = eb_map.get(f"pinky_{side}_01")
    if not (hand and mid and idx and pky):
        return None
    f = (mid.head - hand.head)
    l = (idx.head - pky.head)
    if f.length < 1e-9 or l.length < 1e-9:
        return None
    return f.normalized(), l.normalized()


def _basis(f: Vector, l: Vector):
    from mathutils import Matrix
    f = f.normalized()
    l = (l - f * l.dot(f)).normalized()
    n = f.cross(l)
    return Matrix((f, l, n)).transposed()       # 열 = f, l, n


def _hand_tilt(eb_map, side):
    """T-pose 손(앞 ±X, 가로 −Y) 대비 실제 손의 회전. 기울기가 작으면 None."""
    fr = _hand_frame(eb_map, side)
    if fr is None:
        return None
    ideal = _basis(Vector((1.0 if side == "l" else -1.0, 0.0, 0.0)), Vector((0.0, -1.0, 0.0)))
    actual = _basis(*fr)
    rot = actual @ ideal.transposed()
    import math
    ang = math.degrees(rot.to_quaternion().angle)
    return rot if ang >= _HAND_TILT_MIN_DEG else None


def mixamo_orient_rules(eb_map):
    """(본 이름, 축, 목표 방향) 목록. 이름은 ② 이후의 우리 관례 이름."""
    up, right_x, left_x = Vector((0, 0, 1)), Vector((1, 0, 0)), Vector((-1, 0, 0))
    R = []
    # 몸통: Maya spine_01 yxz/xup(+자식) → X는 캐릭터 왼쪽(+X)
    for n in ("Pelvis", "spine_01", "spine_02", "spine_03", "neck", "head", "head_end"):
        R.append((n, "X", right_x))
    for s in ("l", "r"):
        # 다리: Maya thigh·calf xyz/xdown(+자식) → X는 월드 −X(왼쪽 다리 기준)
        for n in ("thigh", "calf", "foot", "toe", "toe_end"):
            R.append((f"{n}_{s}", "X", _side_target("X", left_x, s)))
        # 팔: Maya clavicle_l xyz/yup(+자식), hand none → X는 위(왼팔 기준)
        for n in ("clavicle", "upperArm", "foreArm", "hand"):
            R.append((f"{n}_{s}", "X", _side_target("X", up, s)))
        # 손가락: Maya 손 기준 — X(Maya Y)는 손 가로(새끼 → 검지), 오른쪽은 반대
        fr = _hand_frame(eb_map, s)
        if fr is not None:
            lat = fr[1] if s == "l" else -fr[1]
            for f in ("index", "middle", "ring", "pinky"):
                for seg in ("01", "02", "03", "end"):
                    R.append((f"{f}_{s}_{seg}", "X", lat))
        # 엄지: 굽힘 축 X가 손바닥 쪽(왼손 기준 아래)을 본다 → 다른 손가락처럼 X 회전으로 굽음.
        # (규칙 버전 2까지는 Z가 이 방향이라 Z로 굽었음) 손이 기울었으면 그만큼 돌림
        tx = _side_target("X", -up, s)      # 오른손은 거울 대칭 목표
        tilt = _hand_tilt(eb_map, s)         # 그 손의 T-pose 대비 기울기
        if tilt is not None:
            tx = tilt @ tx
        for seg in ("01", "02", "03", "end"):
            R.append((f"thumb_{s}_{seg}", "X", tx))
    return R


# ─────────────────────────────────────────────────────────────
#  일반 오리엔트 엔진 — 본마다 "향할 곳 + 축 목표"로 레스트를 다시 잡는다
#
#  spec(본 하나) = dict(
#      aim=Vector|None        이 점(다른 본의 head)을 향하도록 꼬리 방향을 바꿈
#      aim_dir=Vector|None    이 방향을 향하도록
#      like_parent=bool       부모와 같은 방향·roll (Maya판 none)
#      x=Vector|None          X축 목표 / z=Vector|None  Z축 목표)
#  head는 절대 움직이지 않는다 → 관절 위치·메시 변형은 그대로.
#  연결된 본은 적용 동안 풀었다가, 위치가 맞는 것만 다시 연결한다.
# ─────────────────────────────────────────────────────────────
MARK_ORIENT_PLATFORM = "riso_orient_platform"
# Custom 규칙 버전 — 2: root 본을 눕혀 로컬 Z가 위(월드 축과 같은 방향)
#                    3: root 길이를 pelvis 높이의 1/4로 고정
#                    4: ③에 바닥 맞추기·본에 붙은 오브젝트 보호 추가
# Tripo는 Custom과 같은 규칙(구분할 이름 단서가 없어 Custom으로 합침)
# custom·tripo 5: 손가락 굽힘 평면 보정 조건 강화(FINGER_BEND_MIN_DEG·FINGER_BEND_MAX_DEV_DEG)
# custom·tripo·biped 6: 언리얼 IK 본 정리(IK root = root 자리·방향, 자손 = IK root 방향, 바닥 맞추기에서 IK root 제외)
# custom·tripo·biped·game 7: 네 손가락의 굽힘 평면 보정을 7°부터(엄지는 15° 그대로)
RULE_VERSIONS = {"mixamo": ORIENT_RULES_VERSION, "custom": 7, "tripo": 7, "biped": 7,
                 "game": 7}   # Biped = Custom 규칙(③에서 이름만 먼저) · 게임 에셋 = Biped 흐름
ROOT_LENGTH_RATIO = 0.25          # root 본 길이 = pelvis(또는 COG) 높이 × 이 값


# 최상위 노드 업벡터(Maya판 rbUpAxis) — ③에서 스킨 뼈대 오브젝트에 기록. Z(Unreal, 기본) / Y(Unity)
MARK_UP_AXIS = "rbUpAxis"


def up_axis_pref() -> str:
    """애드온 환경설정의 업벡터(마지막 선택). 못 읽으면 Z."""
    try:
        from ...common import ROOT as pkg
        addon = bpy.context.preferences.addons.get(pkg)
        v = addon.preferences.up_axis if addon else "Z"
    except (AttributeError, ImportError):
        v = "Z"
    return v if v in ("Z", "Y") else "Z"


# 굽힘 축(세컨더리, 실험) — ③에서 규칙으로 방향을 정한 본의 roll에 Y축 둘레 회전을 더해 바꾼다.
# 기본 +X(오프셋 0). 뼈 방향(Y)·head·tail은 그대로라 레스트 메시는 변하지 않는다.
MARK_BEND = "riso_bend_axis"
BEND_CODES = ("PX", "NX", "PZ", "NZ")
_BEND_DEG = {"PX": 0.0, "NX": 180.0, "PZ": 90.0, "NZ": -90.0}


def bend_pref() -> str:
    try:
        from ...common import ROOT as pkg
        addon = bpy.context.preferences.addons.get(pkg)
        v = addon.preferences.bend_axis if addon else "PX"
    except (AttributeError, ImportError):
        v = "PX"
    return v if v in BEND_CODES else "PX"


def bend_of(arm) -> str:
    """이 뼈대가 ③을 거칠 때 쓴 굽힘 축(표식이 없으면 예전 파일 = +X)."""
    v = str(arm.get(MARK_BEND, "PX")) if arm is not None else "PX"
    return v if v in BEND_CODES else "PX"


def bend_axis(code):
    """→ (축 글자, 부호, 축 번호): +X → ('X', 1, 0), −Z → ('Z', -1, 2)."""
    letter = "Z" if code in ("PZ", "NZ") else "X"
    return letter, (-1.0 if code in ("NX", "NZ") else 1.0), (2 if letter == "Z" else 0)


def bend_remap(code):
    """+X 기준의 X·Z 축이 이 굽힘 축 뼈대에서 어느 축·부호인지 → {"x": (번호, 부호), "z": (번호, 부호)}.
    roll에 Y축 둘레 φ를 더하면(새 축 = 옛 축 · Rot_Y(φ)): +X φ0 / −X φ180 (X·Z 반전) /
    +Z φ90 (옛 X = 새 Z, 옛 Z = −새 X) / −Z φ−90 (옛 X = −새 Z, 옛 Z = 새 X)."""
    return {"PX": {"x": (0, 1.0), "z": (2, 1.0)}, "NX": {"x": (0, -1.0), "z": (2, -1.0)},
            "PZ": {"x": (2, 1.0), "z": (0, -1.0)}, "NZ": {"x": (2, -1.0), "z": (0, 1.0)}}[code]


def fk_axmap(skel):
    """손가락·Addbone FK_R{x,y,z} 속성 → Blender 회전 채널 + 회전 순서.
    속성 글자 = 그 본의 Blender 로컬 축 그대로(FK_Rx → 로컬 X, FK_Ry → 로컬 Y, FK_Rz → 로컬 Z, 부호 +).
    그래서 굽힘 축이 +X면 FK_Rx, +Z면 FK_Rz로 굽는다. 회전 순서는 뜻 기준(비틀기 Y → 굽힘 → 옆)."""
    rm = bend_remap(bend_of(skel))
    xi, zi = rm["x"][0], rm["z"][0]
    axmap = {"x": (0, 1.0), "y": (1, 1.0), "z": (2, 1.0)}
    return axmap, "Y" + "XYZ"[xi] + "XYZ"[zi]


def bend_label(code) -> str:
    return {"PX": "+X", "NX": "−X", "PZ": "+Z", "NZ": "−Z"}[code]


def up_axis_of(arm) -> str:
    """이 뼈대가 ③을 거칠 때 쓴 업벡터(표시가 없으면 예전 파일 = Z)."""
    v = str(arm.get(MARK_UP_AXIS, "Z"))
    return v if v in ("Z", "Y") else "Z"


def root_axes(up_axis: str):
    """root 관례 본(root·언리얼 IK 본)의 (길이 방향, Z축) — 아마추어 공간.
    Z: 눕힘(길이 +Y, Z 위) — 기본 FBX 내보내기에서 최상위 Null이 Rx −90, 본은 그 아래 회전 0.
    Y: 세움(길이 위, Z = −Y) — 엔진용 FBX 내보내기(Y)에서 최상위 Null 회전 0, 본도 회전 0."""
    if up_axis == "Y":
        return Vector((0.0, 0.0, 1.0)), Vector((0.0, -1.0, 0.0))
    return Vector((0.0, 1.0, 0.0)), Vector((0.0, 0.0, 1.0))


def orient_done_for(arm, platform: str) -> bool:
    done_pf = str(arm.get(MARK_ORIENT_PLATFORM, "mixamo"))   # 표시가 없으면 예전(Mixamo) 파일
    return (done_pf == platform
            and int(arm.get(MARK_ORIENTED, 0)) >= RULE_VERSIONS.get(platform, 1 << 30)
            and up_axis_of(arm) == up_axis_pref()           # 업벡터를 바꿨으면 ③ 다시
            and bend_of(arm) == bend_pref())                 # 굽힘 축을 바꿨어도 ③ 다시


def _hierarchy_order(ebs):
    out, stack = [], [b for b in ebs if b.parent is None][::-1]
    while stack:
        b = stack.pop()
        out.append(b)
        stack.extend(list(b.children)[::-1])
    return out


def apply_orient_specs(arm, specs_fn, platform: str, log: LogFn = _nolog, bend: str = "PX") -> Dict[str, int]:
    view_layer = bpy.context.view_layer
    view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    done, skipped, unlinked = 0, [], 0
    try:
        ebs = arm.data.edit_bones
        eb_map = {b.name: b for b in ebs}
        heads = {b.name: b.head.copy() for b in ebs}
        connected = {b.name for b in ebs if b.use_connect}
        for b in ebs:
            b.use_connect = False
        specs = specs_fn(eb_map)
        phi = math.radians(_BEND_DEG.get(bend, 0.0))
        for eb in _hierarchy_order(ebs):
            sp = specs.get(eb.name)
            if sp is None:
                continue
            length = max(eb.length, 1e-4)
            d = None
            if sp.get("like_parent") and eb.parent is not None:
                p = eb.parent
                d = (p.tail - p.head).normalized()
            elif sp.get("aim") is not None:
                v = sp["aim"] - eb.head
                if v.length > 1e-6:
                    # 다음 관절을 향하는 본은 꼬리를 그 관절에 정확히 — Blender IK는 본 구간을
                    # 그대로 쓰므로, 일반 Blender 리그처럼 관절에서 관절까지가 되게
                    d, length = v.normalized(), v.length
            elif sp.get("aim_dir") is not None:
                d = sp["aim_dir"].normalized()
            if sp.get("length"):
                length = sp["length"]
            if d is not None:
                eb.tail = eb.head + d * length
            if sp.get("like_parent") and eb.parent is not None:
                eb.align_roll(eb.parent.z_axis)
                done += 1
                continue
            ok = True
            if sp.get("x") is not None:
                ok = _align_axis(eb, "X", sp["x"])
            elif sp.get("z") is not None:
                ok = _align_axis(eb, "Z", sp["z"])
            if ok and phi and not sp.get("fixed"):
                # 굽힘 축 선택(실험): 규칙이 정한 축을 Y 둘레로 돌림. 부모를 따르는 본(like_parent)은 이미 돌린
                # 부모 축을 물려받으므로 여기서 또 돌리지 않는다. root(fixed)는 업벡터 규칙 방향 그대로
                eb.matrix = eb.matrix @ Matrix.Rotation(phi, 4, 'Y')
            if ok:
                done += 1
            else:
                skipped.append(eb.name)
        # head가 그대로인지 확인하고, 원래 연결돼 있던 본은 위치가 맞으면 다시 연결
        for b in ebs:
            b.head = heads[b.name]
        for n in connected:
            b = eb_map[n]
            if b.parent is not None and (b.parent.tail - b.head).length < 1e-5:
                b.use_connect = True
            else:
                unlinked += 1
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')
    arm[MARK_ORIENTED] = RULE_VERSIONS[platform]
    arm[MARK_ORIENT_PLATFORM] = platform
    arm[MARK_BEND] = bend if bend in BEND_CODES else "PX"
    log(tr("오리엔트 규칙 적용: {p0}개 본 (굽힘 축 {p1}, 좌우 거울 대칭)", p0=done, p1=bend_label(arm[MARK_BEND])))
    if unlinked:
        log(tr("연결(Connected)을 풀어 둔 본 {p0}개: 꼬리 방향이 바뀌어 자식 관절과 떨어졌습니다. "
               "관절 위치는 그대로입니다", p0=unlinked))
    if skipped:
        log(tr("경고: 오리엔트 규칙을 정할 수 없어 건너뛴 본: {p0}", p0=", ".join(skipped)))
    return {"done": done, "skipped": len(skipped), "unlinked": unlinked}


def mixamo_specs(eb_map):
    """Mixamo 규칙(roll만)을 spec 형식으로. 손은 Maya판 orientJoint none처럼 하박 축을 그대로
    상속한다(방향·roll 모두 부모와 같게 — Custom 규칙과 같은 처리)."""
    out = {}
    for name, axis, target in mixamo_orient_rules(eb_map):
        out[name] = {"x": target} if axis == "X" else {"z": target}
    for s in ("l", "r"):
        if f"hand_{s}" in eb_map:
            out[f"hand_{s}"] = {"like_parent": True}
    return out


# ── Custom (Maya판 _custom_orient_rules 이식, 역할 기반) ──
# Maya 월드(Y 위, 정면 +Z) → Blender 월드(Z 위, 정면 −Y): (x, y, z) → (x, −z, y). 회전이라 외적 보존.
_SAO_B = {"xup": Vector((1, 0, 0)), "xdown": Vector((-1, 0, 0)),
          "yup": Vector((0, 0, 1)), "ydown": Vector((0, 0, -1)),
          "zup": Vector((0, -1, 0)), "zdown": Vector((0, 1, 0))}
_C_EYE = re.compile(r"(?i)eye")
_C_END = re.compile(r"(?i)end")
_C_NECK = re.compile(r"(?i)neck")
_C_HEAD = re.compile(r"(?i)head")
_TANGENT_KEYS = ("skirt", "dress", "hair")
# ── 손가락 굽힘 평면 보정 조건(Blender판 조정 — 원복: MIN 4.6, MAX_DEV 180이면 Maya판과 같음) ──
# Maya판 finger_bend_up은 마디 사이 각의 사인이 0.08(약 4.6°)만 넘으면 굽힘 평면 법선을 보조축으로 쓴다.
# 거의 곧게 모델링된 손가락(4~8°)은 그 법선이 모델링 오차에 가까워, 손가락마다 축이 수십 도씩
# 달라지고 엄지는 손바닥 쪽 규칙에서 70°까지 어긋났다(실제 리그 진단). 그래서
#   ① 마디 사이 각이 FINGER_BEND_MIN_DEG 이상(그리고 180 − MIN 이하)일 때만 굽힘 평면을 쓰고
#   ② 그때도 굽힘 법선이 손 기준 축과 FINGER_BEND_MAX_DEV_DEG 넘게 다르면 손 기준 축을 쓴다.
# 네 손가락은 7°부터 — 게임 캐릭터 325명의 왼손에서 7~15° 굽힘은 손 기준 축과 최대 22° 차이로 방향이 튀지 않았고,
# 벌어진 손(검지 8°·축 차이 16°)은 보정이 없으면 굽힐 때 옆으로 쓸렸다. 엄지는 같은 구간에서 38°까지 벌어져 15° 그대로.
FINGER_BEND_MIN_DEG = 7.0
THUMB_BEND_MIN_DEG = 15.0
FINGER_BEND_MAX_DEV_DEG = 45.0       # Maya판: 180(검사 없음)


def _finger_bend_up(up: Vector, pts, thumb=False) -> Vector:
    """Maya판 finger_bend_up — 손가락 굽힘 평면 법선(부호는 up 쪽). 조건(위 상수)을 못 넘으면 up 그대로."""
    import math
    if up is None or not pts or len(pts) < 3 or any(p is None for p in pts[:3]):
        return up
    a, b = pts[1] - pts[0], pts[2] - pts[1]
    if a.length < 1e-6 or b.length < 1e-6:
        return up
    bend = math.degrees(a.angle(b))
    lim = THUMB_BEND_MIN_DEG if thumb else FINGER_BEND_MIN_DEG
    if bend < lim or bend > 180.0 - lim:     # 거의 곧음·거의 되접힘(Maya판과 같음)
        return up
    n = a.cross(b).normalized()
    if n.dot(up) < 0:
        n = -n
    # 손 기준 축과의 차이 — 첫 마디 방향에 수직인 성분끼리 비교
    ad = a.normalized()
    u = up - ad * up.dot(ad)
    if u.length > 1e-6 and math.degrees(n.angle(u)) > FINGER_BEND_MAX_DEV_DEG:
        return up
    return n

def custom_specs_builder(comps, up_axis="Z"):
    """comps: 컴포넌트 dict 목록(type, side, name, notes, joints, sub_joints). 이름은 본 이름.
    up_axis: root 본 방향(root_axes) — Z 눕힘 / Y 세움."""
    def build(eb_map):
        H = lambda n: eb_map[n].head.copy() if n in eb_map else None
        S = {}
        side_of = lambda c: "r" if c["side"] == "R" else "l"
        root_name, root_keep = None, None
        extra_names = {j for c in comps if c["type"] == "extra" for j in c["joints"]}
        hand_of, finger_base = {}, {}
        for c in comps:
            js = c["joints"]
            if c["type"] == "limb" and c["name"] == "arm" and len(js) >= 3:
                hand_of[c["side"]] = js[2]
            elif c["type"] == "finger" and js:
                finger_base.setdefault(c["side"], {})[c["name"].replace("finger_", "")] = js[0]

        def hand_refs(side):
            hand, fb = hand_of.get(side), finger_base.get(side, {})
            seq = [fb[k] for k in ("pinky", "ring", "middle", "index") if k in fb]
            if not hand or len(seq) < 2 or hand not in eb_map:
                return None
            fwd_t = fb.get("middle") or seq[len(seq) // 2]
            across = H(seq[-1]) - H(seq[0])             # 새끼 → 검지
            fwd = H(fwd_t) - H(hand)                     # 손 → 중지
            if across.length < 1e-6 or fwd.length < 1e-6:
                return None
            return across.normalized(), fwd.normalized()

        X_LAT = Vector((1, 0, 0))
        for c in comps:
            t, side, nm, notes, js = c["type"], c["side"], c["name"], c["notes"] or "", c["joints"]
            js = [j for j in js if j in eb_map]
            if not js:
                continue
            s = side_of(c)
            arm_x = _side_target("X", _SAO_B["yup"], s)
            if t == "root":
                if notes in ("pelvis", "COG"):
                    # detach_none — 월드 정렬: 위를 향하고 X는 +X
                    S[js[0]] = {"aim_dir": Vector((0, 0, 1)), "x": X_LAT}
                    if notes == "COG" or root_keep is None:
                        root_keep = js[0]
                else:
                    root_name = js[0]
            elif t == "spine":
                for i, j in enumerate(js):
                    S[j] = ({"aim": H(js[i + 1]), "x": _SAO_B["xup"]} if i < len(js) - 1
                            else {"like_parent": True})
            elif t == "head":
                body = [j for j in js if not (_C_EYE.search(j) or _C_END.search(j))]
                for j in js:
                    if _C_EYE.search(j) or _C_END.search(j):
                        S[j] = {"like_parent": True}
                    elif _C_HEAD.search(j) and not _C_NECK.search(j):
                        S[j] = {"aim_dir": Vector((0, 0, 1)), "x": X_LAT}       # world_align
                    else:
                        i = body.index(j)
                        nxt = body[i + 1] if i + 1 < len(body) else None
                        S[j] = {"aim": H(nxt) if nxt else None, "x": _SAO_B["xup"]}
            elif t == "limb" and nm == "clavicle":
                for j in js:
                    kids = list(eb_map[j].children)
                    S[j] = {"aim": kids[0].head.copy() if kids else None, "x": arm_x}
            elif t == "limb" and nm == "arm":
                for i, j in enumerate(js):
                    S[j] = ({"aim": H(js[i + 1]) if i + 1 < len(js) else None, "x": arm_x}
                            if i < 2 else {"like_parent": True})
            elif t == "limb" and nm == "leg":
                leg_x = _side_target("X", _SAO_B["xdown"], s)
                for i, j in enumerate(js):
                    S[j] = ({"aim": H(js[i + 1]) if i + 1 < len(js) else None, "x": leg_x}
                            if i < 3 else {"aim_dir": Vector((0, -1, 0)), "x": leg_x})  # ball·toe 월드 정렬
            elif t == "finger":
                kind = "thumb" if "thumb" in nm else "finger"
                fallback = _side_target("X", _SAO_B["ydown"] if kind == "thumb" else _SAO_B["zup"], s)
                refs = hand_refs(side)
                if refs is not None:
                    across, fwd = refs
                    up = fwd.cross(across) if kind == "thumb" else (across if side != "R" else -across)
                    up = _finger_bend_up(up, [H(j) for j in js[:3]], kind == "thumb")
                else:
                    up = fallback
                for i, j in enumerate(js):
                    S[j] = ({"aim": H(js[i + 1]), "x": up} if i < len(js) - 1
                            else {"like_parent": True})
                cups = [cj for cj in c.get("sub_joints", []) if cj in eb_map]
                seq = cups + [js[0]]
                for i, cj in enumerate(cups):
                    S[cj] = {"aim": H(seq[i + 1]), "x": up}
            elif t == "twist":
                for j in js:
                    S[j] = {"like_parent": True}
            elif t == "extra":
                key = (nm + " " + " ".join(js)).lower()
                tangent = any(w in key for w in _TANGENT_KEYS)
                for i, j in enumerate(js):
                    if i == len(js) - 1:
                        S[j] = {"like_parent": True}
                        continue
                    if tangent:
                        # 몸 둘레 접선: 체인이 붙은 몸 뼈 중심에서 체인 시작점까지의 수평 방향 × 위
                        anchor = eb_map[js[0]].parent
                        while anchor is not None and anchor.name in extra_names:
                            anchor = anchor.parent
                        r = (H(js[0]) - anchor.head) if anchor is not None else Vector()
                        r.z = 0.0
                        if r.length < 1e-6:
                            r = H(js[-1]) - H(js[0]); r.z = 0.0
                        xt = r.cross(Vector((0, 0, 1))).normalized() if r.length > 1e-6 else X_LAT
                    else:
                        cd = H(js[-1]) - H(js[0])
                        m = Vector((cd.x, cd.z, -cd.y))                 # Maya 좌표로
                        ax = min(range(3), key=lambda k: abs(m[k]))
                        xt = _side_target("X", _SAO_B["xyz"[ax] + "up"], s)
                    S[j] = {"aim": H(js[i + 1]), "x": xt}
        if root_name:
            # root가 실제 본이면 바닥에 눕혀 로컬 축 = 월드 축(X +X, Y +Y, Z 위) — Maya판 root zxy
            # (Z가 주축으로 위)의 의도. root 컨트롤의 이동·회전 값이 그대로 월드 값이 된다.
            S[root_name] = {"aim_dir": root_axes(up_axis)[0], "x": X_LAT, "fixed": True}   # Z: 눕힘 / Y: 세움(굽힘 축 무관)
            if root_keep is not None:
                h = abs(H(root_keep).z - H(root_name).z)
                if h > 1e-4:
                    S[root_name]["length"] = h * ROOT_LENGTH_RATIO
        # 분류되지 않은 본(ik_ 등)은 Maya판처럼 부모 방향
        for n in eb_map:
            if n not in S and eb_map[n].parent is not None:
                S[n] = {"like_parent": True}
        return S
    return build


# ─────────────────────────────────────────────────────────────
#  ③ 마무리 — 본에 붙은 오브젝트 보호, 바닥 맞추기, 검증 (Maya판 1·6·8단계)
# ─────────────────────────────────────────────────────────────
from mathutils import Matrix

GROUND_EPS = 0.0001          # m — Maya판 _GROUND_EPS 0.01cm와 같은 값
GROUND_WEIGHT = 0.5          # Maya판: 발 웨이트가 절반 이상 실린 정점


def skinned_meshes(arm):
    return [ob for ob in bpy.data.objects
            if ob.type == 'MESH' and _armature_mods(ob, arm)]


def protect_record(arm):
    """본에 붙은(부모 종류가 Bone) 오브젝트의 월드 행렬을 기록. 스킨 메시는 제외."""
    skinned = set(skinned_meshes(arm))
    return [(ob, ob.matrix_world.copy()) for ob in bpy.data.objects
            if ob.parent == arm and ob.parent_type == 'BONE' and ob not in skinned]


def protect_restore(records, shift_z: float, log: LogFn = _nolog) -> int:
    """기록한 월드 위치(+바닥 이동량)로 되돌린다. 부모 관계와 오브젝트 자체의
    위치·회전 값은 그대로 두고, 부모 보정 행렬만 다시 계산한다."""
    if not records:
        return 0
    bpy.context.view_layer.update()
    T = Matrix.Translation((0.0, 0.0, shift_z))
    for ob, world_old in records:
        local = ob.matrix_parent_inverse @ ob.matrix_basis
        parent_now = ob.matrix_world @ local.inverted()
        ob.matrix_parent_inverse = parent_now.inverted() @ T @ world_old @ ob.matrix_basis.inverted()
    bpy.context.view_layer.update()
    log(tr("본에 붙은 오브젝트 {p0}개가 본을 따라 그대로 붙어 있도록 위치를 보정했습니다", p0=len(records)))
    return len(records)


def measure_ground(arm, foot_bones, log: LogFn = _nolog, whole_mesh=True):
    """바닥 높이(z). 발 본에 웨이트 0.5 이상 정점 중 최저점, 없으면 메시 전체 최저점.
    whole_mesh=False(게임 에셋)면 메시 전체로 넘어가지 않고 (None, None) — 효과 · 무기 메시가 멀리 있는 경우가 많아서."""
    meshes = skinned_meshes(arm)
    if not meshes:
        return None, None
    low, src = None, tr("발에 붙은 정점")
    for ob in meshes:
        idx = {vg.index for vg in ob.vertex_groups if vg.name in foot_bones}
        if not idx:
            continue
        mw = ob.matrix_world
        for v in ob.data.vertices:
            w = sum(g.weight for g in v.groups if g.group in idx)
            if w >= GROUND_WEIGHT:
                z = (mw @ v.co).z
                if low is None or z < low:
                    low = z
    if low is None and not whole_mesh:
        return None, None
    if low is None:
        src = tr("메쉬 전체(발 웨이트를 못 찾음)")
        for ob in meshes:
            mw = ob.matrix_world
            for v in ob.data.vertices:
                z = (mw @ v.co).z
                if low is None or z < low:
                    low = z
    return low, src


# ─────────────────────────────────────────────────────────────
#  언리얼 IK 본(ik_hand_root·ik_hand_gun·ik_foot_l …) — Maya판 is_ik_bone·ik_layout과 같은 규칙
#  IK root = 이름이 ik_로 시작하고 부모가 root인 본(root가 아마추어 오브젝트면 최상위 본).
#  pelvis 아래의 ik_… 는 IK root가 아님. IK 자손 = IK root 아래 모든 본.
# ─────────────────────────────────────────────────────────────
def is_ik_bone(name: str) -> bool:
    return name.lower().startswith("ik_")


def ik_layout(bones, root_bone):
    """(IK root 이름 목록, IK 자손 이름 목록) — bones는 edit_bones나 bones."""
    roots = [b.name for b in bones if is_ik_bone(b.name)
             and ((b.parent is not None and b.parent.name == root_bone) if root_bone
                  else b.parent is None)]
    desc = []
    for r in roots:
        stack = list(bones[r].children)
        while stack:
            b = stack.pop()
            desc.append(b.name)
            stack.extend(b.children)
    return roots, desc


def align_ik_bones(arm, root_bone, log: LogFn = _nolog, up_axis="Z"):
    """IK root를 root와 같은 자리·방향(root 본이 없으면 아마추어 원점, 길이 +Y·Z 위 — ③ root 규칙과 같은 관례),
    그 자손은 제자리에서 IK root와 같은 방향으로. (IK root 수, 자손 수)를 반환."""
    view_layer = bpy.context.view_layer
    view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        ebs = arm.data.edit_bones
        roots, desc = ik_layout(ebs, root_bone)
        if not roots:
            return 0, 0
        rb = ebs.get(root_bone) if root_bone else None
        if rb is not None:
            head, d, zax, rlen = rb.head.copy(), (rb.tail - rb.head).normalized(), rb.z_axis.copy(), rb.length
        else:
            head, rlen = Vector((0.0, 0.0, 0.0)), None
            d, zax = root_axes(up_axis)
        for n in roots + desc:
            ebs[n].use_connect = False
        for n in roots:
            b = ebs[n]
            b.head = head
            b.tail = head + d * (rlen or max(b.length, 1e-3))
            b.align_roll(zax)
        for n in desc:
            b = ebs[n]
            b.tail = b.head + d * max(b.length, 1e-3)
            b.align_roll(zax)
        log(tr("IK 본: root와 같은 자리·방향 {p0}개({p1}), 같은 방향 자손 {p2}개",
               p0=len(roots), p1=", ".join(roots), p2=len(desc)))
        return len(roots), len(desc)
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')


def ground_align(arm, foot_bones, root_bone, log: LogFn = _nolog, whole_mesh=True) -> float:
    """root 본을 뺀 뼈대와 스킨 메시(셰이프 키 포함)를 위아래로 옮겨 바닥을 z=0에.
    root가 아마추어 오브젝트(가상 null)면 root_bone=None → 본 전체를 옮긴다. 이동량을 반환.
    whole_mesh=False(게임 에셋): 발 정점을 못 찾으면 옮기지 않는다."""
    low, src = measure_ground(arm, set(foot_bones), log, whole_mesh)
    if low is None:
        if not whole_mesh:
            log(tr("바닥 맞추기 — 발에 붙은 정점을 찾지 못해 그대로 둡니다"))
        return 0.0
    if abs(low) < GROUND_EPS:
        log(tr("바닥 맞추기 — 이미 바닥입니다(가장 낮은 점 z={p0:.4f})", p0=low))
        return 0.0
    dz = -low
    view_layer = bpy.context.view_layer
    view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    try:
        ebs = arm.data.edit_bones
        connected = {b.name for b in ebs if b.use_connect}
        for b in ebs:
            b.use_connect = False
        keep = {root_bone} | set(ik_layout(ebs, root_bone)[0])     # IK root는 바닥 기준이라 root에 고정(dz 안 받음)
        for b in ebs:
            if b.name in keep:
                continue
            b.head.z += dz
            b.tail.z += dz
        for n in connected:
            b = ebs[n]
            if b.parent is not None and (b.parent.tail - b.head).length < 1e-5:
                b.use_connect = True
    finally:
        bpy.ops.object.mode_set(mode='OBJECT')
    for ob in skinned_meshes(arm):
        ob.data.transform(Matrix.Translation((0.0, 0.0, dz)), shape_keys=True)
        ob.data.update()
    log(tr("바닥 맞추기 — {p0} 중 가장 낮은 점 z={p1:.4f} → 0 (root를 뺀 뼈대와 바인드를 {p2:+.4f} 이동)",
           p0=src, p1=low, p2=dz))
    return dz


def verify_generalized(arm, root_bone, log: LogFn = _nolog) -> bool:
    ok = True
    for ob in [arm] + skinned_meshes(arm):
        if not _is_identity(ob.matrix_world):
            ok = False
            log(tr("경고: {p0}의 오브젝트 트랜스폼이 깨끗하지 않습니다", p0=ob.name))
    if root_bone and root_bone in arm.data.bones:
        h = arm.data.bones[root_bone].head_local
        if h.length > GROUND_EPS:
            ok = False
            log(tr("경고: root 본이 원점에 있지 않습니다 ({p0:.4f}, {p1:.4f}, {p2:.4f})", p0=h.x, p1=h.y, p2=h.z))
    if ok:
        log(tr("검증: 아마추어·메시 트랜스폼과 root 위치가 정상입니다"))
    return ok


def game_foot_bones(arm, comps):
    """게임 에셋의 발 본 — 다리의 foot · toe와 그 아래 모든 본(발 피부가 보조 본에 실린 경우, 예: 젠존제 Skn_L_Pes_*).
    프랍(무기) 본은 뺀다(발 근처 무기 메시가 바닥을 끌어내리지 않게)."""
    props = {j for c in comps or [] if c["type"] == "prop" for j in c["joints"]}
    out, stack = [], [n for n in foot_bones_from(comps) if n in arm.data.bones]
    while stack:
        n = stack.pop()
        if n in props or n in out:
            continue
        out.append(n)
        stack.extend(c.name for c in arm.data.bones[n].children)
    return out


def foot_bones_from(comps):
    """다리 컴포넌트의 foot·ball·toe(3번째 마디부터). 분석 결과가 없으면 빈 목록."""
    out = []
    for c in comps or []:
        if c["type"] == "limb" and c["name"] == "leg":
            out.extend(c["joints"][2:])
    return out
