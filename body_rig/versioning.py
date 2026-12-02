# -*- coding: utf-8 -*-
"""
versioning.py — .blend 파일 안의 Scene.riso 데이터 버전 관리.

Blender판은 분석 결과·설정을 .blend 안에 저장하므로, 업데이트로 속성 구조를
바꾸면 예전 파일과 어긋날 수 있다. 그래서:

  · DATA_VERSION      : 지금 애드온이 쓰는 데이터 구조 번호. 속성 이름 변경·삭제·
                        타입 변경처럼 예전 파일과 어긋나는 변경을 할 때만 1 올린다.
                        (속성 추가만 할 때는 올리지 않아도 된다 — 기본값으로 채워짐)
  · MIGRATIONS        : {새 버전: 함수}. N-1 → N으로 옮기는 함수를 하나씩 등록한다.
  · 파일을 열 때(load_post)와 애드온을 켤 때 모든 씬을 검사해서 옮긴다.
  · 데이터를 쓰는 오퍼레이터는 stamp()로 현재 버전을 찍는다.

manifest의 version(배포 버전)과는 별개다 — 배포 버전은 자주 올라가도, 데이터
버전은 구조가 바뀔 때만 올라간다.
"""
import bpy
from bpy.app.handlers import persistent

DATA_VERSION = 3


def _migrate_0_to_1(st):
    """기준 버전. 0.1.0 테스트 빌드 데이터는 구조가 같아서 옮길 것이 없다."""


# 예) 나중에 hierarchy.cog를 hierarchy.cog_bone으로 바꾼다면:
#   DATA_VERSION = 2
#   def _migrate_1_to_2(st):
#       old = st.hierarchy.get("cog")          # 옛 속성 값은 ID 속성으로 남아 있다
#       if old is not None:
#           st.hierarchy.cog_bone = old
#   MIGRATIONS[2] = _migrate_1_to_2
def _migrate_1_to_2(st):
    """0.1.5에서 넣었다가 뺀 레스트 굽힘 분석 결과(bends, bends_index)를 파일에서 지운다."""
    for key in ("bends", "bends_index"):
        if key in st:
            del st[key]


def _migrate_2_to_3(st):
    """1.0.0 CTRL Build 칸 구조(Maya판 셰이프 개별 지정): Finger·Toe 공용 칸(finger_L · toe_L),
    관절별 개별 지정 칸을 만들고 예전 손가락별·발가락별 칸의 값을 공용 칸으로 옮긴다.
    ② 분석을 해 둔 장면에서 ②를 다시 하지 않아도 CTRL Build에 바로 보이게."""
    if not len(st.components):
        return
    from .ops.analyze_ops import ensure_ctrl_keys
    ensure_ctrl_keys(st)


MIGRATIONS = {
    1: _migrate_0_to_1,
    2: _migrate_1_to_2,
    3: _migrate_2_to_3,
}


def stamp(st):
    """데이터를 쓴 직후 현재 데이터 버전을 찍는다."""
    st.data_version = DATA_VERSION


def _has_data(st) -> bool:
    return (st.armature is not None or st.hierarchy.checked
            or len(st.components) > 0 or len(st.id_data.riso_common.log) > 0)


def _log(st, msg, level="INFO"):
    it = st.id_data.riso_common.log.add()          # RISO Log는 공용
    it.name = msg
    it.level = level
    print(f"[RISO] {msg}")


def migrate_scene(scene) -> str:
    """한 씬을 현재 데이터 버전으로 옮긴다. 결과 문자열을 돌려준다(테스트용)."""
    from ..common.i18n import tr
    st = getattr(scene, "riso", None)
    if st is None:
        return "no-data"
    v = st.data_version

    if v > DATA_VERSION:
        _log(st, tr("경고: 이 파일은 더 새 버전의 RISO Rig로 저장되었습니다 "
                    "(데이터 {p0}, 현재 {p1}). 애드온을 업데이트해 주십시오",
                    p0=v, p1=DATA_VERSION), "WARN")
        return "newer"
    if v == DATA_VERSION:
        return "current"
    if not _has_data(st):
        stamp(st)            # 빈 씬은 옮길 것 없이 현재 버전만 찍는다
        return "stamped"

    for target in range(v + 1, DATA_VERSION + 1):
        fn = MIGRATIONS.get(target)
        if fn is not None:
            fn(st)
    stamp(st)
    if v > 0:   # 0 → 1은 기준 버전이라 알릴 필요 없음
        _log(st, tr("RISO 데이터를 버전 {p0}에서 {p1}로 옮겼습니다", p0=v, p1=DATA_VERSION))
    return "migrated"


def migrate_all():
    for sc in bpy.data.scenes:
        migrate_scene(sc)
    _mark_overridable_all()
    return None   # bpy.app.timers용: None이면 다시 호출하지 않음


def _mark_overridable_all():
    """예전에 빌드한 리그 — 사용자 속성에 '라이브러리 오버라이드 가능' 표시가 없으면 붙인다(리그 파일을 열고 저장하면 됨)."""
    from .core.build import engine
    total = 0
    for ob in bpy.data.objects:
        if engine.is_rig(ob):
            total += engine.mark_overridable(ob)
    if total:
        print(f"[RISO] 라이브러리 오버라이드 가능 표시: 속성 {total}개 — 이 리그 파일을 저장하면 링크한 쪽에서 값을 바꿀 수 있습니다")
    return total


@persistent
def _on_load_post(_dummy):
    migrate_all()


def _remove_handlers():
    # Reload Scripts 뒤에는 함수 객체가 바뀌므로, 이름으로 찾아 옛 핸들러까지 지운다
    for h in list(bpy.app.handlers.load_post):
        if getattr(h, "__name__", "") == "_on_load_post" and \
                getattr(h, "__module__", "").endswith(".versioning"):
            bpy.app.handlers.load_post.remove(h)


def register():
    _remove_handlers()
    bpy.app.handlers.load_post.append(_on_load_post)
    # 이미 열려 있는 파일에서 애드온을 켠 경우 load_post가 오지 않으므로 한 번 실행
    bpy.app.timers.register(migrate_all, first_interval=0.1)


def unregister():
    _remove_handlers()
    if bpy.app.timers.is_registered(migrate_all):
        bpy.app.timers.unregister(migrate_all)
