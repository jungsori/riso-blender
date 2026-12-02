# -*- coding: utf-8 -*-
"""picker/detector.py — Blender 판별기(Maya판 riso/detector.py 대체, 같은 함수 이름).

Maya판: rig_GRP의 riso_ 속성 + 네임스페이스. Blender판: 컨트롤 리그 아마추어 오브젝트(*_RIG)의 riso_ 속성 +
**오브젝트 이름**이 네임스페이스 자리(탭의 대상). RISO Rig 코드는 import하지 않는다 — 잇는 것은 속성 사양뿐.
판별: 타입 ARMATURE · riso_rig가 참/거짓 값(스킨 뼈대의 riso_rig = 리그 오브젝트 참조와 구분) · riso_skeleton 있음.
"""
from __future__ import absolute_import

import bpy

from .riso import reader

MARK = "riso_rig"
SKEL_MARK = "riso_skeleton"
DEFORM_MARK = "riso_deform"


def _read_attrs(ob):
    out = {}
    for k in ob.keys():
        if not k.startswith(reader.PREFIX):
            continue
        v = ob[k]
        if k == MARK:
            out[k] = bool(v)
        elif isinstance(v, (str, int, float)):
            out[k] = v
    return out


def is_rig(ob):
    if ob is None or ob.type != 'ARMATURE' or SKEL_MARK not in ob.keys():
        return False
    v = ob.get(MARK)
    return isinstance(v, (bool, int)) and not isinstance(v, bpy.types.ID) and bool(v)


def _scene_objects():
    """지금 장면의 오브젝트만 — 링크된 원본(오버라이드 전, 장면에 없음)이 같은 이름으로 한 번 더 잡히지 않게."""
    sc = getattr(bpy.context, "scene", None)
    return list(sc.objects) if sc is not None else list(bpy.data.objects)


def _get(name):
    """장면 오브젝트를 이름으로(링크 원본과 이름이 같아도 장면 쪽)."""
    return next((o for o in _scene_objects() if o.name == name), None)


def find_rigs():
    """→ [RisoRig] (아마추어 오브젝트 이름순). 표식이 없으면 빈 목록. rig.namespace = 오브젝트 이름."""
    deforms = {}
    for ob in _scene_objects():
        if ob.get(DEFORM_MARK):
            owner = ob.parent.name if ob.parent is not None else ""
            deforms.setdefault(owner, []).append(reader.RisoDeform(ob.name, owner, _read_attrs(ob)))
    rigs = []
    for ob in _scene_objects():
        if not is_rig(ob):
            continue
        rig = reader.parse(_read_attrs(ob), namespace=ob.name, node=ob.name)
        rig.deforms = deforms.get(ob.name, [])
        rigs.append(rig)
    rigs.sort(key=lambda r: r.namespace)
    return rigs


def find_rig(name):
    """해당 아마추어 오브젝트의 리그. 없으면 None."""
    for rig in find_rigs():
        if rig.namespace == name:
            return rig
    return None


def rig_file(name):
    """리그가 링크(또는 라이브러리 오버라이드)면 원본 .blend 경로, 장면 안에서 만든 리그면 None."""
    ob = _get(name)
    if ob is None:
        return None
    lib = ob.library
    if lib is None and ob.override_library is not None and ob.override_library.reference is not None:
        lib = ob.override_library.reference.library
    return bpy.path.abspath(lib.filepath) if lib is not None else None
