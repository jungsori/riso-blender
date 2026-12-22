# -*- coding: utf-8 -*-
"""body_rig/core/game_assets — 게임 에셋 스켈레톤 지원(Platform = Game Asset).

흐름(소리 결정, 2026-12-18):
  Platform에서 Game Asset을 고르면 아래에 게임 선택 칸이 하나 더 나온다.
  게임마다 모듈 하나(예: genshin.py)를 두고, 이 목록(GAMES)에 붙인다.
  각 모듈은 같은 이름의 함수를 가진다:
    detect(names)            — 그 게임 스켈레톤인지(① 자동 감지)
    cleanup(arm, log)        — ① 정리: 웨이트 없는 게임 시스템 뼈 삭제 · 계층 정리(바인드는 건드리지 않음)
    rename_map(names, parents) — ②의 읽기 창 / ③의 실제 이름 변경에 쓰는 {원래 이름: RISO 이름}
    is_prop(name)            — 무기(프랍) 뼈 — 지우지 않고 남김(Maya판 Prop Follow 설계용)
게임 에셋의 몸 뼈대는 3ds Max Biped 규칙을 그대로 따르므로, ③ 일반화는 Biped 흐름을 쓴다.
"""
from . import genshin, starrail, honkai3, zzz

PLATFORM = "game"                     # 아마추어 표식 riso_platform 값
MARK_GAME = "riso_game_asset"         # 아마추어 표식 — 어떤 게임인지(소문자 키)

# (열쇠, 표시 이름, 모듈) — 끝에 붙임(파일엔 번호로 저장돼 앞 순서를 바꾸면 기존 값이 밀림)
GAMES = (
    ("GENSHIN", "Genshin", genshin),
    ("STARRAIL", "Honkai: Star Rail", starrail),
    ("HONKAI3", "Honkai Impact 3rd", honkai3),
    ("ZZZ", "Zenless Zone Zero", zzz),
)
# 자동 감지 순서 — 젠존제(Avatar_<Female|Male>_SizeNN_)를 맨 앞, 그다음 Honkai 3rd, Genshin
# (모두 Avatar_로 시작하는 감싸는 뼈가 있어, 좁은 표시부터 본다). 각 감지는 전용 표시 뼈가 있어야만 참.
_DETECT_ORDER = ("ZZZ", "HONKAI3", "GENSHIN", "STARRAIL")


def module_of(key: str):
    """게임 열쇠(GENSHIN 등, 대소문자 무관) → 모듈. 없으면 None."""
    k = (key or "").upper()
    for gk, _label, mod in GAMES:
        if gk == k:
            return mod
    return None


def detect(names):
    """이름 목록으로 게임을 알아본다 → 게임 열쇠(GENSHIN 등) 또는 None."""
    names = list(names)
    for gk in _DETECT_ORDER:
        if module_of(gk).detect(names):
            return gk
    return None


ROOT = "root"          # ①이 남기는 루트 본 이름 — RISO 관례(소문자)
SRC_ROOT = "Root"      # 원본 게임 파일(과 1.1.2까지 정리한 파일)의 루트 이름


def unify_root_name(arm):
    """원본의 Root 본 → root. cleanup 앞에서 부른다(웨이트 · 애니메이션 연결은 Blender가 같이 옮긴다)."""
    bones = arm.data.bones
    if SRC_ROOT not in bones or ROOT in bones:
        return False
    bones[SRC_ROOT].name = ROOT
    return True


def free_bone_names(arm, log=None):
    """③ 이름 정리 뒤 — 뼈와 이름이 같은 메쉬 오브젝트(무기 메쉬 'Weapon' 등)를 '{이름}_Mesh'로 바꾼다.
    Blender에서는 겹쳐도 되지만, 엔진용 FBX에서는 뼈와 메쉬가 같은 이름의 노드가 되어 언리얼이 뼈 이름을 바꿀 수 있다.
    이 뼈대의 메쉬만 보고, 링크된 메쉬는 건드리지 않는다. {원래: 새} 반환."""
    import bpy
    from .. import normalizer as nz
    bones, out = arm.data.bones, {}
    skinned = set(nz.skinned_meshes(arm))
    for ob in list(bpy.data.objects):
        if ob.type != 'MESH' or ob.name not in bones or not (ob in skinned or ob.parent is arm):
            continue
        if ob.library is not None or ob.override_library is not None:
            continue
        old, k = ob.name, 2
        new = old + "_Mesh"
        while new in bpy.data.objects or new in bones:
            new, k = "{}_Mesh{}".format(old, k), k + 1
        ob.name = new
        out[old] = new
        if log:
            from ....common.i18n import tr
            log(tr("게임 에셋 이름 정리: 뼈와 이름이 겹쳐 메쉬 '{p0}'의 이름을 '{p1}'로 바꿨습니다", p0=old, p1=new))
    return out
