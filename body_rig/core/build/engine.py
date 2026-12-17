# -*- coding: utf-8 -*-
"""
core/build/engine.py — CTRL Build 엔진 (Maya판 CtrlBuilder.build / undo_build 대응).

빌드 순서
  1) 이전 빌드 기록이 있으면 먼저 초기화
  2) Edit 단계  — 각 부위(part)가 본을 만든다(ctx.new_bone)
  3) Object 단계 — 본 컬렉션 정리
  4) Pose 단계  — 각 부위가 셰이프·색·컨스트레인트·드라이버·속성을 붙인다
  5) 만든 것 전부를 아마추어에 기록(JSON, .blend에 함께 저장)

초기화는 그 기록대로만 지운다(Maya판 _created_nodes). 원래 뼈(DEF)는 이름·위치를
바꾸지 않고, DEF에 건 컨스트레인트·드라이버만 기록해 두었다가 떼어 낸다.
모드 전환은 Edit 한 번, Object 한 번으로 최소화한다.
"""
from __future__ import annotations

import json
from typing import Callable, Dict, List, Optional

import bpy
from mathutils import Vector

from . import shapes as shp
from .colors import apply_bone_color

REG_KEY = "riso_build"
META_KEY = "riso_ctrl_meta"
REG_VERSION = 1
COLL_CTRL = "RISO_CTRL"
COLL_MCH = "RISO_MCH"

LogFn = Callable[[str], None]


def tr(text, **kw):
    try:
        from ....common.i18n import tr as _tr
        return _tr(text, **kw)
    except Exception:  # noqa: BLE001
        return text.format(**kw) if kw else text


def _nolog(msg: str) -> None:
    pass


# ── 기록 ──────────────────────────────────────────────────
def load_record(arm) -> Optional[dict]:
    raw = arm.get(REG_KEY)
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


# ── 스킨 뼈대 / 컨트롤 리그 분리(Maya판 스킨 조인트 / rig_GRP) ─────────────────────
PROXY_SUFFIX = "_CopyBone"          # 리그 안 대리 본 = 원래 이름 + 접미어(Maya판 CopyBone 체계처럼 유일 이름)
RIG_SUFFIX = "_RIG"                 # 컨트롤 리그 아마추어 = 스킨 아마추어 이름 + 접미어
BIND_CON = "RISO_Bind"              # 스킨 뼈대 뼈마다 하나 — 리그의 대리 본을 월드 기준으로 따름
from ....common.link import RIG_KEY, SKEL_KEY  # noqa: E402
CONNECTED_KEY = "riso_connected"
HELPER_KEY = "riso_helper"          # 빌드가 만든 보조 오브젝트(IK 커브 등) → 스킨 뼈대 참조
COPYBONE_COLL = "RISO_CopyBone"     # 대리 본 본 컬렉션(빌드 후 숨김)    # 빌드 때 연결(Connected)을 푼 스킨 뼈 — 리그 초기화 때 다시 연결


def proxy(name: str) -> str:
    return name + PROXY_SUFFIX


# 스킨 뼈대 ↔ 컨트롤 리그 연결은 공용(common/link.py) — Retarget 등 다른 모듈도 같은 함수를 씀
from ....common.link import _linked, is_rig, rig_of, skeleton_of  # noqa: E402,F401


def has_leftovers(skel) -> bool:
    """리그가 (사용자가 직접 지워서) 없는데 스킨 뼈대에 빌드 흔적이 남았는지 — RISO_Bind · 연결 기록 · 리그 표식."""
    if skel is None or skel.type != 'ARMATURE' or is_rig(skel):
        return False
    if RIG_KEY in skel.keys() or CONNECTED_KEY in skel.keys():
        return True
    return any(c.name == BIND_CON for pb in skel.pose.bones for c in pb.constraints)


class _Both:
    """스킨 뼈대(원래 이름) 먼저, 없으면 리그(컨트롤·MCH·대리 본)에서 찾는 본 모음."""
    def __init__(self, a, b):
        self.a, self.b = a, b

    def __getitem__(self, k):
        return self.a[k] if k in self.a else self.b[k]

    def get(self, k, d=None):
        return self.a.get(k) or self.b.get(k) or d

    def __contains__(self, k):
        return k in self.a or k in self.b

    def keys(self):
        return list(self.a.keys()) + [k for k in self.b.keys() if k not in self.a]

    def __iter__(self):
        return iter([self[k] for k in self.keys()])


class RigView:
    """분리 구조를 한 아마추어처럼 읽는 창(리그 점검·동작 범위용). 원래 뼈 = 스킨 뼈대의 실제 결과,
    컨트롤·드라이버·컬렉션 = 리그. .skel · .rig로 실제 오브젝트."""
    def __init__(self, skel, rig):
        self.skel, self.rig = skel, rig
        self.pose = type("Pose", (), {"bones": _Both(skel.pose.bones, rig.pose.bones)})()
        self.data = type("Data", (), {"bones": _Both(skel.data.bones, rig.data.bones),
                                      "collections": rig.data.collections})()
        self.animation_data = rig.animation_data
        self.matrix_world = skel.matrix_world
        self.type, self.name = 'ARMATURE', skel.name

    def update_tag(self):
        self.skel.update_tag()
        self.rig.update_tag()

    def driver_add(self, *a):
        return self.rig.driver_add(*a)

    def __getattr__(self, k):                                 # 그 밖의 오브젝트 속성(mode 등)은 스킨 뼈대
        return getattr(self.skel, k)


def view(arm):
    """스킨 뼈대 → 분리 구조면 RigView, 아니면 그대로."""
    rig = rig_of(arm)
    return RigView(arm, rig) if (rig is not None and rig is not arm) else arm


def has_build(arm) -> bool:
    return rig_of(arm) is not None or load_record(arm) is not None or has_leftovers(arm)


def _empty_record() -> dict:
    return {"version": REG_VERSION, "bones": [], "collections": [],
            "def_constraints": [], "drivers": [], "props": [], "objects": []}


# ── 빌드 컨텍스트 ──────────────────────────────────────────
class BuildContext:
    """부위(part)들이 쓰는 도구 모음. 만든 것은 전부 rec에 남는다."""

    def __init__(self, scene, arm, comps: List[dict], shape_settings: Dict[str, dict], log: LogFn,
                 opts: Optional[dict] = None):
        self.scene, self.arm, self.comps, self.log = scene, arm, comps, log
        self.skel = arm                           # 스킨 뼈대(웨이트·메시 판정용) — build()가 분리 구조에서 다시 지정
        self.opts = opts or {}
        self.def_ctrl: Dict[str, str] = {}        # DEF 본 → 그 본을 움직이는 본(컨트롤 또는 MCH)
        self.meta: Dict[str, dict] = {}           # 컨트롤별 Set·enum 이름 → arm.data["riso_ctrl_meta"]
        self._custom_rot: Dict[str, tuple] = {}   # 사용자 지정 위젯 회전(Edit 단계에서 미리 계산·로그)
        self.top_driver: Optional[str] = None     # 계층 맨 위에서 몸 전체가 따라가는 본(root 쪽)
        self.spine_parent: Optional[str] = None   # 척추 FK의 부모(Maya판 _resolve_spine_parent_driver)
        self.after_spine_fk = None                # 척추 부위 — FK 진단 로그 직후 호출(Maya판 로그 순서)
        self.after_head_fk = None                 # 머리 부위 — Head/Neck 진단 로그 직후 호출
        self.top_ctrl: Optional[str] = None       # Global_Scale 속성이 붙는 최상위 컨트롤
        self.pelvis_ctrl: Optional[str] = None
        self.shape_settings = shape_settings
        self.rec = _empty_record()
        self._kind: Dict[str, str] = {}          # 본 이름 → "CTRL" | "MCH"
        # 스케일 규칙(Maya판 FK 평면 구조) — 스케일을 줄 수 있는 컨트롤, 스케일 상속을 끊을 본, 끊은 본의 Global Scale
        self.scalable = set()                     # FK 컨트롤·Pelvis 컨트롤(사용자가 스케일을 줄 수 있음)
        self._flat_req: List[str] = []            # 부모가 scalable이면 위에 space 본을 끼울 본(Edit 마지막에 처리)
        self._flat_of: Dict[str, str] = {}        # Follow 대상 → 스케일을 뺀 대리 본
        self._gs_pending: List[str] = []          # Global Scale(포즈 공간)을 받을 본 — Pose 마지막에 처리
        bones = arm.data.bones
        zs = [b.head_local.z for b in bones] + [b.tail_local.z for b in bones]
        self.char_height = max(max(zs) - min(min(zs), 0.0), 1e-3) if zs else 1.0

    # Edit 단계 ---------------------------------------------------------
    def new_bone(self, name: str, head, tail, roll: float = 0.0,
                 parent: Optional[str] = None, kind: str = "CTRL"):
        ebs = self.arm.data.edit_bones
        if name in ebs:
            raise RuntimeError(tr("같은 이름의 본이 이미 있습니다: {p0}", p0=name))
        eb = ebs.new(name)
        eb.head, eb.tail, eb.roll = Vector(head), Vector(tail), roll
        eb.use_deform = False
        if parent:
            eb.parent = ebs[parent]
        self.rec["bones"].append(name)
        self._kind[name] = kind
        return eb

    def copy_rest(self, name: str, src: str, parent: Optional[str] = None, kind: str = "CTRL",
                  length: Optional[float] = None):
        """src 본(DEF 등)과 같은 레스트(head·방향·roll)로 본을 만든다. length만 바꿀 수 있다."""
        s = self.arm.data.edit_bones[src]
        d = (s.tail - s.head).normalized()
        L = length if length else (s.tail - s.head).length
        eb = self.new_bone(name, s.head.copy(), s.head + d * L, s.roll, parent, kind)
        return eb

    def new_bone_axes(self, name: str, head, y_axis, z_axis, length: float,
                      parent: Optional[str] = None, kind: str = "CTRL"):
        """축을 직접 정한 본: Y(뼈 방향)와 Z를 주면 X = Y × Z. 월드 축 컨트롤·거울 컨트롤용."""
        y = Vector(y_axis).normalized()
        eb = self.new_bone(name, head, Vector(head) + y * length, 0.0, parent, kind)
        eb.align_roll(Vector(z_axis))
        return eb

    def def_driver(self, def_bone: str, ctrl: str) -> str:
        """DEF 본을 움직일 본 이름. 컨트롤 레스트가 DEF와 같으면 컨트롤 그대로, 다르면
        컨트롤 아래에 DEF와 같은 레스트의 MCH 본을 만든다(Maya판 parentConstraint mo=True의
        오프셋 역할). Edit 단계에서 부른다."""
        ebs = self.arm.data.edit_bones
        a, b = ebs[ctrl].matrix, ebs[def_bone].matrix
        if all(abs(a[i][j] - b[i][j]) < 1e-5 for i in range(4) for j in range(4)):
            return ctrl
        from . import naming
        name = naming.mch(def_bone)
        self.copy_rest(name, def_bone, parent=ctrl, kind="MCH")
        return name

    # ── 스케일 규칙(Maya판 FK 평면 구조 — parentConstraint는 위치·회전만, 크기는 자기 스케일) ──────────
    def request_flat(self, bone: str) -> None:
        """bone의 부모가 스케일을 줄 수 있는 컨트롤이면(Edit 마지막에 판정), 사이에 스케일 상속을 끊는 space 본을
        끼운다 — 부모 스케일로 위치만 밀리고 크기는 물려받지 않는다(Maya판 FK offset ← parentConstraint mo).
        Global Scale은 space가 따로 받는다."""
        if bone and bone not in self._flat_req:
            self._flat_req.append(bone)

    def flat_target(self, target: Optional[str], follower: Optional[str] = None) -> Optional[str]:
        """Follow·전환(Armature 컨스트레인트) 대상이 스케일을 줄 수 있는 컨트롤이면, 그 컨트롤을 따라가되 스케일은
        물려받지 않는 숨김 본(레스트 = 따라가는 본, 스케일 상속 끔 + Global Scale)을 돌려준다.
        Armature 컨스트레인트는 대상의 스케일까지 옮기므로(비균등이면 전단) Maya판 parentConstraint(mo)와 같게
        대상 스케일로 위치만 밀리고 크기는 받지 않게 한다. 레스트가 따라가는 본과 같아야 대상 스케일만큼
        위치가 밀린다. Edit 단계에서 부른다(follower 본이 이미 있어야 함)."""
        if not target or target not in self.scalable:
            return target
        key = (target, follower or target)
        if key in self._flat_of:
            return self._flat_of[key]
        from . import naming
        k = sum(1 for t, _f in self._flat_of if t == target) + 1
        name = naming.mch(f"{target}_flat{k}")
        self.copy_rest(name, follower or target, parent=target, kind="MCH")
        self.arm.data.edit_bones[name].inherit_scale = 'NONE'
        self._flat_of[key] = name
        self._gs_pending.append(name)
        return name

    def _apply_flat_requests(self) -> int:
        """Edit 단계 마지막 — request_flat으로 모은 본 중 부모가 scalable인 것에 space 본을 끼운다."""
        from . import naming
        ebs = self.arm.data.edit_bones
        n = 0
        for b in self._flat_req:
            eb = ebs.get(b)
            par = eb.parent if eb is not None else None
            if par is None or par.name not in self.scalable:
                continue
            sp = naming.mch(f"{b}_space")
            if sp in ebs:
                sp = naming.mch(f"{b}_flat_space")
            self.copy_rest(sp, b, parent=par.name, kind="MCH")
            ebs[sp].inherit_scale = 'NONE'
            eb.use_connect = False
            eb.parent = ebs[sp]
            self._gs_pending.append(sp)
            n += 1
        return n

    def _apply_flat_scale(self) -> None:
        """Pose 단계 마지막 — 스케일 상속을 끊은 본에 Global Scale(포즈 공간 Copy Scale). 포즈 공간이라 아마추어
        오브젝트 스케일이 끼지 않는다. 글로벌 스케일을 끄면 1이라 걸지 않는다."""
        from .parts.root import GLOBAL_SCALE_BONE
        if GLOBAL_SCALE_BONE not in self.arm.pose.bones:
            return
        for b in self._gs_pending:
            cs = self.add_constraint(b, 'COPY_SCALE', "RISO_GlobalScale")
            cs.target, cs.subtarget = self.arm, GLOBAL_SCALE_BONE
            cs.target_space = cs.owner_space = 'POSE'
            cs.use_offset = False

    def ctrl_parent_for(self, def_bone: str) -> Optional[str]:
        """DEF 본의 부모를 따라 올라가 처음 만나는 '움직이는 본'. 없으면 top_driver."""
        b = self.arm.data.edit_bones[def_bone].parent
        while b is not None:
            if b.name in self.def_ctrl:
                return self.def_ctrl[b.name]
            b = b.parent
        return self.top_driver

    # Pose 단계 ---------------------------------------------------------
    def follow(self, def_bone: str, driver: str) -> None:
        """DEF 본이 driver 본을 그대로 따라가게(Copy Transforms, 레스트가 같으니 오프셋 없음)."""
        con = self.add_constraint(def_bone, 'COPY_TRANSFORMS', "RISO_Follow")
        con.target, con.subtarget = self.arm, driver

    def child_of(self, def_bone: str, target: str) -> None:
        """부모가 없는 DEF 본을 target 본 아래에 둔 것처럼(Child Of, 레스트 기준 역행렬)."""
        con = self.add_constraint(def_bone, 'CHILD_OF', "RISO_ChildOf")
        con.target, con.subtarget = self.arm, target
        con.inverse_matrix = (self.arm.matrix_world @ self.arm.data.bones[target].matrix_local).inverted()

    def lock(self, bone: str, loc=False, rot=False, scale=False, governed=True) -> None:
        """채널 잠금. governed: Maya판 '컨트롤 채널 자동 잠금'(팔·다리·척추 계열 잠금 함수)이 꺼지면 건너뜀.
        Root·COG 스케일(_lock_hide_scale_vis)이나 표시용 본은 governed=False."""
        if governed and not self.opts.get("ctrl_lock_enabled", True):
            return
        pb = self.arm.pose.bones[bone]
        if loc:
            pb.lock_location = (True, True, True)
        if rot:
            pb.lock_rotation = tuple(rot) if isinstance(rot, (tuple, list)) else (True, True, True)
            pb.lock_rotation_w = True
        if scale:
            axes = tuple(scale) if isinstance(scale, (tuple, list)) else (True, True, True)
            pb.lock_scale = axes

    def freeze_locked_channels(self) -> int:
        """Maya판 lock & hide 채널을 Blender에서는 전부 '구동됨'(보라색)으로 — 빌드 마지막에 한 번.
        자물쇠는 변형 도구만 막고 N 패널 직접 입력(음수 포함)은 막지 않으므로, RISO 컨트롤의 잠긴 축마다
        상수 드라이버(이동·회전 0, 스케일 1)를 건다. 이미 드라이버가 있는 축(Foot_Scale 등)은 그대로."""
        drv = self.arm.animation_data.drivers if self.arm.animation_data else []
        have = {(fc.data_path, fc.array_index) for fc in drv}
        n = 0
        for name, kind in self._kind.items():
            if kind != "CTRL" or name not in self.arm.pose.bones:
                continue
            pb = self.arm.pose.bones[name]
            chans = [("location", pb.lock_location, "0.0"), ("scale", pb.lock_scale, "1.0")]
            if pb.rotation_mode not in ('QUATERNION', 'AXIS_ANGLE'):
                chans.append(("rotation_euler", pb.lock_rotation, "0.0"))
            for prop, locks, val in chans:
                path = f'pose.bones["{name}"].{prop}'
                for i, on in enumerate(locks):
                    if on and (path, i) not in have:
                        self.add_driver(name, prop, i, val, [])
                        n += 1
        return n

    def freeze_scale(self, bone: str, axes=(True, True, True)) -> None:
        """잠근 스케일 축을 상수 1 드라이버로 — Blender 자물쇠는 변형 도구만 막고 N 패널 직접 입력(음수 포함)은
        막지 않아서, 드라이버로 칸을 '구동됨'(보라색, 입력 불가)으로 만든다(Maya판 lock & hide 대신).
        이미 다른 드라이버가 걸린 축은 그대로 둔다(Foot_Scale 등)."""
        path = f'pose.bones["{bone}"].scale'
        have = {fc.array_index for fc in (self.arm.animation_data.drivers if self.arm.animation_data else [])
                if fc.data_path == path}
        for i, on in enumerate(axes):
            if on and i not in have:
                self.add_driver(bone, "scale", i, "1.0", [])

    def set_enum_labels(self, bone: str, prop: str, labels) -> None:
        """정수 속성의 선택지 이름(Maya enum 대응). 애니메이터 패널이 읽는다.
        뼈가 아니라 아마추어 데이터의 riso_ctrl_meta 한 곳에 모아 둔다(Item 탭 Properties가 깨끗하게)."""
        self.meta.setdefault(bone, {}).setdefault("enums", {})[prop] = list(labels)

    def set_link(self, bone: str, set_ctrl: str) -> None:
        """이 컨트롤의 Set_CTRL(애니메이터 패널이 같이 보여 줌)."""
        self.meta.setdefault(bone, {})["set"] = set_ctrl

    def add_driver(self, bone: str, prop: str, index: int, expression: str, variables) -> None:
        """포즈 본 속성에 단순 수식 드라이버. variables: [(이름, data_path)] — 모두 이 아마추어의 속성.
        Blender 5.0이 새 드라이버 F-Curve에 넣는 키를 지워 식의 값이 그대로 들어가게 한다."""
        path = f'pose.bones["{bone}"]{prop}' if prop.startswith("[") else f'pose.bones["{bone}"].{prop}'
        fc = self.arm.driver_add(path, index)
        drv = fc.driver
        drv.type = 'SCRIPTED'
        for v in list(drv.variables):
            drv.variables.remove(v)
        for vname, vpath in variables:
            var = drv.variables.new()
            var.name = vname
            if isinstance(vpath, dict) and "diff" in vpath:   # 두 본 머리 사이 거리(월드)
                var.type = 'LOC_DIFF'
                for t, bn in zip(var.targets, vpath["diff"]):
                    t.id = self.arm
                    t.bone_target = bn
                    t.transform_space = 'WORLD_SPACE'
            elif isinstance(vpath, dict):              # 본의 평가된 변형(컨스트레인트 결과 포함)
                var.type = 'TRANSFORMS'
                t = var.targets[0]
                t.id = self.arm
                t.bone_target = vpath["bone"]
                t.transform_type = vpath["type"]
                t.transform_space = vpath.get("space", 'WORLD_SPACE')
                if "mode" in vpath:
                    t.rotation_mode = vpath["mode"]
            else:
                var.type = 'SINGLE_PROP'
                var.targets[0].id_type = 'OBJECT'
                var.targets[0].id = self.arm
                var.targets[0].data_path = vpath
        drv.expression = expression
        for m in list(fc.modifiers):
            fc.modifiers.remove(m)
        while fc.keyframe_points:
            fc.keyframe_points.remove(fc.keyframe_points[0])
        if not drv.is_simple_expression:
            raise RuntimeError(f"단순 수식이 아닌 드라이버: {expression}")
        self.rec["drivers"].append([path, index])

    def shape_of(self, key: str, default: str = "circle") -> str:
        return self.shape_settings.get(key, {}).get("shape") or default

    def custom_of(self, key):
        """그 칸이 사용자 지정이고 오브젝트가 있으면 그 오브젝트(없으면 None — 사전 셰이프로 폴백)."""
        import bpy
        v = self.shape_settings.get(key or "", {})
        if v.get("mode") != 'CUSTOM' or not v.get("custom"):
            return None
        ob = bpy.data.objects.get(v["custom"])
        return ob if ob is not None and ob.type in {'CURVE', 'MESH'} else None

    def key_for(self, main: str, per=None) -> str:
        """셰이프 개별 지정(Maya판 MultiShapeSelector): 관절별 칸 per에 커브·메시가 들어 있으면 그 칸,
        아니면 공용 칸 main. 개별 지정이 켜져 있으면 공용 칸은 사전 등록으로 돌아가 있다(_shape_settings)
        — 셰이프 이름·색은 언제나 공용 칸에서 읽는다."""
        return per if per and self.custom_of(per) is not None else main

    def shape_name(self, key: str, default: str = "circle") -> str:
        """분기 진단 로그용 — 사용자 지정이면 오브젝트 이름(Maya판은 커브 이름)."""
        ob = self.custom_of(key)
        return ob.name if ob is not None else self.shape_of(key, default)

    def color_of(self, key: str):
        c = self.shape_settings.get(key, {}).get("color")
        return tuple(c) if c else None

    def set_shape(self, bone: str, shape: str, scale=(1.0, 1.0, 1.0), rotation=(0.0, 0.0, 0.0),
                  color=None, translation=(0.0, 0.0, 0.0), key=None, family: str = "A") -> None:
        """key 칸이 사용자 지정이면 그 오브젝트로(family: 'A' 월드 널 트릭, 'B' 척추 계열 뼈 방향 배치,
        'WORLD' 척추 계열 World Origin 정렬), 아니면 사전 셰이프 shape로."""
        pb = self.arm.pose.bones[bone]
        src = self.custom_of(key)
        if src is not None:
            v = self.shape_settings.get(key, {})
            wgt, _n = shp.custom_widget(src, self.scene, bone, mirror=bool(v.get("mirror")),
                                        axis=self.opts.get("mirror_axis", "X"))
            s = self.arm.matrix_world.to_scale()
            inv = 3.0 / (abs(s.x) + abs(s.y) + abs(s.z)) if s.length > 1e-9 else 1.0
            pb.use_custom_shape_bone_size = False
            pb.custom_shape = wgt
            pb.custom_shape_scale_xyz = (inv, inv, inv)            # 그린 크기 그대로
            rot = self._custom_rot.get(bone)
            pb.custom_shape_rotation_euler = rot if rot is not None else self._custom_rotation(bone, family)
            pb.custom_shape_translation = (0.0, 0.0, 0.0)
            pb.bone.show_wire = True
            if color is not None:
                apply_bone_color(pb, color)
            return
        wgt, _new = shp.get_widget(shape, self.scene)
        pb.custom_shape = wgt
        pb.custom_shape_scale_xyz = scale
        pb.custom_shape_rotation_euler = rotation
        pb.custom_shape_translation = translation
        pb.bone.show_wire = True
        if color is not None:
            apply_bone_color(pb, color)

    def prepare_custom(self, bone: str, key, family: str) -> None:
        """Edit 단계에서 부름 — Maya판처럼 그 컨트롤을 만드는 순서에 B 보정 로그가 나오게, 회전을 미리
        계산해 둔다(Pose 단계 set_shape가 그대로 씀)."""
        if self.custom_of(key) is not None:
            self._custom_rot[bone] = self._custom_rotation(bone, family, edit=True)

    def log_mirrors(self) -> None:
        """Maya판은 빌드 전에 R 칸마다 L 커브의 임시 미러 커브를 만들며 로그를 남긴다."""
        for key, v in sorted(self.shape_settings.items()):
            src = self.custom_of(key) if v.get("mirror") else None
            if src is None:
                continue
            d = src.data
            n = len(d.vertices) if src.type == 'MESH' else sum(len(sp.bezier_points) or len(sp.points)
                                                                for sp in d.splines)
            self.log(tr("  [미러링] '{p0}' → '{p1}' (축={p2}, 피벗={p3} 기준 CV {p4}개 반전)",
                        p0=src.name, p1=f"{src.name}_mirror_{key}", p2=self.opts.get("mirror_axis", "X"),
                        p3=["%.2f" % (c * 100.0) for c in src.matrix_world.translation], p4=n))

    def _custom_rotation(self, bone: str, family: str, edit: bool = False):
        """사용자 지정 위젯의 회전(본 공간). 위젯은 월드 방향으로 그린 그대로 들어 있다.
        A·WORLD: 레스트에서 그린 그대로 — 뼈 레스트 회전의 역(Maya판 월드 널 트릭 / 순수 월드)
        B: Maya판 척추 계열 월드 널 + _BONE_DIR_CUSTOM_ROT_TABLE. 정규 프레임(위로 선 뼈: X 좌우, Y 위,
           Z 앞) 기준 뼈의 회전(rx, ry, rz)에서 ry≈0·rz≈0(15° 이내)이면 rx만 상쇄(Maya판 rotateX = −rx),
           아니면 정규 프레임에 고정(뼈를 따라 같이 기울어짐). 위젯 회전 W: 그린 모양 G가
           월드에서 N·rel·Rx(−rx)·N⁻¹·G가 되도록 W = Rx(−rx)·N⁻¹ (rel = 정규 프레임 기준 뼈 회전)."""
        import math
        from mathutils import Matrix
        rest = (self.arm.data.edit_bones[bone].matrix if edit else self.arm.data.bones[bone].matrix_local)
        R = (self.arm.matrix_world.to_3x3().normalized() @ rest.to_3x3().normalized())
        upright = R.col[1].z > 0.5
        if family != "B" or not upright:
            return R.inverted().to_euler()
        N = Matrix(((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)))      # 위로 선 정규 뼈 프레임
        e = (N.inverted() @ R).to_euler('XYZ')
        rx, ry, rz = (math.degrees(a) for a in e)
        key = ("+Y", "+Z") if self.opts.get("platform") == "MIXAMO" else ("+Y", "-Z")

        def near(v, t, tol=15.0):
            return abs((v - t + 180.0) % 360.0 - 180.0) <= tol
        self.log(tr("뼈방향 오프셋 {p0}: 축 키 {p1}, {p2} rx={p3:.3f} ry={p4:.3f} rz={p5:.3f}, 조건 {p6}개 검사 시작",
                    p0=bone, p1=key, p2=bone + "(rest)", p3=rx, p4=ry, p5=rz, p6=1))
        ok = near(ry, 0.0) and near(rz, 0.0)
        self.log(tr("뼈방향 오프셋 {p0}: 조건 {p1} -> {p2}", p0=bone, p1=0, p2=ok))
        if ok:
            # Maya판: 컨트롤 rotateX = −rx 후 프리즈 — 앞뒤 기울기(rx)만 상쇄하고, 15° 안의 ry·rz는 남는다
            self.log(tr("뼈 방향 배치 사용자 지정 회전 오프셋: {p0}.rotateX = {p1}", p0=bone, p1=round(-rx, 3)))
            return (Matrix.Rotation(math.radians(-rx), 3, 'X') @ N.inverted()).to_euler()
        self.log(tr("뼈방향 오프셋 {p0}: 조건 {p1}개 전부 안 맞음 — 적용 없이 건너뜀", p0=bone, p1=1))
        return N.inverted().to_euler()

    def front_up_local(self, bone: str):
        """본 로컬에서 뼈와 수직인 두 축(±X·±Z) 중 월드 앞쪽(−Y)에 가장 가까운 축 f와, 남은 축을 위(+Z)로
        향하게 한 w. 쇄골·hand Set 셰이프 방향 기준(T포즈·A포즈 모두 같은 규칙)."""
        from mathutils import Vector
        M = self.arm.data.bones[bone].matrix_local.to_3x3()
        Mi = M.inverted()
        front = Mi @ Vector((0.0, -1.0, 0.0))
        up = Mi @ Vector((0.0, 0.0, 1.0))
        if abs(front.x) >= abs(front.z):
            f = Vector((1.0 if front.x > 0 else -1.0, 0.0, 0.0))
            w = Vector((0.0, 0.0, 1.0 if up.z > 0 else -1.0))
        else:
            f = Vector((0.0, 0.0, 1.0 if front.z > 0 else -1.0))
            w = Vector((1.0 if up.x > 0 else -1.0, 0.0, 0.0))
        return f, w

    @staticmethod
    def euler_from_axes(x, y, z):
        """위젯 X·Y·Z가 본 로컬의 x·y·z 벡터로 가게 하는 회전(오른손 좌표계로 맞춤)."""
        from mathutils import Matrix
        m = Matrix((x, y, z)).transposed()
        if m.determinant() < 0:
            m.col[0] = -m.col[0]
        return m.to_euler('XYZ')

    def add_object(self, ob) -> None:
        """리그가 쓰는 보조 오브젝트(척추 IK 커브 등) — 초기화 때 같이 지운다."""
        self.rec.setdefault("objects", []).append(ob.name)

    def add_constraint(self, bone: str, ctype: str, name: str):
        pb = self.arm.pose.bones[bone]
        con = pb.constraints.new(ctype)
        con.name = name
        if self._kind.get(bone) is None:          # 빌더가 만들지 않은 본(DEF) — 따로 기록
            self.rec["def_constraints"].append([bone, con.name])
        return con

    def add_separator(self, bone: str, label: str) -> None:
        """Maya판 구분선 enum 속성("------------"). 숨김 문자열 속성 \"_sep_<이름>\"으로 순서 자리만 잡고,
        RISO Rig Attr 패널이 그 자리에 회색 구분줄로 그린다. 문자열이라 키프레임 대상이 아니다
        (Whole Character 키잉 세트도 건너뜀 — Maya판 채널 박스 구분선처럼)."""
        self.add_prop(bone, f"_sep_{label}", "------------")

    def add_prop(self, bone: str, prop: str, value, **ui) -> None:
        pb = self.arm.pose.bones[bone]
        pb[prop] = value
        if isinstance(value, float) and "step" not in ui:
            # 드래그 감도(Blender 숫자 칸: 1픽셀 = step/100) — 기본 1이면 ±60 범위에 수천 픽셀이 필요하다.
            # 범위 폭의 대략 200픽셀에 전체를 움직이도록, 0~1급 속성은 0.01/px, 표시 자리수도 범위에 맞춤
            lo = ui.get("soft_min", ui.get("min"))
            hi = ui.get("soft_max", ui.get("max"))
            rng = (hi - lo) if (lo is not None and hi is not None) else 2.0
            ui["step"] = max(1, int(round(rng / 2.0))) if rng > 2.0 else 1
            ui.setdefault("precision", 1 if rng > 20.0 else 2)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            ui.setdefault("default", value)          # Reset to Default가 처음 값으로(지정 안 하면 0)
        if ui:
            pb.id_properties_ui(prop).update(**ui)
        if self._kind.get(bone) is None:
            self.rec["props"].append([bone, prop])

    # 마무리 -----------------------------------------------------------
    def assign_collections(self) -> None:
        colls = self.arm.data.collections
        made = {}
        for kind, cname in (("CTRL", COLL_CTRL), ("MCH", COLL_MCH)):
            names = [n for n, k in self._kind.items() if k == kind]
            if not names:
                continue
            c = colls.get(cname) or colls.new(cname)
            if cname not in self.rec["collections"]:
                self.rec["collections"].append(cname)
            for n in names:
                c.assign(self.arm.data.bones[n])
            made[kind] = c
        if "MCH" in made:
            made["MCH"].is_visible = False
        # 컨트롤 회전 방식 기본값 = XYZ 오일러(Maya판 기본 rotateOrder xyz). 부위의 pose 단계보다
        # 먼저 넣으므로, 트위스트 값을 뽑는 컨트롤처럼 Maya판이 순서를 바꾸는 곳은 부위 코드가 덮어쓴다
        for n, k in self._kind.items():
            if k == "CTRL":
                self.arm.pose.bones[n].rotation_mode = 'XYZ'
        for pb in self.arm.pose.bones:                   # 원래 뼈(DEF)도 Maya판처럼 XYZ
            if pb.name not in self._kind and pb.rotation_mode == 'QUATERNION':
                pb.rotation_mode = 'XYZ'


    def save(self) -> None:
        self.arm[REG_KEY] = json.dumps(self.rec)
        self.arm.data[META_KEY] = json.dumps(self.meta)


# ── 빌드 / 초기화 ──────────────────────────────────────────
_UNHIDDEN = {}   # 모드 전환 동안 잠깐 보이게 한 오브젝트 → 원래 숨김 상태(OBJECT로 돌아올 때 복원)


def _set_mode(arm, mode: str) -> None:
    """arm을 활성으로 하고 모드 전환. 숨겨진 오브젝트(눈·뷰포트 끔)도 전환되도록 잠깐 보이게 했다가,
    OBJECT 모드로 돌아올 때 원래대로 숨긴다(사용자가 스킨 아마추어를 숨겨 둔 경우 등)."""
    vl = bpy.context.view_layer
    if mode != 'OBJECT' and arm.name not in _UNHIDDEN and (arm.hide_viewport or arm.hide_get()):
        _UNHIDDEN[arm.name] = (arm.hide_viewport, arm.hide_get())
        arm.hide_viewport = False
        arm.hide_set(False)
    vl.objects.active = arm
    target = 'EDIT_ARMATURE' if mode == 'EDIT' else ('POSE' if mode == 'POSE' else 'OBJECT')
    if bpy.context.mode != target:
        bpy.ops.object.mode_set(mode=mode)
    if mode == 'OBJECT' and arm.name in _UNHIDDEN:
        hv, hs = _UNHIDDEN.pop(arm.name)
        arm.hide_viewport = hv
        arm.hide_set(hs)


def to_object_mode(*candidates) -> None:
    """OBJECT 모드로. 활성 오브젝트가 없거나 숨겨져 있어도 — 후보 중 쓸 수 있는 것을 활성으로 잡아 전환."""
    if bpy.context.mode == 'OBJECT':
        return
    vl = bpy.context.view_layer
    act = vl.objects.active
    if act is None or act.name not in vl.objects:
        act = next((c for c in candidates if c is not None and c.name in vl.objects), None)
    if act is None:
        return
    prev = (act.hide_viewport, act.hide_get())
    act.hide_viewport = False
    act.hide_set(False)
    vl.objects.active = act
    try:
        bpy.ops.object.mode_set(mode='OBJECT')
    finally:
        act.hide_viewport = prev[0]
        act.hide_set(prev[1])


HELPERS_SUFFIX = "_Helpers"          # 예전(0.11.1) 부속 컬렉션 — 지금은 만들지 않음, 남아 있으면 정리


def _relink(ob, dest):
    """오브젝트를 dest 컬렉션 하나에만 둔다."""
    for c in list(ob.users_collection):
        if c is not dest:
            c.objects.unlink(ob)
    if ob.name not in dest.objects:
        dest.objects.link(ob)


def _adopt(ob, rig, dest):
    """리그의 자식(숨김)으로 — Maya판 rig_GRP 안처럼 아웃라이너에서 리그 밑에 보인다."""
    from mathutils import Matrix
    _relink(ob, dest)
    if ob.parent is not rig:
        mw = ob.matrix_world.copy()
        ob.parent = rig
        ob.matrix_parent_inverse = Matrix.Identity(4)
        ob.matrix_world = mw
    ob.hide_viewport = True
    ob.hide_render = True
    ob.hide_select = True


def _remove_if_empty(name):
    import bpy
    c = bpy.data.collections.get(name)
    if c is not None and not c.objects and not c.children:
        bpy.data.collections.remove(c)


# 리그에 기록하는 riso_version = 피커가 읽는 리그 속성(매니페스트·디폼)의 '형식' 버전.
# 애드온 배포 버전(blender_manifest.toml)과 따로 둔다 — 피커는 앞자리가 SUPPORTED_MAJOR(0)보다 크면
# 지원하지 않는 리그로 보므로, 배포 버전을 1.0.0으로 올려도 이 값은 형식이 바뀔 때만 올린다.
RISO_FORMAT_VERSION = "0.21"


def _addon_version() -> str:
    """blender_manifest.toml의 version(애드온 배포 버전)."""
    import os
    import re as _re
    p = os.path.join(os.path.dirname(__file__), "..", "..", "..", "blender_manifest.toml")
    try:
        m = _re.search(r'^version\s*=\s*"([^"]+)"', open(p, encoding="utf-8").read(), _re.M)
        return m.group(1) if m else "0.0"
    except OSError:
        return "0.0"


def _write_manifest(ctx, parts):
    from . import manifest_collect
    try:
        setpart = next((p for p in parts if type(p).__name__ == "SetPart"), None)
        src = str(getattr(ctx.scene.riso, "platform", "") or "").lower()
        manifest_collect.write(ctx, setpart, RISO_FORMAT_VERSION, src)
    except Exception as e:  # noqa: BLE001
        ctx.log(tr("경고: 피커용 빌드 내역을 쓰지 못했습니다 — {p0}", p0=e))


def mark_overridable(rig) -> int:
    """컨트롤 리그 포즈 본의 사용자 속성(IKFK · Auto_Rotate · 롤 · Stretch · {뼈}_Roll · Global_Scale …)에
    '라이브러리 오버라이드 가능' 표시. Blender는 파이썬으로 만든 사용자 속성을 이 표시 없이는 오버라이드에서 잠근다.
    표시는 원본(리그 파일)에 있어야 하므로 링크된 것·오버라이드된 것에는 하지 않는다. 표시한 수 반환."""
    if rig is None or rig.type != 'ARMATURE' or rig.library is not None or rig.override_library is not None:
        return 0
    n = 0
    for pb in rig.pose.bones:
        for k in pb.keys():
            if k == "_RNA_UI":
                continue
            path = '["{}"]'.format(k.replace('"', '\\"'))
            try:
                if not pb.is_property_overridable_library(path):
                    pb.property_overridable_library_set(path, True)
                    n += 1
            except (TypeError, ValueError, RuntimeError):
                pass
    return n


def organize_outliner(rig, object_names=()):
    """아웃라이너 정리: 셰이프 원본(이 리그가 쓰는 것)과 보조 오브젝트(IK 커브·라티스)를 모두 리그의 숨긴 자식으로,
    리그와 같은 컬렉션에. 따로 부속 컬렉션을 두지 않는다(최상위 = 스킨 뼈대 · 리그)."""
    import bpy
    dest = rig.users_collection[0] if rig.users_collection else bpy.context.scene.collection
    owner = _linked(rig, SKEL_KEY)
    for n in object_names:
        ob = bpy.data.objects.get(n)
        if ob is not None:
            _adopt(ob, rig, dest)
            if owner is not None:
                ob[HELPER_KEY] = owner                # 리그가 직접 지워져도 초기화가 찾아 지우도록
    used = {pb.custom_shape for pb in rig.pose.bones if pb.custom_shape is not None}
    for ob in used:
        owner = ob.parent
        if owner is None or owner.type != 'ARMATURE' or owner is rig:   # 다른 리그가 이미 맡은 셰이프는 그대로
            _adopt(ob, rig, dest)
    old = bpy.data.collections.get(rig.name + HELPERS_SUFFIX)       # 예전 부속 컬렉션 정리
    if old is not None:
        for ob in list(old.objects):
            _adopt(ob, rig, dest)
        for ch in list(old.children):
            old.children.unlink(ch)
    _remove_if_empty(rig.name + HELPERS_SUFFIX)
    _remove_if_empty(shp.WIDGET_COLLECTION)
    return dest


def _release_widgets(rig):
    """리그를 지우기 전에: 이 리그가 맡은 셰이프 원본 중 다른 아마추어가 아직 쓰는 것은 그 아마추어에게 넘긴다."""
    import bpy
    for ob in [o for o in rig.children if o.name.startswith(shp.WIDGET_PREFIX)]:
        others = [a for a in bpy.data.objects if a.type == 'ARMATURE' and a is not rig and a.pose
                  and any(pb.custom_shape is ob for pb in a.pose.bones)]
        if others:
            dest = others[0].users_collection[0] if others[0].users_collection else bpy.context.scene.collection
            _adopt(ob, others[0], dest)


def _create_rig(skel):
    """컨트롤 리그 아마추어를 새로 만들고 원래 뼈를 같은 레스트·계층으로 복사(Deform 끔). 빌드 중에는 원래 이름 그대로
    (부위 코드가 원래 이름으로 짓도록) — 마무리에서 접미어를 붙인다."""
    import bpy
    data = bpy.data.armatures.new(skel.name + RIG_SUFFIX)
    rig = bpy.data.objects.new(skel.name + RIG_SUFFIX, data)
    for c in (skel.users_collection or [bpy.context.scene.collection]):
        c.objects.link(rig)
    rig.parent = skel.parent
    rig.parent_type, rig.parent_bone = skel.parent_type, skel.parent_bone
    rig.matrix_parent_inverse = skel.matrix_parent_inverse.copy()
    rig.matrix_world = skel.matrix_world.copy()
    data.display_type = skel.data.display_type
    rig.show_in_front = False                          # Plugin Setting "컨트롤 리그 앞에 표시"가 빌드 끝에 정함
    _set_mode(rig, 'EDIT')
    try:
        ebs = data.edit_bones
        for b in skel.data.bones:
            eb = ebs.new(b.name)
            eb.head, eb.tail = b.head_local.copy(), b.tail_local.copy()
            eb.matrix = b.matrix_local.copy()
            eb.length = b.length
            eb.use_deform = False
            eb.inherit_scale = b.inherit_scale
            eb.use_inherit_rotation = b.use_inherit_rotation
            eb.use_local_location = b.use_local_location
        for b in skel.data.bones:
            if b.parent is not None:
                ebs[b.name].parent = ebs[b.parent.name]
                ebs[b.name].use_connect = False          # 대리 본은 컨스트레인트로만 움직임 — 연결되면 이동을 버림
    finally:
        _set_mode(rig, 'OBJECT')
    for b in skel.pose.bones:
        rig.pose.bones[b.name].rotation_mode = b.rotation_mode
    rig[SKEL_KEY] = skel                               # 오브젝트 참조 — 이름을 바꿔도 연결 유지
    skel[RIG_KEY] = rig
    return rig


def _set_connected(skel, names, value):
    """스킨 뼈대의 연결 표시만 바꾼다(위치·방향·계층 그대로)."""
    import bpy
    if not names:
        return
    prev = bpy.context.view_layer.objects.active
    _set_mode(skel, 'EDIT')
    try:
        ebs = skel.data.edit_bones
        for n in names:
            if n in ebs and ebs[n].parent is not None:
                ebs[n].use_connect = value
    finally:
        _set_mode(skel, 'OBJECT')
        if prev is not None:
            bpy.context.view_layer.objects.active = prev


def _bind_skeleton(skel, rig, names, log):
    """대리 본에 접미어를 붙이고(Blender가 컨스트레인트 대상·드라이버를 함께 고침), 스킨 뼈대 뼈마다 RISO_Bind.
    연결된(Connected) 스킨 뼈는 컨스트레인트의 이동을 버리므로 연결만 풀고 기록해 둔다(Maya 조인트엔 연결 개념이 없음)."""
    conn = [b.name for b in skel.data.bones if b.use_connect]
    if conn:
        _set_connected(skel, conn, False)
        skel[CONNECTED_KEY] = json.dumps(conn)
        log(tr("빌드: 스킨 뼈대 연결(Connected) 해제 {p0}개 — 위치·방향 그대로, 리그 초기화 때 복원", p0=len(conn)))
    for n in names:
        b = rig.data.bones.get(n)
        if b is not None:
            b.name = proxy(n)
    # 대리 본은 애니메이터가 만질 본이 아님 — 본 컬렉션 RISO_CopyBone에 모아 숨김(Bone Collections에서 다시 켤 수 있음)
    colls = rig.data.collections
    cb = colls.get(COPYBONE_COLL) or colls.new(COPYBONE_COLL)
    for n in names:
        b = rig.data.bones.get(proxy(n))
        if b is not None:
            cb.assign(b)
    cb.is_visible = False
    for n in names:
        pb = skel.pose.bones.get(n)
        if pb is None or proxy(n) not in rig.data.bones:
            continue
        for c in [c for c in pb.constraints if c.name == BIND_CON]:
            pb.constraints.remove(c)
        c = pb.constraints.new('COPY_TRANSFORMS')
        c.name = BIND_CON
        c.target, c.subtarget = rig, proxy(n)
        c.target_space = c.owner_space = 'WORLD'
        pb.location, pb.rotation_quaternion, pb.rotation_euler, pb.scale = (0, 0, 0), (1, 0, 0, 0), (0, 0, 0), (1, 1, 1)
    log(tr("빌드: 스킨 뼈대 연결 — {p0}개 뼈가 {p1}의 대리 본(*{p2})을 따름", p0=len(names), p1=rig.name, p2=PROXY_SUFFIX))


def build(scene, arm, parts, comps, shape_settings, log: LogFn = _nolog, opts=None, all_comps=None) -> BuildContext:
    """parts: edit(ctx)·pose(ctx)를 가진 부위 객체 목록(순서대로 실행).
    arm = 스킨 뼈대(사용자 아마추어). 컨트롤 리그를 따로 만들어 거기에 짓고, 끝에 스킨 뼈대를 연결한다."""
    if has_build(arm):
        reset(arm, _nolog)
    skel = arm
    names = [b.name for b in skel.data.bones]
    arm = _create_rig(skel)
    log(tr("빌드: 컨트롤 리그 {p0} 생성 — 원래 뼈 {p1}개를 대리 본으로", p0=arm.name, p1=len(names)))
    ctx = BuildContext(scene, arm, comps, shape_settings, log, opts)
    ctx.skel = skel
    ctx.all_comps = all_comps if all_comps is not None else comps   # 꺼진 섹션 포함(가이드 L→R 미러용)
    ctx.log_mirrors()
    from .parts.root import char_length_or_none
    L = char_length_or_none(ctx)
    if L is None:
        log(tr("캐릭터 길이 계산 실패(Root/Head 없음) — 폴백값 {p0} 사용", p0=167.0074))
    else:
        log(tr("Root~Head 길이(L) = {p0:.4f}", p0=L * 100.0))     # Maya판 단위(cm)로 표시
    _set_mode(arm, 'EDIT')
    try:
        for part in parts:
            part.edit(ctx)
        n_flat = ctx._apply_flat_requests()
        log(tr("빌드: FK 스케일 평면 구조 — 스케일 상속 끊기 {p0}개, Follow 대상 스케일 빼기 {p1}개",
               p0=n_flat, p1=len(ctx._flat_of)))
    finally:
        _set_mode(arm, 'OBJECT')
    ctx.assign_collections()
    for part in parts:
        part.pose(ctx)
    ctx._apply_flat_scale()
    for part in parts:                       # 평가가 필요한 마무리(IK Pole Angle 확인 등)
        if hasattr(part, "finalize"):
            part.finalize(ctx)
    ctx.freeze_locked_channels()             # 잠긴 채널 = 구동됨(보라색, 직접 입력 불가)
    mark_overridable(arm)                    # 링크 + Library Override에서 사용자 속성(IKFK 등)을 바꿀 수 있게
    ctx.save()
    _bind_skeleton(skel, arm, names, log)
    organize_outliner(arm, ctx.rec.get("objects", []))
    _write_manifest(ctx, parts)                 # 피커용 빌드 내역(riso_ 속성) — 실패해도 빌드는 성공
    arm.show_in_front = bool(ctx.opts.get("rig_in_front", False))
    arm.update_tag()
    skel.update_tag()
    import bpy as _bpy
    _bpy.context.view_layer.update()
    # Maya판: 팔·다리 뒤에 공용 Global Scale 연결을 한 번(Blender판은 한 아마추어 안이라 연결이
    # 따로 필요 없지만, 같은 시점에 같은 로그를 남긴다)
    log(tr("빌드: 공용 Global Scale 연결"))
    # Maya판 _build_spine_channel_lock — 팔·다리 뒤 한 번(잠금 자체는 각 부위에서 이미 걸었음)
    if ctx.opts.get("ctrl_lock_enabled", True) and any(c["type"] == "spine" for c in comps):
        log(tr("빌드: Spine 계열 컨트롤 채널 잠금"))
    return ctx


def _count_constraints(arm, rec) -> int:
    pbs = arm.pose.bones
    return (sum(len(pbs[n].constraints) for n in rec["bones"] if n in pbs)
            + len(rec["def_constraints"]))


def record_size(arm) -> int:
    rig = rig_of(arm)
    if rig is not None and rig is not arm:
        return len(rig.data.bones) + len((load_record(rig) or {}).get("objects", []))
    rec = load_record(arm) or {}
    return sum(len(rec.get(k, [])) for k in ("bones", "def_constraints", "drivers", "collections", "props", "objects"))


def _reset_leftovers(skel, log) -> int:
    """리그 오브젝트가 (직접 지워져) 없을 때 — 스킨 뼈대에 남은 RISO_Bind · 연결 기록 · 보조 오브젝트만 정리."""
    import bpy
    n = 0
    for pb in skel.pose.bones:
        c = pb.constraints.get(BIND_CON)
        if c is not None:
            pb.constraints.remove(c)
            n += 1
    for ob in [o for o in bpy.data.objects if _linked(o, HELPER_KEY) is skel]:
        data = ob.data
        bpy.data.objects.remove(ob)
        if data is not None and getattr(data, "users", 1) == 0 and isinstance(data, bpy.types.Curve):
            bpy.data.curves.remove(data)
        n += 1
    if CONNECTED_KEY in skel.keys():
        try:
            _set_connected(skel, json.loads(skel[CONNECTED_KEY]), True)
        except (TypeError, ValueError):
            pass
        del skel[CONNECTED_KEY]
    if RIG_KEY in skel.keys():
        del skel[RIG_KEY]
    shp.remove_unused_widgets()
    _remove_if_empty(shp.WIDGET_COLLECTION)
    bpy.context.view_layer.objects.active = skel
    log(tr("리그 초기화: 컨트롤 리그가 없어 스킨 뼈대에 남은 연결만 정리했습니다 — {p0}개", p0=n))
    return n


def reset(arm, log: LogFn = _nolog) -> int:
    """기록대로 지운다. 지운 개수. 로그는 Maya판 undo_build와 같은 문구.
    분리 구조: 컨트롤 리그 오브젝트를 통째로 지우고 스킨 뼈대의 RISO_Bind를 뗀다(스킨 뼈대는 빌드 전 그대로)."""
    import bpy
    skel = skeleton_of(arm)
    rig = rig_of(skel)
    if rig is not None and rig is not skel:
        deleted = 0
        rec = load_record(rig) or {}
        for oname in rec.get("objects", []):                  # 척추·애드본 IK 커브 등 보조 오브젝트
            ob = bpy.data.objects.get(oname)
            if ob is not None:
                data = ob.data
                bpy.data.objects.remove(ob)
                if data is not None and data.users == 0 and isinstance(data, bpy.types.Curve):
                    bpy.data.curves.remove(data)
                deleted += 1
        for pb in skel.pose.bones:
            c = pb.constraints.get(BIND_CON)
            if c is not None:
                pb.constraints.remove(c)
                deleted += 1
        to_object_mode(rig, skel)
        data = rig.data
        n = len(data.bones)
        helpers = rig.name + HELPERS_SUFFIX
        _release_widgets(rig)
        bpy.data.objects.remove(rig)
        if data.users == 0:
            bpy.data.armatures.remove(data)
        deleted += n
        if RIG_KEY in skel:
            del skel[RIG_KEY]
        if CONNECTED_KEY in skel:                             # 빌드 때 푼 연결 복원
            try:
                _set_connected(skel, json.loads(skel[CONNECTED_KEY]), True)
            except (TypeError, ValueError):
                pass
            del skel[CONNECTED_KEY]
        shp.remove_unused_widgets()
        _remove_if_empty(shp.WIDGET_COLLECTION)
        _remove_if_empty(helpers)
        bpy.context.view_layer.objects.active = skel
        log(tr("리그 초기화 완료 — 삭제 {p0}개, 이미 없음 {p1}개, 실패 {p2}개", p0=deleted, p1=0, p2=0))
        return deleted
    if has_leftovers(skel):
        return _reset_leftovers(skel, log)
    rec = load_record(arm)
    if rec is None:
        log(tr("리그 초기화: 되돌릴 빌드 기록이 없습니다."))
        return 0
    deleted = missing = failed = 0
    pbs = arm.pose.bones
    for path, index in rec.get("drivers", []):
        try:
            if arm.driver_remove(path, index):
                deleted += 1
            else:
                missing += 1
        except (TypeError, RuntimeError):
            missing += 1
    for bone, cname in rec.get("def_constraints", []):
        pb = pbs.get(bone)
        con = pb.constraints.get(cname) if pb else None
        if con is not None:
            pb.constraints.remove(con)
            deleted += 1
        else:
            missing += 1
    for bone, prop in rec.get("props", []):
        pb = pbs.get(bone)
        if pb is not None and prop in pb:
            del pb[prop]
            deleted += 1
        else:
            missing += 1
    _set_mode(arm, 'EDIT')
    try:
        ebs = arm.data.edit_bones
        for name in reversed(rec.get("bones", [])):
            eb = ebs.get(name)
            if eb is not None:
                try:
                    ebs.remove(eb)
                    deleted += 1
                except (RuntimeError, ReferenceError) as e:
                    failed += 1
                    log(tr("리그 초기화: {p0} 삭제 실패 — {p1}", p0=name, p1=e))
            else:
                missing += 1
    finally:
        _set_mode(arm, 'OBJECT')
    import bpy
    for oname in rec.get("objects", []):                  # 척추 IK 커브 등 보조 오브젝트
        ob = bpy.data.objects.get(oname)
        if ob is not None:
            data = ob.data
            bpy.data.objects.remove(ob)
            if data is not None and data.users == 0 and isinstance(data, bpy.types.Curve):
                bpy.data.curves.remove(data)
            deleted += 1
        else:
            missing += 1
    colls = arm.data.collections
    for cname in rec.get("collections", []):
        c = colls.get(cname)
        if c is not None:
            colls.remove(c)
            deleted += 1
        else:
            missing += 1
    shp.remove_unused_widgets()
    del arm[REG_KEY]
    if META_KEY in arm.data:
        del arm.data[META_KEY]
    log(tr("리그 초기화 완료 — 삭제 {p0}개, 이미 없음 {p1}개, 실패 {p2}개", p0=deleted, p1=missing, p2=failed))
    return deleted
