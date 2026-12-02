# -*- coding: utf-8 -*-
"""build/manifest_collect.py — 빌드가 끝난 뒤 피커용 빌드 내역을 모아 컨트롤 리그 오브젝트 속성으로 쓴다
(Maya판 builder/manifest_collect.py의 Blender판, 같은 순서·같은 규칙).

· 이름은 빌드가 정할 때 쓴 값으로만 구한다 — 컴포넌트의 뼈 이름 + 빌드와 같은 접미, Addbone은 빌드와 같은
  layout(그룹·세부 키·Set). 규칙을 따로 베끼지 않는다.
· 두 방향으로 확인: 규칙으로 구한 이름 → 리그에 있는지(없으면 missing, 진단 로그),
  리그의 컨트롤(*_CTRL 포즈 본) → 어느 역할에도 안 잡히면 other.
· 지원하지 않는 구조(팔 없는 손 hand, 따로 만든 발 foot)는 other.
"""
from ....common.i18n import tr
from .. import manifest as _mf

_FINGER_WORDS = ("thumb", "index", "middle", "ring", "pinky")


def _limb_prefix(kind):
    """Maya _get_limb_guide_prefix — 팔 hand, 다리 foot(Set·PV 컨트롤 이름 앞부분)."""
    return "hand" if kind == "arm" else "foot"


def _hierarchy(ctx):
    """Maya riso_hierarchy 값: master_root / root_cog / root_pelvis."""
    if ctx.opts.get("hierarchy_naming") == "MASTER":
        return "master_root"
    has_cog = any(c["type"] == "root" and c.get("notes") == "COG" for c in ctx.comps)
    return "root_cog" if has_cog else "root_pelvis"


def collect(ctx, setpart=None):
    """→ (ManifestData, 리그 컨트롤 이름들). setpart = 빌드의 SetPart(Addbone layout·IK 기록)."""
    rig, skel = ctx.arm, ctx.skel
    P = rig.pose.bones
    md = _mf.ManifestData()
    scene = [pb.name for pb in P if pb.name.endswith("_CTRL")]
    present = set(scene)
    comps = ctx.comps

    def pick(cands):
        for c in cands:
            if c and c in present:
                return c
        return cands[0] if cands else None

    joint_part = {}
    ms = "Master_Set_CTRL"
    ms_keys = set(P[ms].keys()) if ms in P else set()
    ms_attr = (lambda a: a if a in ms_keys else None)  # noqa: E731
    master = ctx.opts.get("hierarchy_naming") == "MASTER"

    # 전역 — 루트·COG·Pelvis
    for comp in (c for c in comps if c["type"] == "root" and c["joints"]):
        s = comp["joints"][0]
        if comp.get("notes") == "pelvis":
            md.set_global("pelvis", pick([f"{s}_CTRL"]))
            if f"{s}_sub_CTRL" in present:
                md.set_global("pelvis_sub", f"{s}_sub_CTRL")
        elif comp.get("notes") == "COG":
            md.set_global("cog", pick(["COG_CTRL", f"{s}_CTRL"]))
            sub = pick(["COG_sub_CTRL", f"{s}_sub_CTRL"])
            if sub in present:
                md.set_global("cog_sub", sub)
        else:
            base = (["Master", s] if master else [s, "root"])
            md.set_global("tier1", pick([f"{b}_CTRL" for b in base]))
            sub = pick([f"{b}_sub_CTRL" for b in base])
            if sub in present:
                md.set_global("tier1_sub", sub)
    # 빌려온 COG — COG 자리 이름은 계층 방식마다 다름(Maya판 _TIER_NAME_MAP의 tier2):
    # root-COG · root-pelvis는 COG, Master-root는 root(그 위 최상위가 Master)
    t2 = "root" if master else "COG"
    if "cog" not in md.globals and f"{t2}_CTRL" in present:
        md.set_global("cog", f"{t2}_CTRL")
        if f"{t2}_sub_CTRL" in present:
            md.set_global("cog_sub", f"{t2}_sub_CTRL")
    for role, name in (("master_set", ms), ("addbone_set", "Addbone_Set_CTRL"), ("set_parent", "Set_parent_CTRL")):
        if name in present:
            md.set_global(role, name)
    for n in [md.globals.get("tier1")] + scene:
        if n and n in present and "Global_Scale" in P[n].keys():
            md.set_global_attr("global_scale", n, "Global_Scale")
            break
    if ms in P:
        for a in P[ms].keys():
            v = P[ms][a]
            if not a.startswith("_") and isinstance(v, (bool, int, float)):
                md.master_set_attrs.append(a)

    # 팔다리
    for comp in (c for c in comps if c["type"] == "limb" and c["name"] in ("arm", "leg")):
        lr, S = comp["side"].lower(), comp["side"].upper()
        p = md.part(f"{comp['name']}_{lr}", comp["name"], lr)
        md.set_vis(p, ms_attr(f"{S}_{comp['name']}"))
        js = list(comp["joints"])
        root, mid, end = (js + [None, None, None])[:3]
        for j in js:
            joint_part[j] = p["id"]
            fore = comp["name"] == "leg" and any(t in j.lower() for t in ("ball", "toe"))
            if fore and f"{j}_CTRL" in present:
                md.add_role(p, "toe", [f"{j}_CTRL"])
            else:
                md.add_role(p, "fk", [f"{j}_FK_CTRL"])
        md.add_role(p, "ik", [f"{end}_IK_CTRL"])
        for role, b in (("ik_mid", mid), ("ik_root", root)):
            if b and f"{b}_IK_CTRL" in present:
                md.add_role(p, role, [f"{b}_IK_CTRL"])
        pre = _limb_prefix(comp["name"])
        md.add_role(p, "pv", [f"{pre}_PV_{lr}_IK_CTRL"])
        set_ctrl = f"{pre}_{lr}_Set_CTRL"
        md.add_role(p, "set", [set_ctrl])
        if set_ctrl in present and "IKFK" in P[set_ctrl].keys():
            md.set_switch(p, set_ctrl, "IKFK")
        if comp["name"] == "arm" and f"hand_{lr}_Finger_CTRL" in present:
            md.add_role(p, "finger_anim", [f"hand_{lr}_Finger_CTRL"])
    for comp in (c for c in comps if c["type"] == "limb" and c["name"] == "clavicle"):
        lr = comp["side"].lower()
        p = md.part(f"arm_{lr}", "arm", lr)
        md.add_role(p, "clavicle", [f"{j}_CTRL" for j in comp["joints"]])

    def owner_part(jnt):
        """뼈의 위쪽으로 올라가며 처음 만나는 팔다리 뼈의 부위 id(스킨 뼈대 계층)."""
        b = skel.data.bones.get(jnt)
        b = b.parent if b is not None else None
        while b is not None:
            if b.name in joint_part:
                return joint_part[b.name]
            b = b.parent
        return None

    for comp in (c for c in comps if c["type"] in ("twist", "toe") and c["joints"]):
        names = [f"{j}_CTRL" for j in comp["joints"]]
        pid = owner_part(comp["joints"][0])
        if pid:
            md.add_role(md.part(pid, pid.split("_")[0], pid.split("_")[-1]),
                        "twist" if comp["type"] == "twist" else "toe", names)
        else:
            md.extra_other.extend(names)
    for comp in (c for c in comps if c["type"] in ("hand", "foot")):
        md.extra_other.extend(f"{j}_CTRL" for j in comp["joints"])

    # 손가락
    for comp in (c for c in comps if c["type"] == "finger"):
        lr, S = comp["side"].lower(), comp["side"].upper()
        p = md.part(f"finger_{lr}", "finger", lr)
        md.set_vis(p, ms_attr(f"{S}_arm"))
        key = next((w for w in _FINGER_WORDS if w in comp["name"].lower()), comp["name"].lower())
        md.add_finger(p, key, "fk", [f"{j}_CTRL" for j in comp["joints"]])
        for role, n in (("ik", f"{key}_{lr}_IK_CTRL"), ("pv", f"{key}_PV_{lr}_IK_CTRL")):
            if n in present:
                md.add_finger(p, key, role, [n])
        if f"hand_{lr}_Finger_CTRL" in present:
            md.add_role(p, "anim", [f"hand_{lr}_Finger_CTRL"])

    # 스파인
    for comp in (c for c in comps if c["type"] == "spine"):
        p = md.part("spine", "spine", "c")
        md.set_vis(p, ms_attr("Spine"))
        md.add_role(p, "fk", [f"{j}_FK_CTRL" for j in comp["joints"]])
        md.add_role(p, "ik", [f"spine_{i:02d}_IK_CTRL" for i in range(1, len(comp["joints"]) + 3)
                              if f"spine_{i:02d}_IK_CTRL" in present])
        if "spine_Set_CTRL" in present:
            md.add_role(p, "set", ["spine_Set_CTRL"])
            if "IKFK" in P["spine_Set_CTRL"].keys():
                md.set_switch(p, "spine_Set_CTRL", "IKFK")

    # 목·머리, 눈
    for comp in (c for c in comps if c["type"] == "head" and c["joints"]):
        p = md.part("head", "head", "c")
        md.set_vis(p, ms_attr("Head"))
        names = [f"{j}_CTRL" for j in comp["joints"]]
        md.add_role(p, "neck", names[:-1])
        md.add_role(p, "head", names[-1:])
    if "Eye_all_CTRL" in present:
        p = md.part("eye", "eye", "c")
        md.set_vis(p, ms_attr("Eye"))
        md.add_role(p, "all", ["Eye_all_CTRL"])
        for lr in ("l", "r"):
            if f"Eye_{lr}_CTRL" in present:
                md.add_role(p, lr, [f"Eye_{lr}_CTRL"])

    # Addbone — 빌드와 같은 layout(그룹·세부 키·Set). 그룹이면 {그룹}_Set_CTRL, 단독이면 공용 Addbone_Set_CTRL.
    lay = getattr(setpart, "lay", None) if setpart is not None else None
    if lay is not None:
        from .. import addbone as ab
        enabled = {c["name"] for c in comps if c["type"] == "extra" and c.get("enabled", True)}
        for gk, cs in lay["groups"].items():
            for comp in cs:
                if comp.comp_name not in enabled:
                    continue
                if lay["is_group"](gk):
                    group, set_ctrl = gk, (f"{gk}_Set_CTRL" if f"{gk}_Set_CTRL" in present else None)
                else:
                    group, set_ctrl = "addbone_set", ("Addbone_Set_CTRL" if "Addbone_Set_CTRL" in present else None)
                subkey = lay["subkey_of"].get(ab.member_key(comp), comp.comp_name)
                sw = f"{subkey}_IKFK"
                has_sw = bool(set_ctrl) and sw in P[set_ctrl].keys()
                g = md.addbone_group(group, set_ctrl)
                js = [j.name for j in comp.joints]
                fk = [f"{j}_FK_CTRL" for j in js if f"{j}_FK_CTRL" in present]
                ik = [n for n in (f"{js[-1]}_IK_CTRL",) if n in present]
                if not ik:
                    ik = [f"{j}_IK_CTRL" for j in reversed(js) if f"{j}_IK_CTRL" in present][:1]
                g["chains"].append({"name": comp.comp_name, "fk": fk, "ik": ik,
                                    "switch": sw if (has_sw and ik) else None})
    return md, scene


def write(ctx, setpart=None, version="", source=""):
    """빌드 끝에서 부른다 — 컨트롤 리그 오브젝트 속성으로. 실패해도 빌드는 성공으로 두고 경고 한 줄(부르는 쪽)."""
    md, scene = collect(ctx, setpart)
    attrs, used, missing, other = md.to_attrs(scene)
    # 최상위 노드 업벡터(Maya판 riso_up_axis) — 피커·내보내기 도구 참고용(피커는 선택·전환에 쓰지 않음)
    skel = getattr(ctx, "skel", None)
    attrs[_mf.PREFIX + "up_axis"] = str(skel.get("rbUpAxis", "Z")) if skel is not None else "Z"
    n_attrs = _mf.write_rig_attrs(ctx.arm, attrs, version, source, _hierarchy(ctx))
    n_parts = len((attrs.get(_mf.PREFIX + "parts") or "").split())
    n_groups = len((attrs.get(_mf.PREFIX + "addbone_groups") or "").split())
    ctx.log(tr("피커용 빌드 내역: 리그 속성 {p0}개 — 컨트롤 {p1}개(부위 {p2}개, Addbone 그룹 {p3}개), 기타 {p4}개",
               p0=n_attrs, p1=len(used), p2=n_parts, p3=n_groups, p4=len(other)))
    if missing:
        ctx.log(tr("피커용 빌드 내역: 규칙으로 구한 이름 중 리그에 없는 것 {p0}개 — {p1}",
                   p0=len(missing), p1=", ".join(missing[:6])))
    return attrs
