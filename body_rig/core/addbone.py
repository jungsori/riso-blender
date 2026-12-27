# -*- coding: utf-8 -*-
"""
core/addbone.py — 애드본(extra) 그룹·세부 키 규칙. UI(ctrl_layout·panels)와 빌드가 같은 규칙을 쓴다.

Maya판 대응
  addbone_raw_group_base · addbone_group_key · addbone_merge_candidates · addbone_sub_key ·
  addbone_spatial_class · addbone_effective_joints (core/builder/common.py)
  _addbone_preset_for_group · _compute_addbone_subkeys · _addbone_is_ik_capable (ui/rig_builder_ui.py)

UI 상태(Maya판 UI 인스턴스 변수) — scene.riso.addbone_state(JSON)에 저장
  merge_off      끈 '그룹 묶기' 첫 단어(기본은 후보 전부 켬)      ← _addbone_merge_prefixes의 반대
  merge_seen     후보를 처음 본 애드본 구성(바뀌면 묶기를 전부 다시 켬)
  independent    '독립 그룹' 칩을 켠 단독 체인 그룹               ← _addbone_independent
  set_off        'Set_CTRL 생성'을 끈 그룹                          ← _addbone_group_set_state(False)
                 단독 체인 묶음은 SOLO_SET("Addbone_Set")으로 들어감
  subdivide      그룹 → '세부 그룹'(속성 세분화) 켬/끔             ← _addbone_subdivide_state
  override       멤버 키 → 세부 그룹 배정(번호뿐인 그룹)           ← _addbone_subkey_override
  custom_sub     그룹 → 사용자가 추가한 세부 그룹 이름들          ← _addbone_custom_subgroups
  hidden_auto    그룹 → 지운 기본 분류(front·back·side)            ← _addbone_hidden_auto
  sk_ik          세부 키 → [IK 켬, 솔버 'spline'|'sc']             ← _addbone_subkey_ik_state
"""
import json
import re
from typing import Dict, List

SIDE_SUFFIX_RE = re.compile(r"(?i)(?:[_.](l|r|m|c)|(left|right|middle|center))$")
SIDE_TAIL_RE = re.compile(r"[_.](?:l|r|L|R|left|right|Left|Right|mid|Mid|MID|M|m|C|c)$")

PRESET_KEYWORDS = [
    ("hair_twintail", ("twintail", "twin_tail", "twin")),
    ("hair_ponytail", ("ponytail", "pony_tail", "pony")),
    ("hair_short", ("hair_short", "short_hair")),
    ("skirt", ("skirt", "dress")),
    ("pants", ("pants", "trouser", "shorts")),
    ("necktie", ("necktie", "neck_tie")),
    ("ribbon", ("ribbon",)),
    ("strap", ("strap", "strab")),
    ("pauldrons", ("pauldron",)),
    ("tassets", ("tasset",)),
    ("wing", ("wing",)),
    ("tail", ("tail",)),
    ("hair_bang", ("bang", "hair")),
]
HAIR_REFINE = ("hair_twintail", "hair_ponytail", "hair_short")
HAIR_PRESETS = ("hair_bang", "hair_ponytail", "hair_twintail", "hair_short")
SPATIAL_LABELS = ("front", "back", "side")
SUBGROUP_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


# ── 이름 규칙 ─────────────────────────────────────────────
def raw_group_base(comp_name: str) -> str:
    """'hair_01_l' → 'hair', 'skirt_front_01_l' → 'skirt_front'. 숫자가 없으면 그대로(단독)."""
    no_side = SIDE_SUFFIX_RE.sub("", comp_name)
    base = re.sub(r"_?\d+$", "", no_side)
    return base if base else comp_name


_POS_CODE_TAIL_RE = re.compile(r"^(.*[a-z])[FBUDMLRC]{1,2}$")


def merge_word(base: str) -> str:
    """'그룹 묶기'에 쓰는 첫 단어 — 끝에 붙은 숫자는 뗀다(Skirt0 · Skirt1 → Skirt). 숫자뿐이면 그대로.
    소문자 뒤에 대문자로 붙은 위치 · 순번 코드 1~2글자도 뗀다(HairL · HairFM · SkirtBL · HairB → Hair/Skirt).
    묶기를 끄면 원래 이름대로 나뉜다."""
    first = base.split("_")[0]
    first = re.sub(r"\d+$", "", first) or first
    m = _POS_CODE_TAIL_RE.match(first)
    return m.group(1) if m else first


def group_key(comp_name: str, merge_prefixes=()) -> str:
    """최종 그룹 이름 — '그룹 묶기'로 켠 첫 단어면 그 단어로(skirt_back/front/side → skirt, Skirt0~3 → Skirt)."""
    base = raw_group_base(comp_name)
    if merge_prefixes:
        first = merge_word(base)
        if first and first in merge_prefixes:
            return first
    return base


def merge_candidates(comp_names) -> Dict[str, List[str]]:
    """묶을 수 있는 첫 단어 → 그 밑의 그룹 이름들(첫 단어가 같은 그룹이 2개 이상일 때만)."""
    by_first: Dict[str, set] = {}
    for n in comp_names:
        b = raw_group_base(n)
        by_first.setdefault(merge_word(b), set()).add(b)
    return {k: sorted(v) for k, v in sorted(by_first.items()) if len(v) >= 2}


def sub_key(name: str) -> str:
    """세부 키(번호 · 좌우 · 한 글자 순번을 뗀 것). hair_twintails_bangs_01_l → hair_twintails_bangs,
    HairL_a_00 · HairL_b_00 → HairL."""
    n = name
    for _ in range(5):
        m = SIDE_TAIL_RE.sub("", n)
        m = re.sub(r"_?\d+$", "", m)
        m = re.sub(r"_[a-z]$", "", m)
        if m == n:
            break
        n = m
    return n or name


def spatial_class(root_pos, head_pos) -> str:
    """번호뿐인 애드본의 자동 세부 그룹 — 머리에서 옆으로 더 벗어나면 side, 앞이면 front, 뒤면 back.
    Blender 좌표(정면 −Y): Maya판 dz(앞 +Z) = −dy."""
    dx = root_pos[0] - head_pos[0]
    dz = -(root_pos[1] - head_pos[1])
    if abs(dx) > abs(dz):
        return "side"
    return "front" if dz > 0 else "back"


def preset_for_group(gk: str, member_names=()):
    """그룹 이름에 프리셋 키워드가 있으면 그 프리셋(머리 일반이면 멤버 이름으로 트윈테일 → 포니테일 → 숏컷)."""
    g = (gk or "").lower()
    hit = next((pre for pre, kws in PRESET_KEYWORDS if any(k in g for k in kws)), None)
    if hit == "hair_bang" and member_names:
        m = " ".join(n.lower() for n in member_names)
        kw = dict(PRESET_KEYWORDS)
        hit = next((pre for pre in HAIR_REFINE if any(k in m for k in kw[pre])), hit)
    return hit


def member_key(comp) -> str:
    return f"extra_{comp.comp_name}_{comp.side}"


# ── 스킨 웨이트(유효 뼈) ─────────────────────────────────
_WEIGHTED: Dict[str, set] = {}


def clear_weight_cache() -> None:
    _WEIGHTED.clear()


def weighted_bones(arm) -> set:
    """이 아마추어로 변형되는 메시들에서 0이 아닌 웨이트를 가진 버텍스 그룹 이름(=본 이름). 한 번만 계산."""
    if arm is None:
        return set()
    key = arm.name
    if key in _WEIGHTED:
        return _WEIGHTED[key]
    import bpy
    out = set()
    for ob in bpy.data.objects:
        if ob.type != 'MESH':
            continue
        if not any(m.type == 'ARMATURE' and m.object == arm for m in ob.modifiers) and ob.parent != arm:
            continue
        names = {g.index: g.name for g in ob.vertex_groups}
        for v in ob.data.vertices:
            for g in v.groups:
                if g.weight > 1e-6 and g.group in names:
                    out.add(names[g.group])
    _WEIGHTED[key] = out
    return out


def effective_joints(joints, weighted) -> list:
    """끝쪽의 웨이트 없는 뼈(end 등)를 뺀 목록. 중간의 웨이트 없는 뼈는 남긴다. 웨이트가 하나도 없으면 []."""
    js = list(joints or [])
    w = [j for j in js if j in weighted]
    if not w:
        return []
    last = max(js.index(x) for x in w)
    return js[:last + 1]


def chain_level_count(js) -> int:
    """가중치 칸 수(root·mid·tip) — Maya판 _chain_level_count: 뼈 2개면 2(root·tip), 3개 이상이면 3."""
    return 3 if len(js) >= 3 else len(js)


def ik_capable(comp, extras, arm) -> bool:
    """IK 가능 — 2본 이상이고, 마지막 뼈 아래로 다른 애드본 체인이 이어지지 않음."""
    js = [j.name for j in comp.joints]
    if len(js) < 2 or arm is None:
        return False
    b = arm.data.bones.get(js[-1])
    if b is None:
        return False
    kids = [c.name for c in b.children]
    if not kids:
        return True
    firsts = {c.joints[0].name for c in extras if c is not comp and len(c.joints)}
    return not any(k in firsts for k in kids)


# ── UI 상태 ─────────────────────────────────────────────
SOLO_SET = "Addbone_Set"       # 단독 체인 묶음(공용 Addbone_Set_CTRL)의 set_off 키
_DEFAULT = dict(merge_off=[], merge_seen="", independent=[], set_off=[], subdivide={}, override={},
                custom_sub={}, hidden_auto={}, sk_ik={})


def load_state(st) -> dict:
    try:
        d = json.loads(st.addbone_state or "{}")
    except ValueError:
        d = {}
    out = {k: (type(v)() if not isinstance(v, str) else v) for k, v in _DEFAULT.items()}
    for k in out:
        if k in d and isinstance(d[k], type(out[k])):
            out[k] = d[k]
    return out


def save_state(st, d: dict) -> None:
    st.addbone_state = json.dumps(d, ensure_ascii=False, sort_keys=True)


# ── 배치(그룹 · 세부 키) ─────────────────────────────────
def layout(st, arm=None) -> dict:
    """Maya판 UI가 그리는 애드본 구조를 그대로 계산한다.
    반환: extras, merge_cands, merge_active, groups{gk: [comps]}, indep_cands, standalone,
          subkey_of{member: sk}, subkey_members{sk: [member]}, spatial_auto{member: cls},
          spatial_groups{gk: (base, labels)}, eff{comp.name: [bones]}, has_set{gk: bool}"""
    s = load_state(st)
    extras = [c for c in st.components if c.comp_type == "extra" and len(c.joints)]
    names = [c.comp_name for c in extras]
    cands = merge_candidates(names)
    fp = "|".join(sorted(names))
    if s["merge_seen"] != fp:                      # 새 애드본 구성 — 묶기 전부 켬(Maya판 기본)
        s["merge_seen"], s["merge_off"] = fp, []
        try:
            save_state(st, s)
        except (AttributeError, RuntimeError):
            pass                                   # 그리기 중(쓰기 금지)이면 다음 기회에
    active = set(cands) - set(s["merge_off"])
    weighted = weighted_bones(arm)
    eff = {c.name: effective_joints([j.name for j in c.joints], weighted) for c in extras}
    groups: Dict[str, list] = {}
    for c in extras:
        groups.setdefault(group_key(c.comp_name, active), []).append(c)
    indep_cands = sorted(gk for gk, cs in groups.items() if len(cs) == 1 and len(eff[cs[0].name]) >= 2)
    independent = set(s["independent"]) & set(indep_cands)
    is_group = lambda gk: len(groups[gk]) > 1 or gk in independent
    standalone = [c for gk, cs in groups.items() for c in cs if not is_group(gk)]
    # 세부 키
    subkey_of, members, sp_auto, sp_groups = {}, {}, {}, {}
    head = None
    if arm is not None:
        hc = next((c for c in st.components if c.comp_type == "head" and len(c.joints)), None)
        if hc is not None:
            hb = next((j.name for j in hc.joints if j.name.lower().startswith("head") and "end" not in j.name.lower()),
                      hc.joints[len(hc.joints) - 1].name)
            if hb in arm.data.bones:
                head = arm.matrix_world @ arm.data.bones[hb].head_local
    for gk, cs in groups.items():
        if len(cs) == 1:
            sk_of = {member_key(cs[0]): (gk if gk in independent else cs[0].comp_name)}
        else:
            on = s["subdivide"].get(gk, preset_for_group(gk, [c.comp_name for c in cs]) in HAIR_PRESETS)
            nm = {member_key(c): sub_key(c.comp_name) for c in cs}
            if not on:
                sk_of = {k: gk for k in nm}
            elif len(set(nm.values())) > 1:
                sk_of = nm
            else:
                base = next(iter(nm.values()))
                hidden = set(s["hidden_auto"].get(gk, []))
                labels = [l for l in SPATIAL_LABELS if l not in hidden] + list(s["custom_sub"].get(gk, []))
                sp_groups[gk] = (base, labels)
                sk_of = {}
                for c in cs:
                    k = member_key(c)
                    auto = "back"
                    if head is not None and arm is not None and c.joints[0].name in arm.data.bones:
                        auto = spatial_class(arm.matrix_world @ arm.data.bones[c.joints[0].name].head_local, head)
                    sp_auto[k] = auto
                    ov = s["override"].get(k, "auto")
                    lab = ov if (ov != "auto" and ov in labels) else (auto if auto in labels else None)
                    sk_of[k] = f"{base}_{lab}" if lab else base
        for k, sk in sk_of.items():
            subkey_of[k] = sk
            members.setdefault(sk, []).append(k)
    has_set = {gk: (is_group(gk) and gk not in s["set_off"]
                    and any(len(eff[c.name]) >= 2 for c in cs)) for gk, cs in groups.items()}
    return dict(state=s, extras=extras, merge_cands=cands, merge_active=active, groups=groups,
                indep_cands=indep_cands, independent=independent, standalone=standalone, is_group=is_group,
                subkey_of=subkey_of, subkey_members=members, spatial_auto=sp_auto, spatial_groups=sp_groups,
                eff=eff, has_set=has_set)


def ik_on(lay, comp, arm) -> bool:
    """이 체인의 IK 생성 — 세부 키 줄의 IK가 켜져 있고, IK 가능한 체인이고, 그룹 Set_CTRL이 켜져 있음."""
    if not ik_capable(comp, lay["extras"], arm):
        return False
    sk = lay["subkey_of"].get(member_key(comp))
    v = lay["state"]["sk_ik"].get(sk, [False, "spline"])
    gk = next((g for g, cs in lay["groups"].items() if comp in cs), None)
    if gk is not None and lay["is_group"](gk) and not lay["has_set"].get(gk, False):
        return False
    if gk is not None and not lay["is_group"](gk) and SOLO_SET in lay["state"]["set_off"]:
        return False                               # 단독 체인 — 공용 Addbone_Set_CTRL을 끔
    return bool(v[0])


def ik_solver(lay, comp) -> str:
    sk = lay["subkey_of"].get(member_key(comp))
    return lay["state"]["sk_ik"].get(sk, [False, "spline"])[1]
