# -*- coding: utf-8 -*-
"""
ui/ctrl_layout.py — CTRL Build 섹션 구성 (Maya판 _rebuild_ctrl_sections_impl 순서).

  Root · COG · Pelvis · Spine (N개 조인트) · Head / Neck (N개 조인트)
  L → R 미러링
  L_arm  ─ Clavicle · Arm (N개 조인트) · Twist (N개 조인트) · Finger (index, …)
  L_leg  ─ Leg (N개 조인트) · Twist (N개 조인트) · Toe (…)
  R_arm · R_leg
  Addbone (N개) ─ 애드본마다 · Addbone_Set (N개)
  Master_Set

섹션 = dict(id, title, color(점 색을 정할 키), keys(설정 칸 이름들), comp(체크박스 하나 대상),
            comps(머리 체크박스로 켜고 끄는 컴포넌트들 — Maya판 ToggleSection 온오프), side, children)
"""
from __future__ import annotations

from ...common.i18n import tr


def twist_split(st, weighted_only=False):
    """트위스트 컴포넌트를 팔·다리로 나눈다 → {(side, "arm"|"leg"): [본 이름]}.
    weighted_only: 스킨 웨이트가 없는 트위스트 컴포넌트는 뺀다(빌드하지 않는 것 — 트위스트 없는 구조).
    Maya판은 팔·다리 섹션 안에 각각 Twist를 둔다. 부모를 따라 올라가 처음 만나는
    팔(clavicle·arm) 또는 다리 컴포넌트의 본으로 판정한다."""
    arm = st.armature
    bones = arm.data.bones if arm is not None else {}
    owner = {}
    for c in st.components:
        if c.comp_type == "limb" and c.comp_name in ("arm", "clavicle", "leg"):
            limb = "leg" if c.comp_name == "leg" else "arm"
            for j in c.joints:
                owner[j.name] = (c.side, limb)
    out = {}
    for c in st.components:
        if c.comp_type != "twist" or (weighted_only and not c.has_weights):
            continue
        for j in c.joints:
            b = bones.get(j.name) if bones else None
            hit = None
            while b is not None and hit is None:
                hit = owner.get(b.name)
                b = b.parent
            limb = hit[1] if hit else "arm"
            out.setdefault((c.side, limb), []).append(j.name)
    return out


def _sec(id_, title, keys, color=None, comp=None, side="C", children=None, comps=None):
    kids = children or []
    if comps is None:
        comps = [comp] if comp is not None else [c for k in kids for c in k.get("comps", [])]
    return dict(id=id_, title=title, keys=list(keys), color=color or (keys[0] if keys else None),
                comp=comp, side=side, children=kids, comps=comps)


def build_sections(st):
    comps = list(st.components)
    from ..core.build.keys import (is_per_key, per_key, arm_ik_items, leg_ik_items, ordered,
                                   FINGER_ORDER, TOE_ORDER)
    have = {it.name for it in st.ctrl_shapes}
    # 개별 지정 칸(관절별)·Sub 칸은 공용 칸 아래 목록으로만 그린다(Maya판 MultiShapeSelector 항목)
    keys_of = lambda c: [it.name for it in st.ctrl_shapes if it.comp == c.name
                         and not is_per_key(it.name) and not it.name.endswith("_sub")]
    per_of = lambda main, items: [k for k in (per_key(main, i) for i in items) if k in have]
    out = []
    # 가운데: Root · COG · Pelvis · Spine · Head/Neck
    roots = [c for c in comps if c.comp_type == "root"]
    has_cog = any(c.notes == "COG" for c in roots)
    cog_label = "root" if st.hierarchy_naming == "MASTER" else "COG"     # Maya판 _cog_name_label
    for role, notes in (("Root", ""), ("COG", "COG"), ("Pelvis", "pelvis")):
        for c in roots:
            if (c.notes or "") != notes:
                continue
            ks = keys_of(c)
            main = f"root_{role}"
            if main in ks:                     # 본체 칸을 맨 앞에(섹션 색 점도 본체 색)
                ks = [main] + [k for k in ks if k != main]
            title = role
            if role == "Pelvis" and not has_cog and st.pelvis_cog:
                title = f"{cog_label}/Pelvis"            # Maya판: COG 옵션이 켜지면 "COG/Pelvis"
            sec = _sec(f"c_{role.lower()}", title, ks, comp=c)
            # Maya판 Root·COG: MultiShapeSelector(항목 = 본체 · Sub) — '셰이프 개별 지정'은 Sub Ctrl을 켰을 때만
            if role == "Root":
                sec["opts"] = [("root_sub", tr("Sub Ctrl 생성"))]
                sec["per"] = {"root_Root": ["root_Root", "root_Root_sub"]}
                sec["per_on"] = {"root_Root": lambda st: st.root_sub}
            elif role == "COG":
                sec["opts"] = [("cog_sub", tr("Sub Ctrl 생성"))]
                sec["per"] = {"root_COG": ["root_COG", "root_COG_sub"]}
                sec["per_on"] = {"root_COG": lambda st: st.cog_sub}
            else:
                sec["align"] = "pelvis_align"             # 컨트롤 정렬: 뼈 방향 배치 / World Origin 정렬
                if not has_cog:
                    sec["opts"] = [("pelvis_cog", tr("{p0} 옵션", p0=cog_label)),
                                   ("pelvis_cog_sub", tr("{p0} Sub Ctrl 생성", p0=cog_label))]
                    sec["hide"] = {"root_Pelvis_cog": lambda st: not st.pelvis_cog}
                    sec["per"] = {"root_Pelvis_cog": ["root_Pelvis_cog", "root_Pelvis_cog_sub"]}
                    sec["per_on"] = {"root_Pelvis_cog": lambda st: st.pelvis_cog_sub}
                    # Maya판: COG 옵션을 끄면 COG Sub Ctrl 생성 줄을 숨긴다(chk_cog → _cog_sub_row.setVisible)
                    sec["opt_show"] = {"pelvis_cog_sub": lambda st: st.pelvis_cog}
            out.append(sec)
    for c in comps:
        if c.comp_type == "spine":
            per = [f"spine_fk_{j.name}" for j in c.joints]
            per_ik = [f"spine_ik_{n:02d}" for n in (1, 2, 3)]
            ik_ok = len(c.joints) >= 5                # IK·Set은 척추 5마디 이상일 때만(Maya판과 같음)
            ks = [k for k in keys_of(c) if k not in per and k not in per_ik
                  and (ik_ok or k not in ("spine_ik", "spine_set"))]
            sec = _sec("c_spine", tr("Spine  ({p0}개 조인트)", p0=len(c.joints)), ks, comp=c)
            sec["align"] = "spine_align"
            sec["per"] = {"spine_fk": per}          # Maya판 MultiShapeSelector 셰이프 개별 지정
            if ik_ok:
                sec["iktype"] = "spine_ik_type"
                sec["per"]["spine_ik"] = per_ik     # Maya판 spine_ik_01~03
            else:                                   # Maya판 안내 문구(IK·Set 칸 대신)
                sec["note"] = tr("Spine 본이 {p0}개(최소 5개부터 IK/Set 지원) — FK만 빌드됩니다.", p0=len(c.joints))
            out.append(sec)
    for c in comps:
        if c.comp_type == "head":
            # Maya판: 목 관절이 없으면(Head 하나뿐) Neck 칸을 만들지 않음
            ks = [k for k in keys_of(c) if len(c.joints) > 1 or k != "head_neck"]
            sec = _sec("c_head", tr("Head / Neck  ({p0}개 조인트)", p0=len(c.joints)), ks, comp=c)
            sec["align"] = "head_align"              # Maya판 head 정렬 드롭다운
            sec["per"] = {"head_neck": per_of("head_neck", [j.name for j in c.joints][:-1])}   # 목 관절마다
            sec["preset_only"] = {"head_eye"}        # Maya판 Eye = PresetOnlyShapeSelector
            out.append(sec)
    out.append(dict(id="mirror", mirror=True))
    # 좌우 팔·다리 그룹
    tw = twist_split(st)
    for side in ("L", "R"):
        sc = [c for c in comps if c.side == side]
        kids = []
        for c in sc:
            if c.comp_type == "limb" and c.comp_name == "clavicle":
                kids.append(_sec(f"{side}_clavicle", "Clavicle", keys_of(c), side=side, comp=c))
        for c in sc:
            if c.comp_type == "limb" and c.comp_name == "arm":
                kids.append(_limb_sec(st, c, side, "arm", have, per_of, arm_ik_items))
        if (side, "arm") in tw and f"twist_arm_fk_{side}" in have:
            kids.append(_twist_sec(st, side, "arm", tw, per_of))
        fingers = ordered([c for c in sc if c.comp_type == "finger"], FINGER_ORDER)
        if fingers:
            names = ", ".join(c.comp_name.replace("finger_", "") for c in fingers)
            cup = any(len(c.sub_joints) for c in fingers)
            fmain = f"finger_{side}"
            fk_keys = [fmain] if fmain in have else []
            if cup and f"finger_cup_{side}" in have:
                fk_keys.append(f"finger_cup_{side}")
            fa = f"finger_anim_{side}"
            if fa in have:
                fk_keys.append(fa)
            for k_ in (f"finger_ik_{side}", f"finger_pv_{side}"):
                if k_ in have:
                    fk_keys.append(k_)
            kids.append(_sec(f"{side}_fingers", f"Finger  ({names})" + (" · Cup Bone" if cup else ""),
                             fk_keys, side=side, comps=fingers))
            sec = kids[-1]
            # Maya판 Finger = MultiShapeSelector(groups) — 손가락별 그룹(구분선 + 그룹마다 일괄 불러오기) 아래 관절마다
            groups = [(c.comp_name, per_of(fmain, [j.name for j in c.joints])) for c in fingers]
            sec["per"] = {fmain: [k for _g, ks in groups for k in ks]}
            sec["groups"] = {fmain: groups}
            sec["opts"] = [(f"finger_anim_{side}", tr("Finger Anim CTRL 생성")),
                           (f"finger_anim_place_{side}", tr("Finger Anim CTRL 위치")),
                           (f"finger_anim_align_{side}", tr("Finger Anim CTRL 정렬")),
                           (f"finger_ik_{side}", tr("Finger IK 생성"))]
            sec["opt_show"] = {
                f"finger_anim_place_{side}": lambda st, s_=side: getattr(st, f"finger_anim_{s_}"),
                # 정렬은 사용자 지정 모드일 때만(Maya판 _on.isChecked() and mode == "custom")
                f"finger_anim_align_{side}": lambda st, s_=side: getattr(st, f"finger_anim_{s_}") and (
                    st.ctrl_shapes.get(f"finger_anim_{s_}") is not None
                    and st.ctrl_shapes[f"finger_anim_{s_}"].mode == 'CUSTOM')}
            sec["hide"] = {fa: (lambda st, s_=side: not getattr(st, f"finger_anim_{s_}")),
                           f"finger_ik_{side}": (lambda st, s_=side: not getattr(st, f"finger_ik_{s_}")),
                           f"finger_pv_{side}": (lambda st, s_=side: not getattr(st, f"finger_ik_{s_}"))}
        if kids:
            out.append(_sec(f"{side}_arm", f"{side}_arm", [], color=kids[0]["color"], side=side, children=kids))
        kids = []
        for c in sc:
            if c.comp_type == "limb" and c.comp_name == "leg":
                kids.append(_limb_sec(st, c, side, "leg", have, per_of, leg_ik_items))
        if (side, "leg") in tw and f"twist_leg_fk_{side}" in have:
            kids.append(_twist_sec(st, side, "leg", tw, per_of))
        toes = ordered([c for c in sc if c.comp_type == "toe"], TOE_ORDER)
        if toes:
            names = ", ".join(c.comp_name.replace("toe_", "") for c in toes)
            tmain = f"toe_{side}"
            kids.append(_sec(f"{side}_toes", f"Toe  ({names})", [tmain] if tmain in have else [], side=side,
                             comps=toes))
            kids[-1]["per"] = {tmain: per_of(tmain, [c.comp_name for c in toes])}   # Maya판: 발가락마다
        if kids:
            out.append(_sec(f"{side}_leg", f"{side}_leg", [], color=kids[0]["color"], side=side, children=kids))
    # 애드본 — Maya판 구조: [그룹 묶기 칩 · 독립 그룹 칩] → 이름 그룹(멤버 2개 이상 또는 독립)마다 묶음
    #   (Set_CTRL 생성 · 세부 그룹 · 세부 키 IK 줄 · {그룹}_Set_CTRL 셰이프·색 · 멤버 체인) → Addbone_Set(단독 체인 묶음)
    extras = [c for c in comps if c.comp_type == "extra"]
    if extras:
        from ..core import addbone as ab
        lay = ab.layout(st, getattr(st, "armature", None))

        def member(c):
            ks = [k for k in keys_of(c) if not k.endswith("_ik") and not k.startswith("addbone_group_")]
            ik = f"addbone_{c.comp_name}_ik"
            if ik in have:
                ks.append(ik)
            sec = _sec(f"x_{c.name}", tr("{p0}  ({p1}개 조인트)", p0=f"Addbone_{c.comp_name}", p1=len(c.joints)),
                       ks, comp=c, side=c.side)
            sec["addbone_member"] = c.name
            main = f"addbone_{c.comp_name}"
            if len(c.joints) > 1:                     # Maya판: 2마디 이상 체인은 관절마다 개별 지정
                sec["per"] = {main: per_of(main, [j.name for j in c.joints])}
            sec["hide"] = {ik: (lambda st_, c_=c: not ab.ik_on(ab.layout(st_, getattr(st_, "armature", None)), c_,
                                                               getattr(st_, "armature", None)))}
            return sec

        kids = []
        for gk, cs in lay["groups"].items():
            if not lay["is_group"](gk):
                continue
            title = tr("{p0}  ({p1}개)", p0=gk, p1=len(cs))
            if gk in lay["merge_active"] and gk in lay["merge_cands"]:
                parts = [b[len(gk) + 1:] if b.startswith(gk + "_") else b for b in lay["merge_cands"][gk]]
                title += "   " + " · ".join(parts[:3]) + (" …" if len(parts) > 3 else "")
            gkey = f"addbone_group_{gk}"
            sec = _sec(f"x_grp_{gk}", title, [gkey] if gkey in have else [], children=[member(c) for c in cs])
            sec["addbone_group"] = gk
            sec["color"] = gkey if gkey in have else (sec["children"][0]["color"] if sec["children"] else None)
            kids.append(sec)
        if lay["standalone"]:
            sec = _sec("x_addbone_set", tr("Addbone_Set  ({p0}개)", p0=len(lay["standalone"])),
                       ["addbone_set"] if "addbone_set" in have else [],
                       children=[member(c) for c in lay["standalone"]])
            sec["addbone_group"] = "Addbone_Set"
            kids.append(sec)
        root = _sec("addbone", tr("Addbone  ({p0}개)", p0=len(extras)), [],
                    color=kids[0]["color"] if kids else None, children=kids)
        root["addbone_root"] = True
        out.append(root)
    props_ = [c for c in comps if c.comp_type == "prop"]
    if props_:                                     # 프랍(무기 자리) — 애드본과 따로
        kids = []
        for c in props_:
            main = f"prop_{c.comp_name}"
            sec = _sec(f"p_{c.name}", tr("{p0}  ({p1}개 조인트)", p0=f"Prop_{c.comp_name}", p1=len(c.joints)),
                       [main] if main in have else [], comp=c, side=c.side)
            if len(c.joints) > 1:
                sec["per"] = {main: per_of(main, [j.name for j in c.joints])}
            kids.append(sec)
        out.append(_sec("prop", tr("Prop  ({p0}개)", p0=len(props_)), [],
                        color=kids[0]["color"] if kids else None, children=kids))
    if "master_set" in have:                       # Maya판: Master_Set 섹션은 항상
        sec = _sec("master_set", "Master_Set", ["master_set"], comps=[])
        sec["flag"] = "master_set_on"
        out.append(sec)
    return out


def _limb_sec(st, c, side, limb, have, per_of, ik_items):
    """Arm·Leg 섹션 — Maya판 순서 FK → IK → Hand(Foot) Set → PV, FK·IK는 관절마다 개별 지정.
    IK의 위·아래 마디 행은 Plugin Setting의 UpperArm/LowerArm(Thigh/Calf) IK CTRL 생성을 켰을 때만."""
    s = side
    fk, ik = f"{limb}_fk_{s}", f"{limb}_ik_{s}"
    set_k = f"hand_set_{s}" if limb == "arm" else f"foot_set_{s}"
    keys = [k for k in (fk, ik, set_k, f"{limb}_pv_{s}") if k in have]
    title = tr("Arm  ({p0}개 조인트)", p0=len(c.joints)) if limb == "arm" else tr("Leg  ({p0}개 조인트)", p0=len(c.joints))
    sec = _sec(f"{s}_{limb}sec", title, keys, side=s, comp=c)
    sec["iktype"] = f"{limb}_ik_type_{s}"
    js = [j.name for j in c.joints]
    items = ik_items(js)
    sec["per"] = {fk: per_of(fk, js), ik: per_of(ik, items)}
    up, lo = ("upperarm_ik_ctrl", "lowerarm_ik_ctrl") if limb == "arm" else ("thigh_ik_ctrl", "calf_ik_ctrl")
    from ..core.build.keys import per_key
    show = {}
    if items:
        show[per_key(ik, items[0])] = lambda st, p=up: getattr(st, p)
    if len(js) > 1:
        show[per_key(ik, js[1])] = lambda st, p=lo: getattr(st, p)
    sec["per_show"] = show
    return sec


def _twist_sec(st, side, limb, tw, per_of):
    """Twist 섹션 — Maya판 MultiShapeSelector(트위스트 관절마다 개별 지정)."""
    main = f"twist_{limb}_fk_{side}"
    names = tw[(side, limb)]
    sec = _sec(f"{side}_{limb}_twist", tr("Twist  ({p0}개 조인트)", p0=len(names)), [main], side=side,
               comps=_twist_comps(st, names))
    sec["per"] = {main: per_of(main, names)}
    return sec


def _twist_comps(st, bone_names):
    names = set(bone_names)
    return [c for c in st.components if c.comp_type == "twist" and any(j.name in names for j in c.joints)]


def iter_sections(sections):
    """섹션을 하위 묶음(팔·다리·애드본 그룹)까지 모두 차례로."""
    for s in sections:
        if s.get("mirror"):
            continue
        yield s
        yield from iter_sections(s["children"])


def all_section_ids(sections):
    ids = []
    for s in sections:
        if s.get("mirror"):
            continue
        ids.append(s["id"])
        ids.extend(all_section_ids(s["children"]))
    return ids


# 섹션 머리의 색 점 — Blender 색 아이콘 9개 중 색상(hue)이 가장 가까운 것
_STRIP_HUES = [(1, 0.0), (2, 30.0), (3, 55.0), (4, 110.0), (5, 215.0), (6, 270.0), (7, 320.0)]


def color_icon(rgb) -> str:
    import colorsys
    if rgb is None:
        return 'STRIP_COLOR_09'
    h, l, s = colorsys.rgb_to_hls(*rgb)
    if s < 0.15:
        return 'STRIP_COLOR_09'
    hue = h * 360.0
    best = min(_STRIP_HUES, key=lambda t: min(abs(t[1] - hue), 360 - abs(t[1] - hue)))
    return f'STRIP_COLOR_0{best[0]}'


def weighted_names(arm) -> set:
    """이 아마추어로 변형되는 메시에서 가중치가 실린 정점이 하나라도 있는 버텍스 그룹 이름 — 메시마다 정점을 한 번만 돈다."""
    import bpy
    out = set()
    if arm is None:
        return out
    for ob in bpy.data.objects:
        if ob.type != 'MESH':
            continue
        if not any(m.type == 'ARMATURE' and m.object == arm for m in ob.modifiers) and ob.parent != arm:
            continue
        idx = {g.index: g.name for g in ob.vertex_groups}
        left = set(idx) - {i for i, n in idx.items() if n in out}
        if not left:
            continue
        for v in ob.data.vertices:
            for g in v.groups:
                if g.group in left and g.weight > 1e-6:
                    left.discard(g.group)
                    out.add(idx[g.group])
            if not left:
                break
    return out


def refresh_weights(st, log=None):
    """스킨 웨이트 결과를 저장(② 분석·빌드 직전) — 트위스트 컴포넌트마다 has_weights, 그리고 웨이트 있는 뼈 이름.
    패널은 이 저장값만 읽는다(그릴 때마다 정점을 검사하지 않게)."""
    names = weighted_names(st.armature)
    st.weighted_bones = "\n".join(sorted(names))
    for c in st.components:
        if c.comp_type == "twist":
            w = any(j.name in names for j in c.joints)
            if log and not w:
                log(tr("Twist ({p0}): 스킨 페인트 없음 — 트위스트 없는 구조로 빌드", p0=", ".join(j.name for j in c.joints)))
            c.has_weights = w
    return names


def stored_has_weights(st, name) -> bool:
    """refresh_weights가 저장한 결과로 판정(패널용, 정점 검사 없음)."""
    return name in set(filter(None, st.weighted_bones.split("\n")))


def bone_has_weights(arm, name) -> bool:
    """이 아마추어로 변형되는 메시에 그 뼈 이름의 버텍스 그룹이 있고 가중치가 실린 정점이 있는가
    (Maya판 joint_has_skin_weights)."""
    import bpy
    if arm is None:
        return False
    for ob in bpy.data.objects:
        if ob.type != 'MESH':
            continue
        if not any(m.type == 'ARMATURE' and m.object == arm for m in ob.modifiers) and ob.parent != arm:
            continue
        vg = ob.vertex_groups.get(name)
        if vg is None:
            continue
        gi = vg.index
        for v in ob.data.vertices:
            for g in v.groups:
                if g.group == gi and g.weight > 1e-6:
                    return True
    return False


def leg_twist_rows(st, side, limb="leg"):
    """Maya판 Leg·Arm Twist 섹션의 롤 비율 줄(순서대로): [(키, 라벨, 기본값, 활성)].
    위 마디 트위스트(기본 0) → '<아래 마디> (Roll)'(아래 트위스트가 모두 웨이트 없으면 1, 아니면 0;
    아래 마디에 웨이트가 없으면 비활성) → 아래 마디 트위스트(기본 1). 트위스트가 없으면 '(Roll)' 한 줄(기본 1).
    (Maya판 Arm은 upperArm=0/foreArm=1 — Leg와 같은 원칙)"""
    arm = st.armature
    comp = next((c for c in st.components if c.comp_type == "limb" and c.comp_name == limb
                 and c.side == side and len(c.joints) >= 2), None)
    if comp is None or arm is None:
        return []
    names = twist_split(st, weighted_only=True).get((side, limb), [])
    thigh, calf = comp.joints[0].name, comp.joints[1].name
    bones = arm.data.bones
    up, lo = [], []
    for n in names:
        b = bones.get(n)
        b = b.parent if b else None
        while b is not None:
            if b.name == thigh:
                up.append(n)
                break
            if b.name == calf:
                lo.append(n)
                break
            b = b.parent
    if not (up or lo):
        # 트위스트 없는 구조: 아래 마디 하나가 끝(발·손) 롤을 받는다(Maya판 _attach_forearm_roll_ratio, 기본 1)
        return [(f"{calf}__roll", f"{calf} (Roll)", 1.0, True)]
    rows = [(n, n, 0.0, True) for n in up]
    calf_def = 1.0 if lo and all(not stored_has_weights(st, n) for n in lo) else 0.0
    rows.append((f"{calf}__roll", f"{calf} (Roll)", calf_def, stored_has_weights(st, calf)))
    rows += [(n, n, 1.0, True) for n in lo]
    return rows


def limb_twist_rows(st, side):
    """다리·팔 롤 비율 줄 전부(저장·미러용)."""
    return leg_twist_rows(st, side, "leg") + leg_twist_rows(st, side, "arm")


def ensure_twist_ratios(st):
    """롤 비율 칸을 만든다(이미 있는 칸은 값 유지)."""
    for side in ("L", "R"):
        for key, _lab, dflt, _act in limb_twist_rows(st, side):
            if st.twist_ratios.get(key) is None:
                it = st.twist_ratios.add()
                it.name, it.value = key, dflt
