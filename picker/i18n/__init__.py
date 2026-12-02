# -*- coding: utf-8 -*-
"""한/영/일 문자열. 사용자에게 보이는 한국어 문장은 합니다체로 씁니다.

Blender판: 언어는 RISO 공용 설정(Plugin Setting 맨 위)을 따른다 — Maya판의 optionVar 대신.
strings.py는 Maya판 그대로. tr(키, **값)도 Maya판과 같다.
"""
from __future__ import absolute_import

from .strings import STRINGS

LANGUAGES = (("ko", u"한국어"), ("en", u"English"), ("ja", u"日本語"))
DEFAULT_LANGUAGE = "ko"
_current = None              # 시험·도구용으로 직접 정한 언어(없으면 RISO 공용 언어)


def get_language():
    if _current is not None:
        return _current
    try:
        from ...common.i18n import get_language as _common
        code = _common()
        return code if code in dict(LANGUAGES) else DEFAULT_LANGUAGE
    except Exception:  # noqa: BLE001 — RISO 밖(시험)에서 불러도 동작
        return DEFAULT_LANGUAGE


def set_language(code):
    """시험·도구용. 평소엔 RISO 공용 언어를 따르므로 부를 일이 없다."""
    global _current
    if code in dict(LANGUAGES) or code is None:
        _current = code


def tr(key, **kwargs):
    entry = STRINGS.get(key)
    if entry is None:
        return key
    text = entry.get(get_language()) or entry.get("en") or key
    if kwargs:
        try:
            return text.format(**kwargs)
        except (KeyError, IndexError):
            return text
    return text
