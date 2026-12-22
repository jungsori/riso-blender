# -*- coding: utf-8 -*-
"""body_rig/core/game_assets/zzz.py — Zenless Zone Zero 캐릭터 스켈레톤.

1차 34명 FBX로 확인한 구조(2026-12-21, 나머지는 나눠 받는 중):
  Avatar_<Female|Male>_SizeNN_<코드명>_UI -    ← 감싸는 뼈(웨이트 없음) — 삭제
    Bip001 …                                   ← 몸 = 3ds Max Biped(스파인 3, 손가락 Finger0~4, 허벅지는 Pelvis 아래)
    Root -                                     ← Bip001과 형제(원점). Belle · Wise는 휴대폰(Item_PlayerPhone_Model) 아래
  · Cecilia · Hugie는 Bip001 위에 Bone_Root(감싸는 뼈). 같은 이름이 두 번 있어 '.001'이 붙은 뼈(Cecilia의 웨이트 없는
    몸 사본 등)는 몸으로 보지 않는다.
  · 얼굴(소리 결정): Head 아래 얼굴 뼈(Eye · Eyebrow · Mouth · Teeth · Tooth · Lip · Jaw · Cheek · Tongue · Nose ·
    FaceShadow)는 Honkai: Star Rail처럼 컨트롤 없이 뼈만 둔다(삭제 · 이름 변경 없음). 머리카락(…Hair · FaceHair) · 귀는 에드본.
  · 트위스트(소리 결정): 팔다리 아래 Twist 이름 뼈는 가지째 팔다리 트위스트. 'Adv'(Bip001 L Forearm Adv ·
    Skn_L_ForeArm_Adv · Bdy_L_Calf_Adv — 팔다리와 같은 자리의 웨이트 있는 곁가지)는 트위스트의 뿌리.
    10명은 UpperArm · Forearm 자체에 웨이트가 없다(트위스트 · Adv가 피부를 움직임).
  · 무기: Bip001 Prop#(대부분 손 아래 — 원래 부모를 따름) · 이름 규칙 무기 · 메쉬가 직접 붙은 뼈는 프랍.
  · 파일: FBX 7.3(FBX SDK 2020.3.2), Blender 새 임포터로도 열림. 애니메이션 없음, 불러온 자세 = 바인드.
  · 감지: Biped 몸 + 젠존제 표시(Avatar_<Female|Male>_SizeNN_ · Skn_[LRM]_ · Ctr_[LRBF]_Hair · FaceShadowPoint).
"""
import re

from .. import biped
from .honkai3 import _NEUTRAL, _to_bind

GAME = "zzz"
ROOT = "root"
BODY = "Bip001"
MARK_CLEANED = "riso_game_cleaned"
MARK_MESH_PROPS = "riso_mesh_props"

_SIG_RE = re.compile(r"^(?:Avatar_(?:Female|Male)_Size\d+_|Skn_[LRM]_|Ctr_[LRBF]_Hair|FaceShadowPoint$)")
_DUP_RE = re.compile(r"\.\d{3}$")                               # 같은 이름이 겹쳐 Blender가 붙인 꼬리
_FACE_RE = re.compile(r"(?i)eye|brow|mouth|teeth|tooth|lip|jaw|cheek|tongue|nose|face")
_NOT_FACE_RE = re.compile(r"(?i)hair")                          # FaceHair(얼굴 옆 머리카락)는 머리카락
_LIMB_RE = re.compile(r"^Bip\d+ ([LR]) (UpperArm|Forearm|Thigh|Calf)$")
_LIMB_PART = {"UpperArm": "upperArm", "Forearm": "foreArm", "Thigh": "thigh", "Calf": "calf"}
_ADV_RE = re.compile(r"(?i)(?:^|[_ ])adv$")
_HEADS = ("Bip001 Head", "head")                                # ③ 전 · 후 머리 이름


def detect(names) -> bool:
    names = list(names)
    return biped.detect(names) and any(_SIG_RE.match(n) for n in names)


def is_prop(name: str) -> bool:
    from ..skeleton_analyzer import is_prop_bone
    return is_prop_bone(name)


def is_core(name: str) -> bool:
    """몸(Bip001) 뼈 — '.001' 사본은 아님."""
    if _DUP_RE.search(name):
        return False
    m = re.match(r"^(Bip\d+)(?: |$)", name)
    return bool(m and m.group(1) == BODY and (name == BODY or biped.riso_name(name)))


def face_roots(names, parents):
    """머리 바로 아래의 얼굴 뼈(그 아래 전체가 '컨트롤 없음')."""
    return [n for n in names if parents.get(n) in _HEADS and _FACE_RE.search(n) and not _NOT_FACE_RE.search(n)]


def _face_set(names, parents):
    kids = {}
    for n in names:
        kids.setdefault(parents.get(n), []).append(n)
    out, st = set(), list(face_roots(names, parents))
    while st:
        x = st.pop()
        out.add(x)
        st.extend(kids.get(x, []))
    return out


def _is_twist(name: str) -> bool:
    return ("twist" in name.lower() or bool(_ADV_RE.search(name))) and not is_prop(name)


def _clean(name: str) -> str:
    """보조 뼈 이름 정리: 'Bone_' · 'Bip001 ' 떼기, 띄어쓰기 → '_', 몸 부위 단어 → 부위가 아닌 말."""
    s = re.sub(r"^Bone_(?=.)", "", name)
    s = re.sub(r"^Bip001[ _](?=.)", "", s)
    s = re.sub(r"\s+", "_", s.strip())
    s = re.sub(r"[()]", "", s)
    for pat, rep in _NEUTRAL:
        s = pat.sub(rep, s)
    return s or name


def plan_cleanup(names, parents, weighted, mesh_bones=()):
    """① 정리 계획 → (지울 뼈, 감싸는 뼈).
    지울 뼈 = 웨이트가 없고 아래에도 웨이트 · 몸 · 프랍 · 메쉬 붙은 뼈 · 얼굴이 없는 뼈. 감싸는 뼈 = Bip001의 조상."""
    names = list(names)
    kids = {}
    for n in names:
        kids.setdefault(parents.get(n), []).append(n)
    face = _face_set(names, parents)
    keep = {n for n in names if is_core(n) or (is_prop(n) and not _DUP_RE.search(n))} | set(mesh_bones) | face
    need = {}

    def needed(n):
        if n in need:
            return need[n]
        v = n in weighted or n in keep
        for c in kids.get(n, []):
            v = needed(c) or v
        need[n] = v
        return v

    for n in names:
        needed(n)
    wraps, p = [], parents.get(BODY)
    while p is not None:
        wraps.append(p)
        p = parents.get(p)
    dels = [n for n in names if not need[n] and n not in wraps]
    return dels, wraps


def rename_map(names, parents=None, weighted=None):
    """{원래 이름: RISO 이름} — 바뀌는 것만. ②의 읽기 창과 ③의 실제 이름 변경이 같은 표를 쓴다.
    · 몸(Bip001): Biped 규칙 · Bip001은 그대로(③에서 삭제)
    · 팔다리 트위스트: 위팔 · 아래팔 · 허벅지 · 종아리 아래로 Twist(+Adv) 이름이 이어진 뼈 전부 → {부위}_twist_NN_{l/r}
    · 얼굴 · Root: 그대로 · 나머지 보조 뼈(프랍 포함): _clean"""
    names = list(names)
    parents = parents or {}
    kids = {}
    for n in names:
        kids.setdefault(parents.get(n), []).append(n)
    face = _face_set(names, parents)
    tent = {}
    for n in names:
        if n == BODY or n == ROOT or n in face:
            tent[n] = n
        elif is_core(n):
            tent[n] = biped.riso_name(n) or n
        else:
            tent[n] = _clean(n)
    for limb in names:                                     # 팔다리 트위스트 — 넓이 우선(부모가 먼저 번호)
        m = _LIMB_RE.match(limb)
        if not m:
            continue
        side, part = m.group(1).lower(), _LIMB_PART[m.group(2)]
        order, queue = [], [c for c in kids.get(limb, []) if _is_twist(c)]
        while queue:
            c = queue.pop(0)
            order.append(c)
            queue.extend(x for x in kids.get(c, []) if _is_twist(x))
        for i, c in enumerate(order, 1):
            tent[c] = "{}_twist_{:02d}_{}".format(part, i, side)
    out, used = {}, set(names)
    for n in names:
        new = tent[n]
        if new and new.lower() == ROOT:            # 보조 뼈 'Bone_Root' 등 — 루트와 대소문자만 다른 이름을 만들지 않는다
            new = ROOT
        if not new or new == n:
            continue
        cand, k = new, 2
        while cand in used:
            cand, k = "{}_dup{}".format(new, k), k + 1
        used.add(cand)
        out[n] = cand
    return out


class AliasReader(biped.AliasReader):
    """분석기용 읽기 창 — 젠존제 이름표로 보이고 Bip001 뿌리는 통과형.
    twist_tree: 팔다리 트위스트 가지째 · no_ctrl_roots: 얼굴 · prop_names: 메쉬가 붙은 뼈."""
    twist_tree = True

    def __init__(self, base, names, parents=None, mesh_props=()):
        self._b = base
        self.top = base.top
        parents = parents or {}
        mp = rename_map(names, parents)
        self._v = {n: mp.get(n, n) for n in names}
        self._r = {v: n for n, v in self._v.items()}
        self._skip = {n for n in names if biped.is_biped_root(n)}
        self.no_ctrl_roots = tuple(face_roots(names, parents))   # 얼굴은 이름을 바꾸지 않아 보이는 이름 = 실제 이름
        self.prop_names = {self._v.get(n, n) for n in mesh_props}


def make_reader(base, arm):
    names = [b.name for b in arm.data.bones]
    return AliasReader(base, names, biped.parents_of(arm), list(arm.get(MARK_MESH_PROPS, [])))


def post_reader(reader, arm):
    """③ 뒤(실제 이름이 이미 바뀜) 읽기 창 설정 — 트위스트 가지째 · 얼굴 제외 · 메쉬 프랍."""
    names = [b.name for b in arm.data.bones]
    reader.twist_tree = True
    reader.no_ctrl_roots = tuple(face_roots(names, biped.parents_of(arm)))
    reader.prop_names = set(arm.get(MARK_MESH_PROPS, []) or [])
    return reader


def mesh_bones(arm, names=None):
    """메쉬(오브젝트)가 직접 붙은 뼈 중 몸 · 얼굴이 아닌 것."""
    import bpy
    names = names if names is not None else [b.name for b in arm.data.bones]
    face = _face_set(names, biped.parents_of(arm))
    out = set()
    for ob in bpy.data.objects:
        if ob.parent == arm and ob.parent_type == 'BONE' and ob.parent_bone in arm.data.bones:
            b = ob.parent_bone
            if not is_core(b) and b not in face:
                out.add(b)
    return sorted(out)


def cleanup(arm, log=None):
    """① 정리 — 웨이트 없는 게임 시스템 뼈 · 감싸는 뼈 삭제, 원점의 Root(없으면 만듦) 아래로 남은 맨 위 뼈를 모음.
    지워지는 뼈에 붙은 메쉬는 살아남는 조상(없으면 Root)으로 옮긴다(월드 위치 그대로). 바인드 · 웨이트는 바꾸지 않는다."""
    import bpy
    from ....common.i18n import tr
    from ..addbone import weighted_bones, clear_weight_cache
    _to_bind(arm, None, tr)
    clear_weight_cache()
    weighted = weighted_bones(arm)
    names = [b.name for b in arm.data.bones]
    parents = biped.parents_of(arm)
    mb = mesh_bones(arm, names)
    dels, wraps = plan_cleanup(names, parents, weighted, mb)
    gone = set(dels) | set(wraps)
    # 지워질 뼈 · 감싸는 뼈에 붙은 메쉬 → 살아남는 조상(없으면 Root)으로. 메쉬가 붙은 감싸는 뼈는 프랍이 아님
    rehome = []
    for ob in bpy.data.objects:
        if ob.parent == arm and ob.parent_type == 'BONE' and ob.parent_bone in gone:
            p = parents.get(ob.parent_bone)
            while p is not None and p in gone:
                p = parents.get(p)
            rehome.append((ob, p, ob.matrix_world.copy()))
    mb = [b for b in mb if b not in gone]
    arm[MARK_MESH_PROPS] = mb
    keep_root = ROOT in arm.data.bones and ROOT not in gone
    prev = bpy.context.view_layer.objects.active
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    ebs = arm.data.edit_bones
    for n in list(dels) + list(wraps):
        eb = ebs.get(n)
        if eb is None:
            continue
        p = eb.parent
        while p is not None and p.name in gone:
            p = p.parent
        for c in list(eb.children):
            if c.name not in gone:
                c.use_connect = False
                c.parent = p
    for n in list(dels) + list(wraps):
        eb = ebs.get(n)
        if eb is not None:
            ebs.remove(eb)
    made = False
    if keep_root:
        root_eb = ebs[ROOT]
    else:
        hz = arm.data.bones[BODY].head_local.z if BODY in arm.data.bones else 1.0
        root_eb = ebs.new(ROOT)
        root_eb.head, root_eb.tail, root_eb.roll = (0.0, 0.0, 0.0), (0.0, max(0.05, hz * 0.25), 0.0), 0.0
        root_eb.use_deform = True
        if BODY in ebs:
            for c in list(ebs[BODY].collections)[:1]:
                c.assign(root_eb)
        made = True
    root_eb.parent = None
    moved = []
    for eb in ebs:
        if eb.parent is None and eb is not root_eb:
            eb.use_connect = False
            eb.parent = root_eb
            if eb.name != BODY:
                moved.append(eb.name)
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.context.view_layer.objects.active = prev
    for ob, p, mw in rehome:
        ob.parent_bone = p if p is not None else ROOT
        ob.matrix_world = mw
    for ob in bpy.data.objects:
        if ob.type == 'MESH' and any(m.type == 'ARMATURE' and m.object == arm for m in ob.modifiers):
            for n in gone:
                vg = ob.vertex_groups.get(n)
                if vg is not None:
                    ob.vertex_groups.remove(vg)
    clear_weight_cache()
    arm[MARK_CLEANED] = True
    if log:
        log(tr("Zenless Zone Zero 정리: 웨이트 없는 게임 시스템 뼈 {p0}개 삭제(얼굴 · 무기 · 메쉬가 붙은 뼈는 유지)", p0=len(dels)))
        if wraps:
            log(tr("Zenless Zone Zero 정리: 감싸는 뼈 {p0}개 삭제({p1})", p0=len(wraps), p1=", ".join(wraps[:3])))
        if made:
            log(tr("Zenless Zone Zero 정리: 원점에 웨이트 없는 'root' 본을 만들고 Bip001을 그 아래로 옮겼습니다"))
        if moved:
            log(tr("Zenless Zone Zero 정리: Bip001 밖의 웨이트 있는 묶음 {p0}개를 root 아래로({p1})",
                   p0=len(moved), p1=", ".join(moved[:4])))
        if mb:
            log(tr("Zenless Zone Zero 정리: 메쉬가 직접 붙은 뼈 {p0}개를 프랍으로({p1})", p0=len(mb), p1=", ".join(mb[:4])))
    return {"deleted": len(dels), "wrappers": len(wraps)}


def rename(arm, log=None):
    """③ — 실제 뼈 이름을 젠존제 이름표대로(버텍스 그룹은 Blender가 같이 바꿈). {원래: 새} 반환."""
    names = [b.name for b in arm.data.bones]
    mp = rename_map(names, biped.parents_of(arm))
    for old, new in mp.items():
        b = arm.data.bones.get(old)
        if b is not None:
            b.name = new
    arm[MARK_MESH_PROPS] = [mp.get(n, n) for n in arm.get(MARK_MESH_PROPS, [])]
    arm[biped.MARK_RENAMED] = True
    if log:
        from ....common.i18n import tr
        log(tr("Zenless Zone Zero 이름 정리: {p0}개 → RISO 이름(몸 · 트위스트 · 보조 뼈, 얼굴은 그대로)", p0=len(mp)))
    return mp
