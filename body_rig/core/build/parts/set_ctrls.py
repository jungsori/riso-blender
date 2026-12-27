# -*- coding: utf-8 -*-
"""
core/build/parts/set_ctrls.py — Master_Set·Addbone Set 계열 (Maya판 J1).

Maya판 대응
  _build_addbone_group_set_ctrls   Master_Set_CTRL(머리 위, 원점~머리 거리의 30%) · {그룹}_Set_CTRL ·
                                   Addbone_Set_CTRL(단독 체인) · Set_parent_CTRL(가로선, Master 아래 1.25칸)
  _layout_set_ctrls_by_edge        Master부터 좌우 번갈아(슬롯 0 오른쪽, 1 왼쪽 …), 셰이프 가장자리 간격 0.5칸
  _add_addbone_subkey_attrs        세부 키마다 {키}_Set ── → (IK 켠 체인) IKFK·FK/IK_visibility·SS_Intensity·
                                   IK_Stretch_AND_Squash → (2본 이상) FK_Rx·Ry·Rz·intensity·weight_root·(mid)·tip
  _build_master_set_ctrl_attrs     CTRL_vis_OnOff ── → Root·Root_Sub·COG·COG_Sub·Pelvis·Spine·Neck·Head·Eye·
                                   L/R_arm·L/R_leg·Twist·addbone_{그룹}·addbone·Prop (0/1, 기본 1)
  _build_master_set_ctrl_wiring    → 부위 그룹 visibility  (Blender판: 그 부위 컨트롤의 hide 드라이버에 조건 추가)
  _build_set_parent_ctrl_prtcon    Set CTRL 오프셋들이 Set_parent_CTRL을 따라감 (Blender판: 자식)
  _build_set_parent_ctrl_follow    Follow(Root·COG·Head) → Root_sub·COG_sub·head 컨트롤 (Blender판: Armature)
  채널 잠금                         Master·그룹·Addbone Set: 이동·회전·스케일 전부, Set_parent: 스케일
"""
import math

from mathutils import Vector

from .. import naming
from ..engine import tr
from .root import CTRL_SCALE_X, char_length
from .limb_ik import UP, FRONT, GLOBAL_SCALE_BONE
from ... import addbone as ab

# Addbone FK 일괄 회전 — 속성 글자는 Maya판 ③ 관절 축(X 조준, Y 보조). Blender ③(Y 조준, X 보조)로
# FK_Rx → Blender Y, FK_Ry → Blender X, FK_Rz → −Blender Z, Maya SDK 회전 순서 xyz → 'YXZ' (손가락 Finger_Anim과 같은 원칙)
FK_AXMAP = {"x": (1, 1.0), "y": (0, 1.0), "z": (2, -1.0)}


def weight_bucket(level: int, n: int) -> int:
    """Maya판 _fk_weight_bucket — 깊이 개수 n: root ⌈n/3⌉, tip max(1, ⌊n/3⌋), mid 나머지.
    2: r t, 3: r m t, 4: r r m t, 5: r r m m t, 6: r r m m t t, 7: r r r m m t t."""
    root = -(-n // 3)
    tip = max(1, n // 3)
    mid = max(0, n - root - tip)
    if level < root:
        return 0
    if level < root + mid:
        return 1
    return 2


SET_ROT = (math.radians(90.0), 0.0, 0.0)       # 위젯 XZ 평면 → 정면(월드 X·위). 프리셋 커브의 −Z가 위(spine_set과 같은 90°)


def _shape_extent(ctx, key, shape, size):
    """피벗에서 왼쪽·오른쪽 끝까지 거리(월드 X). 사용자 지정이면 그린 커브, 아니면 사전 셰이프."""
    src = ctx.custom_of(key)
    if src is not None:
        xs = [(src.matrix_world @ Vector(c)).x - src.matrix_world.translation.x for c in src.bound_box]
        return -min(xs), max(xs)
    from .. import shapes as shp
    loops = shp.shape_loops(shape) or shp.builtin_loops(shape) or shp.builtin_loops("circle")
    xs = [p[0] for pts, _c in loops for p in pts]
    return -min(xs) * size, max(xs) * size


class SetPart:
    def __init__(self):
        self.sets = []           # (ctrl, key, shape, comps(세부 키 속성용) | None)
        self.lay = None

    # ── Edit ───────────────────────────────────────────────
    def edit(self, ctx):
        A = ctx.arm
        ebs = A.data.edit_bones
        st = ctx.scene.riso
        enabled = {c["name"] for c in ctx.comps if c["type"] == "extra" and c.get("enabled", True)}
        lay = ab.layout(st, ctx.skel)                 # 웨이트 판정은 스킨 뼈대(분리 구조)
        # 체크를 끈 애드본은 빌드 대상에서 뺀다
        for gk in list(lay["groups"]):
            lay["groups"][gk] = [c for c in lay["groups"][gk] if c.comp_name in enabled]
            if not lay["groups"][gk]:
                del lay["groups"][gk]
        lay["standalone"] = [c for c in lay["standalone"] if c.comp_name in enabled]
        self.lay = lay
        L = char_length(ctx)
        nu = CTRL_SCALE_X["head_neck"] * L
        size = 0.8 * nu
        self.size = size
        # Master_Set 기준 위치 — 머리 위로 (월드 원점~머리 거리)의 30%
        head = None
        hc = next((c for c in ctx.comps if c["type"] == "head" and c["joints"]), None)
        if hc is not None:
            hb = next((j for j in hc["joints"] if j.lower().startswith("head") and "end" not in j.lower()
                       and j in ebs), None) or hc["joints"][-1]
            if hb in ebs:
                head = A.matrix_world @ ebs[hb].head
        mw_inv = A.matrix_world.inverted()
        if head is not None:
            base_w = head + Vector((0.0, 0.0, head.length * 0.3))
        else:
            base_w = Vector((0.0, 0.0, 0.0))
        base = mw_inv @ base_w
        # 슬롯: Addbone_Set(단독이 있고 Set_CTRL 켜짐) → 그룹(Set_CTRL 켜짐 + 체인 있음) 등장 순서
        slots = []
        if lay["standalone"] and ab.SOLO_SET not in lay["state"]["set_off"]:
            slots.append(("addbone_set", "Addbone_Set_CTRL", None))
        for gk, cs in lay["groups"].items():
            if lay["is_group"](gk) and gk not in lay["state"]["set_off"] \
                    and any(len(lay["eff"][c.name]) >= 2 for c in cs):
                slots.append((f"addbone_group_{gk}", f"{gk}_Set_CTRL", gk))
        # 가장자리 배치(Master 기준 좌우 번갈아)
        gap = 0.5 * size
        mkey, mshape = "master_set", ctx.shape_of("master_set", "cross")
        ml, mr = _shape_extent(ctx, mkey, mshape, size)
        cur_r, cur_l = base.x + mr, base.x - ml
        pos = {mkey: base.copy()}
        ext = {mkey: (ml, mr)}
        for i, (key, ctrl, gk) in enumerate(slots):
            shape = ctx.shape_of(key, "circle")
            l, r = _shape_extent(ctx, key, shape, size)
            ext[key] = (l, r)
            if i % 2 == 0:
                x = cur_r + gap + l
                cur_r = x + r
            else:
                x = cur_l - gap - r
                cur_l = x - l
            pos[key] = Vector((x, base.y, base.z))
        # Set_parent_CTRL — Master 아래 1.25칸, 선은 모든 Set 셰이프 왼쪽 끝 ~ 오른쪽 끝
        line = Vector((base.x, base.y, base.z - 1.25 * size))
        xmin = min(pos[k].x - ext[k][0] for k in pos)
        xmax = max(pos[k].x + ext[k][1] for k in pos)
        self.line = (line, xmin, xmax)
        fol = naming.mch("Set_parent_CTRL_follow")
        ctx.new_bone_axes(fol, line, UP, FRONT, size, None, "MCH")
        ctx.new_bone_axes("Set_parent_CTRL", line, UP, FRONT, size, fol, "CTRL")
        self.master_on = bool(ctx.opts.get("master_set_on", True))       # Master_Set 섹션 켜기·끄기
        self.sets = []
        if self.master_on:
            ctx.new_bone_axes("Master_Set_CTRL", base, UP, FRONT, size, "Set_parent_CTRL", "CTRL")
            self.sets.append(("Master_Set_CTRL", mkey, mshape, None))
        for key, ctrl, gk in slots:
            ctx.new_bone_axes(ctrl, pos[key], UP, FRONT, size, "Set_parent_CTRL", "CTRL")
            comps = lay["standalone"] if gk is None else lay["groups"][gk]
            self.sets.append((ctrl, key, ctx.shape_of(key, "circle"), comps))
        for key, ctrl, gk in slots:
            ctx.prepare_custom(ctrl, key, "A")
        # FK 스케일 끊기(J3-0) — Maya판 애드본 FK는 마디마다 오프셋이 앞 마디(첫 마디는 실제 부모 뼈)를
        # 위치·회전만 따라가 스케일이 다음 마디로 넘어가지 않는다(출력: 01 스케일 1.5 → 02~는 1.0, 위치만 늘어난 끝으로).
        # 컨트롤 위에 스케일 상속을 끊는 space 본, 스케일은 Global Scale만
        self.fk_spaces = []
        for c in ctx.comps:
            if c["type"] != "extra" or not c.get("enabled", True):
                continue
            for j in c["joints"]:
                cn = ctx.def_ctrl.get(j)
                if not cn or cn not in ebs or ebs[cn].parent is None:
                    continue
                sp = naming.mch(f"{cn}_space")
                ctx.copy_rest(sp, cn, ebs[cn].parent.name, "MCH")
                ebs[sp].inherit_scale = 'NONE'
                ebs[cn].use_connect = False
                ebs[cn].parent = ebs[sp]
                self.fk_spaces.append(sp)
        self._edit_ik(ctx, ebs, nu)
        self._edit_limb_stretch(ctx, ebs, nu)
        self._edit_spine_stretch(ctx, ebs)
        # Set_parent Follow의 Head 대상 — 머리 스케일은 옮기지 않음(Maya판 parentConstraint)
        hc = next((c for c in ctx.comps if c["type"] == "head" and c["joints"]), None)
        hb = next((j for j in hc["joints"] if j.lower().startswith("head") and "end" not in j.lower()), None) \
            if hc is not None else None
        self.head_follow = ctx.flat_target(ctx.def_ctrl.get(hb), naming.mch("Set_parent_CTRL_follow")) if hb else None
        # FK 일괄 회전(J2) — 체인(유효 뼈 2개 이상)의 FK 컨트롤마다 위에 SDK 층(MCH)을 끼운다
        self.sdk = []            # (set_ctrl, 세부 키, [(sdk, 칸)], comp 이름)
        for ctrl, key, shape, comps in self.sets:
            if comps is None:
                continue
            for c in comps:
                js = [j for j in lay["eff"][c.name] if j in ctx.def_ctrl]
                if len(js) < 2:
                    continue
                n = len(js)
                pairs = []
                for i, j in enumerate(js):
                    cn = ctx.def_ctrl[j]
                    sn = naming.mch(f"{j}_FK_SDK_01")
                    par = ebs[cn].parent
                    ctx.copy_rest(sn, cn, par.name if par else None, "MCH")
                    ebs[cn].use_connect = False
                    ebs[cn].parent = ebs[sn]
                    pairs.append((sn, weight_bucket(i, n)))
                sk = lay["subkey_of"].get(ab.member_key(c), c.comp_name)
                self.sdk.append((ctrl, sk, pairs, c.comp_name))
        if self.master_on:
            ctx.prepare_custom("Master_Set_CTRL", mkey, "A")
        for gk, cs in lay["groups"].items():
            if lay["is_group"](gk) and not any(len(lay["eff"][c.name]) >= 2 for c in cs):
                ctx.log(tr("빌드: Addbone 그룹 {p0} — 체인이 없어 Set_CTRL 생략", p0=gk))
            elif lay["is_group"](gk) and gk in lay["state"]["set_off"]:
                ctx.log(tr("빌드: Addbone 그룹 {p0} — Set_CTRL 생성 꺼짐(FK만, IK 미지원)", p0=gk))
        if lay["standalone"] and ab.SOLO_SET in lay["state"]["set_off"]:
            ctx.log(tr("빌드: Addbone 그룹 {p0} — Set_CTRL 생성 꺼짐(FK만, IK 미지원)", p0=ab.SOLO_SET))

    # ── Pose ───────────────────────────────────────────────
    def pose(self, ctx):
        A = ctx.arm
        P = A.pose.bones
        lay = self.lay
        size = self.size
        for ctrl, key, shape, comps in self.sets:
            P[ctrl].use_custom_shape_bone_size = False
            ctx.set_shape(ctrl, shape, scale=(size,) * 3, rotation=SET_ROT, color=ctx.color_of(key), key=key,
                          family="A")
            ctx.lock(ctrl, loc=True, rot=True, scale=True, governed=False)
            if comps is None:
                continue
            if ctrl == "Addbone_Set_CTRL":
                ctx.add_separator(ctrl, "Addbone_Set")
            self._subkey_attrs(ctx, ctrl, comps)
            if ctrl == "Addbone_Set_CTRL":
                ctx.log(tr("빌드: Addbone_Set_CTRL — 단독 멤버 {p0}개 ({p1})", p0=len(comps),
                           p1=", ".join(c.comp_name for c in comps)))
            else:
                gk = ctrl[:-len("_Set_CTRL")]
                ctx.log(tr("빌드: Addbone 그룹 Set_CTRL — {p0} ({p1}개 멤버: {p2})", p0=ctrl, p1=len(comps),
                           p2=", ".join(c.comp_name for c in comps)))
        if self.master_on:
            ctx.log(tr("빌드: Master_Set_CTRL"))
        if len(self.sets) > 1:
            ctx.log(tr("빌드: Addbone Set 배치 — {p0}개를 가장자리 간격 {p1:.3f}로 좌우 번갈아",
                       p0=len(self.sets) - 1, p1=0.5 * size * 100.0))
        from .limb_ik import LimbIKPart
        for sp in getattr(self, "fk_spaces", []):
            LimbIKPart._global_scale_only(ctx, sp)
        self._fk_sdk(ctx)
        self._pose_ik(ctx)
        self._pose_limb_stretch(ctx)
        self._pose_spine_stretch(ctx)
        self._set_parent(ctx)
        if self.master_on:
            self._master_attrs(ctx)

    # ── 애드본 IK(J3) ─────────────────────────────────────
    def _edit_ik(self, ctx, ebs, nu):
        """Maya판 _build_addbone_bone_drive(IK 켬) · _ik_curve_setup · _ik_visibility · _ik_prt_loc.
          IK 체인(숨김): 뿌리 = 실제 부모 뼈 밑. 마디 스케일 상속 끊고 드라이버(스트레치·스쿼시)
          {끝 뼈}_IK_CTRL: 끝 관절 위치·뼈 방향, 실제 부모 뼈를 따라감(스케일 제외), 0.8칸 square
          측정 커브(degree 1): Spline = 마디 수만큼, SC = 시작·끝 2점. 점마다 시작 관절(실제 부모)·끝 관절(IK 컨트롤)의
            변환을 각각 받은 두 점을 Maya 스킨 웨이트로 섞음 — 웨이트 = d끝⁴ / (d시작⁴ + d끝⁴) (Maya 기본 바인드, 출력으로 확인)
          Spline: Spline IK(체인 길이는 본 스케일), 비틀기 = IK 컨트롤 Y 회전을 끝으로 갈수록 선형 분배
          SC: '뿌리 → 끝' 조준 본(IK 컨트롤 비틀기 + 조준), 체인은 통째로 돎"""
        A = ctx.arm
        lay = self.lay
        self.iks = []
        set_of = {}
        for ctrl, key, shape, comps in self.sets:
            for c in comps or []:
                set_of[c.name] = ctrl
        for c in lay["extras"]:
            if c.name not in set_of or not ab.ik_on(lay, c, ctx.skel):
                continue
            js = [j.name for j in c.joints if j.name in ebs]
            if len(js) < 2:
                continue
            par = ebs[js[0]].parent.name if ebs[js[0]].parent else None
            solver = ab.ik_solver(lay, c)
            sk = lay["subkey_of"].get(ab.member_key(c), c.comp_name)
            P_ = [ebs[j].head.copy() for j in js]
            # IK 체인
            mch, drv = [], []
            for i, j in enumerate(js):
                m = naming.mch(f"{j}_IK")
                ctx.copy_rest(m, j, mch[-1] if mch else par, "MCH")
                ebs[m].use_connect = False
                ebs[m].inherit_scale = 'NONE'
                mch.append(m)
                d = naming.mch(f"{j}_IK_def")
                ctx.copy_rest(d, j, None, "MCH")       # IK 마디를 Child Of로 — 레스트 풀이 오차는 finalize에서 흡수
                drv.append(d)
            # IK 컨트롤(끝 관절, 뼈 방향) — 실제 부모 뼈를 위치·회전만 따라감
            ik = f"{js[-1]}_IK_CTRL"
            isp = naming.mch(f"{ik}_space")
            ctx.copy_rest(isp, js[-1], par, "MCH", length=0.8 * nu)
            ebs[isp].inherit_scale = 'NONE'
            ctx.copy_rest(ik, js[-1], isp, "CTRL", length=0.8 * nu)
            # 측정 커브 점
            idx = list(range(len(js))) if solver == "spline" else [0, len(js) - 1]
            pts = [P_[k] for k in idx]
            st_p, en_p = P_[0], P_[-1]
            cvb = []
            for k, p in zip(idx, pts):
                d0, d1 = (p - st_p).length, (p - en_p).length
                w = 0.0 if d0 < 1e-9 else (1.0 if d1 < 1e-9 else d0 ** 4 / (d0 ** 4 + d1 ** 4))
                a_ = naming.mch(f"{c.comp_name}_cv{k}_s")
                b_ = naming.mch(f"{c.comp_name}_cv{k}_e")
                cb = naming.mch(f"{c.comp_name}_cv{k}")
                for nm, pr in ((a_, par), (b_, ik)):
                    ctx.new_bone_axes(nm, p, UP, FRONT, 0.1 * nu, pr, "MCH")
                    ebs[nm].inherit_scale = 'NONE'
                ctx.new_bone_axes(cb, p, UP, FRONT, 0.1 * nu, None, "MCH")
                cvb.append((cb, a_, b_, w, p.copy()))
            aim = None
            if solver == "sc":
                aim = naming.mch(f"{c.comp_name}_IK_aim")
                ctx.new_bone(aim, P_[0], P_[-1], 0.0, par, "MCH")
                ebs[aim].align_roll(ebs[js[0]].z_axis)
                ebs[aim].inherit_scale = 'NONE'
                ebs[mch[0]].parent = ebs[aim]
            rest_len = sum((pts[i + 1] - pts[i]).length for i in range(len(pts) - 1))
            self.iks.append(dict(comp=c, js=js, mch=mch, drv=drv, ik=ik, isp=isp, cvb=cvb, solver=solver,
                                 set=set_of[c.name], sk=sk, rest=rest_len, aim=aim, par=par))
            ctx.log(tr("빌드: {p0} (Addbone IK, 정렬={p1})", p0=ik, p1=tr("뼈 방향 배치")))

    def _pose_ik(self, ctx):
        import bpy
        from mathutils import Matrix
        from .limb_ik import LimbIKPart
        A = ctx.arm
        P = A.pose.bones
        gs_src = next((b for b, k, _d, _f in (getattr(ctx, "root_made", []) or []) if k == "root_Root"), None)
        gsv = ("gs", f'pose.bones["{gs_src}"]["Global_Scale"]') if gs_src and "Global_Scale" in P[gs_src] else None
        for r in self.iks:
            c, js, mch, ik, sk = r["comp"], r["js"], r["mch"], r["ik"], r["sk"]
            sp = f'pose.bones["{r["set"]}"]'
            key = f"addbone_{c.comp_name}_ik"
            P[ik].use_custom_shape_bone_size = False
            ctx.set_shape(ik, ctx.shape_of(key, "square"), scale=(self.size,) * 3, color=ctx.color_of(key), key=key)
            ctx.lock(ik, scale=True)
            LimbIKPart._global_scale_only(ctx, r["isp"])
            # 커브 점: 시작 쪽·끝 쪽 점을 웨이트로 섞음(스킨과 같은 선형 섞기)
            for cb, a_, b_, w, p in r["cvb"]:
                LimbIKPart._global_scale_only(ctx, a_)
                LimbIKPart._global_scale_only(ctx, b_)
                c1 = ctx.add_constraint(cb, 'COPY_LOCATION', "RISO_CvStart")
                c1.target, c1.subtarget = A, a_
                c2 = ctx.add_constraint(cb, 'COPY_LOCATION', "RISO_CvEnd")
                c2.target, c2.subtarget = A, b_
                c2.influence = w
            # 스트레치·스쿼시: r = 커브 길이 ÷ (빌드 길이 × Global_Scale)
            vs = [(f"l{i}", {"diff": (r["cvb"][i][0], r["cvb"][i + 1][0])}) for i in range(len(r["cvb"]) - 1)]
            vs += [("m", f'{sp}["{sk}_IK_Stretch_AND_Squash"]'), ("q", f'{sp}["{sk}_SS_Intensity"]')]
            if gsv:
                vs.append(gsv)
            length = " + ".join(v for v, _t in vs if v.startswith("l"))
            den = f"{r['rest']:.9f}" + (" * gs" if gsv else "")
            ratio = f"(({length}) / ({den}))"
            for m in mch:
                ctx.add_prop(m, "_riso_r", 1.0)
                ctx.add_driver(m, '["_riso_r"]', -1, ratio, vs)
                rv = ("r", f'pose.bones["{m}"]["_riso_r"]')
                vv = [rv, ("m", f'{sp}["{sk}_IK_Stretch_AND_Squash"]'), ("q", f'{sp}["{sk}_SS_Intensity"]')]
                g = " * gs" if gsv else ""
                if gsv:
                    vv.append(gsv)
                ctx.add_driver(m, "scale", 1, f"(1 + q * ((1 if m == 2 else r) - 1)){g}", vv)
                for ax in (0, 2):
                    ctx.add_driver(m, "scale", ax, f"(1 + q * ((1 if m == 1 else 1 / max(r, 1e-6)) - 1)){g}", vv)
            tw = ("t", {"bone": ik, "type": "ROT_Y", "space": "LOCAL_SPACE"})
            if r["solver"] == "spline":
                cu = bpy.data.curves.new(f"{c.comp_name}_Addbone_IK_Curve", 'CURVE')
                cu.dimensions = '3D'
                spl = cu.splines.new('POLY')
                spl.points.add(len(r["cvb"]) - 1)
                for pt, (_cb, _a, _b, _w, p) in zip(spl.points, r["cvb"]):
                    pt.co = (p.x, p.y, p.z, 1.0)
                ob = bpy.data.objects.new(f"{c.comp_name}_Addbone_IK_Curve", cu)
                for col in A.users_collection:
                    col.objects.link(ob)
                    break
                ob.parent = A
                ob.matrix_parent_inverse = Matrix.Identity(4)
                ob.hide_viewport = ob.hide_render = True
                ob.hide_select = True
                ctx.add_object(ob)
                bpy.context.view_layer.update()
                for i, (cb, _a, _b, _w, p) in enumerate(r["cvb"]):
                    hm = ob.modifiers.new(f"RISO_Hook_{i:02d}", 'HOOK')
                    hm.object, hm.subtarget = A, cb
                    hm.center = p
                    hm.matrix_inverse = A.data.bones[cb].matrix_local.inverted()
                    hm.vertex_indices_set([i])
                n = len(js) - 1                              # 끝 관절까지의 본 구간 수
                sik = ctx.add_constraint(mch[n - 1], 'SPLINE_IK', "RISO_SplineIK")
                sik.target = ob
                sik.chain_count = n
                sik.use_even_divisions = False
                sik.use_chain_offset = False
                sik.y_scale_mode = 'BONE_ORIGINAL'
                sik.xz_scale_mode = 'BONE_ORIGINAL'
                sik.use_curve_radius = False
                # 비틀기 — 뿌리 0 → 끝 관절 전체, 마디마다 선형(Maya판 handle twist). Spline IK는 마디의 Y 회전을
                # 앞 마디 것에 더해 가므로(누적), 마디마다 증분 t/(n−1)만 준다(뿌리는 0)
                for i, m in enumerate(mch[:n]):
                    if i == 0:
                        continue
                    ctx.add_driver(m, "rotation_euler", 1, f"t / {max(n - 1, 1)}", [tw])
                    P[m].rotation_mode = 'XYZ'
            else:
                aim = r["aim"]
                P[aim].rotation_mode = 'XYZ'
                ctx.add_driver(aim, "rotation_euler", 1, "t", [tw])
                dt = ctx.add_constraint(aim, 'DAMPED_TRACK', "RISO_SCAim")
                dt.target, dt.subtarget = A, ik
                ctx.add_prop(aim, "_riso_r", 1.0)
            # IK 마디 → 실제 뼈용 본: Child Of(역행렬은 finalize에서 레스트 풀이로 — 팔·다리 IK와 같은 방식)
            for m, d in zip(mch, r["drv"]):
                co = ctx.add_constraint(d, 'CHILD_OF', "RISO_IKOffset")
                co.target, co.subtarget = A, m
                co.inverse_matrix = (A.matrix_world @ A.data.bones[m].matrix_local).inverted()
            # 섞기: 실제 뼈 = FK 컨트롤 → IK 마디(IKFK)
            k = ("k", f'{sp}["{sk}_IKFK"]')
            for j, d in zip(js, r["drv"]):
                bl = ctx.add_constraint(j, 'COPY_TRANSFORMS', "RISO_IKBlend")
                bl.target, bl.subtarget = A, d
                ctx.add_driver(j, 'constraints["RISO_IKBlend"].influence', -1, "k", [k])
            # 표시: FK = Off 숨김, Auto면 IKFK ≥ 1에서 숨김 / IK = Off 숨김, Auto면 IKFK ≤ 0에서 숨김
            fm = ("m", f'{sp}["{sk}_FK_visibility"]')
            im = ("m", f'{sp}["{sk}_IK_visibility"]')
            for j in js:
                fc = ctx.def_ctrl.get(j)
                if fc:
                    ctx.add_driver(fc, "hide", -1, "m == 2 or (m == 0 and k >= 1)", [fm, k])
            ctx.add_driver(ik, "hide", -1, "m == 2 or (m == 0 and k <= 0)", [im, k])
            # 빌드 직후 기본값: IKFK 0(FK 상태 유지 — 요청), SS_Intensity 1(Maya판)
            P[r["set"]][f"{sk}_IKFK"] = 0.0
            P[r["set"]][f"{sk}_SS_Intensity"] = 1.0
            ctx.log(tr("빌드: {p0} Addbone IK 커브 셋업 완료 ({p1}, {p2}개 조인트)", p0=c.comp_name, p1=r["solver"],
                       p2=len(js)))
            ctx.log(tr("빌드: {p0} Addbone IK Visibility 네트워크 완료", p0=c.comp_name))
            ctx.log(tr("빌드: {p0} Addbone IK Prt_loc 시스템 완료", p0=c.comp_name))

    # ── 팔·다리 마디에 붙은 애드본(J4) ─────────────────────────
    def _edit_limb_stretch(self, ctx, ebs, nu):
        """Maya판 _build_addbone_limb_stretch — 첫 마디의 부모(트위스트 뼈면 그 위)가 팔·다리 마디 뼈인 애드본:
          stretch_prt: 마디 뼈 자리, 마디(위: 실제 위 마디/트위스트 기준 본, 아래: 실제 아래 마디)를 따라감,
            마디 축(Y) 스케일 = 마디 스트레치 비율 r. 첫 FK space·IK 컨트롤 space를 그 밑에(스케일 상속 끔 —
            위치만 마디 축으로 미끄러짐, Maya prtLocal과 같음). 트위스트 뼈에 붙었으면 회전은 그 트위스트 뼈
          실제 뼈: 축마다 √(1 + w·(r² − 1)), w = (뼈 축 · 마디 축)² 을 곱함(Maya 출력으로 검산)"""
        comps = ctx.comps
        segs = {}
        limb_data = {}
        for c in comps:
            if c["type"] == "limb" and c["name"] in ("arm", "leg") and len(c["joints"]) >= 3:
                j = c["joints"]
                segs[j[0]] = (c["name"], c["side"], "upper", j[0], j[1])
                segs[j[1]] = (c["name"], c["side"], "lower", j[1], j[2])
        twist_names = {j for c in comps if c["type"] == "twist" for j in c["joints"]}
        ik_of = {r["comp"].comp_name: r for r in getattr(self, "iks", [])}
        self.lstretch = []
        for c in comps:
            if c["type"] != "extra" or not c.get("enabled", True) or not c["joints"]:
                continue
            j0 = c["joints"][0]
            if j0 not in ebs:
                continue
            p = ebs[j0].parent
            tw = None
            while p is not None and (p.name in twist_names or "twist" in p.name.lower()):
                tw = tw or p.name
                p = p.parent
            seg = segs.get(p.name) if p is not None else None
            if not seg:
                continue
            kind, side, which, sb, nb = seg
            # 따라갈 마디: 위 마디는 트위스트 기준(space) 본이 있으면 그것(Maya Sub_1), 아니면 실제 뼈
            drv = sb
            prt = naming.mch(f"addbone_{c['name']}_stretch_prt")
            ctx.copy_rest(prt, sb, drv, "MCH")
            ebs[prt].inherit_scale = 'NONE'
            twr = None
            if tw:
                twr = naming.mch(f"addbone_{c['name']}_stretch_twref")
                ctx.copy_rest(twr, sb, tw, "MCH")
            cn = ctx.def_ctrl.get(j0)
            sp = naming.mch(f"{cn}_space") if cn else None
            if sp and sp in ebs:
                ebs[sp].parent = ebs[prt]
            r = ik_of.get(c["name"])
            if r:
                ebs[r["isp"]].parent = ebs[prt]
                root = r["aim"] or r["mch"][0]                 # IK 체인 뿌리도 늘어난 공간의 시작점을 따라감
                if sp and sp in ebs:
                    ebs[root].parent = ebs[sp]
                for _cb, a_, _b, _w, _p in r["cvb"]:
                    if sp and sp in ebs:
                        ebs[a_].parent = ebs[sp]           # Maya: CurveJnt_01 ← FK 첫 오프셋
            u = (ebs[nb].head - ebs[sb].head).normalized()
            helpers = []
            for j in c["joints"]:
                if j not in ebs:
                    continue
                h = naming.mch(f"{j}_limbStretch")
                ctx.copy_rest(h, j, None, "MCH")
                M = ebs[j].matrix.to_3x3()
                w = [M.col[k].normalized().dot(u) ** 2 for k in range(3)]
                helpers.append((j, h, w))
            self.lstretch.append(dict(comp=c["name"], prt=prt, twr=twr, sb=sb, nb=nb, which=which,
                                      rest=(ebs[nb].head - ebs[sb].head).length, helpers=helpers, tw=tw,
                                      pushes=self._edit_push(ctx, ebs, helpers)))

    def _pose_limb_stretch(self, ctx):
        A = ctx.arm
        P = A.pose.bones
        gs_src = next((b for b, k, _d, _f in (getattr(ctx, "root_made", []) or []) if k == "root_Root"), None)
        gsv = ("gs", f'pose.bones["{gs_src}"]["Global_Scale"]') if gs_src and "Global_Scale" in P[gs_src] else None
        n_jnt = 0
        for d in self.lstretch:
            prt = d["prt"]
            vs = [("c", {"diff": (d["sb"], d["nb"])})] + ([gsv] if gsv else [])
            den = f"{d['rest']:.9f}" + (" * gs" if gsv else "")
            ctx.add_prop(prt, "_riso_r", 1.0)
            ctx.add_driver(prt, '["_riso_r"]', -1, f"c / ({den})", vs)
            rv = [("r", f'pose.bones["{prt}"]["_riso_r"]')] + ([gsv] if gsv else [])
            g = " * gs" if gsv else ""
            ctx.add_driver(prt, "scale", 1, f"r{g}", rv)
            for ax in (0, 2):
                ctx.add_driver(prt, "scale", ax, "gs" if gsv else "1", rv if gsv else [rv[0]])
            if d["twr"]:
                cr = ctx.add_constraint(prt, 'COPY_ROTATION', "RISO_TwistRot")
                cr.target, cr.subtarget = A, d["twr"]
            for j, h, w in d["helpers"]:
                for k in range(3):
                    ctx.add_driver(h, "scale", k, f"sqrt(1 + {w[k]:.9f} * (r * r - 1))", [rv[0]])
                cs = ctx.add_constraint(j, 'COPY_SCALE', "RISO_LimbStretch")
                cs.target, cs.subtarget = A, h
                cs.target_space = cs.owner_space = 'LOCAL'
                cs.use_offset = True
                cs.use_add = False
                n_jnt += 1
            self._pose_push(ctx, d.get("pushes") or [])
            ctx.log(tr("Addbone 스트레치: {p0} ← {p1}({p2} 마디, 축 {p3}), 뼈 {p4}개 스케일 할당", p0=d["comp"], p1=d["sb"],
                       p2=tr("위") if d["which"] == "upper" else tr("아래"), p3="Y", p4=len(d["helpers"]))
                    + (tr(", 회전은 {p0}(트위스트 비틀림)", p0=d["tw"]) if d["tw"] else ""))
        if self.lstretch:
            ctx.log(tr("빌드: Addbone 팔·다리 스트레치 할당 — 체인 {p0}개, 뼈 {p1}개", p0=len(self.lstretch), p1=n_jnt))

    # ── 스트레치 애드본 체인 잇기 ─────────────────────────────────────
    def _edit_push(self, ctx, ebs, helpers):
        """스트레치로 늘어난 마디 끝에 다음 마디가 붙어 있게 — Maya판은 첫 offset이 prtLocal 스케일을 물려받아 FK 컨트롤이
        커지고, 다음 offset이 그 컨트롤을 parentConstraint(mo)로 따라가 위치가 밀린다. Blender판: 마디 컨트롤 밑에 같은
        레스트의 밀기 본(스트레치 배율 = 뼈와 같은 helper 스케일, Copy Scale)을 두고 다음 마디 space를 그 밑으로
        (space는 스케일 상속을 끊으므로 위치만 밀림). helpers: [(뼈, helper, ...)]"""
        out = []
        for (j, h, *_r), (j2, _h2, *_r2) in zip(helpers, helpers[1:]):
            c1, c2 = ctx.def_ctrl.get(j), ctx.def_ctrl.get(j2)
            sp = naming.mch(f"{c2}_space") if c2 else None
            if not c1 or c1 not in ebs or not sp or sp not in ebs:
                continue
            pu = naming.mch(f"{j}_stretchPush")
            ctx.copy_rest(pu, c1, c1, "MCH")
            ebs[sp].parent = ebs[pu]
            out.append((pu, h))
        return out

    def _pose_push(self, ctx, pushes):
        A = ctx.arm
        for pu, h in pushes:
            cs = ctx.add_constraint(pu, 'COPY_SCALE', "RISO_StretchPush")
            cs.target, cs.subtarget = A, h
            cs.target_space = cs.owner_space = 'LOCAL'
            cs.use_offset = True
            cs.use_add = False

    # ── 스파인 계열(spine·neck·head·pelvis)에 붙은 애드본 ─────────────────────
    def _edit_spine_stretch(self, ctx, ebs):
        """Maya판 _addbone_follow_target · _build_addbone_spine_stretch.
          추종: 첫 FK space가 부모 FK 컨트롤이 아니라 실제 부모 뼈(조준·IKFK 섞기 결과)를 따라간다 — 스파인 IK에서도
            몸통을 따라가고, space가 스케일 상속을 끊어 부모 뼈가 늘어난 만큼 위치만 밀린다(Maya prtLocal과 같음).
            애드본 IK 쪽(IK space·체인 뿌리·커브 시작점)은 원래 실제 부모 뼈를 따라간다.
          스트레치: 축 i마다 √(Σₖ wᵢₖ·sₖ²), wᵢₖ = (애드본 뼈 축 i · 부모 뼈 축 k)², s = 부모 뼈 자기 스케일
            (Global Scale 제외) — 한 축만 늘이면 팔·다리 식 √(1 + w(r²−1))과 같다. 원래 크기(컨트롤)에 곱한다."""
        fam = set()
        for c in ctx.comps:
            if c["type"] in ("spine", "head"):
                fam.update(j for j in c["joints"] if j in ebs)
            elif c["type"] == "root" and c.get("notes") == "pelvis":
                fam.update(j for j in c["joints"][:1] if j in ebs)
        self.sstretch = []
        if not fam:
            return
        src_of = {}
        for c in ctx.comps:
            if c["type"] != "extra" or not c.get("enabled", True) or not c["joints"]:
                continue
            j0 = c["joints"][0]
            p = ebs[j0].parent if j0 in ebs else None
            if p is None or p.name not in fam:
                continue
            cn = ctx.def_ctrl.get(j0)
            sp = naming.mch(f"{cn}_space") if cn else None
            if sp and sp in ebs:
                ebs[sp].parent = ebs[p.name]
            ctx.log(tr("Addbone 추종: {p0} 대신 원본 {p1}을 따라감(스파인 계열)",
                       p0=ctx.def_ctrl.get(p.name) or p.name, p1=p.name))
            if p.name not in src_of:                       # 부모 뼈 스케일 읽기용(부모 없는 본 — 섞기·조준 결과 그대로)
                sn = naming.mch(f"{p.name}_ScaleSrc")
                ctx.copy_rest(sn, p.name, None, "MCH")
                src_of[p.name] = sn
            U = ebs[p.name].matrix.to_3x3()
            u = [U.col[k].normalized() for k in range(3)]
            helpers = []
            for j in c["joints"]:
                if j not in ebs:
                    continue
                h = naming.mch(f"{j}_spineStretch")
                ctx.copy_rest(h, j, None, "MCH")
                M = ebs[j].matrix.to_3x3()
                a = [M.col[i].normalized() for i in range(3)]
                w = [[a[i].dot(u[k]) ** 2 for k in range(3)] for i in range(3)]
                helpers.append((j, h, w))
            self.sstretch.append(dict(comp=c["name"], parent=p.name, src=src_of[p.name], helpers=helpers,
                                      pushes=self._edit_push(ctx, ebs, helpers)))

    def _pose_spine_stretch(self, ctx):
        A = ctx.arm
        P = A.pose.bones
        # 부모 뼈 자기 스케일 = 원본의 월드 스케일 ÷ 루트 컨트롤 월드 스케일(Global Scale × 아마추어 오브젝트 스케일 —
        # 루트는 스케일 잠금). 드라이버의 Transform Space는 컨스트레인트 결과를 읽지 못해 월드 공간으로 읽는다
        top = ctx.top_ctrl if ctx.top_ctrl in P else None
        done, n_jnt = set(), 0
        for d in getattr(self, "sstretch", []):
            src = d["src"]
            if src not in done:
                done.add(src)
                ct = ctx.add_constraint(src, 'COPY_TRANSFORMS', "RISO_ScaleSrc")
                ct.target, ct.subtarget = A, d["parent"]
            vs = [(ax.lower(), {"bone": src, "type": f"SCALE_{ax}", "space": "WORLD_SPACE"}) for ax in "XYZ"]
            if top:
                vs.append(("g", {"bone": top, "type": "SCALE_X", "space": "WORLD_SPACE"}))
            sq = ["(x / g) * (x / g)", "(y / g) * (y / g)", "(z / g) * (z / g)"] if top else \
                ["x * x", "y * y", "z * z"]
            for j, h, w in d["helpers"]:
                for i in range(3):
                    terms = " + ".join(f"{w[i][k]:.9f} * {sq[k]}" for k in range(3))
                    ctx.add_driver(h, "scale", i, f"sqrt({terms})", vs)
                cs = ctx.add_constraint(j, 'COPY_SCALE', "RISO_SpineStretch")
                cs.target, cs.subtarget = A, h
                cs.target_space = cs.owner_space = 'LOCAL'
                cs.use_offset = True
                cs.use_add = False
                n_jnt += 1
            self._pose_push(ctx, d.get("pushes") or [])
            ctx.log(tr("Addbone 스파인 스트레치: {p0} ← {p1}(원본 {p2}), 뼈 {p3}개 스케일 할당",
                       p0=d["comp"], p1=d["parent"], p2=src, p3=len(d["helpers"])))
        if getattr(self, "sstretch", None):
            ctx.log(tr("빌드: Addbone 스파인 계열 스트레치 할당 — 체인 {p0}개, 뼈 {p1}개",
                       p0=len(self.sstretch), p1=n_jnt))

    def finalize(self, ctx):
        """애드본 IK 레스트 오차 흡수 — Spline IK가 커브에 체인을 맞출 때 생기는 미세한 차(0.002~0.005cm)를,
        레스트에서 풀린 IK 마디 자세를 Child Of 역행렬로 잡아 없앤다(팔·다리 IK finalize와 같은 원리)."""
        if not getattr(self, "iks", None):
            return
        A = ctx.arm
        P = A.pose.bones
        A.update_tag()
        bpy_ctx = __import__("bpy").context
        bpy_ctx.view_layer.update()
        for r in self.iks:
            for m, d in zip(r["mch"], r["drv"]):
                P[d].constraints["RISO_IKOffset"].inverse_matrix = (A.matrix_world @ P[m].matrix).inverted()
        A.update_tag()
        bpy_ctx.view_layer.update()

    def _fk_sdk(self, ctx):
        """Maya판 _build_addbone_fk_set_attrs — SDK.rotate{축} = FK_R{축} × intensity × weight_{칸}."""
        A = ctx.arm
        from ...normalizer import fk_axmap
        axmap, rmode = fk_axmap(ctx.skel)            # 굽힘 축 실험 옵션(③)에 맞춘 대응표(기본 +X = FK_AXMAP)
        n_sets, n_sdk, done = 0, 0, set()
        for ctrl, sk, pairs, cname in self.sdk:
            ctx.log(tr("  가중치 배분 {p0}: ", p0=cname) + " ".join("rmt"[b] for _s, b in pairs))
            cp = f'pose.bones["{ctrl}"]'
            for sdk, bk in pairs:
                nm = ("root", "mid", "tip")[bk]
                A.pose.bones[sdk].rotation_mode = rmode
                for ax in "xyz":
                    k, sg = axmap[ax]
                    ctx.add_driver(sdk, "rotation_euler", k, f"r * i * w * {sg * 0.017453292519943295:.15f}",
                                   [("r", f'{cp}["{sk}_FK_R{ax}"]'), ("i", f'{cp}["{sk}_FK_R{ax}_intensity"]'),
                                    ("w", f'{cp}["{sk}_weight_{nm}"]')])
            n_sdk += len(pairs)
            if (ctrl, sk) not in done:
                done.add((ctrl, sk))
                n_sets += 1
                ch = [x for x in self.sdk if x[0] == ctrl and x[1] == sk]
                ctx.log(tr("Addbone FK 속성: {p0} ← {p1}_FK_Rx·Ry·Rz (체인 {p2}개, 뼈 {p3}개)", p0=ctrl, p1=sk,
                           p2=len(ch), p3=sum(len(x[2]) for x in ch)))
        if n_sets:
            ctx.log(tr("빌드: Addbone FK 일괄 회전 — 속성 묶음 {p0}개, FK_SDK_01 {p1}개", p0=n_sets, p1=n_sdk))

    def _subkey_attrs(self, ctx, ctrl, comps):
        lay = self.lay
        A = ctx.arm
        order, by = [], {}
        for c in comps:
            sk = lay["subkey_of"].get(ab.member_key(c), c.comp_name)
            if sk not in by:
                order.append(sk)
                by[sk] = []
            by[sk].append(c)
        for sk in order:
            cs = by[sk]
            ik_cs = [c for c in cs if ab.ik_on(lay, c, ctx.skel)]
            chains = [c for c in cs if len(lay["eff"][c.name]) >= 2]
            if not ik_cs and not chains:
                continue
            ctx.add_separator(ctrl, f"{sk}_Set")
            if ik_cs:
                ctx.add_prop(ctrl, f"{sk}_IKFK", 0.0, min=0.0, max=1.0)
                for v in ("FK_visibility", "IK_visibility"):
                    ctx.add_prop(ctrl, f"{sk}_{v}", 0, min=0, max=2, description="0 Auto · 1 On · 2 Off")
                    ctx.set_enum_labels(ctrl, f"{sk}_{v}", ("Auto", "On", "Off"))
                ctx.add_prop(ctrl, f"{sk}_SS_Intensity", 0.0, min=0.0, max=1.0)
                ctx.add_prop(ctrl, f"{sk}_IK_Stretch_AND_Squash", 0, min=0, max=2,
                             description="0 Both · 1 Stretch · 2 Squash")
                ctx.set_enum_labels(ctrl, f"{sk}_IK_Stretch_AND_Squash", ("Both", "Stretch", "Squash"))
            if chains:
                need_mid = any(ab.chain_level_count(lay["eff"][c.name]) >= 3 for c in chains)
                for ax in "xyz":
                    ctx.add_prop(ctrl, f"{sk}_FK_R{ax}", 0.0, min=-180.0, max=180.0)
                for ax in "xyz":
                    ctx.add_prop(ctrl, f"{sk}_FK_R{ax}_intensity", 1.0, min=0.1, max=3.0)
                for nm, dv in (("root", 0.1), ("mid", 0.3), ("tip", 0.7)):
                    if nm == "mid" and not need_mid:
                        continue
                    ctx.add_prop(ctrl, f"{sk}_weight_{nm}", dv, min=0.0, max=1.0)

    def _set_parent(self, ctx):
        """Set_parent_CTRL — 가로선 위젯, Follow(Root·COG·Head), 스케일 잠금."""
        import bpy
        A = ctx.arm
        P = A.pose.bones
        line, xmin, xmax = self.line
        # 선 위젯(본 로컬 X = 월드 X)
        from .. import shapes as shp
        name = shp.WIDGET_PREFIX + "custom_Set_parent_CTRL"
        old = bpy.data.objects.get(name)
        if old is not None:
            me_old = old.data
            bpy.data.objects.remove(old)
            if me_old is not None and me_old.users == 0:
                bpy.data.meshes.remove(me_old)
        me = bpy.data.meshes.new(name)
        me.from_pydata([(xmin - line.x, 0.0, 0.0), (xmax - line.x, 0.0, 0.0)], [(0, 1)], [])
        ob = bpy.data.objects.new(name, me)
        shp.widget_collection(ctx.scene).objects.link(ob)
        pb = P["Set_parent_CTRL"]
        pb.custom_shape = ob
        pb.use_custom_shape_bone_size = False
        pb.custom_shape_scale_xyz = (1.0, 1.0, 1.0)
        pb.bone.show_wire = True
        from ..colors import apply_bone_color
        apply_bone_color(pb, ctx.color_of("master_set"))
        ctx.lock("Set_parent_CTRL", scale=True, governed=False)
        # Follow — Root(sub 있으면 sub) · COG(있을 때, sub 우선) · Head
        n = getattr(ctx, "root_names", {}) or {}
        made = {k: b for b, k, _d, _f in (getattr(ctx, "root_made", []) or [])}
        root_t = made.get("root_Root_sub") or made.get("root_Root")
        cog_t = next((made[k] for k in made if k.startswith("root_COG") and k.endswith("_sub")), None) or \
            next((made[k] for k in made if k == "root_COG"), None)
        if cog_t is None:                                   # 빌린 COG(Pelvis 섹션)
            cog_t = next((b for b, k, _d, _f in (getattr(ctx, "root_made", []) or [])
                          if "cog" in k.lower() and k.endswith("_sub")), None) or \
                next((b for b, k, _d, _f in (getattr(ctx, "root_made", []) or []) if "cog" in k.lower()), None)
        hc = next((c for c in ctx.comps if c["type"] == "head" and c["joints"]), None)
        head_t = None
        if hc is not None:
            hb = next((j for j in hc["joints"] if j.lower().startswith("head") and "end" not in j.lower()), None)
            head_t = getattr(self, "head_follow", None) or (ctx.def_ctrl.get(hb) if hb else None)
        master = ctx.opts.get("hierarchy_naming") == "MASTER"
        root_lab = n.get("root", "Root") if master else "Root"
        cog_lab = n.get("cog", "COG") if master else "COG"
        rows = [(root_lab, root_t)] + ([(cog_lab, cog_t)] if cog_t else []) + [("Head", head_t)]
        rows = [(lab, t) for lab, t in rows if t and t in P]
        ctx.add_prop("Set_parent_CTRL", "Follow", 0, min=0, max=max(len(rows) - 1, 0),
                     description=" · ".join(f"{i} {lab}" for i, (lab, _t) in enumerate(rows)))
        ctx.set_enum_labels("Set_parent_CTRL", "Follow", [lab for lab, _t in rows])
        fol = naming.mch("Set_parent_CTRL_follow")
        if len(rows) >= 2:
            ac = ctx.add_constraint(fol, 'ARMATURE', "RISO_Follow")
            fv = ("f", 'pose.bones["Set_parent_CTRL"]["Follow"]')
            for i, (lab, tgt) in enumerate(rows):
                t = ac.targets.new()
                t.target, t.subtarget = A, tgt
                ctx.add_driver(fol, f'constraints["RISO_Follow"].targets[{i}].weight', -1, f"f == {i}", [fv])
            ctx.log(tr("빌드: Set_parent_CTRL Follow 배선 ({p0}개 타겟)", p0=len(rows)))
        else:
            ctx.log(tr("Set_parent_CTRL Follow: 타겟이 2개 미만이라 건너뜀"))
        ctx.log(tr("빌드: Set_parent_CTRL ({p0}개 Set_CTRL 연결)", p0=len(self.sets)))
        ctx.log(tr("빌드: Set_parent_CTRL parentConstraint ({p0}개 타겟)", p0=len(self.sets)))

    # ── Master_Set_CTRL 속성 · 부위 표시 배선 ─────────────────
    def _master_attrs(self, ctx):
        A = ctx.arm
        P = A.pose.bones
        lay = self.lay
        ctrl = "Master_Set_CTRL"
        comps = ctx.comps
        kind = getattr(ctx, "_kind", {})
        ctrls = {n for n, k in kind.items() if k == "CTRL"} - {ctrl, "Set_parent_CTRL"} \
            - {c for c, _k, _s, _x in self.sets}
        n = getattr(ctx, "root_names", {}) or {}
        made = {k: b for b, k, _d, _f in (getattr(ctx, "root_made", []) or [])}
        master = ctx.opts.get("hierarchy_naming") == "MASTER"
        if master:
            ra, rsa, ca, csa = n.get("root", "Master"), n.get("root", "Master") + "_Sub", \
                n.get("cog", "root"), n.get("cog", "root") + "_sub"
        else:
            ra, rsa, ca, csa = "Root", "Root_Sub", "COG", "COG_Sub"
        groups = []                                         # (속성 이름, 컨트롤들)
        root_b = made.get("root_Root")
        rsub_b = made.get("root_Root_sub")
        cog_b = made.get("root_COG") or next((b for b, k, _d, _f in (getattr(ctx, "root_made", []) or [])
                                              if "cog" in k.lower() and not k.endswith("_sub")), None)
        csub_b = made.get("root_COG_sub") or next((b for b, k, _d, _f in (getattr(ctx, "root_made", []) or [])
                                                   if "cog" in k.lower() and k.endswith("_sub")), None)
        pel_b = made.get("root_Pelvis")
        for lab, b in ((ra, root_b), (rsa, rsub_b), (ca, cog_b), (csa, csub_b), ("Pelvis", pel_b)):
            if b and b in P:
                groups.append((lab, [b]))
        dc = ctx.def_ctrl
        of_comp = lambda c: [dc[j] for j in c["joints"] + list(c.get("sub_joints") or []) if j in dc]
        sp = [c for c in comps if c["type"] == "spine"]
        if sp:
            groups.append(("Spine", sorted({x for c in sp for x in of_comp(c)}
                                           | {x for x in ctrls if x.startswith("spine_")})))
        hc = next((c for c in comps if c["type"] == "head" and c["joints"]), None)
        if hc is not None:
            body = [j for j in hc["joints"] if "eye" not in j.lower() and "end" not in j.lower()]
            hb = next((j for j in body if j.lower().startswith("head")), body[-1] if body else None)
            necks = [dc[j] for j in body if j != hb and j in dc]
            if necks:
                groups.append(("Neck", necks))
            if hb in dc:
                groups.append(("Head", [dc[hb]]))
        eyes = sorted(x for x in ctrls if x.startswith("Eye"))
        if eyes:
            groups.append(("Eye", eyes))
        twist_bones = {j for c in comps if c["type"] == "twist" for j in c["joints"]}
        for side in ("L", "R"):
            lr = side.lower()
            for limb in ("arm", "leg"):
                lc = next((c for c in comps if c["type"] == "limb" and c["name"] == limb and c["side"] == side), None)
                if lc is None:
                    continue
                parts = [lc]
                if limb == "arm":
                    parts += [c for c in comps if c["side"] == side and
                              (c["type"] == "finger" or (c["type"] == "limb" and c["name"] == "clavicle"))]
                else:
                    parts += [c for c in comps if c["side"] == side and c["type"] == "toe"]
                bs = {x for c in parts for x in of_comp(c)}
                shorts = [j for j in lc["joints"] if j not in twist_bones]
                pre = "hand" if limb == "arm" else "foot"
                for x in ctrls:
                    # 손가락 Anim(hand_{lr}_Finger_CTRL)도 팔 그룹에 — 팔을 숨기면 같이 숨김(소리 결정, Maya판은 그룹 밖이었음).
                    # 이 컨트롤의 기존 숨김(hand Set의 Finger_Anim)과는 _add_hide가 OR로 합친다 — 둘 중 하나라도 끄면 숨김
                    if any(x.startswith(j + "_") for j in shorts) or x.startswith(f"{pre}_PV_{lr}_"):
                        bs.add(x)
                groups.append((f"{side}_{limb}", sorted(bs)))
        tw = sorted({dc[j] for j in twist_bones if j in dc})
        if tw:
            groups.append(("Twist", tw))
        has_solo = False
        ik_of = {r["comp"].name: r["ik"] for r in getattr(self, "iks", [])}     # 애드본 IK 컨트롤도 그 그룹에
        for gk, cs in lay["groups"].items():
            bs = sorted({dc[j.name] for c in cs for j in c.joints if j.name in dc}
                        | {ik_of[c.name] for c in cs if c.name in ik_of})
            if lay["is_group"](gk):
                groups.append((f"addbone_{gk}", bs))
            else:
                has_solo = True
        if has_solo:
            groups.append(("addbone", sorted({dc[j.name] for c in lay["standalone"] for j in c.joints
                                              if j.name in dc} | {ik_of[c.name] for c in lay["standalone"]
                                                                  if c.name in ik_of})))
        # 프랍(무기 자리 · 무기) — 켜진 프랍 컨트롤 전부를 한 속성으로(애드본 뒤)
        prop_bs = sorted({x for c in comps if c["type"] == "prop" and c.get("enabled", True)
                          for x in of_comp(c)})
        if prop_bs:
            groups.append(("Prop", prop_bs))
        ctx.add_separator(ctrl, "CTRL_vis_OnOff")
        for lab, bs in groups:
            ctx.add_prop(ctrl, lab, 1, min=0, max=1)
        # 롤 웨이트(R2) — 팔·다리 트위스트·아래 마디 롤 비율(드라이버가 읽음, 빌드 뒤에도 조절)
        rolls = getattr(ctx, "roll_props", [])
        if rolls:
            ctx.add_separator(ctrl, "Twist_Roll")
            for name, dv in rolls:
                ctx.add_prop(ctrl, name, dv, min=0.0, max=1.0)
            ctx.log(tr("빌드: Master_Set_CTRL 롤 웨이트 속성 {p0}개", p0=len(rolls)))
        ctx.log(tr("빌드: Master_Set_CTRL attr 설계"))
        for lab, bs in groups:
            for b in bs:
                self._add_hide(ctx, b, f'pose.bones["{ctrl}"]["{lab}"]')
        ctx.log(tr("빌드: Master_Set_CTRL attr 배선"))

    @staticmethod
    def _add_hide(ctx, bone, path):
        """기존 hide 드라이버가 있으면 'Master_Set 속성이 0'을 OR로 붙이고, 없으면 새로 만든다."""
        A = ctx.arm
        dp = f'pose.bones["{bone}"].hide'
        fc = A.animation_data.drivers.find(dp) if A.animation_data else None
        if fc is None:
            ctx.add_driver(bone, "hide", -1, "ms < 0.5", [("ms", path)])
            return
        d = fc.driver
        if any(v.name == "ms" for v in d.variables):
            return
        v = d.variables.new()
        v.name, v.type = "ms", 'SINGLE_PROP'
        v.targets[0].id = A
        v.targets[0].data_path = path
        d.expression = f"({d.expression}) or ms < 0.5"
