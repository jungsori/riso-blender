# -*- coding: utf-8 -*-
"""
ops/test_ops.py — 리그 테스트(Plugin Setting · 리그 테스트 섹션).
  · 드라이버 목록 출력 — 컨트롤 리그의 드라이버 구성(대상·식·변수)을 공개해 리그 구조를 그대로 볼 수 있게
  · 스케일 애니메이션 테스트 · 스케일 애니메이션 테스트 지우기 — 엔진(언리얼)으로 넘길 스케일 애니메이션을
    바로 확인. 테스트 키는 resources/maya/scale_test_keys.json(Maya RISO 리그에서 찍어 내보낸 키).
"""
import json
import math

import bpy

from ...common.i18n import tr
from .analyze_ops import log
from .build_ops import _export_skeleton


class RISO_OT_list_drivers(bpy.types.Operator):
    """리그의 드라이버를 전부 텍스트 RISO_Drivers.txt에 적는다(본별 · 식 · 변수). RISO Log엔 요약."""
    bl_idname = "riso.list_drivers"
    bl_label = "List Drivers"
    bl_description = "컨트롤 리그의 드라이버(대상·식·변수)를 Text Editor의 RISO_Drivers.txt에 모두 출력합니다"

    @classmethod
    def poll(cls, context):
        from ..core.build import engine as _eng
        arm = _eng.rig_of(context.scene.riso.armature) or context.scene.riso.armature    # 드라이버는 컨트롤 리그에
        return arm is not None and arm.animation_data is not None and len(arm.animation_data.drivers) > 0

    def execute(self, context):
        """전부를 텍스트 RISO_Drivers.txt에(RISO Log는 마지막 300줄만 보관해 앞쪽이 잘렸음). 로그엔 요약만.
        본별로 묶고, 식·변수(종류·대상 본·채널·공간)를 모두 적는다. 변수 없는 상수 드라이버(잠금 채널)는 끝에 한 줄씩."""
        import bpy
        import re
        from .analyze_ops import log
        from ..core.build import engine as _eng
        scene = context.scene
        arm = _eng.rig_of(scene.riso.armature) or scene.riso.armature
        drivers = arm.animation_data.drivers

        def var_text(v):
            t = v.targets
            if v.type == 'SINGLE_PROP':
                return f"{v.name} = {t[0].data_path}"
            if v.type == 'TRANSFORMS':
                return (f"{v.name} = {t[0].bone_target or t[0].id.name}.{t[0].transform_type}"
                        f" [{t[0].transform_space}{', ' + t[0].rotation_mode if t[0].transform_type.startswith('ROT') else ''}]")
            if v.type == 'LOC_DIFF':
                return f"{v.name} = 거리({t[0].bone_target}, {t[1].bone_target}) [{t[0].transform_space}]"
            if v.type == 'ROTATION_DIFF':
                return f"{v.name} = 회전차({t[0].bone_target}, {t[1].bone_target})"
            return f"{v.name} = {v.type}"
        by_bone, consts, other = {}, [], []
        for fc in drivers:
            d = fc.driver
            m = re.match(r'pose\.bones\["([^"]+)"\]\.?(.*)', fc.data_path)
            bone, prop = (m.group(1), m.group(2)) if m else (None, fc.data_path)
            line = f"{prop}[{fc.array_index}] = {d.expression}"
            if not d.variables:
                consts.append(f"{fc.data_path}[{fc.array_index}] = {d.expression}")
                continue
            entry = [line] + [f"      {var_text(v)}" for v in d.variables]
            if not d.is_valid:
                entry[0] += "   ← 오류"
            (by_bone.setdefault(bone, []) if bone else other).append(entry)
        out = [f"# RISO 드라이버 — {arm.name} · 식 있는 드라이버 {len(drivers) - len(consts)}개 · 상수(잠금) {len(consts)}개", ""]
        for bone in sorted(by_bone):
            out.append(f"■ {bone}")
            for e in by_bone[bone]:
                out.append("    " + e[0])
                out.extend(e[1:])
            out.append("")
        for e in other:
            out.extend(e)
        out += ["", f"# 상수 드라이버(잠긴 채널 고정) {len(consts)}개"] + consts
        txt = bpy.data.texts.get("RISO_Drivers.txt") or bpy.data.texts.new("RISO_Drivers.txt")
        txt.clear()
        txt.write("\n".join(out) + "\n")
        n_bad = sum(1 for fc in drivers if not fc.driver.is_valid)
        log(scene, tr("드라이버 {p0}개 — {p1}", p0=len(drivers), p1=arm.name))
        log(scene, tr("식 있는 드라이버 {p0}개(본 {p1}개), 상수(잠금) {p2}개, 오류 {p3}개 — 전체는 Text Editor의 RISO_Drivers.txt",
                      p0=len(drivers) - len(consts), p1=len(by_bone), p2=len(consts), p3=n_bad))
        self.report({'INFO'}, tr("드라이버 목록을 RISO_Drivers.txt에 썼습니다"))
        return {'FINISHED'}


# ── 엔진 스케일 확인용 테스트 애니메이션 ────────────────────────────────────────────
TEST_KEY = "_riso_dev_scale_backup"     # 저장 키 이름은 그대로(예전 장면의 백업도 지울 수 있게)


def _test_rig(context):
    from ...common.link import rig_of
    sk = _export_skeleton(context)
    rig = rig_of(sk) if sk is not None else None
    return sk, (rig if rig is not None and rig is not sk else None)


def _test_find(rig, pattern):
    import re
    rx = re.compile(pattern, re.I)
    return next((pb for pb in rig.pose.bones if rx.match(pb.name)), None)


def _test_file():
    import os
    return os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "resources", "maya",
                        "scale_test_keys.json")


class RISO_OT_scale_test(bpy.types.Operator):
    """엔진(언리얼)으로 넘길 스케일 애니메이션 확인용 — 소리가 Maya RISO 리그에 찍은 테스트 키
    (resources/maya/scale_test_keys.json, 1~196프레임 — 소리가 찍은 1~66프레임을 3배로 늘림: 손·발 IK 스트레치 + 아래팔·종아리 IK 컨트롤 + Volume Offset,
    Hand_Scale·Foot_Scale, IKFK 전환 후 팔다리를 굽힌 채 위팔·허벅지·아래팔·종아리 FK 길이 늘림 — 부모 한 축 스케일 +
    자식 회전이라 일반 FBX 내보내기와 차이가 드러남)를 같은 이름의 컨트롤에 넣는다. '스케일 애니메이션 테스트 지우기'로 넣기 전 상태로 되돌린다."""
    bl_idname = "riso.scale_test"
    bl_label = "Scale Animation Test"
    bl_description = "스케일 애니메이션 테스트 키를 이 리그에 넣습니다. '스케일 애니메이션 테스트 지우기'로 되돌립니다"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        from ...retarget.core import backup
        _sk, rig = _test_rig(context)
        return rig is not None and not backup.has(rig, TEST_KEY)

    def execute(self, context):
        return _apply_key_file(self, context, _test_file())


class RISO_OT_scale_test_clear(bpy.types.Operator):
    bl_idname = "riso.scale_test_clear"
    bl_label = "Clear Scale Animation Test"
    bl_description = "스케일 애니메이션 테스트 키를 지우고 넣기 전 상태(키·포즈·잠금·프레임 범위)로 되돌립니다"
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        from ...retarget.core import backup
        _sk, rig = _test_rig(context)
        return rig is not None and backup.has(rig, TEST_KEY)

    def execute(self, context):
        from ...retarget.core import backup
        _sk, rig = _test_rig(context)
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        ok, _n = backup.restore(context, rig, TEST_KEY)
        mk = TEST_KEY + "_muted"
        if mk in rig.keys():
            try:
                for path, i in json.loads(rig[mk]):
                    d = next((x for x in rig.animation_data.drivers if x.data_path == path and x.array_index == i), None)
                    if d is not None:
                        d.mute = False
            except Exception:  # noqa: BLE001
                pass
            del rig[mk]
        msg = tr("스케일 애니메이션 테스트를 지웠습니다") if ok else tr("스케일 애니메이션 테스트: 저장해 둔 상태를 찾지 못했습니다")
        log(context.scene, msg, "INFO" if ok else "ERROR")
        self.report({'INFO'} if ok else {'ERROR'}, msg)
        return {'FINISHED'} if ok else {'CANCELLED'}


# ── Maya에서 찍은 키 넣기(스케일 애니메이션 테스트 키 JSON 형식) ─────────────────────────────
_UNIT_M = {"mm": 0.001, "cm": 0.01, "m": 1.0, "km": 1000.0, "in": 0.0254, "ft": 0.3048, "yd": 0.9144}


def _maya_to_blender(v, up):
    from mathutils import Vector
    v = Vector(v)
    return Vector((v.x, -v.z, v.y)) if up == "y" else v


def _axis_pairs(maya_axes, bl3):
    """Maya 로컬 X·Y·Z → (Blender 축 번호, 부호). 여섯 가지 축 순서 중 방향이 가장 잘 맞는 것(합)을 고른다 —
    캐릭터가 달라 팔 각도가 조금 달라도 축끼리 겹치지 않게. 너무 안 맞으면 None."""
    from itertools import permutations
    B = [bl3.col[j].normalized() for j in range(3)]
    A = [a.normalized() for a in maya_axes]
    best, best_sum = None, -1.0
    for perm in permutations(range(3)):
        tot = sum(abs(A[i].dot(B[perm[i]])) for i in range(3))
        if tot > best_sum:
            best, best_sum = perm, tot
    if best_sum < 1.5:                                  # 평균 |cos| < 0.5 — 60° 넘게 어긋남
        return None
    return [(best[i], 1.0 if A[i].dot(B[best[i]]) >= 0 else -1.0, abs(A[i].dot(B[best[i]]))) for i in range(3)]


_NAME_ALIASES = (("lowerarm", ("forearm", "lower_arm")), ("forearm", ("lowerarm", "lower_arm")),
                 ("upperarm", ("upper_arm",)), ("thigh", ("upperleg", "upper_leg")), ("calf", ("lowerleg", "lower_leg")))


def _alias_ctrl(lower, name):
    """Maya·Blender 리그의 관절·세그먼트 네이밍 차이(lowerarm ↔ foreArm, calf ↔ lowerLeg 등)."""
    low = name.lower()
    for a, alts in _NAME_ALIASES:
        if a in low:
            for b in alts:
                hit = lower.get(low.replace(a, b))
                if hit is not None:
                    return hit
    return None


def _sample(keys, f):
    """[[프레임, 값]] 직선 보간 — 이동 세 축의 키 프레임이 서로 다를 때 빈 축을 채우는 데."""
    if not keys:
        return 0.0
    if f <= keys[0][0]:
        return keys[0][1]
    for (f0, v0), (f1, v1) in zip(keys, keys[1:]):
        if f0 <= f <= f1:
            return v0 if f1 == f0 else v0 + (v1 - v0) * (f - f0) / (f1 - f0)
    return keys[-1][1]


def apply_maya_keys(context, rig, data, log_fn):
    """JSON의 키를 리그 컨트롤에 넣는다. 반환 = (넣은 컨트롤 수, 못 찾은 이름들, 축 짝을 못 찾은 이름들, 끈 드라이버 목록,
    리그에 없어 건너뛴 사용자 속성 [(컨트롤, 속성, 값이 기본값과 다른지)])."""
    import math
    scene = context.scene
    P = rig.pose.bones
    lower = {pb.name.lower(): pb for pb in P}
    up = str(data.get("up_axis", "y")).lower()
    k = _UNIT_M.get(str(data.get("linear_unit", "cm")), 0.01) / (scene.unit_settings.scale_length or 1.0)
    deg = str(data.get("angle_unit", "deg")).startswith("deg")
    ad = rig.animation_data_create()
    if ad.action is None:
        ad.action = bpy.data.actions.new(rig.name + "_MayaKeys")
    W3 = rig.matrix_world.to_3x3()
    done, missing, noaxis, muted, skipped = 0, [], [], [], []
    start = int(math.floor(data.get("start") or 0))

    def mute(path, i):
        for d in ad.drivers:
            if d.data_path == path and d.array_index == i and not d.mute:
                d.mute = True
                muted.append([path, i])

    for name, c in data.get("controls", {}).items():
        pb = P.get(name) or lower.get(name.lower()) or _alias_ctrl(lower, name)
        if pb is None:
            missing.append(name)
            continue
        B3 = W3 @ pb.bone.matrix_local.to_3x3()
        pairs = _axis_pairs([_maya_to_blender(a, up) for a in c.get("axes", [])], B3) if c.get("axes") else None
        if pairs is None:
            noaxis.append(pb.name)
            pairs = [(0, 1.0, 0.0), (1, 1.0, 0.0), (2, 1.0, 0.0)]
        curves = c.get("curves", {})
        base = 'pose.bones["{}"].'.format(pb.name)
        for i, ax in enumerate("XYZ"):
            j, sgn, _d = pairs[i]
            for f, v in curves.get("scale" + ax, []):
                mute(base + "scale", j)
                pb.lock_scale[j] = False
                s_ = pb.scale.copy()
                s_[j] = v
                pb.scale = s_
                pb.keyframe_insert("scale", index=j, frame=f)
            rk = curves.get("rotate" + ax, [])
            if rk and pb.rotation_mode in ('QUATERNION', 'AXIS_ANGLE'):
                log_fn(tr("스케일 애니메이션 테스트: {p0}는 쿼터니언 회전이라 회전 키를 건너뜁니다", p0=pb.name), "WARN")
                rk = []
            for f, v in rk:
                mute(base + "rotation_euler", j)
                pb.lock_rotation[j] = False
                e = pb.rotation_euler.copy()
                e[j] = sgn * (math.radians(v) if deg else v)
                pb.rotation_euler = e
                pb.keyframe_insert("rotation_euler", index=j, frame=f)
        tk = [curves.get("translate" + ax, []) for ax in "XYZ"]
        if any(tk):
            PA = [_maya_to_blender(a, up) for a in c.get("parent_axes", [[1, 0, 0], [0, 1, 0], [0, 0, 1]])]
            inv = B3.inverted_safe()
            for i in range(3):
                mute(base + "location", i)
            pb.lock_location = (False, False, False)
            for f in sorted({f for ks in tk for f, _v in ks}):
                v = [_sample(ks, f) for ks in tk]
                w = (PA[0] * v[0] + PA[1] * v[1] + PA[2] * v[2]) * k
                pb.location = inv @ w
                pb.keyframe_insert("location", frame=f)
        for a, ks in curves.items():                   # 사용자 속성(Stretch·IKFK 등) — 같은 이름이 있을 때만
            if a in ("translateX", "translateY", "translateZ", "rotateX", "rotateY", "rotateZ",
                     "scaleX", "scaleY", "scaleZ"):
                continue
            key = next((x for x in pb.keys() if x.lower() == a.lower()), None)
            if key is None:                        # 빌드 옵션에 따라 없는 속성(Length·Volume Offset 등) — 건너뛰고 알림
                skipped.append((pb.name, a, any(abs(v - 1.0) > 1e-4 for _f, v in ks)))
                continue
            if not isinstance(pb[key], (int, float)):
                continue
            mute(base + '["{}"]'.format(key), 0)
            for f, v in ks:
                pb[key] = type(pb[key])(v)
                pb.keyframe_insert('["{}"]'.format(key), frame=f)
        for a, v in c.get("static", {}).items():       # 키 없이 값만 있던 사용자 속성(IKFK 등) — 시작 프레임에 한 번
            key = next((x for x in pb.keys() if x.lower() == a.lower()), None)
            if key is None and a not in curves:
                skipped.append((pb.name, a, isinstance(v, (int, float)) and abs(v - 1.0) > 1e-4))
                continue
            if key is None or not isinstance(pb[key], (int, float)) or a in curves:
                continue
            mute(base + '["{}"]'.format(key), 0)
            pb[key] = type(pb[key])(v)
            pb.keyframe_insert('["{}"]'.format(key), frame=start)
        done += 1
    # IK 컨트롤에 키가 있는데 같은 쪽 Set의 IKFK 값이 파일에 없으면(Maya에서 키 없이 IK로 두고 찍은 경우) IK로
    ctrls = data.get("controls", {})
    for name, c in ctrls.items():
        if not name.endswith("_IK_CTRL") or not c.get("curves"):
            continue
        set_name = name[:-len("_IK_CTRL")] + "_Set_CTRL"
        sc_ = ctrls.get(set_name, {})
        if any(a.lower() == "ikfk" for a in list(sc_.get("curves", {})) + list(sc_.get("static", {}))):
            continue
        pb = P.get(set_name) or lower.get(set_name.lower()) or _alias_ctrl(lower, set_name)
        if pb is None or "IKFK" not in pb.keys():
            continue
        mute('pose.bones["{}"]["IKFK"]'.format(pb.name), 0)
        pb["IKFK"] = type(pb["IKFK"])(1)
        pb.keyframe_insert('["IKFK"]', frame=start)
        log_fn(tr("스케일 애니메이션 테스트: {p0}에 키가 있는데 {p1}의 IKFK 값이 파일에 없어 IK(1)로 두었습니다", p0=name, p1=pb.name), "WARN")
    return done, missing, noaxis, muted, skipped


# 빌드 옵션에 따라 생기는 IK 컨트롤 속성 → Plugin Setting 옵션 이름(건너뛸 때 안내)
_OPTIONAL_ATTRS = (("length_offset_", "IK Length Offset"), ("volume_offset_", "Squash + IK Volume Offset"))


def _pv_follow_limb(rig, frame, muted):
    """스케일 애니메이션 테스트용 — 오른팔·오른발 PV 컨트롤의 Follow를 hand·foot 칸으로(Maya 테스트 장면과 같게. 왼쪽 PV는 그대로).
    좌우는 이름 규칙 대신 PV 위치로 — 캐릭터 오른쪽 = Blender −X.
    칸 번호는 리그마다 달라(COG 칸 유무) 컨트롤 메타의 Follow 이름에서 찾는다. 시작 프레임에 키를 넣어
    '스케일 애니메이션 테스트 지우기'가 액션·속성과 함께 되돌린다."""
    try:
        meta = json.loads(rig.data.get("riso_ctrl_meta", "{}"))
    except Exception:  # noqa: BLE001
        return []
    done = []
    for name, m in meta.items():
        labels = (m.get("enums") or {}).get("Follow") or []
        idx = next((i for i, lab in enumerate(labels) if str(lab).lower() in ("hand", "foot")), None)
        pb = rig.pose.bones.get(name)
        if idx is None or pb is None or "Follow" not in pb.keys():
            continue
        if (rig.matrix_world @ pb.bone.head_local).x >= 0.0:      # 왼쪽(+X) PV는 그대로
            continue
        path = 'pose.bones["{}"]["Follow"]'.format(name)
        for d in (rig.animation_data.drivers if rig.animation_data else []):
            if d.data_path == path and not d.mute:
                d.mute = True
                muted.append([path, 0])
        pb["Follow"] = type(pb["Follow"])(idx)
        pb.keyframe_insert('["Follow"]', frame=frame)
        done.append("{}={}".format(name, labels[idx]))
    return done


def _is_segment_ik(name):
    """위·아래 마디 IK 컨트롤(upperArm·foreArm·thigh·calf의 _IK_CTRL) — Plugin Setting 옵션을 켜야 생긴다."""
    low = name.lower()
    return low.endswith("_ik_ctrl") and any(k in low for k in ("upperarm", "forearm", "lowerarm", "thigh", "calf", "lowerleg"))


def _log_skipped(scene, skipped):
    """리그에 없어 건너뛴 속성 알림 — 빌드 옵션 기능(Length·Volume Offset)만 기능별로 한 줄.
    값이 기본값(1)뿐이면 결과에 영향이 없으니 알리지 않는다. 다른 속성(손가락 없이 빌드해 없는 Finger_Anim 등)은
    예전처럼 조용히 건너뛴다."""
    by_opt = {}
    for ctrl, attr, changed in skipped:
        opt = next((o for pre, o in _OPTIONAL_ATTRS if attr.lower().startswith(pre)), None)
        if opt is not None:
            if changed:
                by_opt.setdefault(opt, []).append(f"{ctrl}.{attr}")
    for opt, items in by_opt.items():
        log(scene, tr("스케일 애니메이션 테스트: 이 리그는 {p0} 없이 빌드되어 {p1}개 키를 건너뛰었습니다 — Plugin Setting에서 {p0}를 켜고 "
                      "다시 빌드하면 들어갑니다 ({p2})", p0=opt, p1=len(items), p2=", ".join(items)), "WARN")
    return sum(len(v) for v in by_opt.values())


def _apply_key_file(op, context, path):
    from ...retarget.core import backup
    scene = context.scene
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except Exception as e:  # noqa: BLE001
        msg = tr("스케일 애니메이션 테스트: 파일을 읽지 못했습니다 — {p0}", p0=e)
        log(scene, msg, "ERROR"); op.report({'ERROR'}, msg)
        return {'CANCELLED'}
    if not data.get("riso_keys") or not data.get("controls"):
        msg = tr("스케일 애니메이션 테스트: 스케일 애니메이션 테스트 키 파일이 아닙니다")
        log(scene, msg, "ERROR"); op.report({'ERROR'}, msg)
        return {'CANCELLED'}
    _sk, rig = _test_rig(context)
    if context.mode != 'OBJECT':
        bpy.ops.object.mode_set(mode='OBJECT')
    backup.take(context, rig, TEST_KEY)
    done, missing, noaxis, muted, skipped = apply_maya_keys(context, rig, data, lambda m, lv: log(scene, m, lv))
    pv_set = _pv_follow_limb(rig, int(math.floor(data.get("start") or 0)), muted)
    if pv_set:
        log(scene, tr("스케일 애니메이션 테스트: 오른팔·오른발 PV Follow를 손·발로 맞췄습니다 ({p0})", p0=", ".join(pv_set)))
    rig[TEST_KEY + "_muted"] = json.dumps(muted)
    fps = float(data.get("fps") or 0)
    if fps > 0:
        scene.render.fps, scene.render.fps_base = max(1, round(fps)), max(1, round(fps)) / fps
    if data.get("start") is not None:
        scene.frame_start, scene.frame_end = int(math.floor(data["start"])), int(math.ceil(data["end"]))
        scene.frame_set(scene.frame_start)
    seg_ik = [n for n in missing if _is_segment_ik(n)]
    for n in missing:
        if n not in seg_ik:
            log(scene, tr("스케일 애니메이션 테스트: 리그에 {p0}가 없어 건너뜁니다", p0=n), "WARN")
    if seg_ik:                                     # 빌드 옵션으로 생기는 위·아래 마디 IK 컨트롤
        log(scene, tr("스케일 애니메이션 테스트: 이 리그는 {p0} 없이 빌드되어 {p1}개 키를 건너뛰었습니다 — Plugin Setting에서 {p0}를 켜고 "
                      "다시 빌드하면 들어갑니다 ({p2})", p0="UpperArm·LowerArm·Thigh·Calf IK CTRL",
                      p1=len(seg_ik), p2=", ".join(seg_ik)), "WARN")
    for n in noaxis:
        log(scene, tr("스케일 애니메이션 테스트: {p0}의 축 짝을 찾지 못해 X·Y·Z 그대로 넣었습니다", p0=n), "WARN")
    n_skip = _log_skipped(scene, skipped)
    msg = tr("스케일 애니메이션 테스트 키를 넣었습니다: 컨트롤 {p0}개(없음 {p1}개), 프레임 {p2}~{p3}, {p4}fps",
             p0=done, p1=len(missing), p2=data.get("start"), p3=data.get("end"), p4=fps)
    log(scene, msg)
    op.report({'WARNING'} if missing or noaxis or n_skip else {'INFO'}, msg)
    return {'FINISHED'}


classes = (RISO_OT_list_drivers,
           RISO_OT_scale_test, RISO_OT_scale_test_clear)


from ...common.i18n import register_class as _i18n_register


def register():
    for c in classes:
        _i18n_register(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
