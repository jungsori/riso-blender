# -*- coding: utf-8 -*-
"""
ops/analyze_ops.py — Skeleton Analyzer 탭의 오퍼레이터.

  ① RISO_OT_check_hierarchy : Object Mode → 트랜스폼 강제 정규화 → 계층 검사
  ② RISO_OT_analyze         : (Mixamo면 이름 변경) → 계층 재검사 → 컴포넌트 분석
  RISO_OT_select_component  : 컴포넌트의 본을 Pose Mode에서 선택(확인용)
  RISO_OT_clear_log         : 로그 비우기

오퍼레이터 하나가 Undo 한 단계다.
"""
import bpy
from bpy.props import StringProperty
from bpy_extras.io_utils import ExportHelper

from ..core.bone_reader import BlenderBoneReader
from ..core.skeleton_analyzer import SkeletonAnalyzer
from ..core import normalizer as nz
from ...common.i18n import tr
from .. import versioning

from ...common.log import LOG_MAX, log, logger as _logger  # noqa: E402,F401 — RISO Log는 공용


# ── 공통 ──
def _ensure_object_mode(context, arm):
    view_layer = context.view_layer
    if arm.name not in view_layer.objects:
        raise RuntimeError(tr("{p0}가 현재 뷰 레이어에 없습니다", p0=arm.name))
    if context.mode != 'OBJECT':
        # 활성 오브젝트가 없거나 숨겨져 있어도 전환(리그·스킨 아마추어를 후보로)
        from ..core.build import engine as _eng
        _eng.to_object_mode(view_layer.objects.active, _eng.rig_of(arm), arm)
    view_layer.objects.active = arm


def _auto_root(arm, current: str):
    """루트 본 자동 선택 → (본 이름, 로그 문구 또는 None).

    · 지정된 본이 있으면 그대로
    · 최상위 본이 하나면 그것
    · 여러 개면(언리얼 계열에서 root 본이 아마추어 오브젝트가 되어 pelvis·ik_* 가 나란히
      남은 경우 등) pelvis·COG 이름 패턴에 맞는 본이 정확히 하나일 때 그것
    """
    from ..core.skeleton_analyzer import _PELVIS_PAT, _COG_PAT, SkeletonAnalyzer
    bones = arm.data.bones
    if current and current in bones:
        return current, None
    tops = [b.name for b in bones if b.parent is None]
    if len(tops) == 1:
        return tops[0], None
    short = SkeletonAnalyzer._short_name
    body = [t for t in tops if _PELVIS_PAT.match(short(t)) or _COG_PAT.match(short(t))]
    if len(body) == 1:
        return body[0], tr("최상위 본이 여러 개라 {p0}을(를) 루트로 골랐습니다", p0=body[0])
    return "", None


def _store_hierarchy(dst, res, reader):
    def s(v):
        return v if v else ""
    dst.checked = True
    dst.root, dst.cog, dst.pelvis = (s(_real(reader, res.root)), s(_real(reader, res.cog)),
                                     s(_real(reader, res.pelvis)))
    dst.root_exists, dst.cog_exists, dst.pelvis_exists = res.root_exists, res.cog_exists, res.pelvis_exists
    dst.lineage_detected = res.lineage_detected
    dst.has_cog = "UNKNOWN" if res.has_cog is None else ("YES" if res.has_cog else "NO")
    dst.root_is_null = res.root_is_null
    dst.root_pelvis_same_node = res.root_pelvis_same_node
    dst.root_cog_same_node = res.root_cog_same_node
    dst.global_scale_target = s(_real(reader, res.global_scale_target))
    dst.global_scale_target_is_root = res.global_scale_target_is_root
    dst.global_scale_target_locked = res.global_scale_target_locked
    dst.global_scale_on = res.global_scale_on
    dst.is_mixamo = res.is_mixamo
    dst.mixamo_orient_done = res.mixamo_orient_done


def _make_reader(scene, arm):
    """분석기 읽기 도구. 3ds Max Biped면 RISO 이름으로 보이고 Bip001(접미 없는 뿌리)은 통과형으로 빠지는 창."""
    from ..core import biped
    reader = BlenderBoneReader(arm)
    names = [b.name for b in arm.data.bones]
    game = _game_module(scene, arm)
    if game is not None:                       # 게임 에셋 — 그 게임의 이름표로 보이는 창(몸은 Biped 규칙)
        if arm.get(biped.MARK_RENAMED):        # ③ 뒤 — 이미 RISO 이름이라 이름표를 다시 씌우지 않음
            reader.twist_tree = True           # 트위스트는 계속 가지째 모음
            if hasattr(game, "post_reader"):   # 얼굴 묶음이 파일마다 다른 게임(젠존제) — 게임이 직접 설정
                return game.post_reader(reader, arm)
            reader.no_ctrl_roots = getattr(game.AliasReader, "no_ctrl_roots", ())   # 얼굴 등 컨트롤 미지원 묶음도 계속
            reader.prop_names = set(arm.get(getattr(game, "MARK_MESH_PROPS", ""), []) or [])  # 메쉬 붙은 뼈 = 프랍
            return reader
        if hasattr(game, "make_reader"):       # 웨이트 · 메쉬 붙은 뼈까지 보는 게임(Honkai 3rd)
            return game.make_reader(reader, arm)
        return game.AliasReader(reader, names, biped.parents_of(arm))
    if scene.riso.platform == "BIPED" or arm.get(nz.MARK_PLATFORM) == biped.PLATFORM or biped.detect(names):
        return biped.AliasReader(reader, names, biped.parents_of(arm))
    return reader


def _game_module(scene, arm):
    """Platform이 Game Asset이면 그 게임 모듈(core/game_assets/…), 아니면 None."""
    from ..core import game_assets
    if scene.riso.platform != "GAME" and arm.get(nz.MARK_PLATFORM) != game_assets.PLATFORM:
        return None
    return game_assets.module_of(str(arm.get(game_assets.MARK_GAME, "")) or scene.riso.game_asset)


def _game_label(key):
    from ..core import game_assets
    return next((n for k, n, _m in game_assets.GAMES if k == (key or "").upper()), key or "")


def _real(reader, name):
    """읽기 창에 보이는 이름 → 실제 뼈 이름(Biped 창이 아니면 그대로)."""
    return reader.real(name) if (name and hasattr(reader, "real")) else name


def _run_check(scene, arm, root_bone):
    """계층 검사 실행(읽기 전용). Mixamo 마커가 있으면 is_mixamo를 유지한다."""
    reader = _make_reader(scene, arm)
    an = SkeletonAnalyzer(reader, log_fn=_logger(scene))
    res = an.check_hierarchy(root_bone, scene.riso.global_scale_on)
    if arm.get(nz.MARK_PLATFORM) == "mixamo":
        res.is_mixamo = True   # 이름 변경 뒤엔 "mixamorig:" 흔적이 사라지므로 마커로 판정
    # Blender판 "일반화 완료" = 고른 플랫폼의 오리엔트 규칙까지 끝난 상태
    res.mixamo_orient_done = nz.orient_done_for(arm, scene.riso.platform.lower())
    return an, res, reader


def ensure_ctrl_keys(st):
    """② 결과에 필요한 CTRL Build 키를 만든다. 이미 있는 키는 사용자가 고른 값을 유지
    (Maya판에서 재분석 때 get_state/set_state로 지키던 것을 구조로 해결)."""
    from ..core.build.keys import (component_keys, MASTER_KEY, ADDBONE_SET_KEY, twist_key,
                                   BORROWED_COG_KEYS, FINGER_KEY, TOE_KEY, FINGER_ORDER, TOE_ORDER,
                                   per_key, is_per_key, ordered)
    from ..core.build.colors import default_color
    from ..ui.ctrl_layout import twist_split

    def ensure(key, label, preset, shape, comp, side):
        it = st.ctrl_shapes.get(key)
        if it is None:
            it = st.ctrl_shapes.add()
            it.name, it.preset = key, preset
            try:
                it.shape = shape
            except TypeError:
                pass
            it.color = default_color(preset, side)
        it.label, it.comp = label, comp

    for stale in ("twist_fk_L", "twist_fk_R"):           # 예전(팔·다리 구분 전) 키 정리
        i = st.ctrl_shapes.find(stale)
        if i >= 0:
            st.ctrl_shapes.remove(i)
    # 애드본 — Maya판: Master_Set 섹션은 항상, Addbone_Set은 단독 체인이 있을 때만, 그룹마다 {그룹}_Set_CTRL 칸,
    # IK 가능한 체인마다 IK 셰이프 칸(IK를 켰을 때 보임)
    from ..core import addbone as ab
    arm = st.armature if getattr(st, "armature", None) is not None else None
    lay = ab.layout(st, arm)
    i = st.ctrl_shapes.find(ADDBONE_SET_KEY[0])
    if i >= 0 and not lay["standalone"]:
        st.ctrl_shapes.remove(i)
    ensure(*MASTER_KEY, "", "C")
    if lay["standalone"]:
        ensure(*ADDBONE_SET_KEY, "", "C")
    want = set()
    for gk, cs in lay["groups"].items():
        if lay["is_group"](gk) and any(len(lay["eff"][c.name]) >= 2 for c in cs):
            k = f"addbone_group_{gk}"
            want.add(k)
            pre = ab.preset_for_group(gk, [c.comp_name for c in cs] + [j.name for c in cs for j in c.joints])
            ensure(k, f"{gk}_Set", "addbone_set", pre or "circle", cs[0].name, "C")   # 기본 노랑(addbone_set 색)
    for c in lay["extras"]:
        if ab.ik_capable(c, lay["extras"], arm):
            k = f"addbone_{c.comp_name}_ik"
            want.add(k)
            ensure(k, "IK", f"addbone_{c.comp_name}", "square", c.name, c.side)
    for it in list(st.ctrl_shapes):
        if (it.name.startswith("addbone_group_") or (it.name.startswith("addbone_") and it.name.endswith("_ik"))) \
                and not is_per_key(it.name) and it.name not in want:
            st.ctrl_shapes.remove(st.ctrl_shapes.find(it.name))
    has_cog = any(c.comp_type == "root" and c.notes == "COG" for c in st.components)
    pelvis_c = next((c for c in st.components if c.comp_type == "root" and c.notes == "pelvis"), None)
    for key, label, preset, shape in BORROWED_COG_KEYS:
        i = st.ctrl_shapes.find(key)
        if pelvis_c is not None and not has_cog:
            ensure(key, label, preset, shape, pelvis_c.name, "C")
        elif i >= 0:
            st.ctrl_shapes.remove(i)
    tw = twist_split(st)
    for c in st.components:
        if c.comp_type == "twist":
            for limb in ("arm", "leg"):
                if (c.side, limb) in tw:
                    main = twist_key(c.side, limb)
                    ensure(*main, c.name, c.side)
                    # Maya판 Twist = MultiShapeSelector(트위스트 관절마다 개별 지정)
                    for j in c.joints:
                        if j.name in tw[(c.side, limb)]:
                            ensure(per_key(main[0], j.name), j.name, main[2], main[3], c.name, c.side)
    # Finger·Toe 공용 칸(Maya판 finger_{side} · toe_{side}) — 예전 손가락별·발가락별 칸은 첫 칸 값을 옮기고 지움
    for ctype, base, order in (("finger", FINGER_KEY, FINGER_ORDER), ("toe", TOE_KEY, TOE_ORDER)):
        for side in ("L", "R"):
            cs = ordered([c for c in st.components if c.comp_type == ctype and c.side == side], order)
            key = base[0].format(s=side)
            if not cs:
                continue
            fresh = st.ctrl_shapes.get(key) is None
            ensure(key, base[1], base[2], base[3], cs[0].name, side)
            old = [f"{c.comp_name}_{side}" for c in cs]
            old = [n for n in old if st.ctrl_shapes.get(n) is not None and not is_per_key(n)]
            if fresh and old:
                it, src = st.ctrl_shapes[key], st.ctrl_shapes[old[0]]
                it.mode, it.custom, it.color = src.mode, src.custom, src.color
                try:
                    it.shape = src.shape
                except TypeError:
                    pass
            for n in old:                          # 이름으로 지움(지우는 중 다른 칸 참조는 무효가 됨)
                i = st.ctrl_shapes.find(n)
                if i >= 0:
                    st.ctrl_shapes.remove(i)
    for c in st.components:
        if c.comp_type not in ("extra", "prop"):
            c.enabled = True                       # 켜기·끄기는 애드본 · 프랍만(나머지는 항상 빌드)
        for key, label, preset, shape in component_keys(c.comp_type, c.side, c.comp_name, c.notes,
                                                        [j.name for j in c.joints]):
            ensure(key, label, preset, shape, c.name, c.side)
        if c.comp_type == "finger":
            ensure(f"finger_anim_{c.side}", "Finger Anim", "finger_anim", "finger_anim", c.name, c.side)
            ensure(f"finger_ik_{c.side}", "Finger IK", "finger_ik", "cube", c.name, c.side)
            ensure(f"finger_pv_{c.side}", "Finger PV", "finger_pv", "diamond", c.name, c.side)
        if c.comp_type == "finger" and len(c.sub_joints):
            # Maya판 Finger 섹션 "Cup Bone CTRL 셰이프·색깔"(Cup 뼈가 있을 때만)
            ensure(f"finger_cup_{c.side}", "Cup Bone", "finger_cup", "square", c.name, c.side)


# ─────────────────────────────────────────────────────────────
class RISO_OT_component_index(bpy.types.Operator):
    """컴포넌트 목록 칸 선택(아래 조인트 체인이 이 컴포넌트로)."""
    bl_idname = "riso.component_index"
    bl_label = "Select Component Row"
    bl_description = "이 컴포넌트의 조인트 체인을 아래에 보여 줍니다"
    bl_options = {'INTERNAL'}

    index: bpy.props.IntProperty()

    def execute(self, context):
        context.scene.riso.components_index = self.index
        return {'FINISHED'}


class RISO_OT_check_hierarchy(bpy.types.Operator):
    bl_idname = "riso.check_hierarchy"
    bl_label = "① Check Hierarchy"
    bl_description = "트랜스폼 강제 정규화 후 계층 구조를 검사합니다"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return context.scene.riso.armature is not None

    def execute(self, context):
        scene = context.scene
        st = scene.riso
        arm = st.armature
        try:
            _ensure_object_mode(context, arm)
        except RuntimeError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

        log(scene, tr("① 계층 검사 시작: {p0}", p0=arm.name))
        nz.normalize_transforms(arm, _logger(scene), keep_pose=nz.is_mixamo_rig(arm))
        if st.strip_def_prefix:                  # 스킨 본 접두사(DEF- · Def_ …) — 골반·머리를 찾기 전에
            renamed = nz.strip_def_prefix(arm, _logger(scene))
            if st.root_bone in renamed:
                st.root_bone = renamed[st.root_bone]

        # 게임 에셋(Genshin 등): 사용자가 고른 게임, 고른 적이 없으면 이름으로 감지 → 루트를 찾기 전에 정리
        # (웨이트 없는 게임 시스템 뼈 · 감싸는 뼈 삭제, Root를 몸의 부모로 — 바인드·웨이트는 그대로)
        from ..core import game_assets
        _chosen = str(arm.get(nz.MARK_PLATFORM, ""))
        if _chosen == game_assets.PLATFORM:
            game_key = (str(arm.get(game_assets.MARK_GAME, "")) or st.game_asset).upper()
        elif not _chosen:
            game_key = game_assets.detect([b.name for b in arm.data.bones])
        else:
            game_key = None
        game_mod = game_assets.module_of(game_key) if game_key else None
        if game_mod is not None:
            arm[nz.MARK_PLATFORM] = game_assets.PLATFORM
            arm[game_assets.MARK_GAME] = game_key.lower()
            if game_assets.unify_root_name(arm) and st.root_bone == game_assets.SRC_ROOT:
                st.root_bone = game_assets.ROOT
            game_mod.cleanup(arm, _logger(scene))
            if st.root_bone and st.root_bone not in arm.data.bones:
                st.root_bone = ""

        from ..core import platform_names           # Tripo 등 플랫폼 스켈레톤 이름(ActorCore·VRM·Unity) → RISO 이름
        renamed = platform_names.apply_platform_names(arm, _logger(scene)) if game_mod is None else {}
        if st.root_bone in renamed:
            st.root_bone = renamed[st.root_bone]
        _rt = st.root_bone or _auto_root(arm, "")[0]  # Root 칸이 비어 있으면 자동으로 고를 본(최상위 본)
        if _rt:                                      # Tripo(ActorCore·VRM) root 본 → 원점(바닥)
            platform_names.root_to_origin(arm, _rt, _logger(scene))
        if nz.ensure_root_bone(arm, _logger(scene)):   # 골반이 최상위면 root 본(웨이트 없음) — Maya판 root 널과 같은 자리
            st.root_bone = nz.ROOT_BONE
        st.root_bone, _note = _auto_root(arm, st.root_bone)
        if _note:
            log(scene, _note)
        if not st.root_bone:
            msg = tr("루트 본을 지정해 주십시오 (최상위 본이 여러 개입니다)")
            log(scene, msg, "ERROR")
            self.report({'ERROR'}, msg)
            return {'CANCELLED'}

        _an, res, reader = _run_check(scene, arm, st.root_bone)
        _store_hierarchy(st.hierarchy, res, reader)
        # 플랫폼: 사용자가 고른 적이 있으면 그대로, 아니면 Mixamo만 자동 감지하고 나머지는 Custom
        # (언리얼식 이름의 Tripo는 Custom과 구분할 수 없어 Custom. ActorCore·VRM·Unity 이름을 위에서 바꿨으면 Tripo)
        from ..core import biped
        chosen = str(arm.get(nz.MARK_PLATFORM, "")).upper()
        # Tripo-Mixamo(mixamorig: 이름)도 MIXAMO — Blender는 아마추어가 기본이라 Maya판의 Armature 단서로
        # Mixamo 사이트 FBX와 가를 수 없다(core/platform_names.py 모듈 설명 참고, 2026-11-17 결정)
        if game_mod is not None:
            st.game_asset = game_key.upper()
        st.platform = "GAME" if game_mod is not None else chosen if chosen in ("MIXAMO", "TRIPO", "CUSTOM", "BIPED") else (
            "MIXAMO" if res.is_mixamo else
            "BIPED" if biped.detect([b.name for b in arm.data.bones]) else
            "TRIPO" if arm.get(platform_names.MARK_PLATFORM_NAMES) else "CUSTOM")
        st.hierarchy.mixamo_orient_done = nz.orient_done_for(arm, st.platform.lower())
        st.components.clear()   # 계층이 바뀌면 이전 분석 결과는 무효
        st.scan_done = False
        versioning.stamp(st)

        cog = res.cog or "-"
        pel = res.pelvis or "-"
        log(scene, tr("계층 검사 완료 — Root: {p0} / COG: {p1} / Pelvis: {p2}",
                      p0=res.root or "-", p1=cog, p2=pel))
        if res.is_mixamo:
            log(scene, tr("Mixamo 리그로 감지되었습니다. ② 분석 시 이름이 자동으로 정리됩니다"))
        elif st.platform == "GAME":
            log(scene, tr("게임 에셋({p0}) 스켈레톤입니다. ②는 RISO 이름으로 보이게 분석하고, ③에서 실제 이름을 정리합니다",
                          p0=_game_label(st.game_asset)))
        elif st.platform == "BIPED":
            log(scene, tr("3ds Max Biped 스켈레톤으로 감지되었습니다. ②는 이름 그대로 분석하고, ③에서 RISO 이름으로 정리합니다"))
        self.report({'INFO'}, tr("계층 검사 완료"))
        return {'FINISHED'}


def _analyze_store(context, scene, st, arm, keep_enabled=False):
    """② 분석을 실행해 결과를 저장한다(연산자 · ③ 뒤 재검사 공용). 반환 = 분석 결과 목록.
    keep_enabled면 같은 이름 컴포넌트의 켜기·끄기를 유지(③ 뒤 재검사)."""
    prev = {c.name: c.enabled for c in st.components} if keep_enabled else {}
    an, res, reader = _run_check(scene, arm, st.root_bone)
    _store_hierarchy(st.hierarchy, res, reader)
    comps = an.analyze_from_root(res.root, res)
    st.components.clear()
    for c in comps:
        it = st.components.add()
        it.name = f"{c.side}_{c.name}"
        it.comp_type, it.side, it.comp_name = c.comp_type, c.side, c.name
        it.confidence, it.notes = c.confidence, c.notes or ""
        it.enabled = prev.get(it.name, c.enabled)
        for j in c.joints:
            it.joints.add().name = _real(reader, j)
        for j in c.sub_joints:
            it.sub_joints.add().name = _real(reader, j)
    st.components_index = 0
    st.scan_done = True
    from ..core import addbone as _ab
    _ab.clear_weight_cache()                 # 새로 분석 — 스킨 웨이트(유효 뼈)를 다시 읽게
    ensure_ctrl_keys(st)
    from ..ui.ctrl_layout import ensure_twist_ratios
    ensure_twist_ratios(st)
    from .build_ops import ensure_panel_states
    ensure_panel_states(context)
    from ..ui.ctrl_layout import refresh_weights
    refresh_weights(st, lambda m: log(scene, m))        # 트위스트 스킨 웨이트(없으면 컨트롤을 만들지 않음)
    return comps


class RISO_OT_analyze(bpy.types.Operator):
    bl_idname = "riso.analyze"
    bl_label = "② Analyze Components"
    bl_description = "컴포넌트를 분석합니다 (① 계층 검사 후 사용 가능)"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        st = context.scene.riso
        arm = st.armature
        return (arm is not None and st.hierarchy.checked
                and bool(arm.get(nz.MARK_NORMALIZED)))

    def execute(self, context):
        scene = context.scene
        st = scene.riso
        arm = st.armature
        try:
            _ensure_object_mode(context, arm)
        except RuntimeError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

        # Mixamo면 분석 직전에 이름 변경(Maya판 _on_scan과 같은 순서)
        if st.platform == "MIXAMO" and not arm.get(nz.MARK_MIXAMO_RENAMED):
            renamed = nz.mixamo_rename(arm, SkeletonAnalyzer._guess_side, _logger(scene))
            if st.root_bone in renamed:
                st.root_bone = renamed[st.root_bone]

        try:
            comps = _analyze_store(context, scene, st, arm)
        except Exception as e:  # noqa: BLE001
            log(scene, tr("분석 실패: {p0}", p0=e), "ERROR")
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        versioning.stamp(st)
        log(scene, tr("② 컴포넌트 분석 완료: {p0}개", p0=len(comps)))
        self.report({'INFO'}, tr("② 컴포넌트 분석 완료: {p0}개", p0=len(comps)))
        return {'FINISHED'}


def _select_bone_names(context, names):
    arm = context.scene.riso.armature
    if arm is None or arm.name not in context.view_layer.objects:
        return {'CANCELLED'}
    context.view_layer.objects.active = arm
    if context.mode != 'POSE':
        bpy.ops.object.mode_set(mode='POSE')
    for pb in arm.pose.bones:
        if hasattr(pb, "select"):       # 5.0: 선택 상태는 포즈 본에 있다
            pb.select = pb.name in names
        else:
            pb.bone.select = pb.name in names
    return {'FINISHED'}


class RISO_OT_mixamo_generalize(bpy.types.Operator):
    bl_idname = "riso.mixamo_generalize"
    bl_label = "③ Normalize Skeleton"
    bl_description = ("고른 플랫폼 규칙으로 스켈레톤을 일반화합니다 "
                      "(Maya판 ③과 같은 역할)")
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        st = context.scene.riso
        arm = st.armature
        # ① 뒤 ②, ② 뒤 ③ — 이미 일반화했어도 다시 누를 수 있다(굽기·이름 정리는 표식으로 한 번만, 오리엔트·바닥 맞추기·
        # IK 본 정리는 다시 해도 같은 결과). 옵션(업벡터·굽힘 축)을 바꾼 뒤 다시 적용할 때도 이 버튼
        return (arm is not None and st.hierarchy.checked and bool(arm.get(nz.MARK_NORMALIZED))
                and st.scan_done)

    def execute(self, context):
        """Maya판 ③과 같은 흐름:
        보호 기록 → (Mixamo: 굽기·이름 정리) → 오리엔트 → 바닥 맞추기 → 보호 복원 → 검증."""
        scene = context.scene
        st = scene.riso
        arm = st.armature
        pf = st.platform.lower()
        up = nz.up_axis_pref()                          # 최상위 노드 업벡터(Plugin Setting, 마지막 선택)
        bend = nz.bend_pref()                           # 굽힘 축(실험, Plugin Setting, 마지막 선택)
        lg = _logger(scene)
        comps = ([dict(type=c.comp_type, side=c.side, name=c.comp_name, notes=c.notes,
                       joints=[j.name for j in c.joints],
                       sub_joints=[j.name for j in c.sub_joints])
                  for c in st.components if c.enabled] if st.scan_done else [])
        try:
            _ensure_object_mode(context, arm)
            protected = nz.protect_record(arm)
            if pf == "mixamo":
                if not arm.get(nz.MARK_MIXAMO_GENERALIZED):
                    nz.bake_pose_as_rest(arm, lg)
                if not arm.get(nz.MARK_MIXAMO_RENAMED):
                    # 오리엔트 규칙은 우리 관례 이름 기준 — ②를 아직 안 했으면 이름부터 정리
                    nz.mixamo_rename(arm, SkeletonAnalyzer._guess_side, lg)
                    if st.root_bone.endswith("Hips"):
                        st.root_bone = "Pelvis"
                nz.apply_orient_specs(arm, nz.mixamo_specs, "mixamo", lg, bend=bend)
                arm[nz.MARK_MIXAMO_RIG] = True
            elif pf in ("biped", "game"):
                # 3ds Max Biped: 이름을 RISO 이름으로 → 단독 뿌리(Bip001) 삭제 → 끝마디(_end) 삭제 → ② 내부 재실행 → Custom 오리엔트
                # 게임 에셋: 몸은 Biped와 같고, 이름표만 그 게임 것(엄지 · 트위스트 · 보조 뼈까지)
                from ..core import biped
                game = _game_module(scene, arm) if pf == "game" else None
                if not arm.get(biped.MARK_RENAMED):
                    mp = (game.rename if game is not None else biped.rename)(arm, lg)
                    st.root_bone = mp.get(st.root_bone, st.root_bone)
                    biped.rename_settings(st, mp)                 # 트위스트 비율·컨트롤 설정 칸(뼈 이름 열쇠)도 새 이름으로
                    roots = biped.delete_biped_roots(arm, lg)          # Bip001 — 자식은 그 부모로
                    if st.root_bone in roots:                         # 뿌리로 지정돼 있었으면 옮겨 간 자식이 새 뿌리
                        top = [b.name for b in arm.data.bones if b.parent is None]
                        st.root_bone = top[0] if len(top) == 1 else ""
                    gone = set(biped.delete_end_bones(arm, lg)) | set(roots)
                    for coll in (st.twist_ratios, st.ctrl_shapes):     # 지운 끝마디의 설정 칸도 정리
                        for i in range(len(coll) - 1, -1, -1):
                            if coll[i].name.partition("__")[0] in gone:
                                coll.remove(i)
                    n = len(_analyze_store(context, scene, st, arm, keep_enabled=True))
                    log(scene, tr("③ 이름 정리 뒤 컴포넌트 재검사: {p0}개", p0=n))
                    comps = [dict(type=c.comp_type, side=c.side, name=c.comp_name, notes=c.notes,
                                  joints=[j.name for j in c.joints], sub_joints=[j.name for j in c.sub_joints])
                             for c in st.components if c.enabled]
                if game is not None:
                    from ..core import game_assets
                    game_assets.free_bone_names(arm, lg)          # 뼈와 같은 이름의 메쉬 → {이름}_Mesh
                nz.apply_orient_specs(arm, nz.custom_specs_builder(comps, up), pf, lg, bend=bend)
            else:
                # Tripo는 Custom과 같은 규칙(구분할 이름 단서가 없어 Custom으로 합침)
                nz.apply_orient_specs(arm, nz.custom_specs_builder(comps, up), pf, lg, bend=bend)
            h = st.hierarchy
            real_root = (h.root if (h.root and not h.root_is_null and h.root in arm.data.bones)
                         else None)
            feet = nz.foot_bones_from(comps) or [f"{n}_{s}" for n in ("foot", "toe", "toe_end", "ball")
                                                 for s in ("l", "r")]
            # 바닥 맞추기는 Custom · 게임 에셋(Maya판 프로필 ground_align). Mixamo · Tripo는 위치 그대로.
            # 게임 에셋: 발 아래 보조 본까지 발로 보고(프랍 제외), 발 정점이 없으면 메시 전체로 넘어가지 않고 그대로 둔다
            if pf == "custom":
                dz = nz.ground_align(arm, feet, real_root, lg)
            elif pf == "game":
                all_comps = [dict(type=c.comp_type, side=c.side, name=c.comp_name,      # 꺼진 프랍도 발에서 빼게 전체로
                                  joints=[j.name for j in c.joints]) for c in st.components]
                dz = nz.ground_align(arm, nz.game_foot_bones(arm, all_comps) or feet, real_root, lg, whole_mesh=False)
            else:
                dz = 0.0
            if pf != "mixamo":                          # 언리얼 IK 본 정리(Maya판: Custom·Biped·Tripo)
                nz.align_ik_bones(arm, real_root, lg, up)
            arm[nz.MARK_UP_AXIS] = up                   # 어떤 업벡터로 만들었는지(엔진용 FBX 내보내기·빌드 내역)
            if real_root and pf != "mixamo":
                log(scene, tr("업벡터 {p0}: root {p1} 고정 방향(rest 방향, 포즈 0)", p0=up, p1=real_root))
            nz.protect_restore(protected, dz, lg)
            nz.verify_generalized(arm, real_root, lg)
            for pb in arm.pose.bones:                   # 회전 방식: Maya판 기본 rotateOrder xyz
                pb.rotation_mode = 'XYZ'
        except Exception as e:  # noqa: BLE001
            if context.mode != 'OBJECT':
                bpy.ops.object.mode_set(mode='OBJECT')
            msg = tr("플랫폼 리그 일반화 실패: {p0}", p0=e)
            log(scene, msg, "ERROR")
            self.report({'ERROR'}, msg)
            return {'CANCELLED'}
        # 마커·이름이 바뀌었으니 계층 결과를 다시 읽는다 — 분석 결과는 이름·계층 기준이라 그대로 유효
        _an, res, reader = _run_check(scene, arm, st.root_bone)
        _store_hierarchy(st.hierarchy, res, reader)
        versioning.stamp(st)
        self.report({'INFO'}, tr("일반화 완료"))
        return {'FINISHED'}


class RISO_OT_select_component(bpy.types.Operator):
    bl_idname = "riso.select_component"
    bl_label = "Select Bones"
    bl_description = "선택한 컴포넌트의 본을 Pose Mode에서 선택합니다"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        st = context.scene.riso
        return st.armature is not None and 0 <= st.components_index < len(st.components)

    def execute(self, context):
        st = context.scene.riso
        arm = st.armature
        comp = st.components[st.components_index]
        names = {j.name for j in comp.joints} | {j.name for j in comp.sub_joints}
        return _select_bone_names(context, names)


_LEVEL_TEXT = {"INFO": "정보", "WARN": "경고", "ERROR": "오류"}


def _addon_version() -> str:
    import os
    # body_rig/ops/analyze_ops.py → riso_rig/blender_manifest.toml (세 단계 위)
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "blender_manifest.toml")
    try:
        for line in open(path, encoding="utf-8"):
            if line.strip().startswith("version"):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return "?"


def log_text(scene) -> str:
    """로그 전체를 저장용 문자열로. 머리말 + 한 줄에 한 항목(Maya판 로그와 같은 ▸ 표기)."""
    import datetime
    st = scene.riso
    lines = [
        "=== RISO Rig Log ===",
        tr("생성일시: {p0}", p0=datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        f"RISO Rig {_addon_version()} / Blender {bpy.app.version_string}",
        f"Armature: {st.armature.name if st.armature else '-'}",
        "",
    ]
    for item in scene.riso_common.log:
        tag = tr(_LEVEL_TEXT[item.level])
        if item.level == "INFO" or item.name.startswith(tag):
            lines.append(f"▸ {item.name}")   # 문장이 이미 "경고: …"로 시작하면 꼬리표 생략
        else:
            lines.append(f"▸ [{tr(_LEVEL_TEXT[item.level])}] {item.name}")
    return "\n".join(lines) + "\n"


class RISO_OT_save_log(bpy.types.Operator, ExportHelper):
    bl_idname = "riso.save_log"
    bl_label = "Save Log"
    bl_description = "로그를 .txt 파일로 저장합니다"
    bl_options = {'REGISTER'}

    filename_ext = ".txt"
    filter_glob: StringProperty(default="*.txt", options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return len(context.scene.riso_common.log) > 0

    def invoke(self, context, event):
        self.filepath = "RISO_Log.txt"
        return ExportHelper.invoke(self, context, event)

    def execute(self, context):
        try:
            with open(self.filepath, "w", encoding="utf-8") as f:
                f.write(log_text(context.scene))
        except OSError as e:
            self.report({'ERROR'}, tr("로그 저장 실패: {p0}", p0=e))
            return {'CANCELLED'}
        self.report({'INFO'}, tr("로그를 저장했습니다: {p0}", p0=self.filepath))
        return {'FINISHED'}


class RISO_OT_clear_log(bpy.types.Operator):
    bl_idname = "riso.clear_log"
    bl_description = 'RISO Log를 비웁니다'
    bl_label = "Clear Log"
    bl_options = {'REGISTER'}

    def execute(self, context):
        context.scene.riso_common.log.clear()
        return {'FINISHED'}


classes = (RISO_OT_component_index, 
    RISO_OT_check_hierarchy,
    RISO_OT_analyze,
    RISO_OT_mixamo_generalize,
    RISO_OT_select_component,
    RISO_OT_save_log,
    RISO_OT_clear_log,
)


from ...common.i18n import register_class as _i18n_register


def register():
    for c in classes:
        _i18n_register(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
