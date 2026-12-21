# -*- coding: utf-8 -*-
"""
ops/build_ops.py — Ctrl Builder 탭의 오퍼레이터.

  RISO_OT_build_rig      ▶ 전체 리그 빌드
  RISO_OT_reset_rig      ↺ 리그 초기화(되돌리기)
  RISO_OT_save_ctrl      CTRL Build 설정 저장(.json, Blender판 전용 형식)
  RISO_OT_load_ctrl      CTRL Build 설정 불러오기
"""
import json

import bpy
from bpy.props import StringProperty, IntProperty
from bpy_extras.io_utils import ExportHelper, ImportHelper

from ..core import normalizer as nz
from ..core.build import engine
from ..core.build.parts.root import RootSetPart
from ..core.build.parts.fk import FKPart
from ..core.build.parts.spine import SpinePart
from ..core.build.parts.head import HeadPart
from ..core.build.parts.limb_ik import LimbIKPart
from ..core.build.parts.finger import FingerPart
from ..core.build.parts.set_ctrls import SetPart
from ..core.build.parts.prt import PrtPart
from ..core.build import guides
from ...common.i18n import tr
from .. import versioning
from .analyze_ops import log, _logger, _ensure_object_mode

SETTINGS_FORMAT = 2        # 2: Maya판과 같은 shape_selectors/color_selectors 구조 + app·plugin 표시


def _plugin_version() -> str:
    import os
    import re
    try:
        txt = open(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "blender_manifest.toml"),
                   encoding="utf-8").read()
        m = re.search(r'^version\s*=\s*"([^"]+)"', txt, re.M)
        return m.group(1) if m else ""
    except OSError:
        return ""


def _comps(st, only_enabled=False):
    """only_enabled: 체크를 끈 애드본 · 프랍은 빌드 대상에서 뺀다(켜기·끄기는 애드본 · 프랍만 — 나머지는 항상 빌드).
    스킨 웨이트가 없는 트위스트 컴포넌트는 언제나 뺀다(컨트롤을 만들지 않고 그 팔·다리는 트위스트 없는 구조 — Maya판)."""
    return [dict(type=c.comp_type, side=c.side, name=c.comp_name, notes=c.notes,
                 enabled=c.enabled or c.comp_type not in ("extra", "prop"),
                 joints=[j.name for j in c.joints], sub_joints=[j.name for j in c.sub_joints])
            for c in st.components if (c.enabled or c.comp_type not in ("extra", "prop") or not only_enabled)
            and not (c.comp_type == "twist" and not c.has_weights)]


def _guide_comps(st):
    """가이드가 필요한 컴포넌트 — 켜진 것 + 켜진 R 팔·다리의 L 짝(R 가이드는 L에서 거울로 계산)."""
    allc = _comps(st)
    on = [c for c in allc if c["enabled"]]
    need = {(c["type"], c["name"]) for c in on if c["side"] == "R" and c["type"] == "limb"}
    return on + [c for c in allc if not c["enabled"] and c["side"] == "L" and (c["type"], c["name"]) in need]


OPT_NAMES = ("lowerarm_rot_axis_L", "lowerarm_rot_axis_R", "calf_rot_axis_L", "calf_rot_axis_R",
             "spine_primary", "spine_secondary", "leg_primary", "leg_secondary",
             "arm_primary", "arm_secondary", "spine_axis_manual", "spine_axis_individual",
             "leg_axis_manual", "leg_axis_individual", "arm_axis_manual", "arm_axis_individual",
             "thigh_ik_ctrl", "calf_ik_ctrl", "upperarm_ik_ctrl", "lowerarm_ik_ctrl",
             "ik_length_offset", "squash_enabled", "ik_volume_offset", "lockknee_pv_scale",
             "ctrl_lock_enabled", "mirror_axis", "delete_guides", "pv_curve_enabled", "gizmo_local_after_build", "rig_in_front", "master_set_on", "root_sub", "cog_sub", "pelvis_cog", "pelvis_cog_sub", "pelvis_align", "spine_align", "spine_ik_type", "head_align",
             "hierarchy_naming", "global_scale_on", "pelvis_scale_lock",
             "spinefk_scale_lock", "neck_scale_lock", "head_scale_lock", "clav_scale_lock",
             "finger_scale_lock", "forefoot_scale_lock",
             "arm_ik_type_L", "arm_ik_type_R", "leg_ik_type_L", "leg_ik_type_R",
             "finger_anim_L", "finger_anim_R", "finger_anim_place_L", "finger_anim_place_R",
             "finger_anim_align_L", "finger_anim_align_R", "finger_ik_L", "finger_ik_R",
             "addbone_state") + tuple(
                 f"leg_{k}_{sd}" for sd in ("L", "R") for k in (
                     "ik_softness_max", "lo_upper_min", "lo_upper_max", "lo_lower_min", "lo_lower_max",
                     "vo_upper_min", "vo_upper_max", "vo_lower_min", "vo_lower_max", "lockknee_scaleblend_factor")) + tuple(
                 f"arm_{k}_{sd}" for sd in ("L", "R") for k in (
                     "ik_softness_max", "lo_upper_min", "lo_upper_max", "lo_lower_min", "lo_lower_max",
                     "vo_upper_min", "vo_upper_max", "vo_lower_min", "vo_lower_max", "lockelbow_scaleblend_factor"))
LEG_NUM_KEYS = tuple(k[:-2] for k in OPT_NAMES if k.startswith(("leg_", "arm_")) and k.endswith("_L")
                     and not k.startswith(("leg_ik_type", "arm_ik_type")))   # 다리·팔 숫자 칸


def _opts(st):
    out = {k: getattr(st, k) for k in OPT_NAMES}
    out["show_diag_log"] = st.id_data.riso_common.show_diag_log      # 공용 설정(RISO Log)
    if st.ctrl_mirror:                              # L → R 미러링이면 R 숫자 칸은 L 값(Maya판 R 칸이 L을 따라감)
        for k in LEG_NUM_KEYS + ("finger_anim", "finger_anim_place", "finger_anim_align", "finger_ik"):
            out[f"{k}_R"] = out[f"{k}_L"]
    out["platform"] = st.platform                 # 사용자 지정 B 보정 로그의 축 키(Mixamo / 그 외)
    # 다리 트위스트 롤 비율(Maya판 Leg Twist 섹션) — 칸이 없으면 기본값. L→R 미러링이면 R은 L의 같은 순서 칸
    from ..ui.ctrl_layout import limb_twist_rows
    tr_ = {}
    rows = {sd: limb_twist_rows(st, sd) for sd in ("L", "R")}
    for sd, rs in rows.items():
        for i, (key, _lab, dflt, _act) in enumerate(rs):
            src = key
            if sd == "R" and st.ctrl_mirror and i < len(rows["L"]):
                src = rows["L"][i][0]
            it = st.twist_ratios.get(src)
            tr_[key] = it.value if it is not None else dflt
    out["twist_ratios"] = tr_
    return out


def _shape_settings(st):
    """칸마다 {shape, color, mode, custom(오브젝트 이름), per_joint, mirror}.
    · 셰이프 개별 지정: 공용 칸이 사용자 지정 + 개별 지정이면, 오브젝트가 들어 있는 관절별 칸만
      사용자 지정으로 쓰고(비운 관절은 공용 칸으로 폴백 — 부위 코드가 판단)
    · L → R 미러링: R 칸은 L 칸의 셰이프·모드·오브젝트를 쓰고, 사용자 지정이면 X를 뒤집어 씀(색은 R 그대로)"""
    out = {it.name: {"shape": it.shape, "color": list(it.color), "mode": it.mode,
                     "custom": it.custom.name if it.custom else "", "per_joint": it.per_joint}
           for it in st.ctrl_shapes}
    from ..ui.ctrl_layout import build_sections, iter_sections
    if "head_eye" in out:
        out["head_eye"]["mode"] = 'PRESET'          # Maya판 Eye = 사전 등록만
    pers_of = {}
    for sec in iter_sections(build_sections(st)):
        on_of = sec.get("per_on", {})
        for main, pers in sec.get("per", {}).items():
            pers_of[main] = pers
            m = out.get(main, {})
            use = m.get("mode") == 'CUSTOM' and m.get("per_joint") and (main not in on_of or on_of[main](st))
            # Maya판 개별 지정: 행에 넣은 커브만 쓰고, 비운 행은 사전 등록 셰이프로(공용 커브 칸은 숨겨져 안 씀)
            for pk in pers:
                if pk in out:
                    out[pk]["mode"] = 'CUSTOM' if use and out[pk]["custom"] else 'PRESET'
            if use and main in out and main not in pers:
                out[main]["mode"] = 'PRESET'
    if st.ctrl_mirror:
        for key, v in out.items():
            if key.endswith("_R") and key[:-2] + "_L" in out:
                lk = key[:-2] + "_L"
                l = out[lk]
                v.update(shape=l["shape"], mode=l["mode"], custom=l["custom"], per_joint=l["per_joint"],
                         mirror=l["mode"] == 'CUSTOM' and bool(l["custom"]))
                # 관절별 칸은 좌우 관절 이름이 달라 순서로 맞춘다(Maya판 per_values 순서 복사)
                for pr, pl in zip(pers_of.get(key, []), pers_of.get(lk, [])):
                    if pr in out and pl in out:
                        ll = out[pl]
                        out[pr].update(mode=ll["mode"], custom=ll["custom"],
                                       mirror=ll["mode"] == 'CUSTOM' and bool(ll["custom"]))
    return out


UTIL_IDS = ["skb_import", "skb_builder", "skb_bones", "util_rto", "util_lra", "util_dump", "util_e2c"]


def ensure_panel_states(context, open_value=None):
    """현재 섹션 id마다 열림 상태 항목을 만든다(그리기 중에는 만들 수 없어 오퍼레이터에서)."""
    from ..ui.ctrl_layout import build_sections, all_section_ids
    states = context.window_manager.riso_ui.panels
    for sid in ["guide_build", "ctrl_build", "deform_build", "lattice_deform", "mirror"] + UTIL_IDS + all_section_ids(build_sections(context.scene.riso)):
        it = states.get(sid)
        if it is None:
            it = states.add()
            it.name = sid
            # 기본 펼침: Guide Build · CTRL Build와 좌우 팔·다리(애드본) 묶음 — 나머지는 접힘
            it.open = (sid in ("guide_build", "ctrl_build", "addbone")
                       or sid in ("L_arm", "L_leg", "R_arm", "R_leg"))
        if open_value is not None and sid not in ["guide_build", "ctrl_build", "deform_build", "lattice_deform"] + UTIL_IDS:
            it.open = open_value


def build_parts(st):
    """이번 빌드에서 실행할 부위(순서대로). 마일스톤마다 늘어난다."""
    return [RootSetPart(), SpinePart(), HeadPart(), FKPart(), LimbIKPart(), FingerPart(), PrtPart(), SetPart()]


class RISO_OT_build_rig(bpy.types.Operator):
    bl_idname = "riso.build_rig"
    bl_label = "Build Full Rig"
    bl_description = "분석 결과와 CTRL Build 설정으로 컨트롤 리그를 만듭니다"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        st = context.scene.riso
        arm = st.armature
        return (arm is not None and st.scan_done
                and nz.orient_done_for(arm, st.platform.lower()))

    def execute(self, context):
        scene = context.scene
        st = scene.riso
        arm = st.armature
        from .analyze_ops import ensure_ctrl_keys
        ensure_ctrl_keys(st)          # 예전 장면도 지금 칸 구조로(손가락·발가락 공용 칸, 관절별 칸) — 고른 값은 유지
        if not st.hierarchy.pelvis:   # 골반 없이는 다리·몸통 리그를 세울 수 없다 — 빌드 중 오류 대신 미리 안내
            msg = tr("⚠ 골반(Pelvis)을 찾지 못해 빌드할 수 없습니다. ① 계층 검사 결과에서 Pelvis를 확인해 주십시오.")
            log(scene, msg, "ERROR")
            self.report({'ERROR'}, msg)
            return {'CANCELLED'}
        missing = guides.missing_guides(_guide_comps(st))
        if missing:
            # Maya판과 같이 Guide Build를 먼저 해야 한다
            msg = tr("⚠ Guide를 설정해 주십시오. Guide Build를 먼저 실행해야 CTRL Build를 진행할 수 있습니다.")
            log(scene, msg, "ERROR")
            self.report({'ERROR'}, msg)
            return {'CANCELLED'}
        try:
            _ensure_object_mode(context, arm)
            from ..ui.ctrl_layout import refresh_weights
            refresh_weights(st, lambda m: log(scene, m))      # 분석 뒤 웨이트를 칠했을 수 있어 빌드 직전에 다시
            engine.build(scene, arm, build_parts(st), _comps(st, only_enabled=True), _shape_settings(st), _logger(scene),
                         _opts(st), all_comps=_comps(st))
            gc = bpy.data.collections.get(guides.GUIDE_COLLECTION)
            if st.delete_guides:                       # Maya판: 다 쓴 가이드는 지움(로그 없음)
                guides.remove_guides()
                if gc is not None and not gc.objects and not gc.children:
                    bpy.data.collections.remove(gc)    # 빈 RISO_Guides도 정리
            elif gc is not None:
                gc.hide_viewport = True                # 남기는 설정이면 숨김(다시 보려면 아웃라이너에서)
            if st.gizmo_local_after_build:
                scene.transform_orientation_slots[0].type = 'LOCAL'
        except Exception as e:  # noqa: BLE001
            if context.mode != 'OBJECT':
                try:
                    engine.to_object_mode(context.view_layer.objects.active, engine.rig_of(st.armature), st.armature)
                except RuntimeError:
                    pass
            msg = tr("빌드 실패: {p0}", p0=e)
            log(scene, msg, "ERROR")
            self.report({'ERROR'}, msg)
            return {'CANCELLED'}
        versioning.stamp(st)
        return {'FINISHED'}


class RISO_OT_reset_rig(bpy.types.Operator):
    bl_idname = "riso.reset_rig"
    bl_label = "Reset Rig"
    bl_description = "빌드로 만든 본·셰이프·컬렉션·컨스트레인트를 지우고 빌드 전으로 되돌립니다"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        arm = context.scene.riso.armature
        return arm is not None and engine.has_build(arm)

    def invoke(self, context, event):
        # Maya판 확인 창: "지금까지 빌드한 컨트롤/노드 N개를 모두 삭제하고 되돌립니다. 계속하시겠습니까?"
        n = engine.record_size(context.scene.riso.armature)
        return context.window_manager.invoke_confirm(
            self, event, title=tr("리그 초기화"),
            message=tr("지금까지 빌드한 컨트롤/노드 {p0}개를 모두 삭제하고 되돌립니다.\n계속하시겠습니까?", p0=n))

    def execute(self, context):
        scene = context.scene
        arm = scene.riso.armature
        try:
            _ensure_object_mode(context, arm)
            from ..core import lattice_deform as _ld
            if _ld.has_records(scene.riso):
                _ld.reset(scene, arm, _logger(scene))      # 머리 컨트롤에 붙은 Lattice Deform부터
            engine.reset(arm, _logger(scene))
            if scene.riso.delete_guides:               # Maya판: 초기화 때 남은 가이드도 정리(로그 없음)
                guides.remove_guides()
            else:
                log(scene, tr("리그 초기화: 가이드 로케이터는 유지됨(설정에 따라)"))
        except Exception as e:  # noqa: BLE001
            msg = tr("리그 초기화 실패: {p0}", p0=e)
            log(scene, msg, "ERROR")
            self.report({'ERROR'}, msg)
            return {'CANCELLED'}
        return {'FINISHED'}


class RISO_OT_save_ctrl(bpy.types.Operator, ExportHelper):
    bl_idname = "riso.save_ctrl"
    bl_label = "Save CTRL Build Settings"
    bl_description = "CTRL Build 설정을 .json으로 저장합니다(Blender판 전용 형식)"
    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return context.scene.riso.scan_done

    def execute(self, context):
        st = context.scene.riso
        # Maya판 _save_ctrl_build_settings와 같은 구조 + 어느 판 파일인지 표시
        shapes, colors = {}, {}
        per_keys = set()
        from ..ui.ctrl_layout import build_sections, iter_sections
        for sec in iter_sections(build_sections(st)):
            for main, pers in sec.get("per", {}).items():
                per_keys.update(p for p in pers if p != main)     # Root·COG는 본체 칸도 목록 첫 행
        for it in st.ctrl_shapes:
            if it.name in per_keys:
                shapes[it.name] = {"individual_text": it.custom.name if it.custom else ""}
                continue
            shapes[it.name] = {"mode": "custom" if it.mode == 'CUSTOM' else "preset",
                               "selected": it.shape, "custom_text": it.custom.name if it.custom else "",
                               "per_joint": it.per_joint}
            colors[it.name] = list(it.color)
        data = {"app": "blender", "plugin": "RISO Rig", "plugin_version": _plugin_version(),
                "format_version": SETTINGS_FORMAT,
                "armature": st.armature.name if st.armature else "",
                "components": {c.name: c.enabled for c in st.components},
                "shape_selectors": shapes, "color_selectors": colors,
                "options": {k: v for k, v in _opts(st).items() if k in OPT_NAMES},
                "twist_ratios": {it.name: it.value for it in st.twist_ratios}}
        try:
            with open(self.filepath, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
        except OSError as e:
            self.report({'ERROR'}, tr("CTRL Build 설정 저장 실패: {p0}", p0=e))
            return {'CANCELLED'}
        log(context.scene, tr("CTRL Build 설정 저장 완료: {p0}", p0=self.filepath))
        return {'FINISHED'}


class RISO_OT_load_ctrl(bpy.types.Operator, ImportHelper):
    bl_idname = "riso.load_ctrl"
    bl_label = "Load CTRL Build Settings"
    bl_description = "저장한 CTRL Build 설정을 불러옵니다"
    filename_ext = ".json"
    filter_glob: StringProperty(default="*.json", options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return context.scene.riso.scan_done

    def execute(self, context):
        scene = context.scene
        st = scene.riso
        try:
            with open(self.filepath, encoding="utf-8") as f:
                data = json.load(f)
            if data.get("app") != "blender":
                # app이 maya이거나 없으면(표시가 없던 예전 Maya판 파일) Maya판 설정
                raise ValueError(tr("Maya판 CTRL Build 설정 파일입니다. Blender판에서는 불러올 수 없습니다."))
            n = 0
            for key, en in data.get("components", {}).items():
                c = st.components.get(key)
                if c is not None and c.comp_type in ("extra", "prop"):   # 켜기·끄기는 애드본 · 프랍만
                    c.enabled = bool(en)
                    n += 1
            for key, v in data.get("options", {}).items():
                if key in OPT_NAMES:
                    try:
                        setattr(st, key, v)
                        n += 1
                    except (TypeError, ValueError):
                        pass
            for key, v in data.get("twist_ratios", {}).items():
                it = st.twist_ratios.get(key) or st.twist_ratios.add()
                it.name, it.value = key, float(v)
                n += 1
            def _obj(name):
                ob = bpy.data.objects.get(name) if name else None
                return ob if ob is not None and ob.type in {'CURVE', 'MESH'} else None
            if "shape_selectors" in data:                         # 형식 2
                for key, v in data["shape_selectors"].items():
                    it = st.ctrl_shapes.get(key)
                    if it is None:
                        continue
                    if "individual_text" in v:
                        it.custom = _obj(v["individual_text"])
                    else:
                        try:
                            it.shape = v.get("selected", it.shape)
                        except TypeError:
                            pass                   # 이 칸에서 고를 수 없는 셰이프 — 그대로 둠
                        it.mode = 'CUSTOM' if v.get("mode") == "custom" else 'PRESET'
                        it.custom = _obj(v.get("custom_text"))
                        it.per_joint = bool(v.get("per_joint", False))
                    n += 1
                for key, c in data.get("color_selectors", {}).items():
                    it = st.ctrl_shapes.get(key)
                    if it is not None and c:
                        it.color = c
            for key, v in data.get("ctrl_shapes", {}).items():    # 형식 1(0.5.x 이전)
                it = st.ctrl_shapes.get(key)
                if it is None:
                    continue
                try:
                    it.shape = v.get("shape", it.shape)
                except TypeError:
                    pass
                if v.get("color"):
                    it.color = v["color"]
                n += 1
        except Exception as e:  # noqa: BLE001
            msg = tr("CTRL Build 설정 불러오기 실패: {p0}", p0=e)
            log(scene, msg, "ERROR")
            self.report({'ERROR'}, msg)
            return {'CANCELLED'}
        log(scene, tr("CTRL Build 설정 불러오기 완료 ({p0}개 항목 복원): {p1}", p0=n, p1=self.filepath))
        return {'FINISHED'}


class RISO_OT_ctrl_sections(bpy.types.Operator):
    bl_idname = "riso.ctrl_sections"
    bl_label = "Expand / Collapse All"
    bl_description = "CTRL Build 섹션을 모두 펼치거나 접습니다"
    bl_options = {'INTERNAL'}

    open: bpy.props.BoolProperty(default=True)

    def execute(self, context):
        ensure_panel_states(context, self.open)
        for area in context.screen.areas if context.screen else []:
            area.tag_redraw()
        return {'FINISHED'}


class RISO_OT_guide_pending(bpy.types.Operator):
    """Guide Build는 팔·다리 IK 단계(M3)에서 동작합니다 — 그 전까지 버튼 자리만 둔다."""
    bl_idname = "riso.guide_pending"
    bl_label = "Guide Locator"
    bl_description = "Guide Build는 준비 중입니다"
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return False

    def execute(self, context):
        return {'CANCELLED'}


class RISO_OT_guide_build(bpy.types.Operator):
    bl_idname = "riso.guide_build"
    bl_label = "Create Guide Locators"
    bl_description = "PV·Set 위치 로케이터를 기준 뼈 위치에 만듭니다(이미 있는 것은 그대로 둠)"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        st = context.scene.riso
        return st.armature is not None and st.scan_done

    def execute(self, context):
        from ..core.build.parts.root import char_length
        scene = context.scene
        st = scene.riso
        comps = _comps(st)
        L = char_length(type("C", (), {"arm": st.armature, "comps": comps, "char_height": 1.0})())
        # Maya판 _on_guide_build 로그: 대상 키 목록 → (척추 5마디 미만이면) Spine Set 안내 → 생성 결과
        keys = ["guide_foot_l_heel", "guide_foot_l_toe", "guide_foot_l_bankout", "guide_foot_l_bankin",
                "guide_foot_l_pv", "guide_hand_l_pv", "guide_spine_set", "guide_foot_l_set",
                "guide_hand_l_set", "guide_eye"]
        log(scene, tr("Guide Build 대상: {p0}", p0=keys))
        spine = next((c for c in comps if c["type"] == "spine"), None)
        if spine is None:
            log(scene, tr("Guide Build: spine 컴포넌트를 찾지 못해 Spine Set locator를 건너뜀"))
        elif len(spine["joints"]) < 5:
            log(scene, tr("Guide Build: spine 본이 {p0}개(최소 5개 필요)라 Spine Set locator를 만들지 않습니다.",
                          p0=len(spine["joints"])))
        n = guides.build_guides(scene, st.armature, comps, L)
        # 그룹 = 같은 뼈를 기준으로 하는 로케이터 묶음(Maya판 {prefix}_offset_local) — heel·toe·bank는 한 그룹
        groups = len({b for _n, b, _l, _k in guides.guide_specs(comps)})
        log(scene, tr("Guide Build: locator {p0}개, 그룹 {p1}개 생성 완료", p0=n, p1=groups))
        return {'FINISHED'}


class RISO_OT_guide_print(bpy.types.Operator):
    """Maya판 _on_export_guide_positions: L 로케이터의 뼈 기준 위치를 복원용 스크립트로 뽑는다.
    Maya판은 MEL을 텍스트 박스·Script Editor에 냈고, Blender판은 Text 데이터에 Python으로 낸다
    (Text Editor에서 바로 보이고 Run Script로 복원)."""
    bl_idname = "riso.guide_print"
    bl_label = "Print Guide Locator Positions"
    bl_description = "Guide Locator 위치를 복원용 Python으로 Text(RISO_Guide_Positions.py)에 출력합니다"

    @classmethod
    def poll(cls, context):
        return context.scene.riso.scan_done

    def execute(self, context):
        scene = context.scene
        comps = _comps(scene.riso)
        if not guides.local_offsets(comps):
            log(scene, tr("가이드 위치 출력: 가이드 로케이터를 찾지 못했습니다 "
                          "— Guide Locator 생성을 먼저 실행해 주십시오."), "ERROR")
            return {'CANCELLED'}
        n = guides.export_text(comps, [])           # 주석 없이 복원 코드만(2026-11-30)
        # Guide Build 안의 전용 출력 로그에 그대로 보여 준다(Maya판 텍스트 박스)
        st = scene.riso
        st.guide_out.clear()
        for line in bpy.data.texts[guides.TEXT_NAME].as_string().splitlines():
            st.guide_out.add().name = line
        st.guide_out_index = 0
        # 열린 Text Editor가 있으면 바로 보여 준다
        for area in context.screen.areas if context.screen else []:
            if area.type == 'TEXT_EDITOR':
                area.spaces.active.text = bpy.data.texts[guides.TEXT_NAME]
        log(scene, tr("가이드 위치 출력 완료 — {p0}개", p0=n))
        return {'FINISHED'}


class RISO_OT_guide_out_copy(bpy.types.Operator):
    bl_idname = "riso.guide_out_copy"
    bl_label = "Copy Guide Output"
    bl_description = "위치 출력 내용을 클립보드에 복사합니다"

    def execute(self, context):
        context.window_manager.clipboard = "\n".join(l.name for l in context.scene.riso.guide_out)
        self.report({'INFO'}, tr("복사했습니다"))
        return {'FINISHED'}


class RISO_OT_guide_out_clear(bpy.types.Operator):
    bl_idname = "riso.guide_out_clear"
    bl_label = "Clear Guide Output"
    bl_description = "위치 출력 로그를 비웁니다"

    def execute(self, context):
        context.scene.riso.guide_out.clear()
        return {'FINISHED'}


class RISO_OT_open_section(bpy.types.Operator):
    # 열림 상태가 아직 없는 섹션(새로 생긴 섹션 등)의 접기 화살표 — 상태를 만들고 펼친다.
    bl_description = "이 섹션을 펼칩니다"
    bl_idname = "riso.open_section"
    bl_label = "Open Section"
    bl_options = {'INTERNAL'}

    section: StringProperty()

    def execute(self, context):
        ensure_panel_states(context)
        it = context.window_manager.riso_ui.panels.get(self.section)
        if it is not None:
            it.open = True
        return {'FINISHED'}


class RISO_OT_set_color(bpy.types.Operator):
    """Maya판 '색깔 선택' 칸."""
    bl_idname = "riso.set_color"
    bl_label = "Set Color"
    bl_description = "이 색으로 컨트롤 색을 정합니다"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    key: StringProperty()
    hexcode: StringProperty()

    def execute(self, context):
        from ..ui.swatches import rgb
        if self.key == "lattice":                      # Deform Build · Lattice Deform 컨트롤 색
            context.scene.riso.lat_color = rgb(self.hexcode)
            return {'FINISHED'}
        it = context.scene.riso.ctrl_shapes.get(self.key)
        if it is None:
            return {'CANCELLED'}
        it.color = rgb(self.hexcode)
        return {'FINISHED'}


class RISO_OT_toggle_section(bpy.types.Operator):
    """묶음 섹션(L_arm 등)의 체크 — 안의 컴포넌트를 한꺼번에 켜고 끈다(Maya판 SectionGroup)."""
    bl_idname = "riso.toggle_section"
    bl_label = "Toggle Section"
    bl_description = "이 묶음의 섹션을 모두 켜거나 끕니다(끄면 빌드 대상에서 빠짐)"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    section: StringProperty()
    value: bpy.props.BoolProperty()

    def execute(self, context):
        from ..ui.ctrl_layout import build_sections

        def find(secs):
            for s in secs:
                if s.get("id") == self.section:
                    return s
                r = find(s.get("children", []))
                if r:
                    return r
        sec = find(build_sections(context.scene.riso))
        if sec is None:
            return {'CANCELLED'}
        for c in sec.get("comps", []):
            c.enabled = self.value
        return {'FINISHED'}


class RISO_OT_custom_pick(bpy.types.Operator):
    """Maya판 사용자 지정 '선택' — 뷰포트에서 고른 커브·메시를 이 칸에."""
    bl_idname = "riso.custom_pick"
    bl_label = "Pick Custom Shape"
    bl_description = "선택한 커브·메시 오브젝트를 이 칸의 사용자 지정 셰이프로 지정합니다"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    key: StringProperty()

    def execute(self, context):
        it = context.scene.riso.ctrl_shapes.get(self.key)
        ob = context.active_object
        if it is None or ob is None or ob.type not in {'CURVE', 'MESH'} or ob.name.startswith("WGT-RISO"):
            self.report({'WARNING'}, tr("오브젝트를 선택한 후 버튼을 눌러 주십시오."))
            return {'CANCELLED'}
        it.custom = ob
        return {'FINISHED'}


class RISO_OT_custom_bulk(bpy.types.Operator):
    """Maya판 '선택 목록 일괄 불러오기' — 고른 순서대로 관절별 칸을 채운다."""
    bl_idname = "riso.custom_bulk"
    bl_label = "Fill From Selection"
    bl_description = "선택한 오브젝트를 고른 순서대로 관절별 칸에 채웁니다"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    key: StringProperty()
    group: IntProperty(default=-1)       # Finger 그룹(손가락) 번호 — -1이면 체인 하나 전체

    def execute(self, context):
        from ...common.selorder import ordered_selection
        from ..ui.ctrl_layout import build_sections, iter_sections
        st = context.scene.riso
        sec = next((s for s in iter_sections(build_sections(st)) if self.key in s.get("per", {})), {})
        if self.group >= 0 and self.key in sec.get("groups", {}):
            per = sec["groups"][self.key][self.group][1]
        else:
            show = sec.get("per_show", {})
            per = [pk for pk in sec.get("per", {}).get(self.key, []) if pk not in show or show[pk](st)]
        obs = ordered_selection(context)
        if not obs:
            self.report({'WARNING'}, tr("오브젝트를 선택한 후 버튼을 눌러 주십시오."))
            return {'CANCELLED'}
        for pk, ob in zip(per, obs):
            it = st.ctrl_shapes.get(pk)
            if it is not None:
                it.custom = ob
        return {'FINISHED'}


class RISO_OT_set_enum(bpy.types.Operator):
    # 애니메이터 패널의 이름 메뉴 — 커스텀 속성 값을 바꾸고, 자동 키가 켜져 있으면 키를 넣는다.
    bl_description = '속성 값을 바꿉니다(자동 키가 켜져 있으면 키를 넣습니다)'
    bl_idname = "riso.set_enum"
    bl_label = "Set Option"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}

    bone: StringProperty()
    prop: StringProperty()
    value: bpy.props.IntProperty()

    def execute(self, context):
        ob = context.active_object
        pb = ob.pose.bones.get(self.bone) if ob is not None and ob.pose else None
        if pb is None or self.prop not in pb:
            return {'CANCELLED'}
        pb[self.prop] = self.value
        if context.scene.tool_settings.use_keyframe_insert_auto:
            pb.keyframe_insert(f'["{self.prop}"]')
        ob.update_tag()
        for area in context.screen.areas if context.screen else []:
            area.tag_redraw()
        return {'FINISHED'}



class RISO_OT_lattice_build(bpy.types.Operator):
    """Maya판 Deform Build · Lattice Deform 생성 — 선택한 메시에 라티스 Squash&Stretch."""
    bl_idname = "riso.lattice_build"
    bl_label = "Lattice Deform"
    bl_description = "선택한 메쉬에 라티스 디포머(Squash&Stretch 포함)를 생성합니다."
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        arm = context.scene.riso.armature
        return arm is not None and arm.type == 'ARMATURE'

    def execute(self, context):
        from ..core import lattice_deform as ld
        scene = context.scene
        st = scene.riso
        meshes = [o for o in context.selected_objects if o.type == 'MESH']
        if context.object and context.object.mode != 'OBJECT' and not meshes:
            meshes = [o for o in context.view_layer.objects if o.select_get() and o.type == 'MESH']
        try:
            ok = ld.build(scene, st.armature, meshes, st.lat_head_ctrl.strip(), int(st.lat_divisions),
                          int(st.lat_mode), int(st.lat_ctrl_count), tuple(st.lat_color), _logger(scene))
        except Exception as e:  # noqa: BLE001
            import traceback
            _logger(scene)(tr("Lattice Deform 빌드 실패: {p0}", p0=e))
            _logger(scene)(traceback.format_exc())
            self.report({'ERROR'}, tr("Lattice Deform 빌드 실패: {p0}", p0=e))
            return {'CANCELLED'}
        if ok:                                   # 새로 생긴 사용자 속성도 오버라이드 가능하게
            from ..core.build import engine as _eng
            _eng.mark_overridable(_eng.rig_of(st.armature))
        return {'FINISHED'} if ok else {'CANCELLED'}


class RISO_OT_lattice_reset(bpy.types.Operator):
    """Maya판 Lattice Deform 초기화 — 지금까지 만든 결과를 모두 지운다(확인 창)."""
    bl_idname = "riso.lattice_reset"
    bl_label = "Lattice Deform 초기화"
    bl_description = "지금까지 빌드한 Lattice Deform 결과를 모두 삭제하고 되돌립니다"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        from ..core import lattice_deform as ld
        return ld.has_records(context.scene.riso)

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        from ..core import lattice_deform as ld
        ld.reset(context.scene, context.scene.riso.armature, _logger(context.scene))
        return {'FINISHED'}

class RISO_OT_export_engine_fbx(bpy.types.Operator):
    """스킨 뼈대와 스킨 메시만 게임엔진용 FBX로(컨트롤 리그·위젯·끝 본 제외).
    업벡터 Y(Unity)면 내보내는 동안만 뼈대를 '오브젝트 +90° X / 본 −90° X'로 바꿔 최상위 Null 회전을 0으로 —
    월드 모양·애니메이션은 그대로이고 끝나면 되돌린다. Z(Unreal)는 Blender 기본 내보내기 그대로."""
    bl_idname = "riso.export_engine_fbx"
    bl_label = "Export Engine FBX"
    bl_description = "스킨 뼈대와 메시만 게임엔진용 FBX로 내보냅니다(컨트롤 리그·위젯·끝 본 제외). 업벡터는 이 뼈대를 ③ 일반화할 때 쓴 값을 따릅니다"
    bl_options = {'REGISTER'}

    filepath: bpy.props.StringProperty(subtype='FILE_PATH')
    filter_glob: bpy.props.StringProperty(default="*.fbx", options={'HIDDEN'})
    bake_anim: bpy.props.BoolProperty(name="Animation", default=True,
                                      description="애니메이션을 함께 굽습니다(컨트롤 리그를 따라 움직인 결과)")

    @classmethod
    def poll(cls, context):
        return _export_skeleton(context) is not None

    def invoke(self, context, event):
        sk = _export_skeleton(context)
        import os
        base = bpy.path.abspath("//") or os.path.expanduser("~")
        self.filepath = os.path.join(base, bpy.path.clean_name(sk.name) + ".fbx")
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        from mathutils import Matrix
        import math
        from ..core import normalizer as nz
        scene = context.scene
        sk = _export_skeleton(context)
        up = nz.up_axis_of(sk) if nz.MARK_UP_AXIS in sk.keys() else nz.up_axis_pref()
        local = sk.library is None and sk.data.library is None and sk.override_library is None
        if up == "Y" and not local:
            msg = tr("업벡터 Y 내보내기는 이 파일에서 만든(링크·레퍼런스가 아닌) 뼈대에서만 할 수 있습니다: {p0}", p0=sk.name)
            log(scene, msg, "ERROR"); self.report({'ERROR'}, msg)
            return {'CANCELLED'}
        meshes = nz.skinned_meshes(sk)
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        # 로컬 값을 언리얼 규칙으로 다시 굽는 경우(아래 cm 굽기와 같은 조건)엔 자식이 틀어지지 않으므로 검사하지 않는다
        can_bake = sk.library is None and sk.data.library is None and sk.override_library is None and \
            all(m.library is None and m.data.library is None and m.override_library is None for m in meshes)
        warn_scale = scan_nonuniform_scale(context, sk, scene.frame_start, scene.frame_end) \
            if (self.bake_anim and not can_bake) else []
        for n, a, b, r in warn_scale:                # 결과물은 바꾸지 않고 알리기만
            log(scene, tr("엔진 스케일 경고: {p0} 프레임 {p1}~{p2}, 한 축 스케일(최대 {p3:.2f}배 차이) — 자식 본이 엔진에서 틀어집니다",
                          p0=n, p1=a, p2=b, p3=r), "WARN")
        sel = [o for o in context.selected_objects]
        act = context.view_layer.objects.active
        R = Matrix.Rotation(math.radians(90.0), 4, 'X') if up == "Y" else Matrix.Identity(4)
        # cm로 굽기 — 언리얼 FBX 가져오기는 파일 단위를 cm로 보고 단위 변환을 기본으로 하지 않는다. Blender 내보내기는
        # cm 변환을 좌표에 굽지 못하고 맨 위 노드 스케일(×100)로만 넣으므로(root 본 스케일 100), 내보내는 동안만
        # 아마추어·메시 데이터 복사본을 ×k로 키우고 오브젝트를 1/k로 줄여 둔다 — 월드 모양은 그대로, 파일엔 cm 숫자 + 스케일 1.
        # 스킨 본은 월드 기준으로 리그를 따르므로 포즈(애니메이션)도 오브젝트 기준 ×k로 함께 나간다.
        k = 100.0 * (scene.unit_settings.scale_length or 1.0)
        cm = local and all(m.library is None and m.data.library is None and m.override_library is None for m in meshes)
        S, Si = Matrix.Scale(k, 4), Matrix.Scale(1.0 / k, 4)
        if not cm:
            S = Si = Matrix.Identity(4)
        sk_mw = sk.matrix_world.copy()
        kids = [(o, o.matrix_world.copy(), o.matrix_basis.copy()) for o in bpy.data.objects if o.parent is sk]
        mesh_keep = [(m, m.data, m.matrix_world.copy(), m.matrix_basis.copy()) for m in meshes] if cm else []
        # 편집 모드를 쓰지 않는다 — 파일 브라우저 안에서 편집 모드를 오가면 끝난 뒤 화면 입력이 막혔다.
        # 아마추어 데이터 복사본을 돌리고(Y: −90° X)·키워 잠깐 끼우고(원본 rest는 건드리지 않음), 끝나면 원본을 되돌려 끼운다.
        orig_data, tmp_data = sk.data, None
        tmp_meshes = []
        scale_fix = None
        ue_keep = None
        obj_root = None
        renamed = []
        from ...common.rootinfo import skin_root_kind
        try:
            if up == "Y" or cm:
                tmp_data = orig_data.copy()
                tmp_data.transform(R.inverted() @ S)   # 복사본의 본(rest) — 아마추어 공간에서 회전·×k
                sk.data = tmp_data
                sk.matrix_world = sk_mw @ R @ Si       # 오브젝트 +90° X · 1/k → 월드 모양은 그대로
                for o, mw, _b in kids:
                    o.matrix_world = mw                # 뼈대에 붙은 것들은 제자리
                if cm:                                 # 본은 월드 기준 Copy Transforms라 월드 스케일 1을 그대로 가져와
                    scale_fix = _cm_scale_fix(context, sk, 1.0 / k)   # 오브젝트 기준 ×k가 된다 → 1/k를 곱해 1로
                for m, data, mw, _b in mesh_keep:
                    tmp = data.copy()                  # 셰이프 키도 함께 복사
                    tmp.transform(S, shape_keys=True)
                    m.data = tmp
                    tmp_meshes.append(tmp)
                    m.matrix_world = mw @ Si
                context.view_layer.update()
            if self.bake_anim and skin_root_kind(sk) == "OBJECT":
                obj_root = _key_object_root(context, sk, scene)
            if self.bake_anim and cm:                    # 본 로컬 값을 언리얼 규칙(이동·회전·스케일)으로 다시 굽기
                ue_keep = _ue_locals_bake(context, sk, scene.frame_start, scene.frame_end,
                                          keep_action=obj_root["tmp"] if obj_root is not None else None)
            if skin_root_kind(sk) == "BONE":              # 진짜 root 본 → 맨 위 노드는 언리얼이 버리는 이름으로
                renamed = _temp_rename(sk, "Armature")
            for o in context.view_layer.objects:
                o.select_set(False)
            for o in [sk] + meshes:
                if o.name in context.view_layer.objects:
                    o.select_set(True)
            context.view_layer.objects.active = sk
            bpy.ops.export_scene.fbx(filepath=self.filepath, use_selection=True, object_types={'ARMATURE', 'MESH'},
                                     add_leaf_bones=False, bake_anim=self.bake_anim,
                                     # 스킨 뼈대는 액션 없이 컨트롤 리그를 따라 움직이므로 액션·NLA별이 아니라
                                     # 장면 타임라인(시작~끝)을 통째로 굽는다(기본값이면 애니메이션이 빠짐)
                                     bake_anim_use_all_actions=False, bake_anim_use_nla_strips=False,
                                     bake_anim_simplify_factor=0.0,   # 리타겟 결과를 키 단순화 없이 그대로
                                     # 파일 단위 cm(언리얼·Unity 기본 가져오기에 맞음). 오브젝트 1/k × 단위 ×100 = 노드 스케일 1
                                     apply_scale_options='FBX_SCALE_NONE')
        except Exception as e:  # noqa: BLE001
            msg = tr("엔진용 FBX 내보내기 실패: {p0}", p0=e)
            log(scene, msg, "ERROR"); self.report({'ERROR'}, msg)
            return {'CANCELLED'}
        finally:
            for ob_, name_ in reversed(renamed):
                ob_.name = name_
            if ue_keep is not None:
                _ue_locals_unbake(context, sk, ue_keep)
            if obj_root is not None:
                _unkey_object_root(sk, obj_root)
            if scale_fix is not None:
                _cm_scale_unfix(sk, scale_fix)
            if tmp_data is not None:
                sk.data = orig_data
                sk.matrix_world = sk_mw
                for o, _mw, b in kids:
                    o.matrix_basis = b
                for m, data, _mw, b in mesh_keep:
                    m.data = data
                    m.matrix_basis = b
                for tmp in tmp_meshes:
                    if tmp.users == 0:
                        bpy.data.meshes.remove(tmp)
                bpy.data.armatures.remove(tmp_data)
                context.view_layer.update()
            for o in context.view_layer.objects:
                o.select_set(o in sel)
            context.view_layer.objects.active = act
        if not cm:
            log(scene, tr("엔진용 FBX: 링크·레퍼런스 뼈대라 cm로 굽지 못해 맨 위 노드에 스케일 100이 들어갑니다"), "WARN")
        if self.bake_anim and cm:
            n_rrs = _fbx_inherit_rrs(self.filepath)
            log(scene, tr("엔진용 FBX: 본 스케일 상속을 마야 Segment Scale Compensate 방식(Rrs)으로 기록했습니다({p0}개)", p0=n_rrs))
        if obj_root is not None:
            log(scene, tr("엔진용 FBX: {p0}의 이동·회전을 맨 위 노드 '{p1}'(엔진의 root 본)에 구웠습니다",
                          p0=obj_root["ctrl"], p1=sk.name))
        if renamed:
            log(scene, tr("엔진용 FBX: root 본이 있어 맨 위 노드 이름을 잠깐 'Armature'로 내보냈습니다(언리얼이 버림 — root 중복 방지)"))
        msg = tr("엔진용 FBX를 내보냈습니다(업벡터 {p0}, 뼈 {p1}개, 메시 {p2}개): {p3}",
                 p0=up, p1=len(sk.data.bones), p2=len(meshes), p3=self.filepath)
        log(scene, msg)
        if warn_scale:
            w = tr("엔진 스케일 경고 {p0}개 — 자식이 있는 본에 한 축 스케일이 있습니다. RISO Log를 확인해 주십시오", p0=len(warn_scale))
            self.report({'WARNING'}, w)
        else:
            self.report({'INFO'}, msg)
        return {'FINISHED'}


# ── 엔진용 로컬 값 굽기(마야 Segment Scale Compensate가 FBX로 나갈 때와 같은 방식) ──────────────────────
# 언리얼은 FBX를 가져올 때 FBX SDK로 본마다 월드 행렬을 계산한 뒤(본의 InheritType을 따름) 그것을 이동·회전·스케일로
# 쪼갠다. Blender 기본(부모 스케일을 행렬로 그대로 물려받음)이면 한 축으로 늘린 부모 아래 꺾인 자식의 월드 행렬에 전단이
# 생겨 쪼갤 때 어긋나 메시가 찢어진다. 마야는 Segment Scale Compensate 본을 InheritType Rrs(부모 스케일을 자식 스케일에
# 물려주지 않음)로 내보내 전단이 생기지 않는다 — 같은 방식으로, 내보내는 동안만 스킨 본마다
#   회전 = 부모 월드 회전⁻¹ · 월드 회전,  이동 = (부모 월드 회전⁻¹ · (월드 위치 − 부모 위치)) ÷ 부모 월드 스케일,
#   스케일 = 자기 월드 스케일
# 로 다시 계산해 키로 굽고, 내보낸 파일의 InheritType을 Rrs(2)로 바꾼다(_fbx_inherit_rrs).
# 언리얼에서 보이는 로컬 스케일은 언리얼이 월드끼리 나눠 다시 계산한 값이라 마야처럼 1/2.567 같은 역수로 보인다.
def _bone_depth(b):
    d = 0
    while b.parent is not None:
        b, d = b.parent, d + 1
    return d


def _ue_locals_bake(context, sk, start, end, keep_action=None):
    from mathutils import Matrix, Vector
    scene = context.scene
    P, B = sk.pose.bones, sk.data.bones
    order = sorted(P, key=lambda pb: _bone_depth(pb.bone))
    keep = {"bones": {}, "cons": [], "action": None, "own_action": None, "fcurves": [], "frame": scene.frame_current}
    for b in B:                                        # 아래 식(부모 @ 레스트 상대 @ 기본값)이 성립하게
        keep["bones"][b.name] = (b.inherit_scale, b.use_inherit_rotation, b.use_local_location)
        b.inherit_scale, b.use_inherit_rotation, b.use_local_location = 'FULL', True, True
    rel = {}
    for pb in order:
        b = pb.bone
        rel[pb.name] = (b.parent.matrix_local.inverted() @ b.matrix_local if b.parent else b.matrix_local).inverted()
    frames = list(range(start, end + 1))
    data = {pb.name: [] for pb in order}
    for f in frames:
        scene.frame_set(f)
        W = {pb.name: pb.matrix.decompose() for pb in order}
        for pb in order:
            t, r, sc_ = W[pb.name]
            if pb.parent is not None:
                pt, pr, ps = W[pb.parent.name]
                pri = pr.inverted()
                d = pri @ (t - pt)
                lt = Vector(tuple(d[i] / ps[i] if abs(ps[i]) > 1e-9 else d[i] for i in range(3)))
                lr = pri @ r
                ls = sc_                                   # 자기 월드 스케일 그대로 — 파일에서 부모 스케일을 물려받지 않게(Rrs)
            else:
                lt, lr, ls = t, r, sc_
            data[pb.name].append((rel[pb.name] @ Matrix.LocRotScale(lt, lr, ls)).decompose())
    # 컨스트레인트를 끄고(리그를 따르던 것) 구운 키로 — 끝나면 모두 되돌림
    for pb in P:
        keep["bones"][pb.name] += (pb.rotation_mode, pb.location.copy(), pb.rotation_quaternion.copy(),
                                   pb.rotation_euler.copy(), pb.scale.copy())
        for c in pb.constraints:
            keep["cons"].append((pb.name, c.name, c.mute))
            c.mute = True
        pb.rotation_mode = 'QUATERNION'
    ad = sk.animation_data_create()
    act = keep_action if keep_action is not None else None
    if act is None:
        keep["action"] = ad.action
        act = bpy.data.actions.new(sk.name + "_RISO_EngineBake")
        keep["own_action"] = act
        ad.action = act
    for name, rows in data.items():
        prev = None
        for i in range(len(rows)):
            q = rows[i][1]
            if prev is not None:
                q.make_compatible(prev)
            prev = q
        base = 'pose.bones["{}"].'.format(name)
        for prop, n, get in (("location", 3, lambda r_, i: r_[0][i]), ("rotation_quaternion", 4, lambda r_, i: r_[1][i]),
                             ("scale", 3, lambda r_, i: r_[2][i])):
            for i in range(n):
                fc = act.fcurve_ensure_for_datablock(sk, base + prop, index=i)
                fc.keyframe_points.clear()
                fc.keyframe_points.add(len(frames))
                co = []
                for fr, r_ in zip(frames, rows):
                    co += (fr, get(r_, i))
                fc.keyframe_points.foreach_set("co", co)
                fc.keyframe_points.foreach_set("interpolation", [1] * len(frames))   # LINEAR
                fc.update()
                keep["fcurves"].append((base + prop, i))
    scene.frame_set(keep["frame"])
    return keep


def _fbx_inherit_rrs(path):
    """이진 FBX의 모든 모델 InheritType을 2(Rrs — 마야 Segment Scale Compensate와 같음)로. 바꾼 개수."""
    key = b"InheritTypeS\x04\x00\x00\x00enumS\x00\x00\x00\x00S\x00\x00\x00\x00I"
    with open(path, "rb") as fh:
        data = bytearray(fh.read())
    n, i = 0, data.find(key)
    while i >= 0:
        j = i + len(key)
        data[j:j + 4] = (2).to_bytes(4, "little")
        n += 1
        i = data.find(key, j + 4)
    if n:
        with open(path, "wb") as fh:
            fh.write(data)
    return n


def _ue_locals_unbake(context, sk, keep):
    P, B = sk.pose.bones, sk.data.bones
    ad = sk.animation_data
    if keep["own_action"] is not None:
        if ad is not None:
            ad.action = keep["action"]
        try:
            bpy.data.actions.remove(keep["own_action"])
        except ReferenceError:
            pass
    elif ad is not None and ad.action is not None:     # 오브젝트 루트용 임시 액션에 넣은 곡선만 뺌
        from bpy_extras import anim_utils
        cb = anim_utils.action_get_channelbag_for_slot(ad.action, ad.action_slot)
        for fc in [fc for fc in (cb.fcurves if cb else []) if (fc.data_path, fc.array_index) in set(keep["fcurves"])]:
            cb.fcurves.remove(fc)
    for pname, cname, mute in keep["cons"]:
        pb = P.get(pname)
        c = pb.constraints.get(cname) if pb is not None else None
        if c is not None:
            c.mute = mute
    for name, v in keep["bones"].items():
        b = B.get(name)
        if b is not None:
            b.inherit_scale, b.use_inherit_rotation, b.use_local_location = v[0], v[1], v[2]
        pb = P.get(name)
        if pb is not None and len(v) > 3:
            pb.rotation_mode = v[3]
            pb.location, pb.rotation_quaternion, pb.rotation_euler, pb.scale = v[4], v[5], v[6], v[7]
    context.view_layer.update()


CM_FIX_CON = "RISO_ExportCmScale"


def _cm_scale_fix(context, sk, f):
    """cm로 굽는 동안 — 스킨 본마다 월드 스케일에 f(=1/k)를 곱하는 Copy Scale(오프셋·곱)을 잠깐 붙인다.
    리그의 늘림(스케일 애니메이션)은 그대로 살고, 오브젝트 1/k 때문에 생기는 ×k 스케일만 지운다."""
    e = bpy.data.objects.new("RISO_ExportCmScale", None)
    context.scene.collection.objects.link(e)
    e.scale = (f, f, f)
    n = 0
    for pb in sk.pose.bones:
        if not pb.constraints:
            continue                                 # 컨스트레인트 없는 본은 부모를 따름(로컬 ×1)
        c = pb.constraints.new('COPY_SCALE')
        c.name = CM_FIX_CON
        c.target = e
        c.use_offset, c.use_add = True, False
        c.target_space = c.owner_space = 'WORLD'
        n += 1
    context.view_layer.update()
    return e


def _cm_scale_unfix(sk, e):
    for pb in sk.pose.bones:
        c = pb.constraints.get(CM_FIX_CON)
        if c is not None:
            pb.constraints.remove(c)
    try:
        bpy.data.objects.remove(e)
    except ReferenceError:
        pass


def _temp_rename(ob, name):
    """내보내는 동안만 이름 바꾸기 — 같은 이름의 다른 오브젝트는 잠깐 비켜 둔다. [(오브젝트, 원래 이름)]."""
    done = []
    if ob.name == name:
        return done
    other = bpy.data.objects.get(name)
    if other is not None and other.library is None:
        done.append((other, other.name))
        other.name = name + "_RISO_tmp"
    done.append((ob, ob.name))
    ob.name = name
    if ob.name != name:                        # 링크 데이터 등으로 못 바꿈 — 되돌림
        for o, n in reversed(done):
            o.name = n
        return []
    return done


def _key_object_root(context, sk, scene):
    """오브젝트가 엔진의 root 본인 뼈대(골반이 최상위 본, 오브젝트 이름이 Armature가 아님) — 내보내는 동안만
    루트 컨트롤의 움직임을 오브젝트 키로 굽는다. 본은 월드 기준으로 리그를 따르므로 그만큼 오브젝트 기준에서 빠진다."""
    from ...common.link import rig_of
    from ...common.rootinfo import object_root_frames
    got = object_root_frames(context, sk, rig_of(sk), sk.matrix_world.copy(), scene.frame_start, scene.frame_end)
    if got is None:
        return None
    ctrl, mats = got
    ad = sk.animation_data
    keep = {"ctrl": ctrl, "had_ad": ad is not None, "action": ad.action if ad else None,
            "slot": ad.action_slot if ad and ad.action else None, "mode": sk.rotation_mode,
            "basis": sk.matrix_basis.copy()}
    if ad is not None:
        ad.action = None
    sk.rotation_mode = 'QUATERNION'
    prev = None
    for i, f in enumerate(range(scene.frame_start, scene.frame_end + 1)):
        sk.matrix_world = mats[i]
        q = sk.rotation_quaternion.copy()
        if prev is not None:
            q.make_compatible(prev)                            # 한 바퀴 넘게 돌아도 키 사이가 이어지게
            sk.rotation_quaternion = q
        prev = q
        for ch in ("location", "rotation_quaternion", "scale"):
            sk.keyframe_insert(ch, frame=f)
    keep["tmp"] = sk.animation_data.action
    context.view_layer.update()
    return keep


def _unkey_object_root(sk, keep):
    ad = sk.animation_data
    tmp = keep.get("tmp")
    if ad is not None:
        ad.action = keep["action"]
        if keep["action"] is not None and keep["slot"] is not None:
            ad.action_slot = keep["slot"]
    if tmp is not None and tmp.users == 0:
        bpy.data.actions.remove(tmp)
    if not keep["had_ad"] and sk.animation_data is not None and sk.animation_data.action is None:
        sk.animation_data_clear()
    sk.rotation_mode = keep["mode"]
    sk.matrix_basis = keep["basis"]


# ── 엔진 스케일 검사 — 자식이 있는 본의 한 축 스케일(전단이 생겨 엔진에서 자식이 틀어짐) ──────────────
NONUNIFORM_TOL = 0.01


def scan_nonuniform_scale(context, sk, start, end):
    """[(본, 첫 프레임, 끝 프레임, 최대 비율)] — 자식이 있는 스킨 본의 부모 기준 로컬 스케일이 축마다 다른 곳.
    FBX·언리얼은 본마다 이동·회전·스케일만 담아 전단을 못 실으므로 그 아래 자식 본이 틀어진다."""
    scene = context.scene
    cur = scene.frame_current
    P = sk.pose.bones
    targets = [pb for pb in P if pb.bone.children]
    hits = {}
    for f in range(start, end + 1):
        scene.frame_set(f)
        for pb in targets:
            m = pb.matrix if pb.parent is None else pb.parent.matrix.inverted_safe() @ pb.matrix
            s = m.to_scale()
            lo, hi = min(abs(v) for v in s), max(abs(v) for v in s)
            if lo < 1e-9:
                continue
            r = hi / lo
            if r > 1.0 + NONUNIFORM_TOL:
                h = hits.setdefault(pb.name, [f, f, r])
                h[1], h[2] = f, max(h[2], r)
    scene.frame_set(cur)
    return [(n, a, b, r) for n, (a, b, r) in sorted(hits.items(), key=lambda kv: kv[1][0])]


def _export_skeleton(context):
    """내보낼 스킨 뼈대 — Skeleton Analyzer의 아마추어, 없으면 선택한 아마추어(리그를 고르면 그 스킨 뼈대)."""
    from ...common.link import is_rig, skeleton_of
    ob = context.scene.riso.armature
    if ob is None:
        ob = context.active_object
    if ob is None or ob.type != 'ARMATURE':
        return None
    if is_rig(ob):
        ob = skeleton_of(ob)
    return ob if (ob is not None and ob.type == 'ARMATURE' and not is_rig(ob)) else None


class RISO_OT_export_unreal_control_rig(bpy.types.Operator):
    """빌드한 리그를 언리얼 컨트롤릭 빌드 스크립트(.py) 하나로 — Maya판 '언리얼 컨트롤릭 내보내기'와 같은 파일.
    언리얼에서 SkeletalMesh를 선택한 뒤 툴 › Python 스크립트 실행으로 연다."""
    bl_idname = "riso.export_unreal_control_rig"
    bl_label = "Export Unreal Control Rig"
    bl_description = ("빌드한 리그를 읽어, 언리얼에서 그대로 실행하는 컨트롤릭 빌드 스크립트 하나로 저장합니다. "
                      "언리얼에서 SkeletalMesh를 선택한 뒤 툴 › Python 스크립트 실행으로 이 파일을 엽니다. "
                      "언어는 지금 RISO 언어를 따르며 언리얼 빌드 로그도 같은 언어로 나옵니다")
    bl_options = {'REGISTER'}

    filepath: bpy.props.StringProperty(subtype='FILE_PATH')
    filter_glob: bpy.props.StringProperty(default="*.py", options={'HIDDEN'})

    @classmethod
    def poll(cls, context):
        from ..unreal import rig_export as ue
        return ue.find_rig(context)[1] is not None

    def invoke(self, context, event):
        """엔진용 FBX처럼 파일 창 — 처음 폴더는 이번에 마지막으로 저장한 폴더(없으면 바탕화면),
        파일 이름은 .blend 이름 + _RISO_ControlRig.py."""
        import os
        from ..unreal import rig_export as ue
        last = context.window_manager.riso_ui.ue_folder
        folder = bpy.path.abspath(last) if last.strip() and os.path.isdir(bpy.path.abspath(last)) else ue.desktop_folder()
        self.filepath = os.path.join(folder, ue.default_file_name())
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        import os
        from ..unreal import rig_export as ue
        scene = context.scene
        path = bpy.path.abspath(self.filepath) if self.filepath else ""
        if not path:
            path = os.path.join(ue.desktop_folder(), ue.default_file_name())
        elif os.path.isdir(path):
            path = os.path.join(path, ue.default_file_name())
        if not path.lower().endswith(".py"):
            path += ".py"
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        try:
            path, data = ue.export_control_rig_py(context, path)
        except Exception as e:  # noqa: BLE001
            msg = tr("언리얼 컨트롤릭 내보내기 실패: {p0}", p0=e)
            log(scene, msg, "ERROR"); self.report({'ERROR'}, msg)
            return {'CANCELLED'}
        context.window_manager.riso_ui.ue_folder = os.path.dirname(path)     # 다음 파일 창의 처음 폴더
        for line in ue.report_lines(data, path):
            log(scene, line, "WARN" if line.startswith(("경고", "Warning", "警告")) else "INFO")
        self.report({'INFO'}, tr("저장: {p0}", p0=path))
        return {'FINISHED'}


classes = (RISO_OT_lattice_build, RISO_OT_lattice_reset, RISO_OT_open_section, RISO_OT_set_color, RISO_OT_toggle_section, RISO_OT_custom_pick, RISO_OT_custom_bulk, RISO_OT_set_enum, RISO_OT_guide_build, RISO_OT_guide_print, RISO_OT_guide_out_copy, RISO_OT_guide_out_clear, RISO_OT_build_rig, RISO_OT_reset_rig, RISO_OT_save_ctrl, RISO_OT_load_ctrl,
           RISO_OT_ctrl_sections, RISO_OT_guide_pending, RISO_OT_export_engine_fbx,
           RISO_OT_export_unreal_control_rig)


from ...common.i18n import register_class as _i18n_register


def register():
    for c in classes:
        _i18n_register(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
