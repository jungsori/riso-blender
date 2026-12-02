# -*- coding: utf-8 -*-
"""
core/lattice_deform.py — Deform Build · Lattice Deform (Maya판 _build_head_lattice_deformer 이식).

선택한 메시(머리 등)에 라티스 Squash&Stretch 디포머를 만든다. CTRL Build와 독립(머리 컨트롤 이름만 받음).

Blender판 구조(결정: 레스트 공간)
  Blender 라티스 모디파이어에는 Maya의 Base(기준 라티스)가 없어, 머리를 따라가는 라티스를 만들면 머리 움직임이
  두 번 들어간다. 그래서 라티스 모디파이어를 메시의 Armature **앞**(레스트 공간)에 두고, 컨트롤의 **머리 기준
  움직임만** 레스트 공간의 체인에 옮긴다. 그 뒤 스킨이 머리를 따라 옮기므로 머리 회전·글로벌 스케일은 스킨이
  처리한다(Maya판의 Roll 연결·Global Scale 입력이 필요 없음).

  라티스: 메시 경계 상자에 맞춘 2 × 2 × 분할(세로 = Blender Z), 보간은 Blender 기본(B-spline),
          점마다 같은 높이의 체인 마디에 버텍스 그룹 웨이트 1 → 라티스 오브젝트의 Armature 모디파이어
  Mode 2(Single Chain): 상자 중심 세로 체인 1벌 + 커브 + Spline IK, 컨트롤 = 원(반지름 = 라티스 가로 폭의 절반 × 1.25)
  Mode 1(Quad Chain):   네 모서리 체인 4벌, 컨트롤 = 네 모서리를 잇는 사각형 × 1.25(모든 채널 열림)
  컨트롤: 머리 컨트롤의 자식(Bottom·Top 또는 Bottom·Mid·Top). 레스트 공간의 거울 본이 컨트롤의 로컬 변형을 받고,
          BindSkin(Mode 2 = 중심, Mode 1 = 네 모서리)이 그 자식
  커브: 점마다 BindSkin들의 변환을 받은 점을 Maya 기본 바인드 웨이트(d⁻⁴ 정규화)로 섞어 Hook (애드본 IK와 같은 방식)
  스트레치·스쿼시: 커브 길이 ÷ 빌드 길이 → Head_Deform_SS(Both·Stretch·Squash) · Head_Deform_SS_Intensity
  기록: scene.riso.lattice_records(JSON) — 초기화가 이번까지 만든 본·오브젝트·모디파이어·드라이버·속성을 모두 지운다.
"""
import json
import math
import re

import bpy
from mathutils import Matrix, Vector

from ...common.i18n import tr
from .build.colors import apply_bone_color

UP, FRONT = Vector((0.0, 0.0, 1.0)), Vector((0.0, -1.0, 0.0))
COLL_CTRL = "RISO_CTRL"
COLL_LAT = "RISO_Lattice_MCH"
SS_PROP, SSI_PROP = "Head_Deform_SS", "Head_Deform_SS_Intensity"
WIDGET_PREFIX = "WGT-RISO_"


def _hex_rgb(h):
    if isinstance(h, (tuple, list)) or hasattr(h, "__len__") and not isinstance(h, str):
        return tuple(float(x) for x in list(h)[:3])
    h = (h or "#ff4800").lstrip("#")
    if len(h) != 6:
        h = "ff4800"
    return tuple(int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))


def _prefix(name):
    p = re.sub(r"[^A-Za-z0-9_]", "_", name.split("|")[-1].split(":")[-1])
    return "_" + p if p[:1].isdigit() else p


def _skin_weights(p, anchors):
    """Maya 기본 바인드(거리, 감쇠 4) — 영향 둘에서 출력과 맞춘 식을 영향 셋까지 일반화: w ∝ d⁻⁴."""
    ds = [(p - a).length for a in anchors]
    if min(ds) < 1e-9:
        return [1.0 if d < 1e-9 else 0.0 for d in ds]
    inv = [d ** -4 for d in ds]
    s = sum(inv)
    return [x / s for x in inv]


def _records(st):
    try:
        return json.loads(st.lattice_records or "[]")
    except ValueError:
        return []


def has_records(st):
    return bool(_records(st))


# ── 만들기 ─────────────────────────────────────────────────────────────
def build(scene, arm, meshes, head_ctrl, start, mode, ctrl_count, color_hex, log):
    """Maya판 _build_head_lattice_deformer. 반환: 성공 여부."""
    st = scene.riso
    from .build import engine as _eng
    arm = _eng.rig_of(arm) or arm                    # 분리 구조: 컨트롤·라티스 본은 컨트롤 리그에
    if not meshes:
        log(tr("Lattice Deform: 라티스를 적용할 메쉬(들)를 먼저 선택해 주십시오!"))
        return False
    if arm is None or head_ctrl not in arm.data.bones:
        log(tr("Lattice Deform: {p0}을 찾지 못했습니다.", p0=head_ctrl))
        return False
    prefix = _prefix(meshes[0].name)
    if any(b.name.startswith(prefix + "_Head_deform_CTRL") for b in arm.data.bones):
        log(tr("Lattice Deform: {p0}에 이미 만든 결과가 있습니다. 초기화 후 다시 만들어 주십시오.", p0=prefix))
        return False
    rec = {"prefix": prefix, "bones": [], "objects": [], "mods": [], "props": [], "groups": []}
    mw_inv = arm.matrix_world.inverted()

    # 경계 상자(레스트 = 메시 데이터 그대로) — 아마추어 공간
    pts = [mw_inv @ (ob.matrix_world @ v.co) for ob in meshes for v in ob.data.vertices]
    if not pts:
        log(tr("Lattice Deform: 메시에 정점이 없습니다."))
        return False
    lo = Vector([min(p[i] for p in pts) for i in range(3)])
    hi = Vector([max(p[i] for p in pts) for i in range(3)])
    size = Vector([max(hi[i] - lo[i], 1e-4) for i in range(3)])
    ctr = (lo + hi) * 0.5
    step = size.z / (start - 1.0)
    mid = (start + 1) // 2
    tgt = [1, start] if ctrl_count == 2 else [1, mid, start]
    zk = [lo.z + k * step for k in range(start)]                       # 마디 높이(k = 0 … start−1)
    corners = [(0, 0), (1, 0), (0, 1), (1, 1)]                         # (u, v): u 0 = −X, v 0 = −Y(앞)

    def cpos(u, v, k):
        return Vector((lo.x if u == 0 else hi.x, lo.y if v == 0 else hi.y, zk[k]))

    def cname(u, v):
        return f"{'front' if v == 0 else 'back'}_{'right' if u == 0 else 'left'}"
    chains = ([("center", [Vector((ctr.x, ctr.y, z)) for z in zk], None)] if mode == 2 else
              [(cname(u, v), [cpos(u, v, k) for k in range(start)], (u, v)) for u, v in corners])

    # ── 본(Edit) ──
    prev_active = bpy.context.view_layer.objects.active
    prev_mode = arm.mode
    _eng._set_mode(arm, 'EDIT')                       # 숨긴 리그도 잠깐 보이게 해서 전환
    E = arm.data.edit_bones
    made = rec["bones"]

    def nb(name, head, length, parent, ctrl=False):
        e = E.new(name)
        e.head, e.tail = head, head + UP * length
        e.align_roll(FRONT)
        e.use_deform = False
        if parent:
            e.parent = E[parent]
        made.append(name)
        return e

    L = size.z
    root = f"{prefix}_lattice_root"
    nb(root, Vector((ctr.x, ctr.y, lo.z)), 0.1 * L, None)
    hrest = f"{prefix}_head_rest"
    he = E[head_ctrl]
    e = E.new(hrest)
    e.head, e.tail, e.roll = he.head.copy(), he.tail.copy(), he.roll
    e.use_deform = False
    made.append(hrest)
    ctrls, mirrors = [], []
    for l, t in enumerate(tgt):
        p = Vector((ctr.x, ctr.y, zk[t - 1]))
        c = f"{prefix}_Head_deform_CTRL_{l + 1}"
        nb(c, p, 0.15 * L, head_ctrl)
        m = f"{prefix}_Head_deform_mirror_{l + 1}"
        nb(m, p, 0.15 * L, hrest)                                    # 레스트 공간의 거울(컨트롤 로컬 변형을 받음)
        ctrls.append(c)
        mirrors.append(m)
    chain_bones, bind_of, cv_of = {}, {}, {}
    for cn, ps, _uv in chains:
        js = []
        for k, p in enumerate(ps):
            j = f"{prefix}_lattice_{cn}_jnt_{k + 1}"
            q = ps[k + 1] if k + 1 < len(ps) else p + (p - ps[k - 1])
            e = E.new(j)
            e.head, e.tail = p, q
            e.align_roll(FRONT)
            e.use_deform = False
            e.parent = E[js[-1]] if js else E[root]
            e.inherit_scale = 'NONE'
            made.append(j)
            js.append(j)
            d_ = E.new(j + "_def")                                   # 라티스 점용(Child Of — 레스트 풀이 오차 흡수)
            d_.head, d_.tail, d_.roll = e.head.copy(), e.tail.copy(), e.roll
            d_.use_deform = True                                     # 라티스 Armature 모디파이어용(메시엔 그룹 없음)
            made.append(j + "_def")
        chain_bones[cn] = js
        binds = []
        for l, t in enumerate(tgt):
            b = f"{prefix}_lattice_{cn}_BindSkin_{l + 1}"
            nb(b, ps[t - 1], 0.05 * L, mirrors[l])
            E[b].inherit_scale = 'NONE'                              # Maya parentConstraint — 위치만 거울의 스케일을 따름
            binds.append((b, ps[t - 1]))
        bind_of[cn] = binds
        cvs = []
        for k, p in enumerate(ps):
            ws = _skin_weights(p, [bp for _b, bp in binds])
            parts = []
            for (b, _bp), w in zip(binds, ws):
                if w < 1e-9:
                    continue
                hb = f"{prefix}_lattice_{cn}_cv{k + 1}_{b.rsplit('_', 1)[-1]}"
                nb(hb, p, 0.03 * L, b)
                E[hb].inherit_scale = 'NONE'
                parts.append((hb, w))
            cb = f"{prefix}_lattice_{cn}_cv{k + 1}"
            nb(cb, p, 0.03 * L, None)
            cvs.append((cb, p.copy(), parts))
        cv_of[cn] = cvs
    rest_mats = {n: arm.data.edit_bones[n].matrix.copy() for n in made}
    _eng._set_mode(arm, 'OBJECT')
    _eng._set_mode(arm, 'POSE')
    P = arm.pose.bones

    # 컬렉션: 컨트롤 = RISO_CTRL(보임), 나머지 = RISO_Lattice_MCH(숨김)
    colls = arm.data.collections
    cc = colls.get(COLL_CTRL) or colls.new(COLL_CTRL)
    lm = colls.get(COLL_LAT) or colls.new(COLL_LAT)
    lm.is_visible = False
    for n in made:
        (cc if n in ctrls else lm).assign(arm.data.bones[n])

    def drv(bone, path, idx, expr, vars_):
        fc = arm.driver_add(f'pose.bones["{bone}"].{path}' if not path.startswith("[") else
                            f'pose.bones["{bone}"]{path}', idx) if idx >= 0 else \
            arm.driver_add(f'pose.bones["{bone}"].{path}' if not path.startswith("[") else f'pose.bones["{bone}"]{path}')
        d = fc.driver
        d.type = 'SCRIPTED'
        for name, spec in vars_:
            v = d.variables.new()
            v.name = name
            if isinstance(spec, tuple):                               # 두 본 사이 거리
                v.type = 'LOC_DIFF'
                for t_, bn in zip(v.targets, spec):
                    t_.id, t_.bone_target = arm, bn
                    t_.transform_space = 'WORLD_SPACE'
            else:
                v.type = 'SINGLE_PROP'
                v.targets[0].id = arm
                v.targets[0].data_path = spec
        d.expression = expr
        return fc

    # 머리 컨트롤 속성(Maya판 Head_Deform_SS · Intensity)
    hp = P[head_ctrl]
    for key, val, lo_, hi_, desc in ((SS_PROP, 0, 0, 2, "0 Both · 1 Stretch · 2 Squash"),
                                     (SSI_PROP, 1.0, 0.0, 1.0, "")):
        if key not in hp.keys():
            hp[key] = val
            ui = hp.id_properties_ui(key)
            ui.update(min=lo_, max=hi_, soft_min=lo_, soft_max=hi_, description=desc)
            hp.property_overridable_library_set(f'["{key}"]', True)
            rec["props"].append([head_ctrl, key])
    hp[SSI_PROP] = 1.0

    # 컨트롤: 셰이프·색·잠금, 거울 본은 컨트롤의 로컬 변형을 그대로
    rgb = _hex_rgb(color_hex)
    half = max(size.x, size.y) * 0.5 * 1.25
    for l, (c, m) in enumerate(zip(ctrls, mirrors)):
        pb = P[c]
        pb.rotation_mode = 'XYZ'
        if mode == 2:
            wgt = _circle_widget(f"{WIDGET_PREFIX}custom_{c}", half, scene)
            pb.lock_rotation[1] = True                                # Maya: ry 잠금(세로축 = Blender Y)
            pb.lock_scale = (True, True, True)
        else:
            t = tgt[l] - 1
            loc = [cpos(u, v, t) - Vector((ctr.x, ctr.y, zk[t])) for u, v in ((0, 0), (1, 0), (1, 1), (0, 1))]
            wgt = _poly_widget(f"{WIDGET_PREFIX}custom_{c}", [Vector((d.x, d.z, -d.y)) * 1.25 for d in loc], scene)
        rec["objects"].append(wgt.name)
        pb.custom_shape = wgt
        pb.use_custom_shape_bone_size = False
        pb.bone.show_wire = True
        apply_bone_color(pb, rgb)
        ct = P[m].constraints.new('COPY_TRANSFORMS')
        ct.name = "RISO_LatticeMirror"
        ct.target, ct.subtarget = arm, c
        ct.target_space = ct.owner_space = 'LOCAL'

    # 커브 점(BindSkin 변환을 웨이트로 섞음) · 커브 · Spline IK · 스트레치
    hpath = f'pose.bones["{head_ctrl}"]'
    for cn, ps, uv in chains:
        cvs = cv_of[cn]
        for cb, p, parts in cvs:
            acc = 0.0
            for hb, w in parts:
                acc += w
                c1 = P[cb].constraints.new('COPY_LOCATION')
                c1.name = f"RISO_Cv_{hb.rsplit('_', 1)[-1]}"
                c1.target, c1.subtarget = arm, hb
                c1.influence = w / acc
        cu = bpy.data.curves.new(f"{prefix}_lattice_{cn}_curve", 'CURVE')
        cu.dimensions = '3D'
        spl = cu.splines.new('POLY')
        spl.points.add(len(cvs) - 1)
        for pt, (_cb, p, _parts) in zip(spl.points, cvs):
            pt.co = (p.x, p.y, p.z, 1.0)
        ob = bpy.data.objects.new(f"{prefix}_lattice_{cn}_curve", cu)
        (arm.users_collection[0] if arm.users_collection else scene.collection).objects.link(ob)
        ob.parent = arm
        ob.matrix_parent_inverse = Matrix.Identity(4)
        ob.hide_viewport = ob.hide_render = True
        ob.hide_select = True
        rec["objects"].append(ob.name)
        bpy.context.view_layer.update()
        for i, (cb, p, _parts) in enumerate(cvs):
            hm = ob.modifiers.new(f"RISO_Hook_{i:02d}", 'HOOK')
            hm.object, hm.subtarget = arm, cb
            hm.center = p
            hm.matrix_inverse = rest_mats[cb].inverted()
            hm.vertex_indices_set([i])
        js = chain_bones[cn]
        n = len(js) - 1
        sik = P[js[n - 1]].constraints.new('SPLINE_IK')
        sik.name = "RISO_SplineIK"
        sik.target = ob
        sik.chain_count = n
        sik.use_even_divisions = False
        sik.use_chain_offset = False
        sik.y_scale_mode = 'BONE_ORIGINAL'
        sik.xz_scale_mode = 'BONE_ORIGINAL'
        sik.use_curve_radius = False
        for j in js:
            co = P[j + "_def"].constraints.new('CHILD_OF')
            co.name = "RISO_LatticeDef"
            co.target, co.subtarget = arm, j
        rest_len = sum((cvs[i + 1][1] - cvs[i][1]).length for i in range(len(cvs) - 1))
        vs = [(f"l{i}", (cvs[i][0], cvs[i + 1][0])) for i in range(len(cvs) - 1)]
        rb = js[0]
        P[rb]["_riso_r"] = 1.0
        drv(rb, '["_riso_r"]', -1, "(" + " + ".join(v for v, _t in vs) + f") / {rest_len:.9f}", vs)
        vv = [("r", f'pose.bones["{rb}"]["_riso_r"]'), ("m", f'{hpath}["{SS_PROP}"]'), ("q", f'{hpath}["{SSI_PROP}"]')]
        for j in js:                                                  # Maya: 1번 마디 스케일을 모든 마디가 그대로
            drv(j, "scale", 1, "1 + q * ((1 if m == 2 else r) - 1)", vv)
            for ax in (0, 2):
                drv(j, "scale", ax, "1 + q * ((1 if m == 1 else 1 / max(r, 1e-6)) - 1)", vv)

    # 레스트에서 풀린 체인 자세를 Child Of 역행렬로(Spline IK가 커브에 맞출 때의 미세한 차를 없앰)
    arm.update_tag()
    bpy.context.view_layer.update()
    for js in chain_bones.values():
        for j in js:
            P[j + "_def"].constraints["RISO_LatticeDef"].inverse_matrix = (arm.matrix_world @ P[j].matrix).inverted()
    # 라티스 오브젝트(레스트, 아마추어 자식) + 점 웨이트 + Armature 모디파이어
    ld = bpy.data.lattices.new(f"{prefix}_lattice")
    ld.points_u, ld.points_v, ld.points_w = 2, 2, start
    lob = bpy.data.objects.new(f"{prefix}_lattice", ld)
    (arm.users_collection[0] if arm.users_collection else scene.collection).objects.link(lob)
    lob.parent = arm
    lob.matrix_parent_inverse = Matrix.Identity(4)
    lob.location, lob.scale = ctr, size
    lob.hide_render = True
    lob.display_type = 'WIRE'
    rec["objects"].append(lob.name)
    groups = {}
    for w in range(start):
        for v in range(2):
            for u in range(2):
                idx = u + v * 2 + w * 4
                bone = (chain_bones["center"][w] if mode == 2 else chain_bones[cname(u, v)][w]) + "_def"
                g = groups.get(bone) or lob.vertex_groups.new(name=bone)
                groups[bone] = g
                g.add([idx], 1.0, 'REPLACE')
    am = lob.modifiers.new("RISO_Armature", 'ARMATURE')
    am.object = arm
    am.use_vertex_groups, am.use_bone_envelopes = True, False
    lob.hide_viewport = False
    lob.hide_set(True)

    # 메시: 라티스 모디파이어를 Armature 앞에(레스트 공간)
    for ob in meshes:
        lmod = ob.modifiers.new(f"RISO_Lattice_{prefix}", 'LATTICE')
        lmod.object = lob
        arm_idx = next((i for i, m_ in enumerate(ob.modifiers) if m_.type == 'ARMATURE'), None)
        if arm_idx is not None:
            ob.modifiers.move(len(ob.modifiers) - 1, arm_idx)
        rec["mods"].append([ob.name, lmod.name])

    # 피커용 Deform 내역 — 라티스 오브젝트(리그의 자식)에 riso_deform 속성(Maya판: Lattice 컨트롤 그룹).
    # 바디 리그 매니페스트와는 따로 둔다(적용 시점·주인이 다름). 실패해도 Lattice Deform은 성공.
    try:
        from . import manifest as _mf
        from .build.engine import RISO_FORMAT_VERSION
        ctrls = [b.name for b in arm.data.bones if b.name.startswith(prefix + "_Head_deform_CTRL")]
        _mf.write_deform_attrs(lob, "head_lattice", mode, meshes[0].name, ctrls, RISO_FORMAT_VERSION)
        log(tr("피커용 Deform 내역: Head Lattice 컨트롤 {p0}개 기록", p0=len(ctrls)))
    except Exception as e:  # noqa: BLE001
        log(tr("피커용 Deform 내역 쓰기 실패: {p0}", p0=e))

    from .build import engine as _e2
    if _e2.is_rig(arm):                           # 분리 구조: 라티스·커브·셰이프를 리그 Helpers로
        _e2.organize_outliner(arm, rec["objects"])
    recs = _records(st)
    recs.append(rec)
    st.lattice_records = json.dumps(recs)
    _eng._set_mode(arm, 'OBJECT')
    if prev_mode == 'POSE':
        _eng._set_mode(arm, 'POSE')
    if prev_active is not None and prev_mode != 'POSE':
        bpy.context.view_layer.objects.active = prev_active
    arm.update_tag()
    bpy.context.view_layer.update()
    log(tr("Lattice Deform 생성 완료 — {p0}: 메시 {p1}개, Mode {p2}, 분할 {p3}, 컨트롤 {p4}개",
           p0=prefix, p1=len(meshes), p2=mode, p3=start, p4=ctrl_count))
    return True


def _widget_coll(scene):
    c = bpy.data.collections.get("RISO_Widgets")
    if c is None:
        c = bpy.data.collections.new("RISO_Widgets")
        scene.collection.children.link(c)
        c.hide_viewport = True
        c.hide_render = True
    return c


def _replace_obj(name):
    old = bpy.data.objects.get(name)
    if old is not None:
        me = old.data
        bpy.data.objects.remove(old)
        if me is not None and getattr(me, "users", 1) == 0:
            bpy.data.meshes.remove(me)


def _poly_widget(name, pts, scene):
    _replace_obj(name)
    me = bpy.data.meshes.new(name)
    n = len(pts)
    me.from_pydata([tuple(p) for p in pts], [(i, (i + 1) % n) for i in range(n)], [])
    ob = bpy.data.objects.new(name, me)
    _widget_coll(scene).objects.link(ob)
    return ob


def _circle_widget(name, r, scene, seg=32):
    return _poly_widget(name, [Vector((r * math.cos(2 * math.pi * i / seg), 0.0, r * math.sin(2 * math.pi * i / seg)))
                               for i in range(seg)], scene)


# ── 초기화 ─────────────────────────────────────────────────────────────
def reset(scene, arm, log):
    """지금까지 만든 Lattice Deform 결과를 모두 지운다(Maya판 _lattice_deform_roots 삭제)."""
    st = scene.riso
    from .build import engine as _eng
    arm = _eng.rig_of(arm) or arm
    recs = _records(st)
    if not recs:
        log(tr("Lattice Deform 초기화: 되돌릴 빌드 기록이 없습니다."))
        return 0
    bones = {b for r in recs for b in r.get("bones", [])}
    for r in recs:
        for obn, mn in r.get("mods", []):
            ob = bpy.data.objects.get(obn)
            if ob is not None and mn in ob.modifiers:
                ob.modifiers.remove(ob.modifiers[mn])
        for on in r.get("objects", []):
            ob = bpy.data.objects.get(on)
            if ob is not None:
                data = ob.data
                bpy.data.objects.remove(ob)
                for coll in (bpy.data.meshes, bpy.data.curves, bpy.data.lattices):
                    if data is not None and data.name in coll and coll[data.name].users == 0:
                        coll.remove(coll[data.name])
                        break
    if arm is not None:
        ad = arm.animation_data
        if ad:
            for fc in list(ad.drivers):
                m = re.match(r'pose\.bones\["([^"]+)"\]', fc.data_path)
                if m and m.group(1) in bones:
                    ad.drivers.remove(fc)
        for r in recs:
            for bn, key in r.get("props", []):
                pb = arm.pose.bones.get(bn)
                if pb is not None and key in pb.keys():
                    del pb[key]
        prev_active = bpy.context.view_layer.objects.active
        prev_mode = arm.mode
        _eng._set_mode(arm, 'EDIT')
        E = arm.data.edit_bones
        for bn in bones:
            if bn in E:
                E.remove(E[bn])
        _eng._set_mode(arm, 'OBJECT')
        if prev_mode == 'POSE':
            _eng._set_mode(arm, 'POSE')
        if prev_active is not None and prev_mode != 'POSE':
            bpy.context.view_layer.objects.active = prev_active
        c = arm.data.collections.get(COLL_LAT)
        if c is not None and not c.bones:
            arm.data.collections.remove(c)
    n = len(recs)
    st.lattice_records = "[]"
    log(tr("Lattice Deform 초기화 완료 ({p0}개 삭제)", p0=n))
    return n
