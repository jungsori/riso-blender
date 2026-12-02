# -*- coding: utf-8 -*-
"""picker/session.py — 피커 상태(파이썬 메모리). Blender 데이터에 두지 않는다 —
자세 되돌리기(Ctrl+Z)가 피커 편집까지 되돌리지 않게(인수인계 3장). 저장은 JSON(사용자가 할 때만).

bpy 객체 참조는 보관하지 않고 이름·포인터로만(되돌리기·파일 열기 뒤 ReferenceError 방지, 인수인계 9장).
탭 규칙은 Maya판 ui/picker_tab.py · main_window.py 그대로(이름 = 사용자 이름 > 아마추어 > 직접 연 파일 > Picker1)."""
from __future__ import absolute_import

import json
import os

from .core import background as pbg
from .core import model as pmodel
from .core.model import PickerDocument
from .view import View

SESSION_KEY = "riso_picker_tabs"


class Tab(object):
    def __init__(self, armature="", doc=None, path=None):
        self.doc = doc or PickerDocument.new()
        self.armature = armature or ""   # 컨트롤 리그 아마추어 오브젝트 이름(Maya판 네임스페이스 자리)
        self.path = path                 # 저장 위치(RISO 피커는 리그 파일 옆 기본 경로)
        self.dirty = False
        self.page = 0
        self.rig = None                  # RisoRig(없으면 None)
        self.missing = False             # RISO 피커인데 리그가 장면에 없음
        self.unsupported = False         # 더 새로운 RISO 버전
        self.stale = []                  # riso.sync.check 결과
        self.default_name = ""           # Picker1, Picker2 … (보일 때만 번호)
        self.custom_name = None          # 사용자가 바꾼 탭 이름
        self.view = View()
        self.fitted_for = None
        self.colors = {}                 # 버튼 id → 컨트롤러 색(hex)
        self.resolved = {}               # 버튼 id → 리그에 있는 포즈 본 이름들
        self.labels_fitted = False

    @property
    def is_riso(self):
        return self.rig is not None or bool(self.doc.extra.get("riso"))

    @property
    def current_page(self):
        pages = self.doc.pages
        return pages[min(self.page, len(pages) - 1)] if pages else None

    def display_name(self):
        if self.custom_name:
            return self.custom_name
        if self.armature:
            return self.armature
        if self.path and not self.is_riso:
            return os.path.splitext(os.path.basename(self.path))[0]
        return self.default_name

    def title(self):
        return self.display_name() + (" *" if self.dirty else "")

    def reset_view(self):
        """문서가 바뀜 — 다시 맞추고, 색·대상·글자 폭을 다시 계산하게."""
        self.view.auto_fit = True
        self.fitted_for = None
        self.colors, self.resolved = {}, {}
        self.labels_fitted = False


TABS = []            # [Tab]
STATE = {"active": 0, "hover": None, "marquee": None, "sel_sig": None,
         "move": False, "picked": set(), "ctx_item": None, "ctx_pos": None}
AREAS = set()        # 피커로 쓰는 이미지 에디터 영역(as_pointer)
MODAL_WINDOWS = set()  # 피커 입력(모달)이 돌고 있는 창(as_pointer)
DOCKED = set()       # 메인 창 영역을 나눠 붙여 연 피커 영역(닫을 때 다시 합침)
FLOAT_WINDOWS = set()  # RISO가 띄운 떠 있는 피커 창(닫을 때 창째)


def active_tab():
    if not TABS:
        return None
    STATE["active"] = max(0, min(STATE["active"], len(TABS) - 1))
    return TABS[STATE["active"]]


def next_default_name():
    used = {t.default_name for t in TABS}
    n = 1
    while "Picker%d" % n in used:
        n += 1
    return "Picker%d" % n


def ensure_default_name(tab):
    """기본 이름이 실제로 보일 때만 번호를 정함(Maya판 _update_tab_label)."""
    if not tab.default_name and not tab.custom_name and not tab.armature \
            and not (tab.path and not tab.is_riso):
        tab.default_name = next_default_name()


def carry_user_items(old_doc, new_doc):
    """사용자가 만든 버튼(user=True)·배경 이미지를 새 문서의 같은 이름 페이지로(Maya판 main_window 그대로).
    → (새 문서, 옮긴 개수)"""
    moved = 0
    for page in old_doc.pages:
        users = [i for i in page.items if i.user]
        if not users:
            continue
        target = next((p for p in new_doc.pages if p.name == page.name), None)
        if target is None:
            target = pmodel.PickerPage(page.name)
            new_doc.pages.append(target)
        for item in users:
            item.id = new_doc.next_item_id()
            target.items.append(item)
            moved += 1
    for page in old_doc.pages:
        entry = pbg.image_entry(page.background)
        if entry is None:
            continue
        for p in new_doc.pages:
            if p.name == page.name:
                kept = dict(entry)
                kept["replaced"] = [sh for sh in (p.background or []) if sh.get("type") != "image"]
                p.background = [kept]
                break
    return new_doc, moved


# ── 장면에 열어 둔 탭(Maya판 fileInfo riso_picker_tabs) ─────────────────
def save_session(scene):
    """[{armature, name, path}] — RISO 탭의 경로는 리그 파일 옆 기본 경로라 남기지 않음(Maya판과 같음)."""
    if scene is None:
        return
    entries = [{"armature": t.armature, "name": t.custom_name or "",
                "path": t.path if (t.path and not t.is_riso) else ""} for t in TABS]
    try:
        scene[SESSION_KEY] = json.dumps(entries, ensure_ascii=False)
    except (TypeError, AttributeError, RuntimeError):
        pass


def load_session(scene):
    try:
        data = json.loads(scene.get(SESSION_KEY, "[]")) if scene is not None else []
    except (ValueError, TypeError):
        return []
    return [d for d in data if isinstance(d, dict)] if isinstance(data, list) else []


def reset():
    """파일 열기·애드온 해제 — 탭·영역·모달 상태를 비운다(탭은 장면 기록으로 다시 복원)."""
    del TABS[:]
    AREAS.clear()
    MODAL_WINDOWS.clear()
    DOCKED.clear()
    FLOAT_WINDOWS.clear()
    STATE.update(active=0, hover=None, marquee=None, sel_sig=None, move=False, picked=set(),
                 ctx_item=None, ctx_pos=None)
