# -*- coding: utf-8 -*-
"""core/naming.py — 이름 규칙(순수 함수, Maya 없이 시험 가능).
· Mixamo 소스 이름 → RISO 관례 뼈 이름, 뼈 이름 대체 표(언리얼·Tripo), 컨트롤 후보, 계층 컨트롤, 스파인 분배.
"""

import math
import re


# Mixamo 원본 이름(사이드·네임스페이스 뗀 이름) → RISO Rig(Mixamo 정규화) 뼈 이름.
# riso_rig/core/rig_normalizers.py 의 MIXAMO_BASE_RENAME_MAP 과 같은 표(독립형이라 복사).
# 확장 대비: Kimodo · ActionForge 등 다른 소스를 붙일 때는 이 표 옆에 소스별 이름표와 키 함수를 둔다.
_MX_BASE = {
    "Spine": "spine_01",
    "Spine1": "spine_02",
    "Spine2": "spine_03",
    "Neck": "neck",
    "Head": "head",
    "Shoulder": "clavicle",
    "Arm": "upperArm",
    "ForeArm": "foreArm",
    "Hand": "hand",
    "UpLeg": "thigh",
    "Leg": "calf",
    "Foot": "foot",
    "ToeBase": "toe",
}


_MX_FINGER_RE = re.compile(r"^Hand(Thumb|Index|Middle|Ring|Pinky)([1-3])$")


_MX_PREFIX_RE = re.compile(r"(?i)^mixamorig\d*[_:]?")


# ── 이름 도우미(순수 함수 — Maya 없이 시험 가능) ───────────────────────
def mixamo_key(node):
    """'|RISO_SRC:mixamorig:LeftArm' / 'mixamorig1:LeftArm' / 'mixamorig_LeftArm' → 'LeftArm'."""
    short = node.split("|")[-1].split(":")[-1]
    return _MX_PREFIX_RE.sub("", short)


def target_bone_for(mx):
    """Mixamo 키 → RISO Rig 뼈 이름. 매핑하지 않는 뼈(끝단 등)는 None."""
    side, base = "", mx
    m = re.match(r"^(Left|Right)(.+)$", mx)
    if m:
        side = "_l" if m.group(1) == "Left" else "_r"
        base = m.group(2)
    if base == "Hips" and not side:
        return "Hips"
    fm = _MX_FINGER_RE.match(base)
    if fm:
        return "{}{}_{:02d}".format(fm.group(1).lower(), side, int(fm.group(2)))
    if base in _MX_BASE:
        b = _MX_BASE[base]
        return b if base.startswith(("Spine", "Neck", "Head")) else b + side
    return None


def ctrl_candidates(bone, ns=""):
    """뼈 → 컨트롤 후보(앞쪽 우선). 팔다리·스파인은 _FK_CTRL, 나머지는 _CTRL."""
    return [ns + bone + "_FK_CTRL", ns + bone + "_CTRL"]


def target_hips(exists, ns=""):
    """타깃 엉덩이 뼈 — 플러그인 ①이 Mixamo Hips를 Pelvis로 개명하므로 Pelvis 우선. 언리얼 관례 pelvis, Hips도."""
    return next((ns + n for n in ("Pelvis", "pelvis", "Hips", "hips") if exists(ns + n)), None)


# 타깃 뼈 이름 대체 표 — (Mixamo 정규화 관례, 다른 관례). foreArm_l이 없으면 lowerArm_l(언리얼) 등
_BONE_ALIASES = (("foreArm", "lowerArm"), ("foreArm", "lowerarm"), ("upperArm", "upperarm"),
                 ("thigh", "upperLeg"), ("calf", "lowerLeg"), ("toe", "ball"))


# 손가락: 우리·Mixamo 정규화 관례 index_l_01 ↔ 언리얼·Tripo 관례 index_01_l (빌더 _finger_base와 같은 규칙)
_FINGER_OURS_RE = re.compile(r"^(thumb|index|middle|ring|pinky)_([lr])_(\d+|end)$")


def resolve_bone(exists, ns, name):
    """타깃 뼈 이름 → 실제 장면 이름(네임스페이스 포함). 없으면 대체 표로 다시 찾고, 그래도 없으면 None."""
    if not name:
        return None
    if exists(ns + name):
        return ns + name
    for base, alt in _BONE_ALIASES:
        if name.startswith(base):
            cand = ns + alt + name[len(base):]
            if exists(cand):
                return cand
    m = _FINGER_OURS_RE.match(name)
    if m:
        cand = "{}{}_{}_{}".format(ns, m.group(1), m.group(3), m.group(2))
        if exists(cand):
            return cand
    return None


_SPINE_SRC = ("Hips", "Spine", "Spine1", "Spine2")


def spine_specs(n):
    """타깃 스파인 n개가 받을 소스 방향. 소스 4점(Hips·Spine·Spine1·Spine2)을 고르게 나눈다.
    각 항목은 키(그대로) 또는 (A, B, B 비율). n=3이면 Spine·Spine1·Spine2 1:1."""
    out = []
    for k in range(1, n + 1):
        u = 3.0 * k / n
        i = int(math.floor(u + 1e-9))
        f = u - i
        out.append(_SPINE_SRC[i] if f < 1e-6 else (_SPINE_SRC[i], _SPINE_SRC[i + 1], f))
    return out


def tier_ctrls(exists, ns=""):
    """(tier1, tier2) — 계층 네이밍 3방식(root_cog / root_pelvis / master_root) 대응."""
    if exists(ns + "Master_CTRL"):
        return ns + "Master_CTRL", (ns + "root_CTRL" if exists(ns + "root_CTRL") else None)
    t1 = ns + "root_CTRL" if exists(ns + "root_CTRL") else None
    for c in ("COG_CTRL", "Pelvis_CTRL"):
        if exists(ns + c):
            return t1, ns + c
    return t1, None


# 매핑 표 순서 — Mixamo 스켈레톤 트리(깊이 우선): 엉덩이 → 몸통 → 목·머리 → 왼팔·손가락 → 오른팔 → 왼다리 → 오른다리
_FINGER_ORDER = ("Thumb", "Index", "Middle", "Ring", "Pinky")
MIXAMO_ORDER = (["Hips", "Spine", "Spine1", "Spine2", "Neck", "Head"]
                + [s + k for s in ("Left", "Right")
                   for k in ["Shoulder", "Arm", "ForeArm", "Hand"]
                   + ["Hand{}{}".format(f, i) for f in _FINGER_ORDER for i in (1, 2, 3)]]
                + [s + k for s in ("Left", "Right") for k in ("UpLeg", "Leg", "Foot", "ToeBase")])
_ORDER_INDEX = dict((k, i) for i, k in enumerate(MIXAMO_ORDER))


def mapping_order_key(label):
    """매핑 표 정렬 키. "Spine(2/5)"·"Neck(1/2)"처럼 나눠 담은 줄은 같은 뼈 자리에서 번호순."""
    m = re.match(r"^(.*?)\((\d+)/\d+\)$", label)
    base, sub = (m.group(1), int(m.group(2))) if m else (label, 0)
    return (_ORDER_INDEX.get(base, len(MIXAMO_ORDER)), sub, label)

