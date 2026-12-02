# -*- coding: utf-8 -*-
"""picker/props.py — 사이드바 상태(window_manager.riso_pk_ui). 피커 문서 자체는 session(메모리)."""
import bpy
from bpy.props import EnumProperty, PointerProperty


def _rig_items(self, context):
    """Armature 칸 — RISO 리그 먼저, 그 밖의 아마추어(직접 버튼을 만드는 빈 판용). RISO 스킨 뼈대는 리그로 대신."""
    from .detector import is_rig
    items = [("", "(None)", "", 'BLANK1', 0)]
    objs = [o for o in bpy.context.scene.objects if o.type == 'ARMATURE'] if bpy.context.scene else []
    rigs = sorted(o.name for o in objs if is_rig(o))
    others = sorted(o.name for o in objs if not is_rig(o) and not o.get("riso_rig"))
    for n in rigs:
        items.append((n, n, "RISO", 'OUTLINER_OB_ARMATURE', len(items)))
    for n in others:
        items.append((n, n, "", 'ARMATURE_DATA', len(items)))
    _rig_items.cache = items                      # 문자열을 붙잡아 둠(Blender 동적 열거 규칙)
    return items


def _on_rig(self, context):
    from .ops import on_armature_changed
    on_armature_changed(context)


class RISO_PkUIState(bpy.types.PropertyGroup):
    rig: EnumProperty(name="Armature", items=_rig_items, update=_on_rig)
    tab: EnumProperty(name="Picker Tab", default='PICKER',
                      items=[('MANUAL', "Manual", ""), ('PICKER', "Picker", "")])    # 사이드바 하위 탭


classes = (RISO_PkUIState,)


def register():
    from ..common.i18n import register_class
    for c in classes:
        register_class(c)
    bpy.types.WindowManager.riso_pk_ui = PointerProperty(type=RISO_PkUIState)
    # 피커를 편집하면 올리는 숫자 — 정식 속성 변경이라 .blend가 "저장 안 됨(*)"이 되어, 파일 열기·새 파일·
    # 종료 때 Blender 기본 경고 창이 뜬다(그 창에서 저장하면 수정된 피커 JSON도 함께 저장 — save_post)
    bpy.types.Scene.riso_picker_edits = bpy.props.IntProperty(options={'HIDDEN', 'SKIP_SAVE'})


def unregister():
    del bpy.types.Scene.riso_picker_edits
    del bpy.types.WindowManager.riso_pk_ui
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
