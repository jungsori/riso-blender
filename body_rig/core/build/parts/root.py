# -*- coding: utf-8 -*-
"""
core/build/parts/root.py — 계층 컨트롤 (Maya판 builder/root_set.py _build_root·_build_pelvis_borrowed_cog).

계층(앞 컨트롤의 마지막 본 아래로 이어짐 — Maya판 _prev_chain_driver):
    [MCH-global_scale] → root(+root_sub) → COG(+COG_sub, 뼈가 없으면 Pelvis 위치에 빌려옴) → Pelvis

이름 (Maya판 _resolve_tier_name·_TIER_NAME_MAP):
    구조 방식  — 원래 뼈 이름 승계(root → root_CTRL, COG → COG_CTRL, pelvis → pelvis_CTRL),
                 빌린 COG는 COG_CTRL
    Master-root — Root 컴포넌트가 Master_CTRL, COG(실제·빌린)가 root_CTRL, Pelvis는 뼈 이름 승계
    root가 아마추어 오브젝트(가상 null)면 Maya판 플러그인 null 이름 "root"를 쓴다.

DEF는 각 단계의 마지막 본(sub가 있으면 sub — Maya판도 sub로 다시 건다)을 따라간다.
크기 = 2 × _CTRL_SCALE_X × 캐릭터 길이 (Maya판은 size=2.0으로 만든 뒤 스케일).
"""
import math

from mathutils import Matrix, Vector

from .. import naming
from ..colors import default_color
from ..engine import tr

# Maya판 CtrlBuilder._CTRL_SCALE_X (컨트롤 크기 = 2 × 계수 × 캐릭터 길이)
CTRL_SCALE_X = {
    "root": 0.239510, "cog": 0.089816, "cog_diamond": 0.119755,
    "pelvis_x": 0.059878, "pelvis_y": 0.023951, "pelvis_z": 0.047902,
    "spine": 0.089816, "head_main": 0.089816, "head_neck": 0.059878,
    "sub_ctrl_offset": 0.017963,
}
MAYA_SIZE = 2.0                 # ControlCurveFactory.create(size=2.0)
GLOBAL_SCALE_BONE = naming.mch("global_scale")
FLAT = math.radians(90)         # 법선 Y 셰이프를 바닥에 눕히는 회전


def char_length(ctx) -> float:
    """Maya판 _compute_char_length — root(없으면 원점)에서 head까지 거리."""
    bones = ctx.arm.data.bones
    head = next((c["joints"][-1] for c in ctx.comps if c["type"] == "head" and c["joints"]), None)
    root = next((c["joints"][0] for c in ctx.comps
                 if c["type"] == "root" and not c["notes"] and c["joints"]
                 and c["joints"][0] in bones), None)
    hp = bones[head].head_local if head and head in bones else None     # 머리를 못 찾은 분석이어도 멈추지 않게
    rp = bones[root].head_local if root else Vector((0.0, 0.0, 0.0))
    if hp is None:
        return ctx.char_height
    return max((hp - rp).length, 1e-3)


def char_length_or_none(ctx):
    """로그용 — head가 없으면 None(Maya판 '캐릭터 길이 계산 실패' 안내)."""
    bones = ctx.arm.data.bones
    head = next((c["joints"][-1] for c in ctx.comps if c["type"] == "head" and c["joints"]), None)
    return char_length(ctx) if head in bones else None


def _is_world_flat(eb) -> bool:
    """레스트가 원점·월드 축과 같은지(바닥에 눕힌 root)."""
    m = eb.matrix
    return all(abs(m[i][j] - (1.0 if i == j else 0.0)) < 1e-5 for i in range(3) for j in range(4))


class RootSetPart:
    def __init__(self):
        self.made = []          # (본, 셰이프 키, 기본 셰이프, 바닥에 눕힌 본인지)

    # ── 이름 ─────────────────────────────────────────────
    def _names(self, ctx, root_c, cog_c, pelvis_c):
        o = ctx.opts
        master = o.get("hierarchy_naming") == "MASTER"
        bones = ctx.arm.data.bones

        def short(c, fallback):
            j = c["joints"][0] if c and c["joints"] else None
            return j.split(":")[-1] if j and j in bones else fallback
        n = {}
        n["root"] = "Master" if master else short(root_c, "root")
        if cog_c:
            n["cog"] = "root" if master else short(cog_c, "COG")
        elif o.get("pelvis_cog", True) and pelvis_c:
            n["cog"] = "root" if master else "COG"                # 빌린 COG(Maya판 tier2, Pelvis면 COG로)
        n["pelvis"] = short(pelvis_c, "pelvis") if pelvis_c else None
        return n

    # ── Edit 단계 ────────────────────────────────────────
    def edit(self, ctx):
        o = ctx.opts
        ebs = ctx.arm.data.edit_bones
        comps = ctx.comps
        root_c = next((c for c in comps if c["type"] == "root" and not c["notes"]), None)
        cog_c = next((c for c in comps if c["type"] == "root" and c["notes"] == "COG"), None)
        pelvis_c = next((c for c in comps if c["type"] == "root" and c["notes"] == "pelvis"), None)
        self.L = L = char_length(ctx)
        X = CTRL_SCALE_X
        n = self._names(ctx, root_c, cog_c, pelvis_c)
        ctx.root_names = n                     # Master_Set_CTRL 표시 배선·Set_parent Follow가 씀
        ctx.root_made = self.made
        self.follows = []                     # (DEF, 따라갈 본)
        self.top_driver = None

        def def_of(c):
            j = c["joints"][0] if c and c["joints"] else None
            return j if j and j in ebs else None

        # 글로벌 스케일 본(숨김) — Global_Scale 속성이 드라이버로 이 본의 스케일을 움직인다
        parent = None
        if o.get("global_scale_on", True):
            ctx.new_bone(GLOBAL_SCALE_BONE, (0, 0, 0), (0, 0.1 * L, 0), 0.0, kind="MCH")
            parent = GLOBAL_SCALE_BONE

        # root (+sub) — 바닥에 눕힌 월드 축. 원래 root 뼈가 있으면 그 위치
        root_def = def_of(root_c)
        r_main = MAYA_SIZE * X["root"] * L
        head = ebs[root_def].head.copy() if root_def else Vector((0, 0, 0))
        root_ctrl = naming.ctrl(n["root"])
        ctx.new_bone(root_ctrl, head, head + Vector((0, r_main, 0)), 0.0, parent, "CTRL")
        self.made.append((root_ctrl, "root_Root", "square", True))
        self.top_ctrl = root_ctrl
        ctx.top_ctrl = root_ctrl
        chain = root_ctrl
        # 로그 — Maya판 _build_root 순서: (글로벌 스케일 끔) → sub → 본체
        if not o.get("global_scale_on", True):
            ctx.log(tr("Root Global_Scale: 글로벌 스케일 끔 — 루트 쪽 연결 건너뜀"))
        if o.get("root_sub", True):
            r_sub = max(r_main - MAYA_SIZE * X["sub_ctrl_offset"] * L, 0.5 * r_main)
            sub = naming.ctrl(n["root"] + "_sub")
            ctx.new_bone(sub, head, head + Vector((0, r_sub, 0)), 0.0, chain, "CTRL")
            self.made.append((sub, "root_Root_sub", "square", True))
            chain = sub
            ctx.prepare_custom(sub, ctx.key_for("root_Root", "root_Root_sub"), "B")
            ctx.log(tr("빌드: {p0}_sub_CTRL (Sub Ctrl)", p0=n["root"]))
        ctx.prepare_custom(root_ctrl, "root_Root", "B")
        ctx.log(tr("빌드: {p0}_CTRL", p0=n["root"]))
        if root_def:
            self.follows.append((root_def, ctx.def_driver(root_def, chain)))
        self.top_driver = chain
        ctx.top_driver = chain

        # COG (+sub) — 실제 COG 뼈, 없으면 Pelvis 뼈 방향·위치로 빌려옴
        cog_def = def_of(cog_c)
        pelvis_def = def_of(pelvis_c)
        src = cog_def or (pelvis_def if n.get("cog") else None)
        if src and n.get("cog"):
            cog_ctrl = naming.ctrl(n["cog"])
            # 이번 빌드에서 COG 셰이프 키: 실제 COG는 root_COG, 빌린 COG는 Pelvis 섹션의 root_Pelvis_cog
            key = "root_COG" if cog_def else "root_Pelvis_cog"
            shape = ctx.shape_of(key, "diamond")
            r = MAYA_SIZE * (X["cog_diamond"] if (shape == "diamond" or not cog_def) else X["cog"]) * L
            ctx.copy_rest(cog_ctrl, src, chain, "CTRL", length=r)
            self.made.append((cog_ctrl, key, "diamond", False))
            chain = cog_ctrl
            if not cog_def:
                ctx.prepare_custom(cog_ctrl, key, "B")
                ctx.log(tr("빌드: {p0}_CTRL (root-pelvis 계층에 빌려온 COG)", p0=n["cog"]))
            want_sub = o.get("cog_sub", True) if cog_def else o.get("pelvis_cog_sub", True)
            if want_sub:
                sub = naming.ctrl(n["cog"] + "_sub")
                ctx.copy_rest(sub, src, chain, "CTRL",
                              length=max(r - MAYA_SIZE * X["sub_ctrl_offset"] * L, 0.5 * r))
                self.made.append((sub, key + "_sub", "diamond", False))
                chain = sub
                ctx.prepare_custom(sub, ctx.key_for(key, key + "_sub"), "B")
                ctx.log(tr("빌드: {p0}_sub_CTRL (Sub Ctrl)", p0=n["cog"]) if cog_def else
                        tr("빌드: {p0}_sub_CTRL (root-pelvis 계층에 빌려온 COG Sub)", p0=n["cog"]))
            if cog_def:
                ctx.prepare_custom(cog_ctrl, key, "B")
                ctx.log(tr("빌드: {p0}_CTRL", p0=n["cog"]))
            if cog_def:
                self.follows.append((cog_def, ctx.def_driver(cog_def, chain)))
            ctx.spine_parent = chain                      # COG가 있으면 척추 FK는 COG 계층 끝을 따라감

        # Pelvis — 뼈 방향 배치(DEF와 같은 레스트) 또는 World Origin 정렬(눕힌 월드 축 + MCH)
        if pelvis_def:
            pel_ctrl = naming.ctrl(n["pelvis"])
            hy = MAYA_SIZE * X["pelvis_y"] * L
            p_shape = ctx.shape_name("root_Pelvis", "cube")
            from ..shape_data import SHAPE_PRESETS
            ctx.log(tr("Pelvis 분기 진단: shape='{p0}' ({p1}), 정렬={p2}", p0=p_shape,
                       p1=tr("사전등록") if p_shape in SHAPE_PRESETS.get("root_Pelvis", []) else tr("사용자지정"),
                       p2=tr("World Origin 정렬" if o.get("pelvis_align", "BONE") == "WORLD" else "뼈 방향 배치")))
            if o.get("pelvis_align", "BONE") == "WORLD":
                p = ebs[pelvis_def].head.copy()
                ctx.new_bone(pel_ctrl, p, p + Vector((0, hy, 0)), 0.0, chain, "CTRL")
                self.made.append((pel_ctrl, "root_Pelvis", "cube", True))
            else:
                ctx.copy_rest(pel_ctrl, pelvis_def, chain, "CTRL", length=hy)
                self.made.append((pel_ctrl, "root_Pelvis", "cube", False))
            self.pelvis_ctrl = pel_ctrl
            ctx.pelvis_ctrl = pel_ctrl
            ctx.scalable.add(pel_ctrl)          # Pelvis 스케일은 다리·척추로 상속되지 않음(Maya판 parentConstraint)
            ctx.prepare_custom(pel_ctrl, "root_Pelvis",
                               "WORLD" if o.get("pelvis_align", "BONE") == "WORLD" else "B")
            ctx.log(tr("빌드: {p0}_CTRL", p0=n["pelvis"]))
            self.follows.append((pelvis_def, ctx.def_driver(pelvis_def, pel_ctrl)))
            if ctx.spine_parent is None:
                ctx.spine_parent = pel_ctrl               # COG가 없으면 Pelvis가 그 역할(Maya판과 같음)
        else:
            self.pelvis_ctrl = None

        for d, drv in self.follows:
            ctx.def_ctrl[d] = drv
        # 따라갈 본이 없는 최상위 DEF(가상 root 리그의 pelvis 외 뼈 등)는 root 쪽을 따라가게
        driven = {d for d, _ in self.follows}
        # 대리 본은 만들 때 모두 use_deform=False라(engine) 디폼 여부로 거르면 늘 비었다 → 스킨 뼈대에 있는 본인지로
        skel_bones = ctx.skel.data.bones if ctx.skel is not None else ()
        self.loose = [b.name for b in ebs if b.parent is None and b.name in skel_bones
                      and not naming.is_rig_bone(b.name) and b.name != GLOBAL_SCALE_BONE
                      and b.name not in driven]

    # ── Pelvis 상자 (Maya판 _build_root 정육면체 분기를 그대로) ──
    def _pelvis_cube(self, ctx, bone, rot, color, flat):
        """Maya판 순서: ±2 정육면체 → 점을 아래로 sy/2 → (sx, sy, sz)로 늘임 → Y 90° 회전.
        sy가 센티미터 값이라(내리는 양이 sy²에 비례) 길이를 cm로 바꿔 똑같이 계산하고 m로 되돌린다.
          좌우 반폭 = 2·sz, 앞뒤 반폭 = 2·sx (Y 90° 회전으로 서로 바뀜)
          위 끝 = (2 − sy/2)·sy, 아래 끝 = (−2 − sy/2)·sy"""
        X = CTRL_SCALE_X
        L_cm = self.L * 100.0
        sx, sy, sz = X["pelvis_x"] * L_cm, X["pelvis_y"] * L_cm, X["pelvis_z"] * L_cm
        lateral, depth = 2.0 * sz / 100.0, 2.0 * sx / 100.0
        top, bottom = (2.0 - sy / 2.0) * sy / 100.0, (-2.0 - sy / 2.0) * sy / 100.0
        half_v, center = (top - bottom) / 2.0, (top + bottom) / 2.0
        # 위젯 정육면체(±1)의 (좌우, 위아래, 앞뒤). 본 길이와 상관없이 절대 크기로
        pb = ctx.arm.pose.bones[bone]
        pb.use_custom_shape_bone_size = False
        move = (0.0, 0.0, center) if flat else (0.0, center, 0.0)   # 눕힌 본은 위가 본 Z
        ctx.set_shape(bone, "cube", scale=(lateral, half_v, depth), rotation=rot, color=color,
                      translation=move)

    # ── Pose 단계 ────────────────────────────────────────
    def pose(self, ctx):
        o = ctx.opts
        X, L = CTRL_SCALE_X, self.L
        for bone, key, dflt, flat in self.made:
            fallback = "root_COG" if "_cog" in key else key.replace("_sub", "")
            # Maya판: Sub 컨트롤은 본체의 셰이프·색깔 선택을 같이 쓴다. 셰이프 개별 지정을 켜고 Sub 행에
            # 커브를 넣었을 때만 그 커브(Maya판 _is_per_rc → shapes[f"{key}_sub"])
            main = key[:-len("_sub")] if key.endswith("_sub") else key
            shape = ctx.shape_of(main, dflt)
            color = ctx.color_of(main) or default_color(fallback, "C")
            if key != main:
                key = ctx.key_for(main, key)
            rot = (FLAT, 0.0, 0.0) if flat else (0.0, 0.0, 0.0)
            # 사용자 지정이면 척추 계열 B(뼈 방향) — Pelvis가 World Origin 정렬이면 WORLD
            family = "WORLD" if key == "root_Pelvis" and o.get("pelvis_align", "BONE") == "WORLD" else "B"
            if key == "root_Pelvis" and shape == "cube" and ctx.custom_of(key) is None:
                self._pelvis_cube(ctx, bone, rot, color, flat)
            else:
                ctx.set_shape(bone, shape, rotation=rot, color=color, key=key, family=family)
            # 스케일 잠금 — 최상위는 Global_Scale로, 나머지는 Maya판 _lock_hide_scale_vis
            if key == "root_Pelvis":                   # Maya판 Spine 계열 잠금 소속
                ctx.lock(bone, scale=o.get("pelvis_scale_lock", True))
            else:                                       # Root·COG: _lock_hide_scale_vis(전체 스위치와 무관)
                ctx.lock(bone, scale=True, governed=False)

        # Global_Scale — 최상위 컨트롤의 속성이 MCH-global_scale 스케일을 움직임(Maya판 connectAttr)
        top = self.top_ctrl
        if o.get("global_scale_on", True):
            # 입력은 0.001~1000(Maya판과 같음), 드래그는 0.01~100 안에서 1픽셀 0.01 — 범위 폭으로 정한
            # 자동 step(500 = 1픽셀 5)은 너무 민감해 직접 지정
            ctx.add_prop(top, "Global_Scale", 1.0, min=0.001, max=1000.0, soft_min=0.01, soft_max=100.0,
                         step=1, precision=3, description=tr("리그 전체 크기"))
            for i in range(3):
                ctx.add_driver(GLOBAL_SCALE_BONE, "scale", i, "gs",
                               [("gs", f'pose.bones["{top}"]["Global_Scale"]')])
        else:
            # Maya판: 끄면 Global_Scale은 1로 잠김
            ctx.add_prop(top, "Global_Scale", 1.0, min=1.0, max=1.0,
                         description=tr("글로벌 스케일 끔 — 1로 고정"))

        for def_bone, drv in self.follows:
            ctx.follow(def_bone, drv)
        for def_bone in self.loose:
            ctx.child_of(def_bone, self.top_driver)
