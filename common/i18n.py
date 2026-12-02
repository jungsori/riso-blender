# -*- coding: utf-8 -*-
"""
utils/i18n.py — 다국어(한국어 · English · 日本語).

· 열쇠는 지금의 한국어 문장 그대로다. 코드의 문자열을 tr("…")로 감싸기만 하면 되고,
  번역이 없으면 한국어가 그대로 나온다(안전).
· 변수가 든 문장은 tr("{n}개 생성", n=n)처럼 자리표시를 쓴다.
· (Blender판) 고른 언어는 AddonPreferences에 저장된다. Blender를 껐다 켜도
  유지되고, .blend 파일과는 무관하다.
· 번역표: i18n_en.py, i18n_ja.py — {한국어 문장: 번역}.
"""

SOURCE = "ko"           # 원문 언어 — 코드 속 문장(번역표의 열쇠)이 한국어
DEFAULT = "en"          # 처음 설치했을 때 언어(Preferences 기본값, 2026-12-02부터 영어)
LANGUAGES = [("ko", "한국어"), ("en", "English"), ("ja", "日本語")]

_lang = None
_tables = {}


def get_language() -> str:
    """지금 언어 코드. 애드온 등록 시 AddonPreferences 값으로 set_language가 불린다."""
    global _lang
    if _lang is None:
        _lang = DEFAULT
    return _lang


def set_language(code: str) -> None:
    """언어를 바꾼다. 저장은 AddonPreferences가 맡는다(Blender를 껐다 켜도 유지)."""
    global _lang
    if code not in dict(LANGUAGES):
        code = DEFAULT
    _lang = code


def _table(code: str) -> dict:
    if code not in _tables:
        try:
            if code == "en":
                from . import i18n_en as m
            elif code == "ja":
                from . import i18n_ja as m
            else:
                m = None
            _tables[code] = dict(getattr(m, "STRINGS", {}) or {}) if m else {}
        except Exception:  # noqa: BLE001
            _tables[code] = {}
    return _tables[code]


def tr(text: str, **kw) -> str:
    """text(한국어 문장)를 지금 언어로. 번역이 없으면 한국어 그대로. kw는 {자리표시}에 채운다."""
    lang = get_language()
    s = text if lang == SOURCE else _table(lang).get(text, text)
    if kw:
        try:
            return s.format(**kw)
        except Exception:  # noqa: BLE001 — 번역문 자리표시가 어긋나도 원문으로
            return text.format(**kw)
    return s


def retr(text: str) -> str:
    """저장된 글자를 지금 언어로 — 원문(한국어)이면 tr, 다른 언어로 이미 번역돼 저장된 글자면 원문을 찾아 tr.
    분석 결과처럼 그 시점 언어로 저장된 문구를 언어를 바꾼 뒤에도 맞게 보이게."""
    if not text:
        return text
    for code, _n in LANGUAGES:
        if code == SOURCE:
            continue
        for ko, other in _table(code).items():
            if other == text:
                return tr(ko)
    return tr(text)


def register_class(cls) -> None:
    """bpy.utils.register_class 대신 — 등록 직전에 툴팁을 지금 언어로.
    · 오퍼레이터: description(context, properties)를 붙여 bl_description을 tr로(언어를 바꾸면 바로)
    · 속성: 어노테이션의 name·description·열거형 항목 이름·설명을 tr로(등록 시점 — 다시 시작 후 반영)"""
    import bpy
    if issubclass(cls, bpy.types.Operator) and getattr(cls, "bl_description", "") and "description" not in cls.__dict__:
        cls.description = classmethod(lambda c, _ctx, _props: tr(c.bl_description))
    ann = cls.__dict__.get("__annotations__", {})
    ko = cls.__dict__.get("_riso_ko")
    if ko is None:
        ko = {}
        cls._riso_ko = ko
    for name, prop in ann.items():
        kw = getattr(prop, "keywords", None)
        if not isinstance(kw, dict):
            continue
        orig = ko.setdefault(name, {k: kw.get(k) for k in ("name", "description", "items")})
        for k in ("name", "description"):
            if isinstance(orig.get(k), str):
                kw[k] = tr(orig[k])
        it = orig.get("items")
        if isinstance(it, (list, tuple)):
            kw["items"] = [tuple(tr(x) if (i in (1, 2) and isinstance(x, str)) else x for i, x in enumerate(e))
                           if isinstance(e, tuple) else e for e in it]
    bpy.utils.register_class(cls)
