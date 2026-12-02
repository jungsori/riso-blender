# -*- coding: utf-8 -*-
"""body_rig/core/biped.py — 3ds Max Biped 스켈레톤(Bip001…) 지원.

흐름(소리 결정):
  ① 계층 검사 — Bip001 계열이 보이면 Platform = 3ds Max Biped
  ② 분석   — 이름은 그대로 두고, 분석기에는 RISO 이름으로 바꿔 보이는 읽기 창(AliasReader)으로 읽힘.
             접미 없는 Biped 뿌리(Bip001)는 "통과형 제외" — 그 뼈만 건너뛰고 자식은 계속 봄
             (언리얼 IK 뼈는 가지 끝이라 하위째 빼지만, Bip001은 root와 Pelvis 사이라 하위를 빼면 몸 전체가 빠짐)
  ③ 일반화 — 실제 이름을 RISO 이름(Mixamo 정규화 관례)으로 바꾸고(Bone_ 접두도 뗌) → 단독 뿌리(Bip001) 삭제 →
             끝마디(_end) 삭제 →
             ②를 내부에서 다시 실행 → Custom 오리엔트 규칙
RISO 이름이 되면 빌드 · Retarget · Picker가 Mixamo 정규화 리그와 같은 규칙으로 동작한다.
"""
import re

PLATFORM = "biped"
MARK_RENAMED = "riso_biped_renamed"              # ③에서 이름을 바꿨는지(아마추어 오브젝트 표식)

# Biped 이름: Bip001Pelvis · Bip001LUpperArm · "Bip001 L UpperArm"(띄어쓰기) · Bip001_L_Elbow_F(보조)
_PREFIX_RE = re.compile(r"^Bip\d+")
ROOT_RE = re.compile(r"^Bip\d+$")                 # 접미 없는 Biped 뿌리 — 통과형 제외
_CORE_RE = re.compile(r"^[ _]?(?:(L|R)[ _]?)?([A-Z][A-Za-z]*?)(\d*)(Nub)?$")
_FINGERS = ("thumb", "index", "middle", "ring", "pinky")
_SIMPLE = {"Clavicle": "clavicle", "UpperArm": "upperArm", "Forearm": "foreArm", "Hand": "hand",
           "Thigh": "thigh", "Calf": "calf", "Foot": "foot"}
_AUX = {"clavicle": "collar", "upperArm": "brachium", "foreArm": "antebrachium", "hand": "palm",
        "thigh": "femur", "calf": "shank", "foot": "pes"}      # 부위와 같은 이름의 보조 뼈 → 부위 단어 없는 이름
_TWIST = {"UpArmTwist": "upperArm", "ForeTwist": "foreArm", "ThighTwist": "thigh", "CalfTwist": "calf"}


def is_biped_name(name: str) -> bool:
    return bool(_PREFIX_RE.match(name))


def is_biped_root(name: str) -> bool:
    """접미 없는 Biped 뿌리(Bip001) — 웨이트 없는 오프셋 뼈라 분석·빌드에서 통과형으로 뺀다."""
    return bool(ROOT_RE.match(name))


def detect(names) -> bool:
    """Biped 스켈레톤인지 — Bip001Pelvis(띄어쓰기·밑줄 변형 포함)가 있으면."""
    return any(re.match(r"^Bip\d+[ _]?Pelvis$", n) for n in names)


def _helper(rest: str):
    """밑줄식 보조 뼈: _L_Elbow_F → Elbow_F_l, _Leg_L_M → Leg_M_l, _L_Calf → calf_aux_l."""
    toks = [t for t in re.split(r"[ _]+", rest) if t]
    side = next((t for t in toks if t in ("L", "R")), None)
    body = [t for t in toks if t not in ("L", "R")]
    if not body:
        return None
    base = "_".join(body)
    low = base[0].lower() + base[1:]
    if low in _SIMPLE.values():                      # 핵심 부위와 같은 이름(예: _L_Calf) → 보조 뼈.
        # 트위스트 사슬의 시작이면 rename_map이 {부위}_twist_NN으로 번호를 매기고, 아니면 부위 단어 없는 이름
        # (부위 단어 calf·thigh…가 남으면 분석기가 팔다리로 잡음)
        base = _AUX.get(low, "aux_" + str(len(low))) + "_aux"
    for k, part in _TWIST.items():                   # _L_CalfTwist → calf_twist_01_l
        m = re.fullmatch(k + r"(\d*)", base)
        if m:
            base = "{}_twist_{:02d}".format(part, int(m.group(1) or 0) + 1)
    return base + ("_" + side.lower() if side else "")


_BONE_PREFIX_RE = re.compile(r"^Bone_(?=.)")       # 추가 뼈 접두(Bone_Hair001_L → Hair001_L)


def riso_name(name: str):
    """Biped 이름 → RISO 이름(Mixamo 정규화 관례). Bone_ 접두는 떼기만. 해당 없거나 뿌리(Bip001)면 None(그대로)."""
    if _BONE_PREFIX_RE.match(name):
        return _BONE_PREFIX_RE.sub("", name)
    if not is_biped_name(name) or is_biped_root(name):
        return None
    end = ""
    if name.endswith("_end"):                        # FBX 끝마디
        name, end = name[:-4], "_end"
    rest = _PREFIX_RE.sub("", name)
    if rest.startswith("_"):
        out = _helper(rest)
        return (out + end) if out else None
    m = _CORE_RE.match(rest)
    if not m:
        return None
    side, part, num, nub = m.group(1), m.group(2), m.group(3), m.group(4)
    s = ("_" + side.lower()) if side else ""
    tail = "_end" if nub else ""
    if part == "Pelvis":
        return "Pelvis" + end
    if part == "Spine":
        return "spine_{:02d}".format(int(num or 0) + 1) + tail + end
    if part == "Neck":
        return ("neck" if not num else "neck_{:02d}".format(int(num) + 1)) + tail + end
    if part == "Head":
        return "head" + ("_end" if nub else "") + end
    if part in _SIMPLE:
        return _SIMPLE[part] + s + tail + end
    if part in ("Finger", "Toe") and num:
        d, seg = int(num[0]), (int(num[1:]) + 1 if len(num) > 1 else 1)
        if part == "Finger" and d < len(_FINGERS):
            return "{}{}_{:02d}".format(_FINGERS[d], s, seg) + tail + end
        if part == "Toe":
            base = "toe" if d == 0 else "toe{}".format(d)
            return base + s + ("" if seg == 1 else "_{:02d}".format(seg)) + tail + end
    if part in _TWIST:
        return "{}_twist_{:02d}{}".format(_TWIST[part], int(num or 0) + 1, s) + tail + end
    return None


_LIMB_RE = re.compile(r"^(upperArm|foreArm|thigh|calf)_(l|r)$")
_AUX_PART = {v + "_aux": k for k, v in _AUX.items()}      # shank_aux → calf


def _twist_like(orig, tent):
    """트위스트 사슬에 들 수 있는 뼈 — 이름에 twist가 있거나, 부위와 같은 이름의 보조 뼈. 끝마디(_end)는 제외."""
    if orig.lower().endswith("_end"):
        return False
    base = tent[:-2] if tent[-2:] in ("_l", "_r") else tent
    return "twist" in orig.lower() or base in _AUX_PART


def rename_map(names, parents=None):
    """{원래 이름: RISO 이름} — 바뀌는 것만. 겹치는 새 이름은 뒤에 _dup 번호로 피함.
    parents({이름: 부모 이름})를 주면 팔다리 뼈 아래로 이어진 트위스트 사슬(보조 뼈 · Bone_HandTwist 포함)을
    계층 순서대로 {부위}_twist_01, 02 …로 다시 번호 매긴다(예: ForeTwist → ForeTwist1 → Bone_HandTwist = 01·02·03)."""
    tent = {n: (riso_name(n) or n) for n in names}
    if parents:
        kids = {}
        for n in names:
            kids.setdefault(parents.get(n), []).append(n)
        for limb in names:
            m = _LIMB_RE.match(tent[limb])
            if not m:
                continue
            part, side = m.group(1), m.group(2)
            chain, cur = [], [c for c in kids.get(limb, []) if _twist_like(c, tent[c])]
            while len(cur) == 1:                        # 한 줄로 이어진 사슬만(갈래가 생기면 거기서 멈춤)
                chain.append(cur[0])
                cur = [c for c in kids.get(cur[0], []) if _twist_like(c, tent[c])]
            for i, n in enumerate(chain, 1):
                tent[n] = "{}_twist_{:02d}_{}".format(part, i, side)
                for c in kids.get(n, []):               # 사슬 뼈의 끝마디는 그 이름 + _end
                    if c.lower().endswith("_end"):
                        tent[c] = tent[n] + "_end"
    out, used = {}, set(names)
    for n in names:
        new = tent[n]
        if not new or new == n:
            continue
        cand, k = new, 2
        while cand in used:
            cand, k = "{}_dup{}".format(new, k), k + 1
        used.add(cand)
        out[n] = cand
    return out


def parents_of(arm):
    return {b.name: (b.parent.name if b.parent else None) for b in arm.data.bones}


class AliasReader:
    """분석기용 읽기 창 — Biped 이름을 RISO 이름으로 보여 주고, Biped 뿌리(Bip001)는 통과형으로 뺀다.
    분석기가 쓰는 질문(exists · parent · children · descendants · is_joint · get_marker ·
    is_scale_locked · long_name)만 감싼다. real()로 실제 이름을 되찾는다."""

    def __init__(self, base, names, parents=None):
        self._b = base
        self.top = base.top
        mp = rename_map(names, parents)
        self._v = {n: mp.get(n, n) for n in names}              # 실제 → 보이는 이름(③과 같은 표)
        self._r = {v: n for n, v in self._v.items()}             # 보이는 이름 → 실제
        self._skip = {n for n in names if is_biped_root(n)}

    def real(self, name):
        return self._r.get(name, name)

    def _vis(self, real):
        return self._v.get(real, real)

    def exists(self, name):
        r = self.real(name)
        return r not in self._skip and self._b.exists(r)

    def parent(self, name):
        p = self._b.parent(self.real(name))
        while p in self._skip:
            p = self._b.parent(p)
        return self._vis(p) if p is not None else None

    def _kids(self, real):
        out = []
        for c in self._b.children(real):
            out.extend(self._kids(c) if c in self._skip else [c])
        return out

    def children(self, name):
        return [self._vis(c) for c in self._kids(self.real(name))]

    def descendants(self, name):
        out, stack = [], list(reversed(self.children(name)))
        while stack:
            n = stack.pop()
            out.append(n)
            stack.extend(reversed(self.children(n)))
        return out

    def is_joint(self, name):
        r = self.real(name)
        return r not in self._skip and self._b.is_joint(r)

    def get_marker(self, name, key, default=None):
        return self._b.get_marker(self.real(name), key, default)

    def is_scale_locked(self, name):
        return self._b.is_scale_locked(self.real(name))

    def long_name(self, name):
        return name


def rename(arm, log=None):
    """③ — 실제 뼈 이름을 RISO 이름으로(버텍스 그룹은 Blender가 같이 바꿈). {원래: 새} 반환."""
    mp = rename_map([b.name for b in arm.data.bones], parents_of(arm))
    for old, new in mp.items():
        b = arm.data.bones.get(old)
        if b is not None:
            b.name = new
    arm[MARK_RENAMED] = True
    if log:
        from ...common.i18n import tr
        log(tr("3ds Max Biped 이름 정리: {p0}개 → RISO 이름, Bone_ 접두 삭제 (Bip001 등 뿌리 뼈는 그대로)", p0=len(mp)))
    return mp


def delete_end_bones(arm, log=None):
    """③ — FBX 끝마디(_end) 삭제: 이름이 _end로 끝나고 자식·웨이트가 없는 뼈만.
    3ds Max 내보내기 끝마디는 뼈 축 방향으로 놓여 엉뚱한 곳(예: 발끝 끝마디가 발목 뒤)에 있는 경우가 있어,
    리버스 풋·리타겟이 잘못 조준하지 않게 Biped 일반화에서 지운다. 지운 이름 목록 반환."""
    import bpy
    from .addbone import weighted_bones, clear_weight_cache
    clear_weight_cache()
    weighted = weighted_bones(arm)
    names = [b.name for b in arm.data.bones
             if b.name.lower().endswith("_end") and not b.children and b.name not in weighted]
    if not names:
        return []
    prev = bpy.context.view_layer.objects.active
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    ebs = arm.data.edit_bones
    for n in names:
        eb = ebs.get(n)
        if eb is not None:
            ebs.remove(eb)
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.context.view_layer.objects.active = prev
    for ob in bpy.data.objects:                       # 비어 있는 같은 이름 버텍스 그룹도 정리
        if ob.type == 'MESH' and any(m.type == 'ARMATURE' and m.object == arm for m in ob.modifiers):
            for n in names:
                vg = ob.vertex_groups.get(n)
                if vg is not None:
                    ob.vertex_groups.remove(vg)
    clear_weight_cache()
    if log:
        from ...common.i18n import tr
        log(tr("3ds Max Biped 끝마디 삭제: {p0}개 (_end · 자식·웨이트 없음)", p0=len(names)))
    return names


def rename_settings(st, mp):
    """뼈 이름을 열쇠로 쓰는 설정 칸(트위스트 비율 · 컨트롤 설정)을 새 이름으로 — ②에서 고른 값 유지.
    종아리 롤 칸('<뼈>__roll')처럼 뒤에 붙은 표시도 지킨다. 새 이름 칸이 이미 있으면 옛 칸은 지움."""
    for coll in (st.twist_ratios, st.ctrl_shapes):
        for i in range(len(coll) - 1, -1, -1):
            it = coll[i]
            base, sep, tail = it.name.partition("__")
            new = mp.get(base)
            if new:
                key = new + (sep + tail if sep else "")
            elif sep and mp.get(tail):               # 셰이프 개별 지정 칸 '<공용 칸>__<뼈>'
                key = base + sep + mp[tail]
                it.label = mp[tail]
            else:
                continue
            if coll.get(key) is not None:
                coll.remove(i)
            else:
                it.name = key


def delete_biped_roots(arm, log=None):
    """③ — Biped 단독 뿌리(Bip001 등, 접미 없음 · 웨이트 없음) 삭제. 자식은 그 부모로 옮긴다(위치·방향 그대로).
    엔진으로 내보낼 때 의미 없는 오프셋 뼈가 계층에 남아 리타겟·내보내기에서 사고가 나지 않게.
    {지운 뼈: 자식을 옮긴 새 부모(없으면 None)} 반환."""
    import bpy
    from .addbone import weighted_bones, clear_weight_cache
    clear_weight_cache()
    weighted = weighted_bones(arm)
    names = [b.name for b in arm.data.bones if is_biped_root(b.name) and b.name not in weighted]
    if not names:
        return {}
    prev = bpy.context.view_layer.objects.active
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    ebs = arm.data.edit_bones
    out = {}
    for n in names:
        eb = ebs.get(n)
        if eb is None:
            continue
        par = eb.parent
        for c in list(eb.children):
            c.use_connect = False
            c.parent = par
        out[n] = par.name if par is not None else None
        ebs.remove(eb)
    bpy.ops.object.mode_set(mode='OBJECT')
    bpy.context.view_layer.objects.active = prev
    for ob in bpy.data.objects:
        if ob.type == 'MESH' and any(m.type == 'ARMATURE' and m.object == arm for m in ob.modifiers):
            for n in out:
                vg = ob.vertex_groups.get(n)
                if vg is not None:
                    ob.vertex_groups.remove(vg)
    clear_weight_cache()
    if log:
        from ...common.i18n import tr
        log(tr("3ds Max Biped 단독 뿌리 뼈 삭제: {p0} (자식은 그 부모 아래로)", p0=", ".join(out)))
    return out
