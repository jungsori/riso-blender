# -*- coding: utf-8 -*-
"""
props.py — Blender판 데이터 모델.

  WindowManager.riso_ui  : 저장 안 되는 화면 상태(탭)
  Scene.riso             : .blend에 저장되는 대상·분석 결과·로그
"""
import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty,
                       FloatVectorProperty, IntProperty, PointerProperty, StringProperty)

from ..common.i18n import tr, get_language


# ── 탭 (동적 Enum — 번역 문구를 쓰려면 반환 목록을 계속 붙잡아 둬야 한다) ──
# 탭 이름은 Maya판 addTab과 같게 — 설명서만 번역, 나머지는 영어 이름 그대로(Maya판도 tr 없음)
TABS = (
    ("MANUAL",   "설명서",             'HELP',                 True),
    ("BUILDER",  "Skeleton Builder",   'BONE_DATA',            False),
    ("ANALYZER", "Skeleton Analyzer",  'VIEWZOOM',             False),
    ("CTRL",     "Ctrl Builder",       'OUTLINER_OB_ARMATURE', False),
    ("SETTING",  "Plugin Setting",     'PREFERENCES',          False),
)
_tab_items_cache = {}


def _tab_items(self, context):
    lang = get_language()
    if lang not in _tab_items_cache:
        _tab_items_cache[lang] = [
            (key, tr(label) if trans else label, tr(label) if trans else label, icon, i)
            for i, (key, label, icon, trans) in enumerate(TABS)
        ]
    return _tab_items_cache[lang]


class RISO_PanelOpen(bpy.types.PropertyGroup):
    """CTRL Build 섹션 하나의 열림 상태(name = 섹션 id). WindowManager에 두어 Undo·파일에 안 남김."""
    open: BoolProperty(default=False)


class RISO_UIState(bpy.types.PropertyGroup):
    tab: EnumProperty(name="Tab", items=_tab_items, default=2)
    panels: CollectionProperty(type=RISO_PanelOpen)
    # 설명서 '지원하는 스켈레톤' — 표만 바꿈(장면에 뼈를 만들지 않음)
    skel_style: EnumProperty(name="Name Style", default="RECOMMENDED", items=(
        ("RECOMMENDED", "추천 네이밍", "관절·세그먼트를 섞은 RISO 추천 이름(upperArm · lowerArm · hand / thigh · calf · foot)"),
        ("JOINT", "관절 네이밍", "Mixamo · 3ds Max Biped를 ③에서 정리한 이름(upperArm · foreArm · toe)"),
        ("SEGMENT", "세그먼트 네이밍", "언리얼 매니킨 이름(upperarm · lowerarm · ball)")))
    skel_spines: EnumProperty(name="Spine", default="3", items=(
        ("3", "spine 3개 (Only FK)", "기본 — Mixamo · UE4 매니킨 등"),
        ("5", "spine 5개 (IK+FK)", "UE5 매니킨 등 — Spine IK · Set이 만들어집니다")))
    skel_case: EnumProperty(name="Case", default="CAMEL", items=(
        ("CAMEL", "camelCase", "upperArm_l"),
        ("PASCAL", "PascalCase", "UpperArm_L"),
        ("SNAKE", "snake_case", "upper_arm_l"),
        ("UPPER", "UPPER_CASE", "UPPERARM_L")))
    skel_sel: StringProperty(name="Selected", default="")      # 트리에서 고른 줄(표 키) — 그림의 그 관절 점을 강조
    # 언리얼 컨트롤릭 내보내기 — 이번 Blender 실행에서 마지막으로 저장한 폴더(파일 창의 처음 폴더, 창 상태라 저장 안 됨)
    ue_folder: StringProperty(name="Folder", default="", subtype='DIR_PATH', options={'HIDDEN', 'SKIP_SAVE'})


# ── 분석 결과 ──
class RISO_Name(bpy.types.PropertyGroup):
    """name 하나만 쓰는 문자열 항목(본 이름 목록용)."""


class RISO_Component(bpy.types.PropertyGroup):
    # name(내장) = "{side}_{comp_name}" 키
    comp_type: StringProperty()
    side: StringProperty()
    comp_name: StringProperty()
    confidence: FloatProperty()
    notes: StringProperty()
    enabled: BoolProperty(default=True)
    has_weights: BoolProperty(default=True)   # 트위스트: 스킨 웨이트가 있는가(없으면 컨트롤을 만들지 않음 — Maya판과 같음)
    joints: CollectionProperty(type=RISO_Name)
    sub_joints: CollectionProperty(type=RISO_Name)
    joints_index: IntProperty()


class RISO_Hierarchy(bpy.types.PropertyGroup):
    """HierarchyCheckResult 1:1 대응. Optional[str]의 None은 빈 문자열."""
    checked: BoolProperty(default=False)
    root: StringProperty()
    cog: StringProperty()
    pelvis: StringProperty()
    root_exists: BoolProperty()
    cog_exists: BoolProperty()
    pelvis_exists: BoolProperty()
    use_root: BoolProperty(default=True)
    use_cog: BoolProperty(default=True)
    use_pelvis: BoolProperty(default=True)
    lineage_detected: BoolProperty()
    has_cog: EnumProperty(items=[("UNKNOWN", "?", ""), ("YES", "Yes", ""), ("NO", "No", "")],
                          default="UNKNOWN")
    root_is_null: BoolProperty()
    root_pelvis_same_node: BoolProperty()
    root_cog_same_node: BoolProperty()
    global_scale_target: StringProperty()
    global_scale_target_is_root: BoolProperty()
    global_scale_target_locked: BoolProperty()
    global_scale_on: BoolProperty(default=True)
    is_mixamo: BoolProperty()
    mixamo_orient_done: BoolProperty()


# ── CTRL Build 설정: 컨트롤 셰이프·색 한 칸 = 항목 하나(name = Maya판과 같은 키) ──
_shape_items_cache = {}


def _shape_items(self, context):
    from .core.build.shape_data import SHAPE_PRESETS
    from .core.build.shapes import all_shape_names
    preset = self.preset
    if preset not in _shape_items_cache:
        # 전용 목록이 없는 칸은 Maya판 기본 셰이프 7종(_PRESET_NAMES)
        names = SHAPE_PRESETS.get(preset) or ["circle", "square", "cube", "sphere", "arrow", "cross", "diamond"]
        _shape_items_cache[preset] = [(n, n, "") for n in names]
    return _shape_items_cache[preset]


def _custom_poll(self, ob):
    """사용자 지정에 쓸 수 있는 오브젝트 — 커브·메시(RISO 위젯 제외)."""
    return ob.type in {'CURVE', 'MESH'} and not ob.name.startswith("WGT-RISO")


class RISO_CtrlShape(bpy.types.PropertyGroup):
    label: StringProperty()
    preset: StringProperty()          # 고를 수 있는 셰이프 목록의 키(Maya판 _SHAPE_PRESETS)
    comp: StringProperty()            # 이 칸이 속한 컴포넌트 키("L_arm" 등), Master는 ""
    shape: EnumProperty(name="Shape", items=_shape_items)
    # Maya판 ShapeSelector: 사전 등록 / 사용자 지정(커브 이름 → Blender는 커브·메시 오브젝트)
    mode: EnumProperty(name="Mode", default='PRESET', items=(
        ('PRESET', "Preset", ""), ('CUSTOM', "Custom", "")))
    custom: PointerProperty(name="Custom", type=bpy.types.Object, poll=_custom_poll)
    per_joint: BoolProperty(name="Per Joint", default=False)    # 셰이프 개별 지정(사용자 지정에서만)
    color: FloatVectorProperty(name="Color", subtype='COLOR', size=3, min=0.0, max=1.0,
                               default=(1.0, 1.0, 0.0))


from ..common.props import RISO_LogLine  # noqa: E402 — 로그 줄 형식은 공용(Guide 위치 출력도 같은 형식)


PLATFORMS = (("MIXAMO", "Mixamo"), ("TRIPO", "Tripo"), ("CUSTOM", "Custom"),
             ("BIPED", "3ds Max Biped"),
             ("GAME", "Game Asset"))              # 끝에 붙임 — 파일엔 번호로 저장돼 앞 순서를 바꾸면 기존 값이 밀림


def _game_items():
    from .core.game_assets import GAMES
    return [(k, n, "") for k, n, _m in GAMES]


_GAME_ITEMS = _game_items()                        # Blender는 목록을 붙잡아 둬야 한다(함수 목록이면 글자가 깨질 수 있음)


def _on_platform(self, context):
    # 고른 소스를 아마추어에도 적어 둔다 — ①을 다시 해도 사용자의 선택이 유지되게
    if self.armature is not None:
        self.armature["riso_platform"] = self.platform.lower()
        if self.platform == "GAME":                 # 게임 에셋 — 어떤 게임인지도 같이
            from .core.game_assets import MARK_GAME
            self.armature[MARK_GAME] = self.game_asset.lower()
        from .core.normalizer import orient_done_for
        self.hierarchy.mixamo_orient_done = orient_done_for(self.armature, self.platform.lower())


def _on_game(self, context):
    if self.armature is not None and self.platform == "GAME":
        from .core.game_assets import MARK_GAME
        self.armature[MARK_GAME] = self.game_asset.lower()


def _apply_in_front(st):
    """이미 빌드된 리그에도 바로 반영."""
    arm = st.armature
    from .core.build import engine as _eng
    rig = _eng.rig_of(arm) if arm is not None else None
    if rig is not None:
        rig.show_in_front = st.rig_in_front


def _poll_armature(self, obj):
    # 컨트롤 리그(빌드가 만든 *_RIG)는 고를 수 없음 — 분석·빌드 대상은 항상 스킨 뼈대
    return obj.type == 'ARMATURE' and "riso_skeleton" not in obj.keys()


class RISO_TwistRatio(bpy.types.PropertyGroup):
    """다리 트위스트 롤 비율 한 칸(Maya판 Leg Twist 섹션 본별 칸). name = 뼈 이름, 종아리 롤 칸은 '<종아리>__roll'."""
    value: FloatProperty(name="Ratio", default=0.0, min=0.0, max=1.0, precision=4, step=1)


def _skb2_sync(self, context):
    from .core import skeleton_builder as sb
    sb.sync_rows(context.scene.riso)


def _skb2_parent_pick(self, context):
    """부모를 이름으로 고르면 바뀌지 않는 열쇠로 저장(이름 규칙이 바뀌어도 유지)."""
    if self.get("_sync"):
        return
    from .core import skeleton_builder as sb
    st = context.scene.riso
    s = sb.skb2_settings(st)
    lists = sb.key_lists(s)
    by_name = {sb.display_name(k, s): k for sec in sb.SECTIONS for k, _dp in lists[sec]}
    self.parent_key = by_name.get(self.parent_name, "None") if self.parent_name else "None"
    self.parent_custom = True                       # 직접 고른 부모 — 설정이 바뀌어도 유지


class RISO_SkbRow(bpy.types.PropertyGroup):
    """Skeleton Builder 관절 한 줄(Maya판 _skel2 행) — name = 지금 표시 이름, key = 바뀌지 않는 열쇠."""
    key: StringProperty()
    section: StringProperty()
    create: BoolProperty(name="Create", default=True)
    guide: PointerProperty(type=bpy.types.Object, name="Guide")
    parent_on: BoolProperty(name="Parent", default=True)
    parent_key: StringProperty(default="None")
    parent_name: StringProperty(name="Parent", update=_skb2_parent_pick)
    parent_custom: BoolProperty(default=False)      # False = 기본 부모를 따름(마디 수가 바뀌면 새 기본값으로)


def _skb3_sync(self, context):
    from .core import skeleton_builder as sb
    sb.sync_chains(context.scene.riso)


def _skb3_parent_pick(self, context):
    """부모를 이름으로 고르면 열쇠로 저장 — 체인 관절은 '번호_마디', 기존 뼈는 'bone:이름'."""
    if self.get("_sync"):
        return
    from .core import skeleton_builder as sb
    st = context.scene.riso
    by_name = {}
    for ch in st.skb3_chains:
        u = sb.chain_unique(st, ch)
        for j in range(1, ch.count + 1):
            by_name[f"{u}_{j}"] = f"{ch.uid}_{j}"
    if not self.parent_name:
        self.parent_key = "None"
    elif self.parent_name in by_name:
        self.parent_key = by_name[self.parent_name]
    else:
        self.parent_key = sb.BONE_PREFIX + self.parent_name
    self.parent_custom = True


class RISO_SkbRow3(bpy.types.PropertyGroup):
    """Bone Builder 관절 한 줄 — key = '체인번호_마디'(바뀌지 않음), section = 체인 번호."""
    key: StringProperty()
    section: StringProperty()
    create: BoolProperty(name="Create", default=True)
    guide: PointerProperty(type=bpy.types.Object, name="Guide")
    parent_on: BoolProperty(name="Parent", default=True)
    parent_key: StringProperty(default="None")
    parent_name: StringProperty(name="Parent", update=_skb3_parent_pick)
    parent_custom: BoolProperty(default=False)


class RISO_SkbChain(bpy.types.PropertyGroup):
    """Bone Builder 체인 — 이름·개수·펼침. uid는 지워도 다른 체인과 섞이지 않게 하는 번호."""
    uid: IntProperty()
    count: IntProperty(name="Count", default=5, min=1, max=100, update=_skb3_sync)
    expanded: BoolProperty(default=True)


class RISO_SceneSettings(bpy.types.PropertyGroup):
    # .blend 안 데이터 구조 번호 — versioning.py가 관리(0 = 아직 찍히지 않음)
    data_version: IntProperty(default=0)
    twist_ratios: CollectionProperty(type=RISO_TwistRatio)

    armature: PointerProperty(type=bpy.types.Object, poll=_poll_armature,
                              name="Armature")
    root_bone: StringProperty(name="Root")
    platform: EnumProperty(
        name="Platform", items=[(k, n, "") for k, n in PLATFORMS], default="CUSTOM",
        description="감지가 틀리면 여기서 소스를 바꿔 주십시오.", update=_on_platform)
    game_asset: EnumProperty(
        name="Game", items=_GAME_ITEMS, default=_GAME_ITEMS[0][0],
        description="게임 에셋의 게임을 고릅니다. 바꾼 뒤에는 ① 계층 검사부터 다시 실행해 주십시오.",
        update=_on_game)
    global_scale_on: BoolProperty(name="Global Scale", default=True)
    weighted_bones: StringProperty(options={'HIDDEN'})   # 웨이트가 실린 뼈 이름(줄바꿈) — ②·빌드 때 갱신, 패널은 이것만 읽음
    strip_def_prefix: BoolProperty(name="Strip Deform Prefix", default=True,
        description="① 계층 검사 때 스킨 본 이름 앞의 DEF- · Def_ · def. · Deform_ 같은 접두사를 지웁니다(본 이름과 버텍스 그룹을 함께 바꿈)")

    hierarchy: PointerProperty(type=RISO_Hierarchy)
    components: CollectionProperty(type=RISO_Component)
    components_index: IntProperty()
    scan_done: BoolProperty(default=False)   # ② 실행 여부(0개 결과와 "분석 전"을 구분)
    ctrl_shapes: CollectionProperty(type=RISO_CtrlShape)
    # ── M1 계층 컨트롤 옵션 (Maya판 Root·COG·Pelvis 섹션, Plugin Setting) ──
    root_sub: BoolProperty(name="Root Sub Ctrl", default=True)
    cog_sub: BoolProperty(name="COG Sub Ctrl", default=True)
    pelvis_cog: BoolProperty(name="COG Option", default=True,
                             description="COG 뼈가 없는 리그에서 Pelvis 위치에 COG 컨트롤을 끼웁니다")
    pelvis_cog_sub: BoolProperty(name="COG Sub Ctrl", default=True)
    # Spine Set_CTRL IKFK 속성 타입(Maya판 _add_transition_attr(…, "spine"))
    spine_ik_type: EnumProperty(name="Spine IKFK Type", default='FLOAT', items=(
        ('FLOAT', "Float", ""), ('INTEGER', "Integer", "")))
    head_align: EnumProperty(name="Head Align", default='BONE', items=(
        ('BONE', "뼈 방향 배치", ""), ('WORLD', "World Origin 정렬", "")))
    spine_align: EnumProperty(name="Spine Align", default='BONE', items=(
        ('BONE', "뼈 방향 배치", ""), ('WORLD', "World Origin 정렬", "")))
    pelvis_align: EnumProperty(name="Pelvis Align", default='BONE', items=(
        ('BONE', "뼈 방향 배치", ""), ('WORLD', "World Origin 정렬", "")))
    hierarchy_naming: EnumProperty(name="Hierarchy Naming", default='STRUCT', items=(
        ('STRUCT', "Structure", "root-COG 또는 root-pelvis — 원래 뼈 이름을 그대로 승계"),
        ('MASTER', "Master-root", "최상위를 Master_CTRL, 그 아래를 root_CTRL로")))
    # ── Plugin Setting (Maya판 순서·기본값) ──
    spine_primary: EnumProperty(name="Spine Primary", default='BROADCAST', description="Blender판은 아직 기능이 연결되지 않았습니다(M5에서 연결 예정)", items=(
        ('BROADCAST', "브로드캐스트 (기본값)", ""), ('PER_JOINT', "관절별 독립 감지", "")))
    spine_secondary: EnumProperty(name="Spine Secondary", default='WORLD_UP', description="Blender판은 아직 기능이 연결되지 않았습니다(M5에서 연결 예정)", items=(
        ('WORLD_UP', "방식1 — 월드업 기준 (기본값)", ""), ('SIDE_VEC', "방식2 — side_vec 기준(primary×월드업)", "")))
    leg_primary: EnumProperty(name="Leg Primary", default='BROADCAST', description="Blender판은 아직 기능이 연결되지 않았습니다(M5에서 연결 예정)", items=(
        ('BROADCAST', "브로드캐스트 (기본값)", ""), ('PER_JOINT', "관절별 독립 감지", "")))
    leg_secondary: EnumProperty(name="Leg Secondary", default='WORLD_UP', description="Blender판은 아직 기능이 연결되지 않았습니다(M5에서 연결 예정)", items=(
        ('WORLD_UP', "방식1 — 월드업 기준 (기본값)", ""), ('SIDE_VEC', "방식2 — side_vec 기준(primary×월드업)", "")))
    arm_primary: EnumProperty(name="Arm Primary", default='BROADCAST', description="Blender판은 아직 기능이 연결되지 않았습니다(M5에서 연결 예정)", items=(
        ('BROADCAST', "브로드캐스트 (기본값)", ""), ('PER_JOINT', "관절별 독립 감지", "")))
    arm_secondary: EnumProperty(name="Arm Secondary", default='WORLD_UP', description="Blender판은 아직 기능이 연결되지 않았습니다(M5에서 연결 예정)", items=(
        ('WORLD_UP', "방식1 — 월드업 기준 (기본값)", ""), ('SIDE_VEC', "방식2 — side_vec 기준(primary×월드업)", "")))
    spine_axis_manual: BoolProperty(name="Spine Manual", default=False, description="Blender판은 아직 기능이 연결되지 않았습니다(M5에서 연결 예정)")
    spine_axis_individual: BoolProperty(name="Spine Individual", default=False, description="Blender판은 아직 기능이 연결되지 않았습니다(M5에서 연결 예정)")
    leg_axis_manual: BoolProperty(name="Leg Manual", default=False, description="Blender판은 아직 기능이 연결되지 않았습니다(M5에서 연결 예정)")
    leg_axis_individual: BoolProperty(name="Leg Individual", default=False, description="Blender판은 아직 기능이 연결되지 않았습니다(M5에서 연결 예정)")
    arm_axis_manual: BoolProperty(name="Arm Manual", default=False, description="Blender판은 아직 기능이 연결되지 않았습니다(M5에서 연결 예정)")
    arm_axis_individual: BoolProperty(name="Arm Individual", default=False, description="Blender판은 아직 기능이 연결되지 않았습니다(M5에서 연결 예정)")
    thigh_ik_ctrl: BoolProperty(name="Thigh IK CTRL", default=True)
    calf_ik_ctrl: BoolProperty(name="Calf IK CTRL", default=True)
    upperarm_ik_ctrl: BoolProperty(name="UpperArm IK CTRL", default=True)
    # Finger 섹션(Maya판): Finger Anim CTRL 생성·위치·정렬(사용자 지정 셰이프일 때)
    # 애드본 UI 상태(그룹 묶기·독립 그룹·Set_CTRL 생성·세부 그룹·세부 키 IK) — core/addbone.py가 JSON으로 읽고 씀
    addbone_state: StringProperty(default="{}")
    finger_ik_L: BoolProperty(name="Finger IK", default=False)
    finger_ik_R: BoolProperty(name="Finger IK", default=False)
    finger_anim_L: BoolProperty(name="Finger Anim CTRL", default=True)
    finger_anim_R: BoolProperty(name="Finger Anim CTRL", default=True)
    finger_anim_place_L: EnumProperty(name="Finger Anim Place", default='HAND', items=(
        ('HAND', "중지 끝", ""), ('SET', "hand_Set_CTRL 위", "")))
    finger_anim_place_R: EnumProperty(name="Finger Anim Place", default='HAND', items=(
        ('HAND', "중지 끝", ""), ('SET', "hand_Set_CTRL 위", "")))
    finger_anim_align_L: EnumProperty(name="Finger Anim Align", default='WORLD', items=(
        ('WORLD', "World", ""), ('HAND', "손 기준", "")))
    finger_anim_align_R: EnumProperty(name="Finger Anim Align", default='WORLD', items=(
        ('WORLD', "World", ""), ('HAND', "손 기준", "")))
    lowerarm_ik_ctrl: BoolProperty(name="LowerArm IK CTRL", default=True)
    ik_length_offset: BoolProperty(name="IK Length Offset", default=False)
    squash_enabled: BoolProperty(name="Squash", default=False)
    ik_volume_offset: BoolProperty(name="IK Volume Offset", default=False)
    lockknee_pv_scale: BoolProperty(name="LockKnee/Elbow PV Scale", default=False)
    # Maya판 LowerArm_FK / Calf_FK 회전 축 설정 — 자동: 굽힘 축만 열고 나머지 회전 잠금
    lowerarm_rot_axis_L: EnumProperty(name="LowerArm_FK(L) Rotate Axis", default='AUTO', items=(
        ('AUTO', "자동", "굽힘 축만 엽니다(Blender판 굽힘 축 X)"), ('X', "Unlock: Rx (Lock: Ry,Rz)", ""),
        ('Y', "Unlock: Ry (Lock: Rx,Rz)", ""), ('Z', "Unlock: Rz (Lock: Rx,Ry)", "")))
    lowerarm_rot_axis_R: EnumProperty(name="LowerArm_FK(R) Rotate Axis", default='AUTO', items=(
        ('AUTO', "자동", "굽힘 축만 엽니다(Blender판 굽힘 축 X)"), ('X', "Unlock: Rx (Lock: Ry,Rz)", ""),
        ('Y', "Unlock: Ry (Lock: Rx,Rz)", ""), ('Z', "Unlock: Rz (Lock: Rx,Ry)", "")))
    calf_rot_axis_L: EnumProperty(name="Calf_FK(L) Rotate Axis", default='AUTO', items=(
        ('AUTO', "자동", "굽힘 축만 엽니다(Blender판 굽힘 축 X)"), ('X', "Unlock: Rx (Lock: Ry,Rz)", ""),
        ('Y', "Unlock: Ry (Lock: Rx,Rz)", ""), ('Z', "Unlock: Rz (Lock: Rx,Ry)", "")))
    calf_rot_axis_R: EnumProperty(name="Calf_FK(R) Rotate Axis", default='AUTO', items=(
        ('AUTO', "자동", "굽힘 축만 엽니다(Blender판 굽힘 축 X)"), ('X', "Unlock: Rx (Lock: Ry,Rz)", ""),
        ('Y', "Unlock: Ry (Lock: Rx,Rz)", ""), ('Z', "Unlock: Rz (Lock: Rx,Ry)", "")))
    # Maya판 chk_ctrl_lock_enabled — 팔·다리·척추 계열 채널 잠금 전체 스위치
    ctrl_lock_enabled: BoolProperty(name="Auto Channel Lock", default=True)
    pelvis_scale_lock: BoolProperty(name="Pelvis Scale Lock", default=True)
    # Maya판 "가이드 로케이터 함께 지우기"(기본 켬): 빌드에서 다 쓴 가이드와 리그 초기화 때 남은 가이드를 지움
    delete_guides: BoolProperty(name="Delete Guide Locators", default=True)
    # Maya판 컨트롤 설정 "PoleVector Visibility 활성화"(기본 끔): 켜야 PV 선과 PoleVector_Curve 속성을 만든다
    pv_curve_enabled: BoolProperty(name="PoleVector Visibility", default=False)
    # Blender판 전용: Global 기즈모는 Z-up이라 Maya와 축 글자가 다르다 — 빌드 후 Local로(컨트롤 레스트 축 = Maya 기즈모)
    gizmo_local_after_build: BoolProperty(name="Local Gizmo After Build", default=True)
    # Skeleton Builder ▸ Skeleton Importer(Maya판과 같은 범위·기본값)
    skb_root: BoolProperty(name="Root", default=True)
    skb_cog: BoolProperty(name="COG", default=True)
    skb_eye: BoolProperty(name="Eye", default=True)
    skb_spine: IntProperty(name="Spine Count", default=5, min=1, max=10)
    skb_neck: IntProperty(name="Neck Count", default=1, min=1, max=5)
    skb_finger: IntProperty(name="Finger Segments", default=3, min=1, max=5)
    skb_toe: IntProperty(name="Toe Segments", default=3, min=1, max=5)
    skb_ball: BoolProperty(name="Ball Joint", default=True)
    skb_toechains: BoolProperty(name="Toe Chains", default=False)
    skb_case: EnumProperty(name="Naming Rule", default='PascalCase', items=(
        ('PascalCase', "PascalCase", ""), ('camelCase', "camelCase", ""), ('Snake_Case', "Snake_Case", ""),
        ('snake_case_lower', "snake_case_lower", "")))
    # Skeleton Builder ▸ Skeleton Builder(가이드 기반, Maya판 범위·기본값) — 바뀌면 줄 목록을 맞춤
    skb2_rows: CollectionProperty(type=RISO_SkbRow)
    skb2_names: CollectionProperty(type=RISO_Name)
    skb2_root: BoolProperty(name="Root", default=True, update=_skb2_sync)
    skb2_cog: BoolProperty(name="COG", default=True, update=_skb2_sync)
    skb2_eye: BoolProperty(name="Eye", default=True, update=_skb2_sync)
    skb2_spine: IntProperty(name="Spine Count", default=5, min=1, max=100, update=_skb2_sync)
    skb2_neck: IntProperty(name="Neck Count", default=1, min=1, max=100, update=_skb2_sync)
    skb2_ua: IntProperty(name="UpperArm Segs", default=1, min=1, max=100, update=_skb2_sync)
    skb2_la: IntProperty(name="LowerArm Segs", default=1, min=1, max=100, update=_skb2_sync)
    skb2_hd: IntProperty(name="Hand Segs", default=1, min=1, max=100, update=_skb2_sync)
    skb2_finger: IntProperty(name="Finger Segs", default=3, min=1, max=100, update=_skb2_sync)
    skb2_armtwist: BoolProperty(name="Arm Twist", default=False, update=_skb2_sync)
    skb2_armtwist_n: IntProperty(name="Arm Twist Count", default=2, min=1, max=100, update=_skb2_sync)
    skb2_th: IntProperty(name="Thigh Segs", default=1, min=1, max=100, update=_skb2_sync)
    skb2_ca: IntProperty(name="Calf Segs", default=1, min=1, max=100, update=_skb2_sync)
    skb2_ft: IntProperty(name="Foot Segs", default=1, min=1, max=100, update=_skb2_sync)
    skb2_ball: BoolProperty(name="Ball", default=True, update=_skb2_sync)
    skb2_ba: IntProperty(name="Ball Segs", default=1, min=1, max=100, update=_skb2_sync)
    skb2_to: IntProperty(name="Toe Segs", default=1, min=1, max=100, update=_skb2_sync)
    skb2_toechain: BoolProperty(name="Toe Chains", default=False, update=_skb2_sync)
    skb2_toechain_segs: IntProperty(name="Toe Chain Segs", default=3, min=1, max=100, update=_skb2_sync)
    skb2_legtwist: BoolProperty(name="Leg Twist", default=False, update=_skb2_sync)
    skb2_legtwist_n: IntProperty(name="Leg Twist Count", default=2, min=1, max=100, update=_skb2_sync)
    skb2_arm_naming: EnumProperty(name="Arm Naming", default='UpperArm / LowerArm', update=_skb2_sync, items=(
        ('UpperArm / LowerArm', "UpperArm / LowerArm", ""), ('Arm / ForeArm', "Arm / ForeArm", "")))
    skb2_leg_naming: EnumProperty(name="Leg Naming", default='Thigh / Calf', update=_skb2_sync, items=(
        ('Thigh / Calf', "Thigh / Calf", ""), ('UpperLeg / LowerLeg', "UpperLeg / LowerLeg", "")))
    skb2_case: EnumProperty(name="Naming Rule", default='PascalCase', update=_skb2_sync, items=(
        ('PascalCase', "PascalCase", ""), ('camelCase', "camelCase", ""), ('Snake_Case', "Snake_Case", ""),
        ('snake_case_lower', "snake_case_lower", "")))
    # Skeleton Builder ▸ Bone Builder(임의 체인)
    skb3_chains: CollectionProperty(type=RISO_SkbChain)
    skb3_rows: CollectionProperty(type=RISO_SkbRow3)
    skb3_names: CollectionProperty(type=RISO_Name)
    skb3_uid: IntProperty(default=0)
    skb3_new_name: StringProperty(name="Chain Name", default="Chain_A")
    skb3_new_count: IntProperty(name="Count", default=5, min=1, max=100)
    skb3_into_armature: BoolProperty(name="Add to Analyzer Armature", default=True, update=_skb3_sync,
                                     description="Skeleton Analyzer에 잡힌 아마추어에 바로 추가(기존 뼈도 부모로 고를 수 있음)")
    # Skeleton Builder ▸ Rigging Utilities · Hierarchy Export 옵션(Maya판과 같은 기본값)
    util_dump_bones_only: BoolProperty(name="Bones Only", default=True)
    util_dump_show_type: BoolProperty(name="Show Type", default=False)
    rig_in_front: BoolProperty(name="Rig In Front", default=False,
                               description="컨트롤 리그를 메시 앞에 그립니다(In Front) — 끄면 메시 뒤 컨트롤은 가려짐",
                               update=lambda self, ctx: _apply_in_front(self))
    master_set_on: BoolProperty(name="Master_Set", default=True)          # Master_Set 섹션 온오프
    # Deform Build · Lattice Deform(Maya판 Deform Build 섹션)
    lattice_records: StringProperty(default="[]")                         # 초기화용 빌드 기록(JSON)
    lat_head_ctrl: StringProperty(name="Head CTRL", default="head_CTRL",
                                  description="Head CTRL 이름 — 다른 리그에도 쓸 수 있게 직접 입력")
    lat_divisions: EnumProperty(name="Lattice 세로 분할", default='5',
                                items=(('3', "3", ""), ('5', "5", ""), ('10', "10", "")))
    lat_mode: EnumProperty(name="Lattice 제어 방식", default='2',
                           items=(('1', "Quad Chain (Mode 1)", "네 모서리 체인 — 단면 기울기·크기까지"),
                                  ('2', "Single Chain (Mode 2)", "중심 체인 하나")))
    lat_ctrl_count: EnumProperty(name="컨트롤 개수", default='2',
                                 items=(('2', "2개 (Bottom/Top)", ""), ('3', "3개 (Bottom/Mid/Top)", "")))
    lat_color: FloatVectorProperty(name="컨트롤 색상", subtype='COLOR', size=3, min=0.0, max=1.0,
                                   default=(1.0, 72 / 255.0, 0.0))
    # Maya판 미러 축(기본 X — 마야 표준). 사용자 지정 커브 L→R 반전에 쓴다
    mirror_axis: EnumProperty(name="Mirror Axis", default='X', items=(
        ('X', "X", ""), ('Y', "Y", ""), ('Z', "Z", "")))
    spinefk_scale_lock: BoolProperty(name="SpineFK Scale Lock", default=True)
    neck_scale_lock: BoolProperty(name="Neck Scale Lock", default=True)
    head_scale_lock: BoolProperty(name="Head Scale Lock", default=True)
    clav_scale_lock: BoolProperty(name="Clavicle Scale Lock", default=True)
    finger_scale_lock: BoolProperty(name="Finger Scale Lock", default=True)
    forefoot_scale_lock: BoolProperty(name="ForeFoot Scale Lock", default=True)
    # 팔·다리 "전환 어트리뷰트 타입"(Maya판 _ik_transition_type_combos): IKFK를 Float 또는 Integer로
    arm_ik_type_L: EnumProperty(items=(('FLOAT', "Float", ""), ('INTEGER', "Integer", "")), default='FLOAT')
    arm_ik_type_R: EnumProperty(items=(('FLOAT', "Float", ""), ('INTEGER', "Integer", "")), default='FLOAT')
    leg_ik_type_L: EnumProperty(items=(('FLOAT', "Float", ""), ('INTEGER', "Integer", "")), default='FLOAT')
    leg_ik_type_R: EnumProperty(items=(('FLOAT', "Float", ""), ('INTEGER', "Integer", "")), default='FLOAT')
    # Leg 탭 숫자 칸(Maya판 Leg 섹션) — Plugin Setting 토글이 켜질 때만 보임. R은 L→R 미러링이면 L 값
    leg_ik_softness_max_L: FloatProperty(name="IK Softness Max", default=20.0, min=0.1, max=100.0, precision=1)
    leg_lo_upper_min_L: FloatProperty(name="Length Offset Upper Min", default=0.1, min=0.0, max=10.0, precision=2)
    leg_lo_upper_max_L: FloatProperty(name="Length Offset Upper Max", default=2.0, min=0.0, max=10.0, precision=2)
    leg_lo_lower_min_L: FloatProperty(name="Length Offset Lower Min", default=0.1, min=0.0, max=10.0, precision=2)
    leg_lo_lower_max_L: FloatProperty(name="Length Offset Lower Max", default=2.0, min=0.0, max=10.0, precision=2)
    leg_vo_upper_min_L: FloatProperty(name="Volume Offset Upper Min", default=0.1, min=0.0, max=10.0, precision=2)
    leg_vo_upper_max_L: FloatProperty(name="Volume Offset Upper Max", default=2.0, min=0.0, max=10.0, precision=2)
    leg_vo_lower_min_L: FloatProperty(name="Volume Offset Lower Min", default=0.1, min=0.0, max=10.0, precision=2)
    leg_vo_lower_max_L: FloatProperty(name="Volume Offset Lower Max", default=2.0, min=0.0, max=10.0, precision=2)
    leg_lockknee_scaleblend_factor_L: FloatProperty(name="LockKnee PV Scale", default=2.0, min=0.1, max=10.0, precision=2)
    leg_ik_softness_max_R: FloatProperty(name="IK Softness Max", default=20.0, min=0.1, max=100.0, precision=1)
    leg_lo_upper_min_R: FloatProperty(name="Length Offset Upper Min", default=0.1, min=0.0, max=10.0, precision=2)
    leg_lo_upper_max_R: FloatProperty(name="Length Offset Upper Max", default=2.0, min=0.0, max=10.0, precision=2)
    leg_lo_lower_min_R: FloatProperty(name="Length Offset Lower Min", default=0.1, min=0.0, max=10.0, precision=2)
    leg_lo_lower_max_R: FloatProperty(name="Length Offset Lower Max", default=2.0, min=0.0, max=10.0, precision=2)
    leg_vo_upper_min_R: FloatProperty(name="Volume Offset Upper Min", default=0.1, min=0.0, max=10.0, precision=2)
    leg_vo_upper_max_R: FloatProperty(name="Volume Offset Upper Max", default=2.0, min=0.0, max=10.0, precision=2)
    leg_vo_lower_min_R: FloatProperty(name="Volume Offset Lower Min", default=0.1, min=0.0, max=10.0, precision=2)
    leg_vo_lower_max_R: FloatProperty(name="Volume Offset Lower Max", default=2.0, min=0.0, max=10.0, precision=2)
    leg_lockknee_scaleblend_factor_R: FloatProperty(name="LockKnee PV Scale", default=2.0, min=0.1, max=10.0, precision=2)
    # Arm 탭 숫자 칸(Maya판 Arm 섹션) — Leg와 같은 규칙
    arm_ik_softness_max_L: FloatProperty(name="IK Softness Max", default=20.0, min=0.1, max=100.0, precision=1)
    arm_lo_upper_min_L: FloatProperty(name="Length Offset Upper Min", default=0.1, min=0.0, max=10.0, precision=2)
    arm_lo_upper_max_L: FloatProperty(name="Length Offset Upper Max", default=2.0, min=0.0, max=10.0, precision=2)
    arm_lo_lower_min_L: FloatProperty(name="Length Offset Lower Min", default=0.1, min=0.0, max=10.0, precision=2)
    arm_lo_lower_max_L: FloatProperty(name="Length Offset Lower Max", default=2.0, min=0.0, max=10.0, precision=2)
    arm_vo_upper_min_L: FloatProperty(name="Volume Offset Upper Min", default=0.1, min=0.0, max=10.0, precision=2)
    arm_vo_upper_max_L: FloatProperty(name="Volume Offset Upper Max", default=2.0, min=0.0, max=10.0, precision=2)
    arm_vo_lower_min_L: FloatProperty(name="Volume Offset Lower Min", default=0.1, min=0.0, max=10.0, precision=2)
    arm_vo_lower_max_L: FloatProperty(name="Volume Offset Lower Max", default=2.0, min=0.0, max=10.0, precision=2)
    arm_lockelbow_scaleblend_factor_L: FloatProperty(name="LockElbow PV Scale", default=2.0, min=0.1, max=10.0, precision=2)
    arm_ik_softness_max_R: FloatProperty(name="IK Softness Max", default=20.0, min=0.1, max=100.0, precision=1)
    arm_lo_upper_min_R: FloatProperty(name="Length Offset Upper Min", default=0.1, min=0.0, max=10.0, precision=2)
    arm_lo_upper_max_R: FloatProperty(name="Length Offset Upper Max", default=2.0, min=0.0, max=10.0, precision=2)
    arm_lo_lower_min_R: FloatProperty(name="Length Offset Lower Min", default=0.1, min=0.0, max=10.0, precision=2)
    arm_lo_lower_max_R: FloatProperty(name="Length Offset Lower Max", default=2.0, min=0.0, max=10.0, precision=2)
    arm_vo_upper_min_R: FloatProperty(name="Volume Offset Upper Min", default=0.1, min=0.0, max=10.0, precision=2)
    arm_vo_upper_max_R: FloatProperty(name="Volume Offset Upper Max", default=2.0, min=0.0, max=10.0, precision=2)
    arm_vo_lower_min_R: FloatProperty(name="Volume Offset Lower Min", default=0.1, min=0.0, max=10.0, precision=2)
    arm_vo_lower_max_R: FloatProperty(name="Volume Offset Lower Max", default=2.0, min=0.0, max=10.0, precision=2)
    arm_lockelbow_scaleblend_factor_R: FloatProperty(name="LockElbow PV Scale", default=2.0, min=0.1, max=10.0, precision=2)
    ctrl_mirror: BoolProperty(name="L → R Mirror", default=False,
                              description="켜면 R쪽 셰이프를 L쪽 설정 그대로 씁니다(색은 R쪽 그대로)")

    guide_out: CollectionProperty(type=RISO_LogLine)        # Guide 위치 출력 전용 로그
    guide_out_index: IntProperty()


classes = (
    RISO_PanelOpen,
    RISO_UIState,
    RISO_Name,
    RISO_SkbRow,
    RISO_SkbRow3,
    RISO_SkbChain,
    RISO_Component,
    RISO_Hierarchy,
    RISO_CtrlShape,
    RISO_TwistRatio,
    RISO_SceneSettings,
)


from ..common.i18n import register_class as _i18n_register


def register():
    for c in classes:
        _i18n_register(c)
    bpy.types.WindowManager.riso_ui = PointerProperty(type=RISO_UIState)
    bpy.types.Scene.riso = PointerProperty(type=RISO_SceneSettings)


def unregister():
    del bpy.types.Scene.riso
    del bpy.types.WindowManager.riso_ui
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
