# -*- coding: utf-8 -*-
"""common/ui.py — 모듈 공용 그리기 도구: 줄바꿈 · 설명서(Maya판 _make_manual_tab과 같은 상자 구조)."""


MARGIN = 50          # 패널 안 글 상자의 좌우 여백 합(UI 배율 1 기준 픽셀)
MARGIN_NESTED = 66   # 그룹 상자 안의 글 상자(상자 두 겹)
_BULLETS = ("• ", "· ", "- ", "※ ")
_cache = {}


def _scale():
    """UI 픽셀 배율 — 사용자 UI 배율과 화면(고해상도) 배율을 모두 담은 값(dpi / 72)."""
    import bpy
    sysp = bpy.context.preferences.system if bpy.context.preferences else None
    if sysp is None:
        return 1.0
    dpi = getattr(sysp, "dpi", 0) or 0
    return (dpi / 72.0) if dpi > 0 else (sysp.ui_scale or 1.0)


def _measure_fn(scale):
    """글자 폭 재는 함수(픽셀) — Blender 기본 글꼴로 실제 폭을 잰다. 못 쓰면 어림값(영문 6 · 한중일 11)."""
    import bpy
    try:
        import blf
        pts = 11.0
        try:
            pts = bpy.context.preferences.ui_styles[0].widget.points or 11.0
        except Exception:  # noqa: BLE001
            pass
        blf.size(0, pts * scale)

        def m(s):
            return blf.dimensions(0, s)[0]
        m("가a")                                    # 실패하면 아래 어림값으로
        return m
    except Exception:  # noqa: BLE001
        return lambda s: sum(11.0 if ord(ch) > 0x2E80 else 6.0 for ch in s) * scale


_NO_START = "。、，．・：；）)」』】〉》！？!?ーぁぃぅぇぉっゃゅょァィゥェォッャュョ"   # 줄 첫 글자로 오면 안 되는 글자


def _breakable(ch):
    """띄어쓰기 없이 글자 사이에서 끊어도 되는 글자 — 일본어 가나·한자·전각 기호. 한글은 띄어쓰기로만 끊는다."""
    o = ord(ch)
    return (0x3000 <= o <= 0x30FF) or (0x3400 <= o <= 0x9FFF) or (0xF900 <= o <= 0xFAFF) or (0xFF00 <= o <= 0xFFEF)


def _fit(prefix, word, avail, m):
    """prefix 뒤에 word의 앞 몇 글자까지 들어가는지(글자 수)."""
    k = 0
    while k < len(word) and m(prefix + word[:k + 1]) <= avail:
        k += 1
    return k


def wrap_lines(text, width=None, margin=MARGIN):
    """Blender 라벨은 줄바꿈이 없어 사이드바 폭에 맞춰 직접 나눈다.
    글자 폭은 Blender 글꼴로 실제로 잰다(한글·영문·일본어가 섞여도 맞게). width = 쓸 수 있는 폭(픽셀, 생략하면
    지금 영역 폭 - margin × 배율). "• "처럼 글머리표로 시작한 문단은 넘어간 줄을 글머리표 폭만큼 들여 쓴다."""
    import bpy
    scale = _scale()
    if width is None:
        region = getattr(bpy.context, "region", None)
        width = (region.width if region else 400) - margin * scale
    avail = max(80.0 * scale, float(width)) * 0.97      # 라벨 안쪽 여백만큼 조금 덜 채움
    key = (text, int(avail), round(scale, 3))
    hit = _cache.get(key)
    if hit is not None:
        return list(hit)
    m = _measure_fn(scale)
    out = []
    for para in text.split("\n"):
        if not para:
            out.append("")
            continue
        indent = ""
        for b in _BULLETS:
            if para.startswith(b):
                indent = "   "                          # 글머리표 아래로 맞춤(공백 3칸 ≈ "• " 폭)
                break
        line = ""
        for word in para.split(" "):
            while word:
                empty = not line.strip()
                sep = "" if empty else " "
                if m(line + sep + word) <= avail:
                    line = line + sep + word
                    break
                # 넘침 — 일본어 가나·한자는 띄어쓰기 없이도 끊을 수 있으니 이 줄 남은 자리를 글자로 채우고,
                # 영문 단어는 통째로 다음 줄로(한 줄보다 긴 단어만 글자로 자름)
                if empty or any(_breakable(ch) for ch in word):
                    k = _fit(line + sep, word, avail, m)
                    if not empty:
                        while k and not _breakable(word[k - 1]):      # 가나·한자 사이에서만 끊음(영문·한글 중간 X)
                            k -= 1
                    while 0 < k < len(word) and word[k] in _NO_START:  # 。、 등이 다음 줄 첫 글자가 되지 않게
                        k -= 1
                    if empty and k == 0:
                        k = 1                            # 한 글자도 안 들어가는 폭 — 무한 반복 방지
                    if k:
                        line, word = line + sep + word[:k], word[k:]
                out.append(line)
                line = indent
        out.append(line)
    if len(_cache) > 512:
        _cache.clear()
    _cache[key] = tuple(out)
    return out


def draw_manual(layout, content, special=None):
    """content[언어] = [(섹션 키, 그룹 제목, [글 상자 본문, ...])] — 제목 있는 섹션은 그룹 상자.
    special = {섹션 키: 그리기 함수(상자)} — 글 상자 대신 그 함수가 섹션 안을 그림(표 등)."""
    from .i18n import get_language
    for key, title, boxes in (content.get(get_language()) or content["ko"]):
        parent = layout
        if title:
            parent = layout.box()
            parent.label(text=title, translate=False)
        if special and key in special:
            special[key](parent)
            layout.separator(factor=0.4)
            continue
        for text in boxes:
            col = parent.box().column(align=True)
            for line in wrap_lines(text, margin=MARGIN_NESTED if title else MARGIN):
                col.label(text=line, translate=False)
        layout.separator(factor=0.4)


def prefs(context):
    """애드온 환경설정(언어 · 개발자 모드) — 모든 모듈 공용."""
    from . import ROOT
    addon = context.preferences.addons.get(ROOT)
    return addon.preferences if addon else None


def draw_common_settings(context, layout):
    """모든 모듈의 Plugin Setting 맨 위 — 언어 · 로그 출력. 값은 한 곳(환경설정 · scene.riso_common)이라
    Body Rig에서 바꾸든 Retarget에서 바꾸든 같이 바뀐다."""
    from .i18n import tr
    p = prefs(context)
    head = layout.column(align=True)                 # 제목과 상자를 붙여서(제목-상자 사이 여백 좁게)
    head.label(text="Language · 언어 · 言語")
    box = head.box()
    if p is not None:
        box.prop(p, "language", text="")
    layout.separator(factor=1.2)
    head = layout.column(align=True)
    head.label(text=tr("로그 출력"))
    head.box().prop(context.scene.riso_common, "show_diag_log", text=tr("진단 로그 표시"))
