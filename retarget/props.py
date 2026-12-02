# -*- coding: utf-8 -*-
"""retarget/props.py — Retarget 설정(scene.riso_rt) · 화면 상태(window_manager.riso_rt_ui).
사전 설정 항목·기본값·툴팁은 Maya판 Retarget-Mixamo 탭 · Plugin Setting과 같다."""
import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty,
                       StringProperty)

from ..common.i18n import get_language, tr
from ..common.i18n import register_class as _i18n_register

TABS = (("MANUAL", "설명서", 'HELP', True), ("MIXAMO", "Retarget-Mixamo", 'ANIM', False),
        ("SETTING", "Plugin Setting", 'PREFERENCES', False))          # Maya판 RISO Retarget 탭과 같게
_tab_cache = {}


def _tab_items(self, context):
    lang = get_language()
    if lang not in _tab_cache:
        _tab_cache[lang] = [(k, tr(n) if t else n, tr(n) if t else n, ic, i) for i, (k, n, ic, t) in enumerate(TABS)]
    return _tab_cache[lang]


class RISO_RtRow(bpy.types.PropertyGroup):
    """매핑 표 한 줄(소스 = name | 컨트롤 | 타깃 뼈 | 오차)."""
    ctrl: StringProperty()
    axes: StringProperty()
    bone: StringProperty()
    err: FloatProperty(default=-1.0)


class RISO_RtIssue(bpy.types.PropertyGroup):
    """확인할 항목 한 줄(name = 문장, 앞에 ⚠ 경고 / ✖ 오류)."""


ACTIVE = "__ACTIVE__"                      # 대상 칸 첫 항목: 선택한(활성) RISO 리그를 씀


def editable_rig(ob):
    """리타겟할 수 있는 RISO 컨트롤 리그인지 — 링크 원본·편집 불가 오버라이드는 키를 넣어도 저장되지 않아 뺀다."""
    from ..common.link import is_rig
    if ob is None or ob.type != 'ARMATURE' or not is_rig(ob) or ob.library is not None:
        return False
    ol = ob.override_library
    return ol is None or not ol.is_system_override


def _rig_source(ob):
    """툴팁용 출처 — 레퍼런스면 원본 파일, 아니면 이 파일 + 컬렉션."""
    import os
    ol = ob.override_library
    lib = ol.reference.library if (ol is not None and ol.reference is not None) else None
    src = os.path.basename(bpy.path.abspath(lib.filepath)) if lib is not None else tr("이 파일")
    coll = ob.users_collection[0].name if ob.users_collection else ""
    return "{} · {}".format(src, coll) if coll else src


def _target_items(self, context):
    """Armature 칸 — 첫 항목은 '선택한 리그', 그 아래 지금 장면의 편집 가능한 RISO 컨트롤 리그(한 번에 펼쳐지는 메뉴)."""
    scene = context.scene if context is not None else bpy.context.scene
    items = [(ACTIVE, tr("(선택한 리그)"), tr("선택한(활성) RISO 리그나 그 스킨 뼈대를 씁니다"), 'RESTRICT_SELECT_OFF', 0)]
    if scene is not None:
        for ob in sorted((o for o in scene.objects if editable_rig(o)), key=lambda o: o.name):
            items.append((ob.name, ob.name, _rig_source(ob), 'OUTLINER_OB_ARMATURE', len(items)))
    _target_items.cache = items                # 문자열을 붙잡아 둠(Blender 동적 열거 규칙)
    return items


# 동적 열거는 값을 '목록 순서 번호'로 저장해 리그가 늘고 줄면 다른 리그로 바뀔 수 있다 →
# 실제 값은 리그 이름(target_name)으로 저장하고, 칸(target)은 그 이름을 보여 주기만 한다.
def _target_get(self):
    items = _target_items(self, bpy.context)
    return next((i for i, it in enumerate(items) if it[0] == self.target_name), 0)


def _target_set(self, value):
    items = getattr(_target_items, "cache", None) or _target_items(self, bpy.context)
    self.target_name = items[value][0] if 0 <= value < len(items) and items[value][0] != ACTIVE else ""


class RISO_RtSettings(bpy.types.PropertyGroup):
    # Blender판 전용: Body Rig의 Skeleton Analyzer와 따로, 리타겟할 리그를 여기서 고름(레퍼런스 리그도 분석 없이)
    target_name: StringProperty()                 # 고른 리그 이름(비면 선택한 리그)
    target: EnumProperty(name="Armature", items=_target_items, get=_target_get, set=_target_set,
        description="리타겟할 RISO 리그. 이 장면에서 편집할 수 있는 컨트롤 리그만 보입니다")
    fbx: StringProperty(name="Mixamo FBX", subtype='FILE_PATH')
    clear_keys: BoolProperty(name="Clear existing keys", default=True,
        description='리타겟할 컨트롤 채널에 이미 애니메이션 키가 있으면, 그 키를 지운 뒤 새로 굽습니다.\n끄면: 키가 하나라도 있으면 아무것도 바꾸지 않고 멈춥니다. 기존 애니메이션을 실수로 덮어쓰지 않게 하는 안전장치입니다.\n참고: 지운 키는 Ctrl+Z로 되돌릴 수 있습니다.')
    new_action: BoolProperty(name="New action per motion", default=True,
        description='리타겟할 때마다 FBX 이름으로 새 액션을 만들어 굽고, 리그에 걸려 있던 액션은 NLA 트랙으로 내립니다.\n효과: 여러 모션을 리타겟한 뒤 NLA 에디터에서 겹치고 블렌드(전환)할 수 있습니다. 액션마다 IKFK 값도 함께 담깁니다.\n끄면: 지금 걸린 액션에 그대로 굽습니다(이전 모션은 덮어씀).\n참고: 리타겟 초기화는 리타겟이 만든 액션과 NLA 트랙도 지웁니다.')
    unlock: BoolProperty(name="Unlock FK rotation axes", default=True,
        description='팔꿈치·무릎처럼 한 축만 열려 있는(경첩) FK 컨트롤의 나머지 회전 축 잠금을 풀고, 세 축 모두에 키를 굽습니다.\n왜: 모션캡처의 팔꿈치·무릎은 옆으로도 조금씩 비틀립니다. 잠긴 채로 구우면 그 움직임이 빠져 손·발 위치가 어긋납니다.\n끄면: 잠긴 축은 굽지 않습니다. 경첩 구조를 꼭 유지해야 할 때만 끄십시오.\n참고: 푼 축은 리타겟 뒤에도 풀린 채로 남습니다.')
    ground: BoolProperty(name="Foot ground height", default=True,
        description='소스 캐릭터와 내 캐릭터의 발목 높이 차이만큼 몸 전체를 위아래로 옮겨, 디딘 발이 땅에 정확히 닿게 합니다. FK·IK 모두에 적용됩니다.\n기준: 애니메이션 전체에서 소스 발목이 가장 낮을 때를 땅을 디딘 순간으로 봅니다.\n끄면: 점프·수영·매달리기처럼 발이 땅에 닿지 않는 동작에서는 기준이 틀어지므로 꺼 주십시오.')
    ik: BoolProperty(name="Bake limb IK", default=True,
        description='FK를 굽은 뒤, 팔다리 IK 컨트롤(손·발 끝, 폴벡터)에도 프레임마다 키를 굽습니다. 다리는 소스 발 위치를, 팔은 FK 결과를 따라갑니다.\n효과: 애니메이터가 IKFK를 바꿔 가며 어느 쪽으로든 수정할 수 있습니다.\n끄면: FK에만 굽고 더 빨리 끝납니다. 아래 두 옵션(디딘 발 고정, 끝나면 다리를 IK로)도 함께 꺼집니다.')
    foot_lock: BoolProperty(name="Foot lock", default=True,
        description='발이 땅을 딛고 있는 구간을 스스로 찾아, 그동안 IK 발을 한 점에 고정합니다. 모션캡처에서 생기는 디딤 중 미끄러짐·떨림을 없앱니다.\n판정: 발목이 땅 가까이에 있고 거의 움직이지 않을 때를 디딤으로 봅니다(장면 FPS에 맞춰 환산).\n참고: 구간 앞뒤는 부드럽게 섞이고, 다리가 닿지 못하면 바닥 높이를 유지한 채 필요한 만큼만 미끄러지게 합니다.')
    # 루트 모션 — 소스의 루트 이동(골반에 섞임 / 루트 본)을 누가 받나
    root_motion: EnumProperty(name="Root Motion", default="BODY", items=(
        ("BODY", "몸통에 받기", "루트(마스터) 컨트롤은 기준 자리에 고정하고, 이동은 몸통(COG)이 모두 받습니다(제자리 루트). 소스에 루트 본이 있으면 그 이동도 몸통이 받습니다"),
        ("ROOT", "루트에 받기", "수평 이동(과 방향)은 루트(마스터) 컨트롤이 받고, 높이·흔들림·회전은 몸통(COG)이 받습니다.\n엔진: 뼈대에 root(root 본, 또는 맨 위 노드가 되는 아마추어 오브젝트)가 있으면 root 이동(루트 모션)으로, 없으면 골반 이동으로 나갑니다.\n소스에 루트 본이 있으면 그 궤적을, 없으면 골반 궤적을 바닥에 투영해 씁니다")))
    root_base: EnumProperty(name="Root Base", default="CURRENT", items=(
        ("CURRENT", "현 위치", "루트(마스터) 컨트롤을 지금 위치·방향 그대로 기준으로 씁니다(사용자가 옮긴 값)"),
        ("ORIGIN", "원점(월드 오리진)", "루트(마스터) 컨트롤을 원점(0,0,0)·회전 0에 두고 리타겟합니다")))
    root_yaw: BoolProperty(name="Root Yaw", default=True,
        description="루트(마스터)에 받기일 때 진행 방향 회전(Yaw — 위쪽 축 회전, 언리얼 rZ · 유니티 rY)도 루트(마스터)가 받습니다.\n골반 궤적을 쓸 때는 걸음마다 생기는 골반 좌우 흔들림을 자동으로 부드럽게 해서 넣습니다")
    leg_ik: BoolProperty(name="Legs to IK", default=True,
        description='리타겟이 끝나면 다리의 IKFK를 IK(1)로, 팔은 FK(0)로 둡니다.\n왜: 다리는 발이 땅에 붙는 IK가, 팔은 휘두르는 동작이 자연스러운 FK가 수정하기 좋습니다.\n끄면: 다리도 FK(0)로 둡니다. 두 방식 모두 키는 구워져 있으므로 언제든 바꿀 수 있습니다.')
    unwind: BoolProperty(name="Unwind rotations", default=True,
        description='이 플러그인에서 말하는 공회전은, 자세는 같은데 회전 값만 360°의 배수만큼 더 돌아가 있는 상태입니다.\n하는 일: 리타겟이 구운 컨트롤의 회전 곡선마다, 곡선 전체가 떠 있는 360°의 배수만 한 번에 내립니다(369.6° → 9.6°). 키 사이 간격은 그대로라 동작은 프레임 단위로 같습니다.\n끄면: 구운 값을 그대로 둡니다.')
    timeline: BoolProperty(name="Fit timeline", default=True,
        description='재생 구간(타임라인 Start·End)을 불러온 애니메이션 길이에 맞춥니다.\n끄면: 지금 재생 구간을 그대로 둡니다.')
    keep_source: BoolProperty(name="Keep source", default=False,
        description='리타겟이 끝난 뒤에도 불러온 소스 스켈레톤(지금은 Mixamo)을 장면에 남깁니다. 내 캐릭터와 겹쳐서 동작을 비교할 때 씁니다.\n참고: 소스는 RISO_RT_SRC_GRP 아래에 있으며, 확인이 끝나면 직접 지워 주십시오. 기본은 꺼짐(리타겟 뒤 자동 삭제)입니다.')
    rows: CollectionProperty(type=RISO_RtRow)
    index: IntProperty(default=0, update=lambda self, context: _on_row(self, context))
    issues: CollectionProperty(type=RISO_RtIssue)
    done: StringProperty()                          # "dry" · "run" · ""


def _on_row(st, context):
    """매핑 표의 행을 누르면 그 컨트롤만 선택(포즈 모드) — 그래프 에디터에 그 곡선이 바로 보이게(Maya판과 같음)."""
    from .ops import select_row_ctrl
    select_row_ctrl(context, st)


class RISO_RtUIState(bpy.types.PropertyGroup):
    tab: EnumProperty(name="Retarget Tab", items=_tab_items, default=1)
    # 실행 중 진행(창 상태라 파일에 남지 않음 — 중간에 꺼져도 다음엔 깨끗하게)
    running: BoolProperty(default=False)
    progress: FloatProperty(default=0.0, min=0.0, max=1.0)
    stage: StringProperty()
    count: StringProperty()


classes = (RISO_RtRow, RISO_RtIssue, RISO_RtSettings, RISO_RtUIState)


def register():
    for c in classes:
        _i18n_register(c)
    bpy.types.Scene.riso_rt = PointerProperty(type=RISO_RtSettings)
    bpy.types.WindowManager.riso_rt_ui = PointerProperty(type=RISO_RtUIState)


def unregister():
    del bpy.types.WindowManager.riso_rt_ui
    del bpy.types.Scene.riso_rt
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
