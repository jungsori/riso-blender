# -*- coding: utf-8 -*-
"""
core/build/keys.py — CTRL Build 설정 키(컨트롤 셰이프·색 한 칸 = 키 하나).

키 이름은 Maya판 _shape_selectors 키와 같게(예: arm_fk_L, leg_pv_R, hand_set_L).
컴포넌트마다 어떤 키가 생기는지를 여기 한 곳에서 정한다. 부위별 세부 키(스파인
관절별, 손가락별 등)는 해당 마일스톤에서 늘린다.

반환 형식: (키, 화면 라벨, 프리셋 목록 키, 기본 셰이프)
"""
from __future__ import annotations

from typing import List, Tuple

from .shape_data import SHAPE_PRESETS

Key = Tuple[str, str, str, str]


def _first(preset: str, fallback: str = "circle") -> str:
    lst = SHAPE_PRESETS.get(preset)
    return lst[0] if lst else fallback


PER_SEP = "__"     # 셰이프 개별 지정 칸 = "<공용 칸>__<관절·체인 이름>" (Maya판 f"{공용 키}_{관절}")

# Maya판 Finger·Toe 개별 지정 목록 순서(_FINGER_ORDER · _TOE_ORDER)
FINGER_ORDER = ["finger_index", "finger_middle", "finger_ring", "finger_pinky", "finger_thumb"]
TOE_ORDER = ["toe_index", "toe_middle", "toe_ring", "toe_pinky", "toe_thumb"]


def per_key(main: str, item: str) -> str:
    """공용 칸 main 아래의 개별 지정 칸 이름(item = 관절 이름, Toe는 발가락 이름)."""
    return f"{main}{PER_SEP}{item}"


def is_per_key(key: str) -> bool:
    return PER_SEP in key


def ordered(comps, order):
    """Maya판 표시 순서(order에 없는 것은 뒤로, 원래 순서 유지)."""
    return sorted(comps, key=lambda c: order.index(c.comp_name) if c.comp_name in order else len(order))


def arm_ik_items(joints):
    """Maya판 Arm IK 개별 지정 항목: upperArm → lowerArm → hand(마지막 관절)."""
    js = list(joints)
    if not js:
        return []
    out = [js[0]] + ([js[1]] if len(js) > 1 else [])
    return out + ([js[-1]] if js[-1] not in out else [])


def leg_ik_items(joints):
    """Maya판 Leg IK 개별 지정 항목: thigh → calf → foot(3번째 관절, 없으면 마지막)."""
    js = list(joints)
    if not js:
        return []
    foot = js[2] if len(js) > 2 else js[-1]
    out = [js[0]] + ([js[1]] if len(js) > 1 else [])
    return out + ([foot] if foot not in out else [])


def component_keys(comp_type: str, side: str, name: str, notes: str, joints=()) -> List[Key]:
    s = side
    if comp_type == "root":
        role = {"COG": "COG", "pelvis": "Pelvis"}.get(notes, "Root")
        k = f"root_{role}"
        # Maya판 기본값: Root square, COG diamond, Pelvis cube (목록 첫 항목이 아님).
        # Root·COG는 Sub 컨트롤 칸이 붙는다(Maya판 MultiShapeSelector 항목 disp / disp_sub)
        d = {"Root": "square", "COG": "diamond", "Pelvis": "cube"}[role]
        out = [(k, role, k, d)]
        if role in ("Root", "COG"):
            out.append((f"{k}_sub", f"{role}_sub", k, d))
        return out
    if comp_type == "spine":
        return ([("spine_fk", "FK", "spine_fk", "circle")]
                + [(f"spine_fk_{j}", j, "spine_fk", "circle") for j in joints]     # 셰이프 개별 지정
                + [("spine_ik", "IK", "spine_ik", "circle")]
                + [(f"spine_ik_{n:02d}", f"spine_{n:02d}_IK", "spine_ik", "circle") for n in (1, 2, 3)]
                + [("spine_set", "Set", "spine_set", "cross")])
    if comp_type == "head":
        # Maya판 Neck = MultiShapeSelector(목 관절마다 개별 지정, 마지막 관절 = Head 제외)
        return ([("head_neck", "Neck", "head_neck", "circle")]
                + [(per_key("head_neck", j), j, "head_neck", "circle") for j in list(joints)[:-1]]
                + [("head", "Head", "head", "circle"),
                   ("head_eye", "Eye", "head_eye", "eyes")])
    if comp_type == "limb" and name == "clavicle":
        return [(f"clavicle_{s}", "Clavicle", "clavicle", "clavicle")]
    if comp_type == "limb" and name in ("arm", "leg"):
        # Maya판 순서: FK → IK → Hand(Foot) Set → PV. FK·IK는 관절마다 개별 지정
        fk, ik = f"{name}_fk_{s}", f"{name}_ik_{s}"
        items = arm_ik_items(joints) if name == "arm" else leg_ik_items(joints)
        st_key, st_lab = (f"hand_set_{s}", "Hand Set") if name == "arm" else (f"foot_set_{s}", "Foot Set")
        return ([(fk, "FK", fk[:-2], "circle")]
                + [(per_key(fk, j), j, fk[:-2], "circle") for j in joints]
                + [(ik, "IK", ik[:-2], "cube")]
                + [(per_key(ik, j), j, ik[:-2], "cube") for j in items]
                + [(st_key, st_lab, st_key[:-2], "cross"),
                   (f"{name}_pv_{s}", "PV", f"{name}_pv", "octahedron")])
    if comp_type == "finger":
        # Maya판: Finger 셰이프·색은 한 칸(finger_{side}) — 손가락별 그룹 아래 관절마다 개별 지정
        return [(per_key(f"finger_{s}", j), j, "finger_fk", "circle") for j in joints]
    if comp_type == "twist":
        return []          # 팔·다리로 나눠야 해서 ensure_ctrl_keys가 twist_split으로 만든다
    if comp_type == "toe":
        # Maya판: Toe 셰이프·색은 한 칸(toe_{side}) — 발가락마다 개별 지정
        return [(per_key(f"toe_{s}", name), name.replace("toe_", ""), "toe_fk", "circle")]
    if comp_type == "prop":
        # 프랍: 한 칸(prop_{이름}) — 2마디 이상이면 관절마다 개별 지정(애드본과 같은 규칙)
        main = f"prop_{name}"
        out = [(main, "FK", "prop", "cube")]
        if len(joints) > 1:
            out += [(per_key(main, j), j, "prop", "cube") for j in joints]
        return out
    if comp_type == "extra":
        main = f"addbone_{name}"
        out = [(main, "FK", main, "circle")]
        if len(joints) > 1:                       # Maya판: 2마디 이상 체인만 관절마다 개별 지정
            out += [(per_key(main, j), j, main, "circle") for j in joints]
        return out
    return []


FINGER_KEY: Key = ("finger_{s}", "Finger", "finger_fk", "circle")
TOE_KEY: Key = ("toe_{s}", "Toe", "toe_fk", "circle")


# Master_Set_CTRL — Maya판에서 애드본이 있을 때 머리 위에 만드는 설정 컨트롤(애드본 단계에서 사용)
MASTER_KEY: Key = ("master_set", "Set", "master_set", "cross")
ADDBONE_SET_KEY: Key = ("addbone_set", "Set", "addbone_set", "circle")


# COG 뼈가 없는 리그에서 Pelvis 섹션에 붙는 빌린 COG 칸(Maya판 f"{key}_cog", f"{key}_cog_sub")
BORROWED_COG_KEYS = [("root_Pelvis_cog", "COG", "root_COG", "diamond"),
                     ("root_Pelvis_cog_sub", "COG_sub", "root_COG", "diamond")]


def twist_key(side: str, limb: str) -> Key:
    return (f"twist_{limb}_fk_{side}", "FK", "twist_fk", "rectangle")
