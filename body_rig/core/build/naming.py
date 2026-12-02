# -*- coding: utf-8 -*-
"""
core/build/naming.py — 빌더가 만드는 본 이름.

결정 사항: 애니메이터가 보는 컨트롤은 Maya판 이름 그대로(RISO Retarget 이름 약속과
설명서를 공유), 숨김·기계 본만 Blender식 "MCH-" 접두어.
원래 뼈(DEF)는 이름을 바꾸지 않는다.
"""
MCH_PREFIX = "MCH-"

# Maya판과 같은 계층 컨트롤 이름(인수인계 문서 7장 이름 약속)
MASTER_CTRL = "Master_CTRL"
ROOT_CTRL = "root_CTRL"
COG_CTRL = "COG_CTRL"
PELVIS_CTRL = "Pelvis_CTRL"


def ctrl(base: str) -> str:
    """예: ctrl("Master") → Master_CTRL"""
    return f"{base}_CTRL"


def fk_ctrl(bone: str) -> str:
    """예: upperarm_l → upperarm_l_FK_CTRL"""
    return f"{bone}_FK_CTRL"


def mch(name: str) -> str:
    """예: mch("upperarm_l_FK") → MCH-upperarm_l_FK"""
    return f"{MCH_PREFIX}{name}"


def is_rig_bone(name: str) -> bool:
    return name.endswith("_CTRL") or name.startswith(MCH_PREFIX)
