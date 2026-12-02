# -*- coding: utf-8 -*-
# SPDX-License-Identifier: GPL-3.0-or-later
"""RISO Rig (리깅하는 소리) — Blender판.
폴더: common/(모듈 공용) · body_rig/(Body Rig 모듈) · retarget/(Retarget 모듈). 모듈끼리는 common만 통해 이어짐."""

# ── 다시 불러오기 ──
# 아래는 보조 장치: Blender 5.0의 Reload Scripts(F3)는 이 __init__.py의 수정 시각이
# 바뀌었을 때만 패키지를 importlib.reload 한다. 그때는 하위 모듈이 옛 것으로 남으므로,
# 두 번째 실행부터 하위 모듈을 "의존받는 쪽 → 의존하는 쪽" 순서로 다시 읽는다.
# 새 모듈 파일을 추가하면 이 목록에도 넣어야 한다.
_RELOAD_ORDER = (
    # common — 모듈 공용
    "common", "common.i18n_en", "common.i18n_ja", "common.i18n", "common.link", "common.log", "common.ui",
    "common.props", "common.selorder",
    # body_rig — Body Rig 모듈
    "body_rig.core.skeleton_analyzer", "body_rig.core.bone_reader", "body_rig.core.normalizer",
    "body_rig.core.build.shape_data", "body_rig.core.build.shapes", "body_rig.core.build.colors",
    "body_rig.core.build.naming", "body_rig.core.build.keys", "body_rig.core.build.engine",
    "body_rig.core.build.guides", "body_rig.core.build.parts.root", "body_rig.core.build.parts.spine",
    "body_rig.core.build.parts.head", "body_rig.core.build.parts.fk", "body_rig.core.build.parts.reverse_foot",
    "body_rig.core.build.parts.limb_ik", "body_rig.core.build.parts.finger", "body_rig.core.build.parts.set_ctrls",
    "body_rig.core.addbone", "body_rig.core.rig_checker", "body_rig.core.lattice_deform",
    "body_rig.core.skeleton_builder", "body_rig.core.manifest", "body_rig.core.build.manifest_collect",
    "body_rig.versioning", "body_rig.props",
    "body_rig.ops.analyze_ops", "body_rig.ops.dev_ops", "body_rig.ops.build_ops", "body_rig.ops.test_ops", "body_rig.ops.addbone_ops",
    "body_rig.ops.util_ops",
    "body_rig.ui.ctrl_layout", "body_rig.ui.swatches", "body_rig.ui.manual_content", "body_rig.ui.panels",
    # retarget — Retarget 모듈
    "retarget.core.naming", "retarget.core.mathutil", "retarget.core.fbxinfo", "retarget.core.logic",
    "retarget.core.run", "retarget.props", "retarget.manual", "retarget.ops", "retarget.ui",
    # picker — Picker 모듈(코어는 Maya판 그대로)
    "picker.i18n.strings", "picker.i18n", "picker.core.model", "picker.core.naming", "picker.core.fileio",
    "picker.core.selection_rules", "picker.core.background", "picker.riso.reader", "picker.riso.template",
    "picker.riso.sync", "picker.riso.reference", "picker.detector", "picker.view", "picker.session", "picker.bridge",
    "picker.resources", "picker.props", "picker.ops", "picker.edit", "picker.script", "picker.settings", "picker.manual", "picker.canvas", "picker.header", "picker.ui",
    # 메인 패널(모듈 탭) — 맨 끝
    "common.panel",
)
if "_reload_count" in locals():
    import importlib
    import sys
    for _name in _RELOAD_ORDER:
        _mod = sys.modules.get(f"{__package__}.{_name}")
        if _mod is not None:
            importlib.reload(_mod)
    _reload_count += 1  # noqa: F821
else:
    _reload_count = 0

import bpy
from bpy.props import BoolProperty, EnumProperty

from .common import i18n, selorder
from .common import props as common_props
from .common import panel as common_panel
from .body_rig import props, versioning
from .body_rig.ops import analyze_ops, dev_ops, build_ops, addbone_ops, util_ops
from .body_rig.ops import test_ops
from .body_rig.ui import swatches, panels
from .retarget import props as rt_props
from .retarget import ops as rt_ops
from .retarget import ui as rt_ui
from .picker import props as pk_props
from .picker import canvas as pk_canvas
from .picker import ops as pk_ops
from .picker import header as pk_header
from .picker import edit as pk_edit
from .picker import script as pk_script
from .picker import settings as pk_settings


def _on_up_axis(self, context):
    """업벡터를 바꿨을 때 — 이미 ① 계층 검사를 했으면 다시 하라고 안내(Maya판과 같은 경고)."""
    try:
        st = context.scene.riso
        if st.hierarchy.checked:
            from .common.log import log
            log(context.scene, i18n.tr("업벡터 설정을 바꿨습니다 — 이미 분석한 결과엔 반영되지 않습니다. ① 계층 검사부터 다시 해 주십시오"), "WARN")
    except (AttributeError, ImportError):
        pass


def _on_language(self, context):
    i18n.set_language(self.language)
    # 툴팁(속성·연산자 설명)은 등록할 때 번역되므로, 한 박자 뒤 RISO 클래스를 다시 등록해 바로 반영한다
    # (이 업데이트 함수 안에서 바로 하면 자기 클래스를 지우게 되어 타이머로 미룬다)
    if not bpy.app.timers.is_registered(_reregister_for_language):
        bpy.app.timers.register(_reregister_for_language, first_interval=0.05)
    props._tab_items_cache.clear()
    rt_props._tab_cache.clear()
    for win in context.window_manager.windows:
        for area in win.screen.areas:
            area.tag_redraw()


class RISO_Preferences(bpy.types.AddonPreferences):
    bl_idname = __package__

    language: EnumProperty(
        name="Language",
        items=[(c, n, "") for c, n in i18n.LANGUAGES],
        default=i18n.DEFAULT,
        update=_on_language,
    )
    picker_dock: EnumProperty(
        name="Picker Dock",
        items=[("CHANNEL", "Properties Top", ""), ("PROPS_LEFT", "Properties Left", ""), ("FLOAT", "Float", "")],
        default="CHANNEL",                       # Maya판 기본(채널 박스 옆) — Blender는 Properties 위
    )
    picker_addbone_visible: BoolProperty(name="Picker: Addbone Visible", default=True)   # 새 피커 기본값(마지막 값)
    # 최상위 노드 업벡터(Maya판 optionVar RISO_UpAxis) — 마지막 선택을 기억
    up_axis: EnumProperty(
        name="Up Axis",
        items=[("Z", "Z — Unreal", ""), ("Y", "Y — Unity", "")],
        default="Z",
        description="최상위 노드의 업벡터. Z(Unreal)는 내보낸 FBX에서 최상위 노드의 로컬 Z가 위, Y(Unity)는 회전 없음. ③ 일반화의 root 본·언리얼 IK 본과 엔진용 FBX 내보내기에 적용됩니다. 스켈레톤 분석 전에 정해 주십시오",
        update=lambda self, context: _on_up_axis(self, context),
    )
    # 굽힘 축(세컨더리) — ③에서 팔꿈치·무릎·손가락 등이 어느 로컬 축으로 굽을지. 기본 +X(지금과 같음)
    bend_axis: EnumProperty(
        name="Bend Axis",
        items=[("PX", "+X", ""), ("NX", "−X", ""), ("PZ", "+Z", ""), ("NZ", "−Z", "")],
        default="PX",
        description="③ 일반화에서 팔꿈치·무릎·손가락 등이 굽는 로컬 축. 뼈 방향(Y)은 그대로이고 roll만 바뀝니다. FK 회전 값의 축이 바뀌므로 스켈레톤 분석 전에 정해 주십시오",
        update=lambda self, context: _on_up_axis(self, context),
    )

    def draw(self, context):
        self.layout.prop(self, "language")
        self.layout.label(text=i18n.tr("언어를 바꾸면 툴팁도 바로 바뀝니다"), icon='INFO')


# 등록 순서: 공용 → Body Rig → Retarget → 메인 패널(모듈 탭)
_modules = (common_props, selorder,
            props, versioning, analyze_ops, dev_ops, build_ops, test_ops,
            addbone_ops, util_ops, swatches, panels,
            rt_props, rt_ops, rt_ui,
            pk_props, pk_ops, pk_edit, pk_script, pk_settings, pk_canvas, pk_header,
            common_panel)


# Windows 시스템 콘솔: Blender가 C로 찍는 로그(operator 보고 등)는 UTF-8 바이트인데, 한국어 Windows 콘솔은
# CP949로 읽어 글자가 깨진다(Python print는 유니코드로 써서 멀쩡). 콘솔 출력 코드 페이지를 UTF-8(65001)로 —
# 등록 해제 때 원래 값으로 되돌린다. Windows가 아니거나 콘솔이 없으면 아무것도 하지 않는다.
_console_cp = None


def _console_utf8(on: bool):
    global _console_cp
    import sys
    if sys.platform != "win32":
        return
    try:
        import ctypes
        k32 = ctypes.windll.kernel32
        if on:
            cp = k32.GetConsoleOutputCP()
            if cp and cp != 65001 and k32.SetConsoleOutputCP(65001):
                _console_cp = cp
        elif _console_cp:
            k32.SetConsoleOutputCP(_console_cp)
            _console_cp = None
    except (AttributeError, OSError):
        pass


def _reregister_for_language():
    """언어 변경 뒤: 모듈·환경설정 클래스를 다시 등록(장면 데이터·환경설정 값은 Blender가 보존)."""
    try:
        for m in reversed(_modules):
            m.unregister()
        bpy.utils.unregister_class(RISO_Preferences)
        i18n.register_class(RISO_Preferences)
        for m in _modules:
            m.register()
        props._tab_items_cache.clear()
        rt_props._tab_cache.clear()
        for win in bpy.context.window_manager.windows:
            for area in win.screen.areas:
                area.tag_redraw()
    except Exception as e:  # noqa: BLE001
        print("[RISO] 언어 변경 후 다시 등록 실패:", e)
    return None


def register():
    _console_utf8(True)
    i18n.register_class(RISO_Preferences)            # 속성 설명을 지금 언어로(언어를 바꾸면 다시 등록)
    try:
        i18n.set_language(bpy.context.preferences.addons[__package__].preferences.language)
    except Exception:  # noqa: BLE001
        i18n.set_language(i18n.DEFAULT)
    for m in _modules:
        m.register()


def unregister():
    for m in reversed(_modules):
        m.unregister()
    bpy.utils.unregister_class(RISO_Preferences)
    _console_utf8(False)
