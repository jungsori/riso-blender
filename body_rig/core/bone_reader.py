# -*- coding: utf-8 -*-
"""
core/bone_reader.py — 분석기용 읽기 어댑터(Blender 구현).

분석기(skeleton_analyzer)가 씬에 묻는 질문 8가지에 답한다. 읽기 전용이며
씬을 바꾸지 않는다.

Armature 오브젝트 자체를 "가상 최상위 null"로 노출한다:
  · is_joint(가상 null) == False
  · 부모가 없는 모든 본의 parent() == 가상 null
이렇게 하면 Maya판의 "루트 위에 null이 있는가" 규칙(글로벌 스케일 규칙 2·3)이
분석기 코드 변경 없이 그대로 작동한다.

주의: Edit Mode에서는 armature.data.bones가 최신 상태가 아니므로, 이 객체는
Object/Pose Mode에서만 만든다(오퍼레이터가 보장).
"""
from __future__ import annotations

from typing import Any, List, Optional


class BlenderBoneReader:

    def __init__(self, arm_obj):
        if arm_obj is None or arm_obj.type != 'ARMATURE':
            raise ValueError("BlenderBoneReader: Armature 오브젝트가 아님")
        self._obj = arm_obj
        self._bones = arm_obj.data.bones
        # 가상 null 이름 — 본 이름과 겹치면 접미사를 붙여 구분한다
        top = arm_obj.name
        if top in self._bones:
            top = f"{top}_Armature"
        self.top = top

    # ── 8가지 질문 ──
    def exists(self, name: str) -> bool:
        return name == self.top or name in self._bones

    def parent(self, name: str) -> Optional[str]:
        if name == self.top:
            return None
        b = self._bones.get(name)
        if b is None:
            return None
        return b.parent.name if b.parent is not None else self.top

    def children(self, name: str) -> List[str]:
        if name == self.top:
            return [b.name for b in self._bones if b.parent is None]
        b = self._bones.get(name)
        return [c.name for c in b.children] if b is not None else []

    def descendants(self, name: str) -> List[str]:
        out: List[str] = []
        stack = list(reversed(self.children(name)))
        while stack:
            n = stack.pop()
            out.append(n)
            stack.extend(reversed(self.children(n)))
        return out

    def is_joint(self, name: str) -> bool:
        return name != self.top and name in self._bones

    def get_marker(self, name: str, key: str, default: Any = None) -> Any:
        if name == self.top:
            return self._obj.get(key, default)
        b = self._bones.get(name)
        return b.get(key, default) if b is not None else default

    def is_scale_locked(self, name: str) -> bool:
        if name == self.top:
            return any(self._obj.lock_scale)
        pb = self._obj.pose.bones.get(name)
        return any(pb.lock_scale) if pb is not None else False

    def long_name(self, name: str) -> str:
        return name
