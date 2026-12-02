# -*- coding: utf-8 -*-
"""retarget/core/backup.py — 리타겟 초기화: 첫 리타겟(매핑 확인 포함) 직전의 컨트롤 리그 상태를 저장했다가 되돌린다.

저장(리그 오브젝트의 '_riso_rt_backup'에 JSON, 액션은 가짜 사용자를 단 복사본):
  · 액션 — 리타겟이 키를 지우고 굽는 액션의 복사본(링크 원본이면 원본 이름만)과 슬롯
  · 포즈 본 — 위치·회전(오일러·쿼터니언·축각)·크기·회전 방식, 잠금, 사용자 속성(IKFK·Stretch 등)
  · 회전 상수 드라이버 — '잠긴 회전 축 풀기'가 지우는 것
  · 장면 — FPS, 시작·끝 프레임, 지금 프레임
  · 남긴 리타겟 소스 — '리타겟 소스 남기기'로 남은 오브젝트·컬렉션
  · 모션마다 새 액션 — 리타겟이 만든 액션과, 이전 액션을 내린 NLA 트랙(초기화 때 지움)
이미 저장본이 있으면 새로 찍지 않는다 — 리타겟을 여러 번 해도 초기화는 첫 리타겟 직전으로 간다."""
import json

import bpy

KEY = "_riso_rt_backup"
ACT_SUFFIX = "_RISO_before_retarget"


def has(rig, key=KEY):
    return rig is not None and key in rig.keys()


def _load(rig, key=KEY):
    try:
        return json.loads(rig[key])
    except Exception:  # noqa: BLE001
        return None


def _save(rig, data, key=KEY):
    rig[key] = json.dumps(data)


def _custom(pb):
    out = {}
    for k in pb.keys():
        v = pb[k]
        if isinstance(v, (bool, int, float)):
            out[k] = v
    return out


def take(context, rig, key=KEY):
    """첫 리타겟 직전 상태를 저장(이미 있으면 그대로). 반환 = 새로 찍었는지."""
    if rig is None or has(rig, key):
        return False
    scene = context.scene
    ad = rig.animation_data
    act = ad.action if ad else None
    a = {"name": "", "copy": "", "slot": "", "linked": False, "fake": False}
    if act is not None:
        a["name"], a["linked"], a["fake"] = act.name, act.library is not None, bool(act.use_fake_user)
        a["slot"] = ad.action_slot.identifier if ad.action_slot else ""
        if act.library is not None:
            a["lib"] = act.library.filepath
        else:
            cp = act.copy()
            cp.name = rig.name + ACT_SUFFIX + ("" if key == KEY else "_" + key.strip("_"))
            cp.use_fake_user = True
            a["copy"] = cp.name
    bones = {}
    for pb in rig.pose.bones:
        bones[pb.name] = {
            "mode": pb.rotation_mode,
            "loc": list(pb.location), "eul": list(pb.rotation_euler), "quat": list(pb.rotation_quaternion),
            "aa": list(pb.rotation_axis_angle), "scl": list(pb.scale),
            "lk_loc": list(pb.lock_location), "lk_rot": list(pb.lock_rotation), "lk_w": bool(pb.lock_rotation_w),
            "lk_scl": list(pb.lock_scale), "props": _custom(pb)}
    drv = []
    if ad:
        for fc in ad.drivers:
            if fc.data_path.startswith('pose.bones["') and fc.data_path.endswith('"].rotation_euler') \
                    and not fc.driver.variables:
                drv.append([fc.data_path, fc.array_index, fc.driver.type, fc.driver.expression])
    sc = {"fps": scene.render.fps, "fps_base": scene.render.fps_base, "start": scene.frame_start,
          "end": scene.frame_end, "cur": scene.frame_current}
    _save(rig, {"action": a, "bones": bones, "drivers": drv, "scene": sc, "sources": []}, key)
    return True


def add_sources(rig, coll_name, obj_names):
    """'리타겟 소스 남기기'로 남은 소스 — 초기화 때 지운다."""
    data = _load(rig) if has(rig) else None
    if data is None:
        return
    data["sources"].append([coll_name or "", list(obj_names)])
    _save(rig, data)


def add_motion(rig, action_name, track_name):
    """'모션마다 새 액션'으로 만든 액션과 내린 NLA 트랙 — 초기화 때 지운다."""
    data = _load(rig) if has(rig) else None
    if data is None:
        return
    data.setdefault("motions", []).append([action_name, track_name])
    _save(rig, data)


def _remove_motions(rig, motions):
    """리타겟이 만든 NLA 트랙을 지우고, 리타겟이 만든 액션은 쓰는 곳이 없으면 지운다."""
    ad = rig.animation_data
    names = {t for _a, t in motions if t}
    if ad is not None:
        for t in [t for t in ad.nla_tracks if t.name in names]:
            ad.nla_tracks.remove(t)
    created = [a for a, _t in motions]
    if ad is not None and ad.action is not None and ad.action.name in created:
        ad.action = None                                         # 아래 _restore_action이 원래 액션을 건다
    n = 0
    for nme in created:
        act = bpy.data.actions.get(nme)
        if act is not None and act.library is None and act.users - int(act.use_fake_user) <= 0:
            bpy.data.actions.remove(act)
            n += 1
    return n


def _remove_sources(sources):
    n = 0
    for coll_name, names in sources:
        for nme in names:
            ob = bpy.data.objects.get(nme)
            if ob is None:
                continue
            data = ob.data
            ad = ob.animation_data
            act = ad.action if ad else None
            bpy.data.objects.remove(ob)
            if act is not None and act.library is None and act.users - int(act.use_fake_user) == 0:
                bpy.data.actions.remove(act)
            n += 1
            if data is not None and data.users == 0:
                if isinstance(data, bpy.types.Armature):
                    bpy.data.armatures.remove(data)
                elif isinstance(data, bpy.types.Mesh):
                    bpy.data.meshes.remove(data)
        coll = bpy.data.collections.get(coll_name) if coll_name else None
        if coll is not None and not coll.all_objects:
            bpy.data.collections.remove(coll)
    return n


def _restore_action(rig, a):
    """액션을 저장해 둔 복사본으로 — 리타겟이 고친 액션(또는 새로 만든 액션)은 쓰는 곳이 없으면 지운다."""
    ad = rig.animation_data
    cur = ad.action if ad else None
    if not a["name"]:                                            # 원래 액션이 없었음
        if ad is not None:
            ad.action = None
        new = None
    elif a["linked"]:                                            # 링크 원본은 고칠 수 없어 그대로 남아 있음
        new = next((x for x in bpy.data.actions if x.name == a["name"] and x.library is not None
                    and x.library.filepath == a.get("lib")), None)
        if new is None:
            return False
        rig.animation_data_create().action = new
    else:
        new = bpy.data.actions.get(a["copy"])
        if new is None:
            return False
        rig.animation_data_create().action = new
    if cur is not None and cur != new and cur.library is None and cur.users - int(cur.use_fake_user) <= 0:
        bpy.data.actions.remove(cur)
    if new is not None and not a["linked"]:
        old = bpy.data.actions.get(a["name"])                    # 같은 이름이 비었으면 원래 이름으로
        if old is None or (old != new and old.library is None and old.users - int(old.use_fake_user) <= 0):
            if old is not None:
                bpy.data.actions.remove(old)
            new.name = a["name"]
        new.use_fake_user = a["fake"]
    if new is not None and a["slot"]:
        hit = next((s for s in new.slots if s.identifier == a["slot"]), None)
        if hit is not None:
            rig.animation_data.action_slot = hit
    return True


def restore(context, rig, key=KEY):
    """저장한 상태로 되돌리고 저장본을 지운다. 반환 = (성공, 지운 소스 수)."""
    data = _load(rig, key) if has(rig, key) else None
    if data is None:
        return False, 0
    a = data["action"]
    if not a["name"] or a["linked"] or bpy.data.actions.get(a["copy"]) is not None:
        _remove_motions(rig, data.get("motions", []))         # 원래 액션을 되돌릴 수 있을 때만(아니면 아무것도 바꾸지 않음)
    if not _restore_action(rig, a):                            # 저장한 액션을 찾지 못함 — 아무것도 바꾸지 않음
        return False, 0
    for pb in rig.pose.bones:
        b = data["bones"].get(pb.name)
        if b is None:
            continue
        pb.rotation_mode = b["mode"]
        pb.location, pb.rotation_euler, pb.rotation_quaternion = b["loc"], b["eul"], b["quat"]
        pb.rotation_axis_angle, pb.scale = b["aa"], b["scl"]
        pb.lock_location, pb.lock_rotation, pb.lock_scale = b["lk_loc"], b["lk_rot"], b["lk_scl"]
        pb.lock_rotation_w = b["lk_w"]
        for k, v in b["props"].items():
            if k in pb.keys():
                pb[k] = type(pb[k])(v)
    for path, idx, typ, expr in data["drivers"]:
        ad = rig.animation_data_create()
        if any(fc.data_path == path and fc.array_index == idx for fc in ad.drivers):
            continue
        try:
            fc = rig.driver_add(path, idx)
        except Exception:  # noqa: BLE001
            continue
        fc.driver.type = typ
        fc.driver.expression = expr
    sc, scene = data["scene"], context.scene
    scene.render.fps, scene.render.fps_base = sc["fps"], sc["fps_base"]
    scene.frame_start, scene.frame_end = sc["start"], sc["end"]
    n_src = _remove_sources(data["sources"])
    del rig[key]
    scene.frame_set(sc["cur"])
    return True, n_src
