# -*- coding: utf-8 -*-
"""
core/skeleton_builder.py — Skeleton Builder 탭 ▸ Skeleton Build (Maya판 Skeleton Importer 등의 Blender판).

Skeleton Importer (Maya판 _build_skeleton_import_step1 / _finalize)
  1단계: 정해진 좌표(Maya cm, Y 위)로 표준 뼈대(L쪽)를 새 아마추어로 만들고, 크기 맞춤용 원(빈 오브젝트
         GlobalScale_CTRL, 반지름 50cm) 아래에 둔다 → 사용자가 원을 키우고 줄여 캐릭터에 맞춘다
  2단계: 원의 크기를 아마추어에 적용하고 원을 지운 뒤, L → R 미러(Blender 대칭, _L → _R)
  오리엔트는 하지 않는다 — Skeleton Analyzer ①②③(Custom 일반화)이 리그의 축 규칙으로 정리(결정).
  Preferred Angle은 Blender에 해당 없음.
좌표 변환: Maya (x, y, z) cm → Blender (x, −z, y) × 0.01 m.
"""
import bpy
from mathutils import Vector

from ...common.i18n import tr

CASES = ("PascalCase", "camelCase", "Snake_Case", "snake_case_lower")
_SPLIT = {"UpperArm": ["Upper", "Arm"], "LowerArm": ["Lower", "Arm"], "ForeArm": ["Fore", "Arm"],
          "UpperLeg": ["Upper", "Leg"], "LowerLeg": ["Lower", "Leg"], "ToeThumb": ["Toe", "Thumb"],
          "ToeIndex": ["Toe", "Index"], "ToeMiddle": ["Toe", "Middle"], "ToeRing": ["Toe", "Ring"],
          "ToePinky": ["Toe", "Pinky"]}
SCALE_EMPTY = "GlobalScale_CTRL"


def fmt(base: str, case: str) -> str:
    """Maya판 format_skeleton_base_name — COG는 어느 규칙에서도 COG/cog."""
    words = []
    for p in base.split("_"):
        words.extend(_SPLIT.get(p, [p]))
    if case == "PascalCase":
        return "".join("COG" if w == "COG" else w[:1].upper() + w[1:].lower() for w in words)
    if case == "camelCase":
        return "".join(("cog" if w == "COG" else w.lower()) if i == 0 else
                       ("COG" if w == "COG" else w[:1].upper() + w[1:].lower()) for i, w in enumerate(words))
    if case == "Snake_Case":
        return "_".join("COG" if w == "COG" else w[:1].upper() + w[1:].lower() for w in words)
    if case == "snake_case_lower":
        return "_".join("cog" if w == "COG" else w.lower() for w in words)
    return base


def import_template(o):
    """Maya판 1단계 좌표 그대로 → [(이름, Maya 좌표 cm, 부모 이름 또는 None)] (L쪽만)."""
    fn = lambda b: fmt(b, o["case"])
    out = []
    cog_y = 65.0
    parent = None
    if o["root"]:
        out.append((fn("Root"), (0, 0, 0), None))
        parent = fn("Root")
    if o["cog"]:
        out.append((fn("COG"), (0, cog_y, 0), parent))
        out.append((fn("Pelvis"), (0, cog_y, 0), fn("COG")))
        spine_parent, pelvis = fn("COG"), fn("Pelvis")
    else:
        out.append((fn("Pelvis"), (0, cog_y, 0), parent))
        spine_parent = pelvis = fn("Pelvis")
    last, y = spine_parent, cog_y
    for i in range(1, o["spine"] + 1):
        y += 6.0
        n = f"{fn('Spine')}_{i}"
        out.append((n, (0, y, 0), last))
        last = n
    last_spine, last_neck = last, last
    for i in range(1, o["neck"] + 1):
        y += 4.0
        n = f"{fn('Neck')}_{i}"
        out.append((n, (0, y, 0), last_neck))
        last_neck = n
    y += 5.0
    out.append((fn("Head"), (0, y, 0), last_neck))
    if o["eye"]:
        out.append((f"{fn('Eye')}_L", (3, y + 5, 5), fn("Head")))
    arm_y = cog_y + o["spine"] * 6.0 - 2.0
    cl, ua, la, hd = (f"{fn(b)}_L" for b in ("Clavicle", "UpperArm", "LowerArm", "Hand"))
    out += [(cl, (4, arm_y, 0), last_spine), (ua, (15, arm_y, -1), cl), (la, (30, arm_y, -3), ua),
            (hd, (45, arm_y, -3), la)]
    for f_base, off in zip(("Thumb", "Index", "Middle", "Ring", "Pinky"), (2, 0, -1, -2, -3)):
        prev = hd
        for i in range(1, o["finger"] + 1):
            n = f"{fn(f_base)}_{i}_L"
            out.append((n, (45 + i * 2.5, arm_y, -3 + off), prev))
            prev = n
    thigh_y, foot_y = cog_y - 5.0, 10.0
    th, ca, ft = (f"{fn(b)}_L" for b in ("Thigh", "Calf", "Foot"))
    out += [(th, (8, thigh_y, 0), pelvis), (ca, (8, foot_y + (thigh_y - foot_y) * 0.5, 2), th),
            (ft, (8, foot_y, -5), ca)]
    last_foot = ft
    if o["ball"]:
        out.append((f"{fn('Ball')}_L", (8, 3, 8), ft))
        last_foot = f"{fn('Ball')}_L"
    out.append((f"{fn('Toe')}_L", (8, 3, 15), last_foot))
    if o["toe_chains"]:
        for t_base, dx in zip(("ToeThumb", "ToeIndex", "ToeMiddle", "ToeRing", "ToePinky"), (-2, -1, 0, 1, 2)):
            prev = last_foot
            for i in range(1, o["toe"] + 1):
                n = f"{fn(t_base)}_{i}_L"
                out.append((n, (8 + dx, 3, 8 + i * 3.5), prev))
                prev = n
    return out


def _m2b(p):
    return Vector((p[0], -p[2], p[1])) * 0.01


def build_bones(arm_ob, joints):
    """[(이름, Maya 좌표, 부모)] → 편집 본. 꼬리는 처음으로 떨어져 있는 자식 쪽, 자식이 없으면 부모 방향으로 짧게."""
    pos = {n: _m2b(p) for n, p, _par in joints}
    kids = {}
    for n, _p, par in joints:
        if par:
            kids.setdefault(par, []).append(n)
    bpy.context.view_layer.objects.active = arm_ob
    bpy.ops.object.mode_set(mode='EDIT')
    E = arm_ob.data.edit_bones
    for n, _p, par in joints:
        h = pos[n]
        tgt = next((pos[k] for k in kids.get(n, []) if (pos[k] - h).length > 1e-4), None)
        if tgt is None:
            pp = pos.get(par) if par else None
            if pp is None and par and par in E:
                pp = E[par].head                                 # 기존 아마추어의 뼈가 부모(Bone Builder)
            d = (h - pp) if pp is not None and (h - pp).length > 1e-4 else Vector((0, 0, 1))
            tgt = h + d.normalized() * max(0.02, min(0.08, d.length * 0.5 if pp is not None else 0.08))
        e = E.new(n)
        e.head, e.tail = h, tgt
        e.use_deform = True
    for n, _p, par in joints:
        if par and par in E:
            E[n].parent = E[par]
    bpy.ops.object.mode_set(mode='OBJECT')


def import_step1(context, o, log):
    """1단계 — 새 아마추어 + 크기 맞춤 원. 이전 결과(같은 원)가 있으면 지우고 다시."""
    old = bpy.data.objects.get(SCALE_EMPTY)
    if old is not None:
        for ch in list(old.children):
            if ch.type == 'ARMATURE' and ch.get("riso_imported"):
                data = ch.data
                bpy.data.objects.remove(ch)
                if data.users == 0:
                    bpy.data.armatures.remove(data)
        bpy.data.objects.remove(old)
    if context.object is not None and context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    coll = context.collection or context.scene.collection
    emp = bpy.data.objects.new(SCALE_EMPTY, None)
    emp.empty_display_type = 'CIRCLE'
    emp.empty_display_size = 0.5                         # Maya 원 반지름 50cm
    emp.rotation_euler = (1.5707963, 0.0, 0.0)            # 바닥에 눕힌 원(Maya normal Y)
    coll.objects.link(emp)
    data = bpy.data.armatures.new("Skeleton")
    arm = bpy.data.objects.new("Skeleton", data)
    arm["riso_imported"] = True
    coll.objects.link(arm)
    build_bones(arm, import_template(o))
    arm.parent = emp
    arm.matrix_parent_inverse = emp.matrix_world.inverted()
    for x in context.selected_objects:
        x.select_set(False)
    emp.select_set(True)
    context.view_layer.objects.active = emp
    n = len(arm.data.bones)
    log(tr("Skeleton Importer: 1단계(L) 생성 완료 — {p0} 크기를 지금 캐릭터에 맞춰 조절해 주십시오. ({p1}개 본)",
           p0=SCALE_EMPTY, p1=n))
    return arm


def import_finalize(context, log):
    """2단계 — 원의 크기를 아마추어에 적용하고 원 삭제, L → R 미러."""
    emp = bpy.data.objects.get(SCALE_EMPTY)
    arm = next((c for c in (emp.children if emp else []) if c.type == 'ARMATURE'), None)
    if emp is None or arm is None:
        log(tr("Skeleton Importer: {p0}을 찾을 수 없습니다.", p0=SCALE_EMPTY))
        return None
    if context.object is not None and context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    mw = arm.matrix_world.copy()
    arm.parent = None
    arm.matrix_world = mw
    bpy.data.objects.remove(emp)
    for x in context.selected_objects:
        x.select_set(False)
    arm.select_set(True)
    context.view_layer.objects.active = arm
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)   # 크기를 본에 굳힘
    bpy.ops.object.mode_set(mode='EDIT')
    E = arm.data.edit_bones
    for e in E:
        e.select = e.select_head = e.select_tail = e.name.endswith("_L")
    nl = sum(1 for e in E if e.select)
    bpy.ops.armature.symmetrize()
    bpy.ops.object.mode_set(mode='OBJECT')
    nr = sum(1 for b in arm.data.bones if b.name.endswith("_R"))
    if "riso_imported" in arm:
        del arm["riso_imported"]
    log(tr("Skeleton Importer: 2단계 완료 — 크기 적용, L → R 미러 {p0}개(왼쪽 {p1}개). "
           "다음: Skeleton Analyzer에서 ① 계층 검사 → ② → ③", p0=nr, p1=nl))
    return arm


# ── Skeleton Builder(가이드 기반, Maya판 _skel2_*) ─────────────────────
# 줄 상태는 바뀌지 않는 내부 열쇠(예: upperarm_l_1)로 저장하고, 표시 이름은 그때그때 계산 —
# 이름 규칙이나 Arm·Leg 명명을 바꿔도 가이드·부모 지정이 유지된다(Maya판과 같은 설계).
ARM_NAMINGS = ("UpperArm / LowerArm", "Arm / ForeArm")
LEG_NAMINGS = ("Thigh / Calf", "UpperLeg / LowerLeg")
SECTIONS = ("center", "arm", "leg")


def skb2_settings(st):
    return dict(root_on=st.skb2_root, cog_on=st.skb2_cog, eye_on=st.skb2_eye, spine_count=st.skb2_spine,
                neck_count=st.skb2_neck, finger_segs=st.skb2_finger, toe_chain_on=st.skb2_toechain,
                toe_chain_segs=st.skb2_toechain_segs, arm_naming=st.skb2_arm_naming, leg_naming=st.skb2_leg_naming,
                case_type=st.skb2_case, ua_segs=st.skb2_ua, la_segs=st.skb2_la, hd_segs=st.skb2_hd, th_segs=st.skb2_th,
                ca_segs=st.skb2_ca, ft_segs=st.skb2_ft, ball_on=st.skb2_ball, ba_segs=st.skb2_ba, to_segs=st.skb2_to,
                arm_twist_on=st.skb2_armtwist, arm_twist_count=st.skb2_armtwist_n, leg_twist_on=st.skb2_legtwist,
                leg_twist_count=st.skb2_legtwist_n)


def key_lists(s):
    """Maya판 _skel2_key_list 그대로 — 섹션마다 (열쇠, 기본 부모 열쇠) 순서."""
    center, arm, leg = [], [], []
    last = None
    if s["root_on"]:
        center.append(("root", "None")); last = "root"
    if s["cog_on"]:
        center.append(("cog", last or "None")); last = "cog"
    center.append(("pelvis", last or "None"))
    _last = "pelvis"
    for i in range(1, s["spine_count"] + 1):
        k = f"spine_{i}"; center.append((k, _last)); _last = k
    last_spine = _last
    for i in range(1, s["neck_count"] + 1):
        k = f"neck_{i}"; center.append((k, _last)); _last = k
    center.append(("head", _last))
    if s["eye_on"]:
        center.append(("eye_l", "head"))
    arm.append(("clavicle_l", last_spine))
    _last = "clavicle_l"
    for i in range(1, s["ua_segs"] + 1):
        k = f"upperarm_l_{i}"; arm.append((k, _last)); _last = k
    last_ua = _last
    if s["arm_twist_on"]:
        for i in range(1, s["arm_twist_count"] + 1):
            arm.append((f"armtwist_upper_l_{i}", last_ua))
    _last = last_ua
    for i in range(1, s["la_segs"] + 1):
        k = f"lowerarm_l_{i}"; arm.append((k, _last)); _last = k
    last_la = _last
    if s["arm_twist_on"]:
        for i in range(1, s["arm_twist_count"] + 1):
            arm.append((f"armtwist_lower_l_{i}", last_la))
    _last = last_la
    for i in range(1, s["hd_segs"] + 1):
        k = f"hand_l_{i}"; arm.append((k, _last)); _last = k
    last_hd = _last
    for f_key in ("thumb", "index", "middle", "ring", "pinky"):
        _lf = last_hd
        for i in range(1, s["finger_segs"] + 1):
            k = f"finger_{f_key}_l_{i}"; arm.append((k, _lf)); _lf = k
    _last = "pelvis"
    for i in range(1, s["th_segs"] + 1):
        k = f"thigh_l_{i}"; leg.append((k, _last)); _last = k
    last_th = _last
    if s["leg_twist_on"]:
        for i in range(1, s["leg_twist_count"] + 1):
            leg.append((f"legtwist_upper_l_{i}", last_th))
    _last = last_th
    for i in range(1, s["ca_segs"] + 1):
        k = f"calf_l_{i}"; leg.append((k, _last)); _last = k
    last_ca = _last
    if s["leg_twist_on"]:
        for i in range(1, s["leg_twist_count"] + 1):
            leg.append((f"legtwist_lower_l_{i}", last_ca))
    _last = last_ca
    for i in range(1, s["ft_segs"] + 1):
        k = f"foot_l_{i}"; leg.append((k, _last)); _last = k
    last_ba = _last
    if s["ball_on"]:
        _lb = _last
        for i in range(1, s["ba_segs"] + 1):
            k = f"ball_l_{i}"; leg.append((k, _lb)); _lb = k
        last_ba = _lb
    _lt = last_ba
    for i in range(1, s["to_segs"] + 1):
        k = f"toe_l_{i}"; leg.append((k, _lt)); _lt = k
    if s["toe_chain_on"]:
        for t_key in ("thumb", "index", "middle", "ring", "pinky"):
            _ltc = last_ba
            for i in range(1, s["toe_chain_segs"] + 1):
                k = f"toechain_{t_key}_l_{i}"; leg.append((k, _ltc)); _ltc = k
    return {"center": center, "arm": arm, "leg": leg}


def display_name(key, s):
    """Maya판 _skel2_display_name 그대로 — 열쇠 → 지금 이름 규칙의 표시 이름."""
    fn = lambda b: fmt(b, s["case_type"])

    def seg(raw, side, idx, total):
        base = fn(raw)
        return f"{base}{side}" if total == 1 else f"{base}_{idx}{side}"
    arm_u = "UpperArm" if s["arm_naming"] == ARM_NAMINGS[0] else "Arm"
    arm_l = "LowerArm" if s["arm_naming"] == ARM_NAMINGS[0] else "ForeArm"
    leg_u = "Thigh" if s["leg_naming"] == LEG_NAMINGS[0] else "UpperLeg"
    leg_l = "Calf" if s["leg_naming"] == LEG_NAMINGS[0] else "LowerLeg"
    fixed = {"root": fn("Root"), "cog": fn("COG"), "pelvis": fn("Pelvis"), "head": fn("Head"),
             "eye_l": f"{fn('Eye')}_L", "clavicle_l": f"{fn('Clavicle')}_L"}
    if key in fixed:
        return fixed[key]
    if key.startswith("spine_"):
        return f"{fn('Spine')}_{key.split('_')[1]}"
    if key.startswith("neck_"):
        return f"{fn('Neck')}_{key.split('_')[1]}"
    i = int(key.rsplit("_", 1)[1]) if key[-1].isdigit() else 1
    table = (("upperarm_l_", arm_u, "ua_segs"), ("lowerarm_l_", arm_l, "la_segs"), ("hand_l_", "Hand", "hd_segs"),
             ("armtwist_upper_l_", f"{arm_u}_Twist", "arm_twist_count"),
             ("armtwist_lower_l_", f"{arm_l}_Twist", "arm_twist_count"),
             ("thigh_l_", leg_u, "th_segs"), ("calf_l_", leg_l, "ca_segs"), ("foot_l_", "Foot", "ft_segs"),
             ("legtwist_upper_l_", f"{leg_u}_Twist", "leg_twist_count"),
             ("legtwist_lower_l_", f"{leg_l}_Twist", "leg_twist_count"),
             ("ball_l_", "Ball", "ba_segs"), ("toe_l_", "Toe", "to_segs"))
    for pre, raw, cnt in table:
        if key.startswith(pre):
            return seg(raw, "_L", i, s[cnt])
    for f_key, base in (("thumb", "Thumb"), ("index", "Index"), ("middle", "Middle"), ("ring", "Ring"),
                        ("pinky", "Pinky")):
        if key.startswith(f"finger_{f_key}_l_"):
            return seg(base, "_L", i, s["finger_segs"])
        if key.startswith(f"toechain_{f_key}_l_"):
            return seg(f"Toe{base}", "_L", i, s["toe_chain_segs"])
    return key


def sync_rows(st):
    """설정에 맞춰 줄 목록을 맞춘다 — 있던 열쇠의 상태는 그대로, 새 열쇠는 기본값(만들기·부모 켬, 기본 부모)."""
    s = skb2_settings(st)
    lists = key_lists(s)
    have = {r.key: r for r in st.skb2_rows}
    for sec in SECTIONS:
        for key, dp in lists[sec]:
            r = have.get(key)
            if r is None:
                r = st.skb2_rows.add()
                r.key = key
            if not r.parent_custom:                     # 직접 고르지 않은 줄은 지금 구조의 기본 부모를 따름
                r.parent_key = dp
            r.section = sec
            r.name = display_name(key, s)
    names = {k: display_name(k, s) for sec in SECTIONS for k, _dp in lists[sec]}
    for r in st.skb2_rows:
        r["_sync"] = True
        r.parent_name = names.get(r.parent_key, "") if r.parent_key != "None" else ""
        del r["_sync"]
    st.skb2_names.clear()
    for sec in SECTIONS:
        for k, _dp in lists[sec]:
            st.skb2_names.add().name = names[k]
    return lists


def build_from_guides(context, st, log):
    """Maya판 _skel2_build_from_guides — 가이드 위치에 관절, 부모 연결, L → R 미러(오리엔트는 ③에 맡김)."""
    lists = sync_rows(st)
    s = skb2_settings(st)
    rows = {r.key: r for r in st.skb2_rows}
    joints, made = [], set()
    for sec in SECTIONS:
        for key, _dp in lists[sec]:
            r = rows.get(key)
            if r is None or not r.create or r.guide is None:
                continue
            p = r.guide.matrix_world.translation
            joints.append([display_name(key, s), p.copy(), None, key])
            made.add(key)
    if not joints:
        log(tr("Skeleton Builder: 생성된 조인트가 없습니다 — 가이드를 지정했는지 확인해 주십시오."))
        return None
    for j in joints:
        r = rows[j[3]]
        if r.parent_on and r.parent_key in made:
            j[2] = display_name(r.parent_key, s)
    if context.object is not None and context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    coll = context.collection or context.scene.collection
    data = bpy.data.armatures.new("Skeleton")
    arm = bpy.data.objects.new("Skeleton", data)
    coll.objects.link(arm)
    # build_bones는 Maya 좌표를 받으므로 월드 → Maya 좌표로 넘긴다
    build_bones(arm, [(n, (p.x * 100, p.z * 100, -p.y * 100), par) for n, p, par, _k in joints])
    for x in context.selected_objects:
        x.select_set(False)
    arm.select_set(True)
    context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode='EDIT')
    E = arm.data.edit_bones
    for e in E:
        e.select = e.select_head = e.select_tail = e.name.endswith("_L")
    nl = sum(1 for e in E if e.select)
    if nl:
        bpy.ops.armature.symmetrize()
    bpy.ops.object.mode_set(mode='OBJECT')
    log(tr("Skeleton Builder: 빌드 완료 — {p0}개 조인트 생성, L → R 미러 {p1}개. 다음: Skeleton Analyzer에서 ① → ② → ③",
           p0=len(arm.data.bones), p1=sum(1 for b in arm.data.bones if b.name.endswith("_R"))))
    return arm


# ── Bone Builder(임의 체인, Maya판 _skel3_*) ─────────────────────────────
# 체인마다 바뀌지 않는 번호(uid)로 줄을 저장 — 앞 체인을 지워도 뒤 체인의 지정이 섞이지 않는다.
# 미러·이름 규칙 없음(Maya판과 같음). 오리엔트는 ③에 맡김. Blender판 추가: Analyzer 아마추어에 바로 추가할 수 있고,
# 그때는 기존 뼈도 부모로 고를 수 있다(아마추어끼리는 본을 부모로 이을 수 없어서).
BONE_PREFIX = "bone:"


def chain_unique(st, ch):
    """Maya판 _skel3_unique_name — 같은 이름이 앞에 있으면 _Sub2, _Sub3 …"""
    occ = 0
    for c in st.skb3_chains:
        if c.uid == ch.uid:
            break
        if c.name == ch.name:
            occ += 1
    return ch.name if occ == 0 else f"{ch.name}_Sub{occ + 1}"


def sync_chains(st):
    """체인 설정에 맞춰 줄을 맞춘다. 표시 이름 = {체인 고유 이름}_{번호}."""
    names = {}
    alive = set()
    for ch in st.skb3_chains:
        u = chain_unique(st, ch)
        for j in range(1, ch.count + 1):
            key = f"{ch.uid}_{j}"
            names[key] = f"{u}_{j}"
            alive.add(key)
    have = {r.key: r for r in st.skb3_rows}
    for ch in st.skb3_chains:
        for j in range(1, ch.count + 1):
            key = f"{ch.uid}_{j}"
            r = have.get(key)
            if r is None:
                r = st.skb3_rows.add()
                r.key = key
            r.section = str(ch.uid)
            if not r.parent_custom:
                r.parent_key = "None" if j == 1 else f"{ch.uid}_{j - 1}"
            r.name = names[key]
    for i in range(len(st.skb3_rows) - 1, -1, -1):             # 지운 체인·줄인 개수의 줄은 정리
        if st.skb3_rows[i].key not in alive:
            st.skb3_rows.remove(i)
    arm = st.armature if st.skb3_into_armature else None
    for r in st.skb3_rows:
        r["_sync"] = True
        pk = r.parent_key
        r.parent_name = (names.get(pk, "") if not pk.startswith(BONE_PREFIX) else pk[len(BONE_PREFIX):]) \
            if pk != "None" else ""
        del r["_sync"]
    st.skb3_names.clear()
    for k in [f"{ch.uid}_{j}" for ch in st.skb3_chains for j in range(1, ch.count + 1)]:
        st.skb3_names.add().name = names[k]
    if arm is not None and arm.type == 'ARMATURE':
        for b in arm.data.bones:
            if b.name not in names.values():
                st.skb3_names.add().name = b.name
    return names


def build_bones_from_guides(context, st, log):
    """Maya판 _skel3_build_from_guides — 가이드 위치에 관절, 부모 연결(오리엔트는 ③에 맡김)."""
    names = sync_chains(st)
    rows = {r.key: r for r in st.skb3_rows}
    target = st.armature if (st.skb3_into_armature and st.armature is not None) else None
    existing = set(target.data.bones.keys()) if target else set()
    joints, made = [], set()
    for ch in st.skb3_chains:
        for j in range(1, ch.count + 1):
            key = f"{ch.uid}_{j}"
            r = rows.get(key)
            if r is None or not r.create or r.guide is None:
                continue
            if names[key] in existing:
                log(tr("Bone Builder: {p0} 이름의 본이 이미 있어 건너뜁니다.", p0=names[key]))
                continue
            joints.append([names[key], r.guide.matrix_world.translation.copy(), None, key])
            made.add(key)
    if not joints:
        log(tr("Bone Builder: 생성된 조인트가 없습니다 — 가이드 오브젝트를 확인해 주십시오."))
        return None
    for jt in joints:
        r = rows[jt[3]]
        if not r.parent_on or r.parent_key == "None":
            continue
        if r.parent_key.startswith(BONE_PREFIX):
            if target is not None and r.parent_key[len(BONE_PREFIX):] in existing:
                jt[2] = r.parent_key[len(BONE_PREFIX):]
        elif r.parent_key in made:
            jt[2] = names[r.parent_key]
    if context.object is not None and context.object.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    if target is None:
        coll = context.collection or context.scene.collection
        target = bpy.data.objects.new("Bones", bpy.data.armatures.new("Bones"))
        coll.objects.link(target)
    inv = target.matrix_world.inverted()
    loc = [(n, inv @ p, par) for n, p, par, _k in joints]
    # build_bones는 Maya 좌표(cm, Y 위)를 받는다 — 아마추어 공간 좌표를 거꾸로 바꿔 넘김
    build_bones(target, [(n, (p.x * 100, p.z * 100, -p.y * 100), par) for n, p, par in loc])
    log(tr("Bone Builder: 빌드 완료 — {p0}개 조인트 생성 ({p1})", p0=len(joints), p1=target.name))
    return target
