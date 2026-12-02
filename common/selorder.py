# -*- coding: utf-8 -*-
"""
utils/selorder.py — 오브젝트 선택 순서 기록(Maya판 "선택 목록 일괄 불러오기"용).

Blender는 오브젝트를 고른 순서를 기록하지 않아서, 활성 오브젝트가 바뀔 때만 Blender가 알려 주는
구독(msgbus)으로 이름을 쌓는다. 매 프레임 검사하지 않고 최근 64개만 들고 있어 부담이 거의 없다.
클릭(Shift+클릭)으로 고르면 그 순서가 남고, 박스 선택처럼 활성이 바뀌지 않은 것은 이름순으로 뒤에 붙는다.
"""
import bpy
from bpy.app.handlers import persistent

_OWNER = object()
_history = []          # 활성이 된 순서(오래된 것 → 최근)
_MAX = 64


def _on_active_change():
    ob = bpy.context.view_layer.objects.active if bpy.context.view_layer else None
    if ob is None:
        return
    if ob.name in _history:
        _history.remove(ob.name)
    _history.append(ob.name)
    del _history[:-_MAX]


def _subscribe():
    bpy.msgbus.clear_by_owner(_OWNER)
    bpy.msgbus.subscribe_rna(key=(bpy.types.LayerObjects, "active"), owner=_OWNER, args=(),
                             notify=_on_active_change)


@persistent
def _on_load(_dummy):
    _history.clear()
    _subscribe()            # 파일을 열면 구독이 지워지므로 다시


def ordered_selection(context, types=("CURVE", "MESH")):
    """지금 선택된 오브젝트를 고른 순서대로. 기록에 없는 것은 이름순으로 뒤에."""
    sel = [ob for ob in context.selected_objects if ob.type in types]
    rank = {n: i for i, n in enumerate(_history)}
    known = sorted((ob for ob in sel if ob.name in rank), key=lambda ob: rank[ob.name])
    rest = sorted((ob for ob in sel if ob.name not in rank), key=lambda ob: ob.name)
    return known + rest


def register():
    _subscribe()
    if _on_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load)


def unregister():
    bpy.msgbus.clear_by_owner(_OWNER)
    if _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    _history.clear()
