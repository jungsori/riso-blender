# -*- coding: utf-8 -*-
"""common/link.py — 스킨 뼈대 ↔ 컨트롤 리그 연결(Body Rig가 만들고, Retarget 등이 읽음).
서로를 오브젝트 참조로 저장(이름을 바꿔도 유지). 예전 파일(이름 문자열)은 찾으면 참조로 옮김."""
import bpy

RIG_KEY, SKEL_KEY = "riso_rig", "riso_skeleton"


def _linked(ob, key):
    if ob is None:
        return None
    v = ob.get(key)
    if isinstance(v, bpy.types.Object):
        try:
            return v if v.name in bpy.data.objects else None
        except ReferenceError:
            return None
    if isinstance(v, str) and v:
        o = bpy.data.objects.get(v)
        if o is not None:
            try:
                ob[key] = o
            except (TypeError, AttributeError):
                pass
        return o
    return None


def is_rig(ob) -> bool:
    """빌드가 만든 컨트롤 리그인지(스킨 뼈대를 가리키는 표식이 있음)."""
    return ob is not None and SKEL_KEY in ob.keys()


def rig_of(arm):
    """스킨 뼈대 → 컨트롤 리그 오브젝트(없으면 None). 리그를 주면 그대로."""
    if arm is None:
        return None
    if is_rig(arm):
        return arm
    return _linked(arm, RIG_KEY)


def skeleton_of(arm):
    """컨트롤 리그 → 스킨 뼈대(리그가 아니면 그대로)."""
    if arm is None or not is_rig(arm):
        return arm
    return _linked(arm, SKEL_KEY) or arm


def current_skeleton(scene):
    """지금 다루는 스킨 뼈대 — Body Rig의 Skeleton Analyzer에 지정된 아마추어(모듈 공용 대상)."""
    st = getattr(scene, "riso", None)
    return getattr(st, "armature", None) if st is not None else None
