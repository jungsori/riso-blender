# -*- coding: utf-8 -*-
"""
ops/util_ops.py — Skeleton Builder 탭 ▸ Rigging Utilities (Maya판 _make_*_section 도구들의 Blender판).

  Rotate To Orient   선택 본의 지금 포즈 회전만 레스트에 적용(Maya makeIdentity -r 1)
  LRA Toggle         선택 아마추어의 축 표시(Blender는 아마추어 단위)
  Hierarchy Export   선택 최상위부터 들여쓰기 트리 → Text RISO_Hierarchy.txt
  Edge To Curve      메시·모서리 → 커브(이어진 모서리는 한 커브, 원점·회전은 메시와 같게)
(Maya판의 BlendShape Suffix · Connection Transfer는 Maya 블렌드셰이프용, Joint Filter · Chain · Flatten Parent는
 Blender에서 필요 없음, Curve Width는 부분 대응, Preferred Angle · Inverse Scale Repair는 해당 없음 — 넣지 않음)
"""
import bpy
from mathutils import Matrix

from ...common.i18n import tr


def pb_selected(pb):
    """포즈 본 선택 여부(Blender 5.0+: PoseBone.select, 이전: Bone.select)."""
    return pb.select if hasattr(pb, "select") else pb.bone.select


def pb_set_select(pb, value):
    if hasattr(pb, "select"):
        pb.select = value
    else:
        pb.bone.select = value


def _log(context, msg):
    from .analyze_ops import log
    log(context.scene, msg)


def _done(op, context, msg, level='INFO'):
    _log(context, msg)
    op.report({level}, msg)
    return {'FINISHED'}


# ── Rotate To Orient ──────────────────────────────────────────────────
class RISO_OT_util_rotate_to_orient(bpy.types.Operator):
    bl_idname = "riso.util_rotate_to_orient"
    bl_label = "Rotate To Orient"
    bl_description = "선택한 본의 지금 포즈 회전을 레스트(본 방향)에 적용하고 회전은 0으로 초기화합니다"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        ob = context.object
        if ob is None or ob.type != 'ARMATURE' or context.mode != 'POSE':
            return _done(self, context, tr("Rotate To Orient: 포즈 모드에서 본을 선택해 주십시오."), 'WARNING')
        from ..core.build import engine as _eng
        if _eng.is_rig(ob) or _eng.has_build(ob):          # 레스트가 리그 대리 본과 어긋나게 됨
            return _done(self, context, tr("Rotate To Orient: 빌드된 아마추어입니다 — 리그 초기화 후 사용해 주십시오."), 'WARNING')
        pbs = [pb for pb in ob.pose.bones if pb_selected(pb)]
        if not pbs:
            return _done(self, context, tr("Rotate To Orient: 선택된 본이 없습니다."), 'WARNING')
        keep = {}
        for pb in pbs:                                   # 회전만 — 위치·스케일은 잠시 빼 두었다가 되돌림
            R = pb.matrix_basis.to_3x3().normalized()
            keep[pb.name] = (R, pb.location.copy(), pb.scale.copy())
            pb.location = (0.0, 0.0, 0.0)
            pb.scale = (1.0, 1.0, 1.0)
        bpy.ops.pose.armature_apply(selected=True)
        for pb in pbs:
            R, loc, scl = keep[pb.name]
            pb.location = R.inverted() @ loc             # 새 레스트 기준으로 같은 이동
            pb.scale = scl
        skinned = any(m.type == 'ARMATURE' and m.object == ob for o in bpy.data.objects if o.type == 'MESH'
                      for m in o.modifiers)
        msg = tr("Rotate To Orient 적용 완료 — {p0}개 본", p0=len(pbs))
        if skinned:
            msg += tr(" (스킨이 붙은 아마추어 — 메시가 새 레스트 기준으로 다시 변형됩니다)")
        return _done(self, context, msg)


# ── LRA Toggle ────────────────────────────────────────────────────────
class RISO_OT_util_lra_toggle(bpy.types.Operator):
    bl_idname = "riso.util_lra_toggle"
    bl_label = "LRA Toggle"
    bl_description = "선택한 아마추어의 본 축(Local Rotation Axis) 표시를 켜고 끕니다"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        arms = {o for o in context.selected_objects if o.type == 'ARMATURE'}
        if context.object is not None and context.object.type == 'ARMATURE':
            arms.add(context.object)
        if not arms:
            return _done(self, context, tr("LRA Toggle: 선택된 아마추어가 없습니다."), 'WARNING')
        for a in arms:
            a.data.show_axes = not a.data.show_axes
        return _done(self, context, tr("LRA Toggle 완료 — {p0}개 아마추어", p0=len(arms)))


# ── Hierarchy Export ──────────────────────────────────────────────────
class RISO_OT_util_hierarchy_dump(bpy.types.Operator):
    bl_idname = "riso.util_hierarchy_dump"
    bl_label = "Hierarchy Export"
    bl_description = "선택한 최상위(본 또는 오브젝트)부터 전체 계층을 들여쓰기 트리로 Text RISO_Hierarchy.txt에 출력합니다"
    bl_options = {'REGISTER'}

    def execute(self, context):
        st = context.scene.riso
        bones_only, show_type = st.util_dump_bones_only, st.util_dump_show_type
        lines = []

        def put(depth, name, kind):
            lines.append("    " * depth + ("└─ " if depth > 0 else "") + name + (f"  [{kind}]" if show_type else ""))

        def walk_bone(b, depth):
            put(depth, b.name, "BONE")
            for c in b.children:
                walk_bone(c, depth + 1)

        def walk_obj(o, depth):
            shown = (not bones_only) or o.type == 'ARMATURE'
            d = depth
            if shown:
                put(depth, o.name, o.type)
                d = depth + 1
            if o.type == 'ARMATURE':
                for b in o.data.bones:
                    if b.parent is None:
                        walk_bone(b, d)
            for c in o.children:
                walk_obj(c, d)
        ob = context.object
        if ob is not None and ob.type == 'ARMATURE' and context.mode in ('POSE', 'EDIT_ARMATURE'):
            b = ob.data.bones.active if context.mode == 'POSE' else ob.data.edit_bones.active
            if b is None:
                return _done(self, context, tr("Hierarchy Dump: 먼저 최상위 뼈를 선택해 주십시오."), 'WARNING')
            walk_bone(ob.data.bones[b.name], 0)
            root = b.name
        else:
            if not context.selected_objects:
                return _done(self, context, tr("Hierarchy Dump: 먼저 최상위 뼈를 선택해 주십시오."), 'WARNING')
            top = ob if (ob is not None and ob.select_get()) else context.selected_objects[0]
            walk_obj(top, 0)
            root = top.name
        txt = bpy.data.texts.get("RISO_Hierarchy.txt") or bpy.data.texts.new("RISO_Hierarchy.txt")
        txt.clear()
        txt.write("\n".join(lines) + "\n")
        return _done(self, context, tr("Hierarchy Dump 완료 — {p0}개 노드 (루트: {p1}) — Text Editor의 RISO_Hierarchy.txt",
                                       p0=len(lines), p1=root))


# ── Edge To Curve ─────────────────────────────────────────────────────
def edge_chains(edges, points=None):
    """Maya판 core/curve_utils.edge_chains 그대로 — 모서리를 가능한 긴 꺾은선들로(갈래에선 가장 곧게)."""
    adj, seen = {}, set()
    for a, b in edges:
        k = (a, b) if a < b else (b, a)
        if a == b or k in seen:
            continue
        seen.add(k)
        adj.setdefault(a, []).append(b)
        adj.setdefault(b, []).append(a)
    used = set()

    def free(v):
        return [n for n in adj[v] if ((v, n) if v < n else (n, v)) not in used]

    def pick(prev, cur, cands):
        if points is None or prev is None or len(cands) == 1:
            return cands[0]
        p0, p1 = points[prev], points[cur]
        d0 = p1 - p0
        best, best_c = None, -2.0
        for n in cands:
            d1 = points[n] - p1
            c = d0.normalized().dot(d1.normalized()) if d0.length > 1e-12 and d1.length > 1e-12 else -1.0
            if c > best_c:
                best, best_c = n, c
        return best

    def walk(start):
        path, prev, cur = [start], None, start
        while True:
            cands = free(cur)
            if not cands:
                return path
            nxt = pick(prev, cur, cands)
            used.add((cur, nxt) if cur < nxt else (nxt, cur))
            path.append(nxt)
            prev, cur = cur, nxt
    chains = []
    for v in [v for v in sorted(adj) if len(adj[v]) % 2] + sorted(adj):
        while free(v):
            chains.append(walk(v))
    return chains


def _unique(base):
    if base not in bpy.data.objects:
        return base
    head, tail = (base[:-5], "_CTRL") if base.endswith("_CTRL") else (base, "")
    i = 2
    while f"{head}{i}{tail}" in bpy.data.objects:
        i += 1
    return f"{head}{i}{tail}"


class RISO_OT_util_edge_to_curve(bpy.types.Operator):
    bl_idname = "riso.util_edge_to_curve"
    bl_label = "Edge To Curve"
    bl_description = "선택한 메시(편집 모드면 고른 모서리)로, 메시와 같은 원점·회전의 커브를 만듭니다(이어진 모서리는 한 커브)"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        edit = context.mode == 'EDIT_MESH'
        if edit:
            bpy.ops.object.mode_set(mode='OBJECT')           # 편집 중 선택을 메시 데이터에 반영
        meshes = [o for o in context.selected_objects if o.type == 'MESH']
        if not meshes:
            return _done(self, context, tr("Edge To Curve: 메쉬나 모서리를 먼저 선택해 주십시오."), 'WARNING')
        made = []
        for o in meshes:
            me = o.data
            eds = [e for e in me.edges if (e.select or not edit)]
            if not eds:
                continue
            pts = {v.index: o.matrix_world @ v.co for v in me.vertices}
            chains = edge_chains([tuple(e.vertices) for e in eds], points=pts)
            loc, rot, _scl = o.matrix_world.decompose()
            M = Matrix.Translation(loc) @ rot.to_matrix().to_4x4()      # 원점·회전은 메시와 같게(스케일 제외)
            inv = M.inverted()
            cu = bpy.data.curves.new(_unique(f"{o.name}_edge_CTRL"), 'CURVE')
            cu.dimensions = '3D'
            for ch in chains:
                cyc = len(ch) > 2 and ch[0] == ch[-1]
                vs = ch[:-1] if cyc else ch
                spl = cu.splines.new('POLY')
                spl.points.add(len(vs) - 1)
                for p, v in zip(spl.points, vs):
                    q = inv @ pts[v]
                    p.co = (q.x, q.y, q.z, 1.0)
                spl.use_cyclic_u = cyc
            co = bpy.data.objects.new(cu.name, cu)
            (o.users_collection[0] if o.users_collection else context.scene.collection).objects.link(co)
            co.matrix_world = M
            made.append(co)
            _log(context, tr("Edge To Curve: {p0} → {p1} (커브 {p2}개)", p0=o.name, p1=co.name, p2=len(chains)))
        if not made:
            return _done(self, context, tr("Edge To Curve: 메쉬나 모서리를 먼저 선택해 주십시오."), 'WARNING')
        for x in context.selected_objects:
            x.select_set(False)
        for c in made:
            c.select_set(True)
        context.view_layer.objects.active = made[0]
        return _done(self, context, tr("Edge To Curve 완료 — 컨트롤 {p0}개", p0=len(made)))


# ── Skeleton Importer ─────────────────────────────────────────────────
def _skb_opts(st):
    return dict(root=st.skb_root, cog=st.skb_cog, eye=st.skb_eye, spine=st.skb_spine, neck=st.skb_neck,
                finger=st.skb_finger, toe=st.skb_toe, ball=st.skb_ball, toe_chains=st.skb_toechains, case=st.skb_case)


class RISO_OT_skel_import(bpy.types.Operator):
    bl_idname = "riso.skel_import"
    bl_label = "Skeleton Import"
    bl_description = "정해진 좌표로 기본 스켈레톤(L)을 새 아마추어로 만들고, 크기 맞춤용 원 아래에 둡니다"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from ..core import skeleton_builder as sb
        sb.import_step1(context, _skb_opts(context.scene.riso), lambda m: _log(context, m))
        return {'FINISHED'}


class RISO_OT_skel_import_finalize(bpy.types.Operator):
    bl_idname = "riso.skel_import_finalize"
    bl_label = "Skeleton Finalize"
    bl_description = "원의 크기를 뼈대에 적용하고 원을 지운 뒤, 왼쪽(L)을 오른쪽(R)으로 미러합니다"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        from ..core import skeleton_builder as sb
        return sb.SCALE_EMPTY in bpy.data.objects

    def execute(self, context):
        from ..core import skeleton_builder as sb
        arm = sb.import_finalize(context, lambda m: _log(context, m))
        if arm is not None and context.scene.riso.armature is None:
            context.scene.riso.armature = arm             # Skeleton Analyzer에 바로 잡아 둠
        return {'FINISHED'} if arm else {'CANCELLED'}


# ── Skeleton Builder(가이드 기반) ─────────────────────────────────────
class RISO_OT_skb2_refresh(bpy.types.Operator):
    bl_idname = "riso.skb2_refresh"
    bl_label = "Refresh Rows"
    bl_description = "설정에 맞춰 관절 줄 목록을 다시 만듭니다(지정한 가이드·부모는 유지)"
    bl_options = {'REGISTER', 'INTERNAL'}

    def execute(self, context):
        from ..core import skeleton_builder as sb
        sb.sync_rows(context.scene.riso)
        return {'FINISHED'}


class RISO_OT_skb2_fill(bpy.types.Operator):
    bl_idname = "riso.skb2_fill"
    bl_label = "Select Guide"
    bl_description = "지금 선택한 오브젝트를 고른 순서대로 이 섹션의 가이드 칸에 채웁니다"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    section: bpy.props.StringProperty()

    def execute(self, context):
        from ..core import skeleton_builder as sb
        from ...common.selorder import ordered_selection
        st = context.scene.riso
        sel = ordered_selection(context, types=("MESH", "CURVE", "EMPTY", "ARMATURE", "LATTICE", "SURFACE", "META"))
        if not sel:
            return _done(self, context, tr("Skeleton Builder: 가이드로 쓸 오브젝트를 먼저 선택해 주십시오."), 'WARNING')
        lists = sb.sync_rows(st)
        rows = {r.key: r for r in st.skb2_rows}
        n = 0
        for (key, _dp), ob in zip(lists[self.section], sel):
            rows[key].guide = ob
            n += 1
        return _done(self, context, tr("Skeleton Builder: {p0} 섹션 가이드 {p1}개 채움", p0=self.section.capitalize(), p1=n))


class RISO_OT_skb2_master(bpy.types.Operator):
    bl_idname = "riso.skb2_master"
    bl_label = "Toggle Section"
    bl_description = "이 섹션 전체의 만들기(또는 부모 연결)를 한꺼번에 켜고 끕니다"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    section: bpy.props.StringProperty()
    kind: bpy.props.StringProperty()
    value: bpy.props.BoolProperty()

    def execute(self, context):
        from ..core import skeleton_builder as sb
        st = context.scene.riso
        lists = sb.sync_rows(st)
        keys = {k for k, _dp in lists[self.section]}
        for r in st.skb2_rows:
            if r.key in keys:
                setattr(r, "create" if self.kind == "create" else "parent_on", self.value)
        return {'FINISHED'}


class RISO_OT_skb2_build(bpy.types.Operator):
    bl_idname = "riso.skb2_build"
    bl_label = "Build Skeleton From Guides"
    bl_description = "가이드 오브젝트 위치에 관절을 만들고 부모를 잇고, 왼쪽(L)을 오른쪽(R)으로 미러합니다"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from ..core import skeleton_builder as sb
        arm = sb.build_from_guides(context, context.scene.riso, lambda m: _log(context, m))
        if arm is not None and context.scene.riso.armature is None:
            context.scene.riso.armature = arm
        return {'FINISHED'} if arm else {'CANCELLED'}


# ── Bone Builder(임의 체인) ───────────────────────────────────────────
def _chain(st, uid):
    return next((c for c in st.skb3_chains if c.uid == uid), None)


class RISO_OT_skb3_add(bpy.types.Operator):
    bl_idname = "riso.skb3_add"
    bl_label = "Add Chain"
    bl_description = "이름과 개수로 체인을 추가합니다(같은 이름이면 _Sub2, _Sub3 …)"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    def execute(self, context):
        from ..core import skeleton_builder as sb
        st = context.scene.riso
        name = st.skb3_new_name.strip()
        if not name:
            return _done(self, context, tr("Bone Builder: 체인 이름을 입력해 주십시오."), 'WARNING')
        st.skb3_uid += 1
        c = st.skb3_chains.add()
        c.uid, c.name = st.skb3_uid, name
        c["count"] = st.skb3_new_count
        sb.sync_chains(st)
        return {'FINISHED'}


class RISO_OT_skb3_chain(bpy.types.Operator):
    bl_idname = "riso.skb3_chain"
    bl_label = "Chain"
    bl_description = "체인 개수를 늘리거나 줄이고, 지웁니다"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    uid: bpy.props.IntProperty()
    action: bpy.props.StringProperty()          # plus · minus · remove · clear_all

    def execute(self, context):
        from ..core import skeleton_builder as sb
        st = context.scene.riso
        if self.action == "clear_all":
            st.skb3_chains.clear()
            st.skb3_rows.clear()
        else:
            c = _chain(st, self.uid)
            if c is None:
                return {'CANCELLED'}
            if self.action == "plus":
                c["count"] = c.count + 1
            elif self.action == "minus" and c.count > 1:
                c["count"] = c.count - 1
            elif self.action == "remove":
                st.skb3_chains.remove(next(i for i, x in enumerate(st.skb3_chains) if x.uid == self.uid))
        sb.sync_chains(st)
        return {'FINISHED'}


class RISO_OT_skb3_fill(bpy.types.Operator):
    bl_idname = "riso.skb3_fill"
    bl_label = "Select"
    bl_description = "지금 선택한 오브젝트를 고른 순서대로 이 체인의 가이드 칸에 채웁니다"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    uid: bpy.props.IntProperty()

    def execute(self, context):
        from ..core import skeleton_builder as sb
        from ...common.selorder import ordered_selection
        st = context.scene.riso
        sel = ordered_selection(context, types=("MESH", "CURVE", "EMPTY", "ARMATURE", "LATTICE", "SURFACE", "META"))
        if not sel:
            return _done(self, context, tr("Bone Builder: 가이드로 쓸 오브젝트를 먼저 선택해 주십시오."), 'WARNING')
        sb.sync_chains(st)
        c = _chain(st, self.uid)
        rows = {r.key: r for r in st.skb3_rows}
        n = 0
        for j, ob in zip(range(1, c.count + 1), sel):
            rows[f"{c.uid}_{j}"].guide = ob
            n += 1
        return _done(self, context, tr("Bone Builder: {p0} 가이드 {p1}개 채움", p0=sb.chain_unique(st, c), p1=n))


class RISO_OT_skb3_master(bpy.types.Operator):
    bl_idname = "riso.skb3_master"
    bl_label = "Toggle Chain"
    bl_description = "이 체인 전체의 만들기(또는 부모 연결)를 한꺼번에 켜고 끕니다"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    uid: bpy.props.IntProperty()
    kind: bpy.props.StringProperty()
    value: bpy.props.BoolProperty()

    def execute(self, context):
        for r in context.scene.riso.skb3_rows:
            if r.section == str(self.uid):
                setattr(r, "create" if self.kind == "create" else "parent_on", self.value)
        return {'FINISHED'}


class RISO_OT_skb3_build(bpy.types.Operator):
    bl_idname = "riso.skb3_build"
    bl_label = "Build Bones From Guides"
    bl_description = "체인마다 가이드 오브젝트 위치에 관절을 만들고 부모를 잇습니다(미러 없음)"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        from ..core import skeleton_builder as sb
        arm = sb.build_bones_from_guides(context, context.scene.riso, lambda m: _log(context, m))
        return {'FINISHED'} if arm else {'CANCELLED'}


class RISO_OT_manual_skel_pick(bpy.types.Operator):
    """설명서 '지원하는 스켈레톤' 트리에서 줄 고르기 — 그림의 그 관절 점을 강조(다시 누르면 해제). 장면은 건드리지 않음."""
    bl_idname = "riso.manual_skel_pick"
    bl_label = "Pick Bone"
    bl_description = "그림에서 이 뼈의 관절을 강조합니다. 다시 누르면 해제합니다"
    bl_options = {'INTERNAL'}

    key: bpy.props.StringProperty()

    def execute(self, context):
        ui = context.window_manager.riso_ui
        ui.skel_sel = "" if ui.skel_sel == self.key else self.key
        for area in context.screen.areas if context.screen else ():
            if area.type == 'VIEW_3D':
                area.tag_redraw()
        return {'FINISHED'}


classes = (RISO_OT_manual_skel_pick, RISO_OT_skb3_add, RISO_OT_skb3_chain, RISO_OT_skb3_fill, RISO_OT_skb3_master, RISO_OT_skb3_build,
           RISO_OT_skb2_refresh, RISO_OT_skb2_fill, RISO_OT_skb2_master, RISO_OT_skb2_build,
           RISO_OT_skel_import, RISO_OT_skel_import_finalize, RISO_OT_util_rotate_to_orient, RISO_OT_util_lra_toggle, RISO_OT_util_hierarchy_dump,
           RISO_OT_util_edge_to_curve)

from ...common.i18n import register_class as _i18n_register


def register():
    for c in classes:
        _i18n_register(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
