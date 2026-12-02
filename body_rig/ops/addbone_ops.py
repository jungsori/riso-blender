# -*- coding: utf-8 -*-
"""ops/addbone_ops.py — 애드본 UI(Maya판 Addbone 섹션의 칩·토글·세부 그룹 버튼)."""
import bpy
from bpy.props import StringProperty, BoolProperty

from ..core import addbone as ab
from ...common.i18n import tr

SPATIAL = ab.SPATIAL_LABELS


def _refresh(context, keys=False):
    st = context.scene.riso
    if keys:
        from .analyze_ops import ensure_ctrl_keys
        ensure_ctrl_keys(st)
        from .build_ops import ensure_panel_states
        ensure_panel_states(context)
    for area in context.screen.areas if context.screen else ():
        area.tag_redraw()


def _arm(st):
    return getattr(st, "armature", None)


class RISO_OT_addbone_toggle(bpy.types.Operator):
    # 애드본 켜기·끄기 칸(그룹 묶기·독립 그룹·Set_CTRL 생성·세부 그룹·세부 키 IK).
    bl_description = '애드본 설정을 켜거나 끕니다(그룹 묶기 · 독립 그룹 · Set_CTRL 생성 · 세부 그룹 · 세부 키 IK)'
    bl_idname = "riso.addbone_toggle"
    bl_label = "Addbone Toggle"
    bl_options = {'INTERNAL', 'UNDO'}

    action: StringProperty()        # merge · indep · set · subdivide · sk_ik
    key: StringProperty()
    value: BoolProperty()

    @classmethod
    def description(cls, context, props):
        return {"merge": tr("켜면 첫 단어가 같은 그룹을 하나로 묶습니다"),
                "indep": tr("켜면 공용 Addbone_Set 대신 자기 그룹({p0}_Set_CTRL)으로", p0=props.key),
                "set": tr("끄면 이 그룹은 Set_CTRL을 만들지 않습니다. IK는 지원되지 않으며 FK로만 빌드됩니다"),
                "subdivide": tr("켜면 그룹 안을 세부 키(이름에서 번호·좌우를 뗀 것, 번호뿐이면 앞·뒤·옆)로 "
                                "나눠 속성·IK를 따로 둡니다"),
                "sk_ik": tr("이 세부 키의 체인에 IK를 만듭니다")}.get(props.action, "")

    def execute(self, context):
        st = context.scene.riso
        s = ab.load_state(st)
        k, v = self.key, self.value
        if self.action == "merge":
            off = set(s["merge_off"])
            (off.discard if v else off.add)(k)
            s["merge_off"] = sorted(off)
        elif self.action == "indep":
            ind = set(s["independent"])
            (ind.add if v else ind.discard)(k)
            s["independent"] = sorted(ind)
        elif self.action == "set":
            off = set(s["set_off"])
            (off.discard if v else off.add)(k)
            s["set_off"] = sorted(off)
        elif self.action == "subdivide":
            s["subdivide"][k] = bool(v)
        elif self.action == "sk_ik":
            cur = s["sk_ik"].get(k, [False, "spline"])
            s["sk_ik"][k] = [bool(v), cur[1]]
        ab.save_state(st, s)
        _refresh(context, keys=self.action in ("merge", "indep", "set", "subdivide"))
        return {'FINISHED'}


class RISO_OT_addbone_solver(bpy.types.Operator):
    # 세부 키 IK 솔버(Spline IK · SC 솔버).
    bl_description = '세부 키 IK 솔버를 고릅니다(Spline IK · SC 솔버)'
    bl_idname = "riso.addbone_solver"
    bl_label = "Addbone IK Solver"
    bl_options = {'INTERNAL', 'UNDO'}

    key: StringProperty()
    value: StringProperty()

    def execute(self, context):
        st = context.scene.riso
        s = ab.load_state(st)
        cur = s["sk_ik"].get(self.key, [False, "spline"])
        s["sk_ik"][self.key] = [cur[0], self.value]
        ab.save_state(st, s)
        _refresh(context)
        return {'FINISHED'}


class RISO_OT_addbone_override(bpy.types.Operator):
    # 이 체인이 속할 세부 그룹(자동은 머리 기준 위치로 정합니다).
    bl_description = '이 체인이 속할 세부 그룹을 고릅니다(자동은 머리 기준 위치로 정합니다)'
    bl_idname = "riso.addbone_override"
    bl_label = "Addbone Sub Group"
    bl_options = {'INTERNAL', 'UNDO'}

    member: StringProperty()
    value: StringProperty()

    def execute(self, context):
        st = context.scene.riso
        s = ab.load_state(st)
        if self.value in ("", "auto"):
            s["override"].pop(self.member, None)
        else:
            s["override"][self.member] = self.value
        ab.save_state(st, s)
        _refresh(context, keys=True)
        return {'FINISHED'}


class RISO_OT_addbone_subgroup(bpy.types.Operator):
    # 세부 그룹 추가·이름 수정·삭제(번호뿐인 그룹).
    bl_description = '세부 그룹을 추가하거나 이름을 바꾸거나 지웁니다'
    bl_idname = "riso.addbone_subgroup"
    bl_label = "Addbone Sub Group"
    bl_options = {'INTERNAL', 'UNDO'}

    action: StringProperty()        # add · rename · delete
    group: StringProperty()
    label: StringProperty()
    name: StringProperty(name="Name")

    @classmethod
    def description(cls, context, props):
        return {"add": tr("세부 그룹을 추가합니다. 이름은 영문·숫자·_ 로 입력해 주십시오"),
                "rename": tr("세부 그룹 이름 바꾸기(기본 front·back·side 포함)"),
                "delete": tr("삭제 — 이 체인들은 자동 분류(그것도 없으면 미배정)로 돌아갑니다")}.get(props.action, "")

    def invoke(self, context, event):
        if self.action in ("add", "rename"):
            self.name = self.label if self.action == "rename" else ""
            return context.window_manager.invoke_props_dialog(self)
        return self.execute(context)

    def draw(self, context):
        self.layout.prop(self, "name", text=tr("이름(영문·숫자·_):"))

    def execute(self, context):
        st = context.scene.riso
        s = ab.load_state(st)
        gk, label = self.group, self.label
        cus = s["custom_sub"].setdefault(gk, [])
        hid = s["hidden_auto"].setdefault(gk, [])
        if self.action in ("add", "rename"):
            name = (self.name or "").strip()
            if not name or not ab.SUBGROUP_NAME_RE.match(name):
                self.report({'WARNING'}, tr("세부 그룹 이름 '{p0}'은 쓸 수 없습니다(영문으로 시작, 영문·숫자·_만)",
                                            p0=name))
                return {'CANCELLED'}
        lay = ab.layout(st, _arm(st))
        base, labels = lay["spatial_groups"].get(gk, (gk, []))
        grp_members = {ab.member_key(c) for c in lay["groups"].get(gk, [])}
        if self.action == "add":
            if name in SPATIAL:
                if name in hid:
                    hid.remove(name)                  # 지웠던 기본 분류를 되살림
            elif name not in cus:
                cus.append(name)
        elif self.action == "rename":
            if name == label:
                return {'CANCELLED'}
            if name in labels:
                self.report({'WARNING'}, tr("세부 그룹 '{p0}'이 이미 있습니다", p0=name))
                return {'CANCELLED'}
            old_sk, new_sk = f"{base}_{label}", f"{base}_{name}"
            if label in SPATIAL:
                if label not in hid:
                    hid.append(label)
                if name in SPATIAL:
                    if name in hid:
                        hid.remove(name)
                else:
                    cus.append(name)
                for k in lay["subkey_members"].get(old_sk, []):
                    s["override"][k] = name
            else:
                cus[cus.index(label)] = name
                for k, v in list(s["override"].items()):
                    if v == label and k in grp_members:
                        s["override"][k] = name
            if old_sk in s["sk_ik"]:
                s["sk_ik"][new_sk] = s["sk_ik"].pop(old_sk)
        elif self.action == "delete":
            if label in SPATIAL:
                if label not in hid:
                    hid.append(label)
            elif label in cus:
                cus.remove(label)
            for k, v in list(s["override"].items()):
                if v == label and k in grp_members:
                    s["override"].pop(k, None)
        ab.save_state(st, s)
        _refresh(context, keys=True)
        return {'FINISHED'}


class RISO_OT_addbone_subgroup_select(bpy.types.Operator):
    # 이 세부 그룹 체인의 뼈를 뷰포트에서 선택.
    bl_description = '이 세부 그룹 체인의 뼈를 뷰포트에서 선택합니다'
    bl_idname = "riso.addbone_subgroup_select"
    bl_label = "Select Sub Group"
    bl_options = {'INTERNAL', 'UNDO'}

    key: StringProperty()

    def execute(self, context):
        st = context.scene.riso
        arm = _arm(st)
        if arm is None:
            return {'CANCELLED'}
        lay = ab.layout(st, arm)
        comp_of = {ab.member_key(c): c for c in lay["extras"]}
        names = {j.name for k in lay["subkey_members"].get(self.key, []) for j in comp_of[k].joints}
        from .util_ops import pb_set_select                # Blender 5.0+: 선택은 포즈 본에
        for pb in arm.pose.bones:
            pb_set_select(pb, pb.name in names)
        self.report({'INFO'}, tr("세부 그룹 {p0}: 체인 {p1}개, 뼈 {p2}개 선택", p0=self.key,
                                 p1=len(lay["subkey_members"].get(self.key, [])), p2=len(names)))
        _refresh(context)
        return {'FINISHED'}


class RISO_OT_addbone_subgroup_assign(bpy.types.Operator):
    # 뷰포트에서 선택한 뼈가 속한 체인을 이 세부 그룹으로.
    bl_description = '뷰포트에서 선택한 뼈가 속한 체인을 이 세부 그룹으로 옮깁니다'
    bl_idname = "riso.addbone_subgroup_assign"
    bl_label = "Assign to Sub Group"
    bl_options = {'INTERNAL', 'UNDO'}

    group: StringProperty()
    label: StringProperty()

    def execute(self, context):
        st = context.scene.riso
        arm = _arm(st)
        if arm is None or not self.label:
            return {'CANCELLED'}
        from .util_ops import pb_selected
        sel = {pb.name for pb in arm.pose.bones if pb_selected(pb)}
        if not sel:
            self.report({'WARNING'}, tr("세부 그룹 배정: 뷰포트에서 뼈를 먼저 선택해 주십시오"))
            return {'CANCELLED'}
        lay = ab.layout(st, arm)
        s = ab.load_state(st)
        n = 0
        for c in lay["groups"].get(self.group, []):
            if any(j.name in sel for j in c.joints):
                s["override"][ab.member_key(c)] = self.label
                n += 1
        ab.save_state(st, s)
        self.report({'INFO'}, tr("세부 그룹 배정: 체인 {p0}개 → {p1}", p0=n, p1=self.label))
        _refresh(context, keys=True)
        return {'FINISHED'}


classes = (RISO_OT_addbone_toggle, RISO_OT_addbone_solver, RISO_OT_addbone_override, RISO_OT_addbone_subgroup,
           RISO_OT_addbone_subgroup_select, RISO_OT_addbone_subgroup_assign)


from ...common.i18n import register_class as _i18n_register


def register():
    for c in classes:
        _i18n_register(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
