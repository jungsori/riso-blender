# -*- coding: utf-8 -*-
"""
core/build/parts/fk.py — 전신 FK (Maya판 _build_fk_chain, _build_spine_fk, _build_head, 팔·다리 FK).

원칙
  · FK 컨트롤 본 = DEF 본과 같은 레스트 → 회전 축 = 뼈 축(비틀기 Y, 굽힘 X), DEF는 Copy Transforms
  · 부모 = DEF 부모를 따라 올라가 처음 만나는 '움직이는 본'(그 뼈의 컨트롤). 척추 첫 마디만
    Maya판 규칙대로 COG 계층 끝(COG가 없으면 Pelvis)
  · 셰이프는 법선 = 뼈 방향(뼈를 감싸는 고리, Maya판 axis="x"), 크기는 본 길이와 상관없는 절대 크기

이름(Maya판, harin 출력으로 확인)
  척추 {뼈}_FK_CTRL · 목/머리 {뼈}_CTRL · 쇄골 {뼈}_CTRL · 팔 {뼈}_FK_CTRL
  다리 앞 3마디 {뼈}_FK_CTRL, 4번째(볼·발가락) {뼈}_CTRL · 손가락·발가락·트위스트 {뼈}_CTRL
  애드본 {뼈}_FK_CTRL

크기(반지름) — L = 캐릭터 길이, nu(neck_unit) = 0.059878 × L
  척추 0.089816 L · 목 nu · 머리 1.5 × 0.089816 L · 쇄골·팔·다리 nu
  손가락·발가락 0.3 nu · 트위스트 0.75 nu · 애드본 0.8 nu
"""
import math

from mathutils import Vector

from .root import CTRL_SCALE_X, char_length
from ..colors import default_color
from ..engine import tr

FK_SIZE = {"finger": 0.3, "toe": 0.3, "clavicle": 1.5, "extra": 0.8, "twist": 0.75, "limb": 1.0,
           "prop": 0.6}   # 쇄골: Maya판 1.5배
CLAVICLE_ROT = (math.radians(90), 0.0, 0.0)       # 위젯 −Z(막대) → 본 +Y(뼈 방향)


# Maya판 _build_spine_fk의 _PRESET_NAMES_SPINE — 이 이름들은 '사전등록', 크기 = spine 배율 × L
SPINE_PRESET_NAMES = {"circle", "square", "cube", "sphere", "arrow", "cross", "diamond"}
# Maya판 _build_fk_chain의 _PRESET_NAMES_LIMB
LIMB_PRESET_NAMES = {"circle", "square", "diamond", "cube", "sphere", "arrow", "cross", "rectangle", "octahedron"}


class FKPart:
    def __init__(self):
        self.made = []        # (DEF, 컨트롤, 셰이프 키, 기본 셰이프, 반지름, 잠금 옵션 이름 또는 None)

    def _short(self, j):
        return j.split(":")[-1]

    def _limb_of(self, ctx, bone):
        """트위스트 뼈가 팔·다리 어느 쪽인지 — 부모를 따라 올라가 팔·쇄골 또는 다리 컴포넌트를 찾는다."""
        owner = {}
        for c in ctx.comps:
            if c["type"] == "limb" and c["name"] in ("arm", "clavicle", "leg"):
                for j in c["joints"]:
                    owner[j] = "leg" if c["name"] == "leg" else "arm"
        b = ctx.arm.data.edit_bones[bone]
        while b is not None:
            if b.name in owner:
                return owner[b.name]
            b = b.parent
        return "arm"

    def _plan(self, ctx):
        from ..keys import per_key
        self.per = {}                    # 컨트롤 → 셰이프 개별 지정 칸(Maya판 MultiShapeSelector 항목)
        L = self.L
        nu = CTRL_SCALE_X["head_neck"] * L
        sp = CTRL_SCALE_X["spine"] * L
        ebs = ctx.arm.data.edit_bones
        out = []
        for c in ctx.comps:
            t, s, joints = c["type"], c["side"], [j for j in c["joints"] if j in ebs]
            if t == "spine":
                for j in joints:
                    out.append((j, f"{self._short(j)}_FK_CTRL", "spine_fk", "circle", sp, "spinefk_scale_lock"))
                    self.per[out[-1][1]] = f"spine_fk_{j}"
            elif t == "head":
                for i, j in enumerate(joints):
                    head = i == len(joints) - 1
                    out.append((j, f"{self._short(j)}_CTRL", "head" if head else "head_neck", "circle",
                                1.5 * sp if head else nu, "head_scale_lock" if head else "neck_scale_lock"))
                    if not head:
                        self.per[out[-1][1]] = per_key("head_neck", j)
            elif t == "limb" and c["name"] == "clavicle":
                for j in joints:
                    out.append((j, f"{self._short(j)}_CTRL", f"clavicle_{s}", "clavicle",
                                FK_SIZE["clavicle"] * nu, "clav_scale_lock"))
            elif t == "limb" and c["name"] == "arm":
                for j in joints:
                    out.append((j, f"{self._short(j)}_FK_CTRL", f"arm_fk_{s}", "circle", nu, None))
                    self.per[out[-1][1]] = per_key(f"arm_fk_{s}", j)
            elif t == "limb" and c["name"] == "leg":
                for i, j in enumerate(joints):
                    fore = i >= 3                                   # 볼·발가락(ForeFoot)
                    out.append((j, f"{self._short(j)}_{'CTRL' if fore else 'FK_CTRL'}", f"leg_fk_{s}",
                                "circle", nu, "forefoot_scale_lock" if fore else None))
                    self.per[out[-1][1]] = per_key(f"leg_fk_{s}", j)
            elif t in ("finger", "toe"):
                # Cup 뼈(손바닥 뼈 — 분석기 sub_joints): 순수 FK, 손가락 01의 부모(Maya판 _build_finger_cup_ctrl)
                subs = [x for x in (c.get("sub_joints") or []) if x in ebs]
                for k, cj in enumerate(subs):
                    nxt = subs[k + 1] if k + 1 < len(subs) else (joints[0] if joints else None)
                    ln = (ebs[nxt].head - ebs[cj].head).length if nxt and nxt in ebs else ebs[cj].length
                    out.append((cj, f"{self._short(cj)}_CTRL", f"finger_cup_{s}", "square",
                                (ln or ebs[cj].length) * 0.35, "finger_scale_lock"))
                # Maya판: Finger·Toe 셰이프·색은 한 칸(finger_{side} · toe_{side}) — 손가락은 관절마다,
                # 발가락은 발가락마다 개별 지정
                main = f"{t}_{s}"
                for j in joints:
                    out.append((j, f"{self._short(j)}_CTRL", main, "circle",
                                FK_SIZE[t] * nu, "finger_scale_lock"))
                    self.per[out[-1][1]] = per_key(main, j if t == "finger" else c["name"])
            elif t == "twist":
                for j in joints:
                    main = f"twist_{self._limb_of(ctx, j)}_fk_{s}"
                    out.append((j, f"{self._short(j)}_CTRL", main, "rectangle", FK_SIZE["twist"] * nu, None))
                    self.per[out[-1][1]] = per_key(main, j)
            elif t == "prop" and c.get("enabled", True):
                # 프랍(무기 자리): 부모 뼈의 컨트롤을 따라가는 FK 하나씩 — Follow(손 · 몸 · 월드 전환)는 이후 설계
                main = f"prop_{c['name']}"
                for j in joints:
                    out.append((j, f"{self._short(j)}_CTRL", main, "cube", FK_SIZE["prop"] * nu, None))
                    if len(joints) > 1:
                        self.per[out[-1][1]] = per_key(main, j)
            elif t == "extra" and c.get("enabled", True):
                for j in joints:
                    out.append((j, f"{self._short(j)}_FK_CTRL", f"addbone_{c['name']}", "circle",
                                FK_SIZE["extra"] * nu, None))
                    if len(c["joints"]) > 1:              # Maya판: 2마디 이상 체인만 관절마다 개별 지정
                        self.per[out[-1][1]] = per_key(f"addbone_{c['name']}", j)
        # 부모가 먼저 만들어지도록 계층 깊이 순서로
        def depth(name):
            d, b = 0, ebs[name].parent
            while b is not None:
                d, b = d + 1, b.parent
            return d
        seen, uniq = set(), []
        for row in out:
            if row[0] not in seen and row[0] not in ctx.def_ctrl:
                seen.add(row[0])
                uniq.append(row)
        return sorted(uniq, key=lambda r: depth(r[0]))

    # ── Edit 단계 ────────────────────────────────────────
    def edit(self, ctx):
        self.L = char_length(ctx)
        o = ctx.opts
        spine_first = {c["joints"][0] for c in ctx.comps if c["type"] == "spine" and c["joints"]}
        spine_world = o.get("spine_align", "BONE") == "WORLD"
        head_world = o.get("head_align", "BONE") == "WORLD"
        self.driver = {}
        for def_bone, ctrl, key, dflt, radius, lock in self._plan(ctx):
            parent = ctx.spine_parent if def_bone in spine_first and ctx.spine_parent else ctx.ctrl_parent_for(def_bone)
            if (key.startswith("spine_fk") and spine_world) or (key in ("head_neck", "head") and head_world):
                # World Origin 정렬: 컨트롤 축 = 월드(Maya판 offset을 회전 0으로), DEF는 오프셋 MCH로
                eb = ctx.arm.data.edit_bones[def_bone]
                ctx.new_bone(ctrl, eb.head.copy(), eb.head + Vector((0.0, 0.0, eb.length)), 0.0, parent, "CTRL")
                self.driver[def_bone] = ctx.def_driver(def_bone, ctrl)
            else:
                ctx.copy_rest(ctrl, def_bone, parent, "CTRL")
                self.driver[def_bone] = ctrl
            ctx.def_ctrl[def_bone] = ctrl
            self.made.append((def_bone, ctrl, key, dflt, radius, lock))
            ctx.scalable.add(ctrl)
            # Maya판 FK 평면 구조: 스파인·넥·헤드·쇄골·팔다리 첫 마디 FK는 앞 컨트롤을 위치·회전만 따라간다
            # (앞 컨트롤 스케일로 위치만 밀리고 크기는 자기 스케일). 손가락·애드본·팔다리 둘째 마디부터는
            # 각 부위가 이미 space 본을 끼운다. 볼·발가락(앞발)·트위스트는 발·마디 스케일을 그대로 받는다
            if key.startswith(("spine_fk", "head_neck", "clavicle_")) or key == "head" or \
                    (key.startswith(("arm_fk_", "leg_fk_")) and ctrl.endswith("_FK_CTRL")):
                ctx.request_flat(ctrl)
        # 로그 — 본은 부모부터 만들어야 해서 깊이 순서로 만들었지만, Maya판은 컴포넌트 순서대로 하나씩
        # 빌드하며 로그를 남기므로 그 순서로 내보낸다(분기 진단 → 사용자 지정 B 보정)
        order = {}
        for ci, c in enumerate(ctx.comps):
            for ji, j in enumerate(c["joints"]):
                order.setdefault(j, (ci, ji))
        # 컴포넌트 단계 — 척추(IK·Set·IKFK)·머리(Follow)는 그 컴포넌트의 진단 로그가 끝난 바로 뒤(Maya판 순서)
        hooks = []
        for ctype, attr in (("spine", "after_spine_fk"), ("head", "after_head_fk")):
            ci0 = next((ci for ci, c in enumerate(ctx.comps) if c["type"] == ctype), None)
            if ci0 is not None and getattr(ctx, attr, None):
                hooks.append([ci0, getattr(ctx, attr), False])
        hooks.sort(key=lambda h: h[0])

        def run_hooks(upto):
            for h in hooks:
                if not h[2] and h[0] < upto:
                    h[2] = True
                    h[1](ctx)
        for def_bone, ctrl, key, dflt, radius, lock in sorted(self.made, key=lambda r: order.get(r[0], (1e9, 0))):
            ci = order.get(def_bone, (1e9, 0))[0]
            run_hooks(ci)
            fam = self.family(key, o)
            ck = ctx.key_for(key, self.per.get(ctrl))      # 셰이프 개별 지정 칸(커브가 있을 때만)
            if key.startswith("spine_fk"):
                shape = ctx.shape_name(ck, dflt)
                ctx.log(tr("Spine FK({p0}) 분기 진단: shape='{p1}' ({p2}), 정렬={p3}", p0=ctrl, p1=shape,
                           p2=tr("사전등록") if shape in SPINE_PRESET_NAMES else tr("사용자지정"),
                           p3=tr("World Origin 정렬" if spine_world else "뼈 방향 배치")))
            elif key in ("head_neck", "head"):
                shape = ctx.shape_name(ck, dflt)
                ctx.log(tr("Head/Neck({p0}) 분기 진단: shape='{p1}' ({p2}), 정렬={p3}", p0=ctrl, p1=shape,
                           p2=tr("사전등록") if shape in SPINE_PRESET_NAMES else tr("사용자지정"),
                           p3=tr("World Origin 정렬" if head_world else "뼈 방향 배치")))
            elif key.startswith(("arm_fk_", "leg_fk_")):
                # Maya판 _build_fk_chain 팔·다리 분기: 정렬 선택 없이 World Null(뼈 방향 승계)
                shape = ctx.shape_name(ck, dflt)
                ctx.log(tr("{p0} 분기 진단: shape='{p1}' ({p2}), 정렬=World Null(뼈 방향 승계, 드롭다운 없음)",
                           p0=ctrl, p1=shape,
                           p2=tr("사전등록") if shape in LIMB_PRESET_NAMES else tr("사용자지정")))
            ctx.prepare_custom(ctrl, ck, fam)
        run_hooks(float("inf"))                        # 뒤에 다른 컴포넌트가 없을 때

    # Maya판 _build_fk_chain의 clavicle 사전 셰이프 표(_CLAV_TABLE) — 관절의 (주축, 보조축) 열쇠마다 컨트롤 회전.
    # 주축 = 뼈(다음 관절 방향)와 가장 나란한 관절 축, 보조축 = 나머지 중 월드 위와 가장 나란한 축(부호 포함).
    # Maya 출력으로 확인: 표 회전은 관절 방향 기준으로 들어간다(chisa L: 관절 −26.5° + 표 +45° = 막대 +18.5°)
    CLAV_TABLE = {
        "L": {("+Y", "+X"): (-90, 0, 135), ("+Y", "-X"): (-90, 0, -135), ("+Y", "+Z"): (0, -225, -90),
              ("+Y", "-Z"): (0, -45, 90), ("+Z", "+Y"): (0, -45, 90), ("+Z", "-Y"): (0, 45, 90),
              ("+Z", "+X"): (-45, 0, 90), ("+Z", "-X"): (45, 0, 90), ("+X", "-Z"): (90, -45, 0),
              ("+X", "+Z"): (90, 45, 0), ("+X", "+Y"): (90, 0, -45), ("+X", "-Y"): (90, 0, 45)},
        "R": {("+Y", "-X"): (90, 0, 45), ("+Y", "+X"): (90, 0, -45), ("+Y", "+Z"): (0, -225, -90),
              ("+Y", "-Z"): (0, -45, 90), ("+Z", "-Y"): (0, -45, -90), ("+Z", "+Y"): (0, 45, -90),
              ("+Z", "-X"): (-45, 0, -90), ("+Z", "+X"): (45, 0, -90), ("+X", "-Z"): (-90, -45, 0),
              ("+X", "+Z"): (-90, 45, 0), ("+X", "-Y"): (-90, 0, 45), ("+X", "+Y"): (-90, 0, -45)},
    }

    @classmethod
    def clavicle_rot(cls, ctx, ctrl, def_bone=None, side="L"):
        """위젯(Maya 셰이프 좌표 그대로: 막대 −Z, 고리 법선 Y)을 Maya와 같은 회전으로.
        Maya 관절 축 ↔ Blender 본 축: Maya X = Blender Y(뼈), Maya Y = Blender X, Maya Z = −Blender Z."""
        import math
        from mathutils import Euler, Matrix, Vector
        A = ctx.arm
        bone = A.data.bones[def_bone or ctrl]
        M = (A.matrix_world.to_3x3() @ bone.matrix_local.to_3x3()).normalized()
        ax = {"X": M.col[1].normalized(), "Y": M.col[0].normalized(), "Z": -M.col[2].normalized()}   # Maya 관절 축(월드)
        kids = [c for c in bone.children if not c.name.endswith("_CTRL")]
        d = ((A.matrix_world @ kids[0].head_local) - (A.matrix_world @ bone.head_local)) if kids else M.col[1]
        d = d.normalized()
        pri = max(ax, key=lambda k: abs(d.dot(ax[k])))
        up = Vector((0.0, 0.0, 1.0))
        sec = max((k for k in ax if k != pri), key=lambda k: abs(up.dot(ax[k])))
        key = (("+" if d.dot(ax[pri]) > 0 else "-") + pri, ("+" if up.dot(ax[sec]) > 0 else "-") + sec)
        rot = cls.CLAV_TABLE.get(side, {}).get(key)
        if rot is None:
            ctx.log(tr("clavicle 오프셋 미정의: {p0} {p1}", p0=side, p1=key))
            return (0.0, 0.0, 0.0)
        R = Euler(tuple(math.radians(v) for v in rot), 'XYZ').to_matrix()      # Maya 관절 기준 회전(rotateOrder xyz)
        C = Matrix(((0, 1, 0), (1, 0, 0), (0, 0, -1)))                        # Maya 관절 좌표 → Blender 본 좌표
        return (C @ R).to_euler('XYZ')

    @staticmethod
    def family(key, o):
        """사용자 지정 커브 배치 방식 — 척추 계열은 B(뼈 방향) 또는 WORLD, 나머지는 A(월드 널 트릭)."""
        if key.startswith("spine_fk"):
            return "WORLD" if o.get("spine_align", "BONE") == "WORLD" else "B"
        if key in ("head_neck", "head"):
            return "WORLD" if o.get("head_align", "BONE") == "WORLD" else "B"
        return "A"

    # ── Pose 단계 ────────────────────────────────────────
    def pose(self, ctx):
        o = ctx.opts
        # 팔꿈치(lowerarm)·무릎(calf) FK 경첩 축 — 자동은 ③의 굽힘 축(기본 X, 실험 옵션으로 Z)
        from ...normalizer import bend_axis, bend_of
        auto_axis = bend_axis(bend_of(ctx.skel))[0]
        hinge = {}
        for c in ctx.comps:
            if c["type"] == "limb" and c["name"] in ("arm", "leg") and len(c["joints"]) > 1:
                prop = f"{'lowerarm' if c['name'] == 'arm' else 'calf'}_rot_axis_{c['side']}"
                v = o.get(prop, "AUTO")
                hinge[c["joints"][1]] = auto_axis if v == "AUTO" else v
        for def_bone, ctrl, key, dflt, radius, lock in self.made:
            shape = ctx.shape_of(key, dflt)
            color = ctx.color_of(key) or default_color(key, "R" if key.endswith("_R") else "L")
            pb = ctx.arm.pose.bones[ctrl]
            pb.use_custom_shape_bone_size = False
            rot = self.clavicle_rot(ctx, ctrl, def_bone, "R" if key.endswith("_R") else "L") \
                if shape == "clavicle" else (0.0, 0.0, 0.0)
            ctx.set_shape(ctrl, shape, scale=(radius, radius, radius), rotation=rot, color=color,
                          key=ctx.key_for(key, self.per.get(ctrl)), family=self.family(key, o))
            if lock and o.get(lock, True):
                ctx.lock(ctrl, scale=True)
            keep = hinge.get(def_bone)
            if keep and o.get("ctrl_lock_enabled", True):
                # Maya판 LowerArm_FK / Calf_FK 회전 축 설정: 굽힘 축만 열고 나머지 회전 잠금
                pb.lock_rotation = tuple(ax != keep for ax in "XYZ")
            ctx.follow(def_bone, self.driver.get(def_bone, ctrl))
