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
from . import genshin, starrail, honkai3

PLATFORM = "game"                     # 아마추어 표식 riso_platform 값
MARK_GAME = "riso_game_asset"         # 아마추어 표식 — 어떤 게임인지(소문자 키)

# (열쇠, 표시 이름, 모듈) — 끝에 붙임(파일엔 번호로 저장돼 앞 순서를 바꾸면 기존 값이 밀림)
GAMES = (
    ("GENSHIN", "Genshin", genshin),
    ("STARRAIL", "Honkai: Star Rail", starrail),
    ("HONKAI3", "Honkai Impact 3rd", honkai3),
)
# 자동 감지 순서 — Honkai 3rd를 Genshin보다 먼저(UI 모델의 Avatar_ 뼈를 Genshin 감싸는 뼈로 오인하지 않게).
# Honkai 3rd 감지는 전용 표시 뼈가 있어야만 참이라 Genshin · 일반 Biped를 잡지 않는다.
_DETECT_ORDER = ("HONKAI3", "GENSHIN", "STARRAIL")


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
