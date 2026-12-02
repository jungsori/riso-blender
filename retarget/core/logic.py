# -*- coding: utf-8 -*-
"""retarget/logic.py — Maya판 core/retarget.py 안의 순수 함수만 옮긴 것(Blender·Maya 없이 시험 가능).
FPS 판정 · COG 규칙 · 오차 측정 · 공회전 대상 판단에 쓰는 계산. 장면을 만지는 부분은 retarget/blender_run.py.
"""

from .mathutil import _mat_angle, _mat_mul

_STD_FPS = (15.0, 23.976, 24.0, 25.0, 29.97, 30.0, 48.0, 50.0, 59.94, 60.0, 100.0, 120.0)


def fps_from_key_spacing(scene_fps, times):
    """가져온 키 시각(장면 프레임 단위)의 간격으로 원본 FBX의 fps를 알아낸다(Maya판 그대로).
    30fps FBX가 24fps 장면에 들어오면 키 간격이 0.8 → 24 / 0.8 = 30. 가장 흔한 간격을 쓰고,
    표준 fps에 2% 안으로 가까우면 그 값으로 붙인다. 알 수 없으면 None."""
    if not scene_fps:
        return None
    ts = sorted(set(round(t, 4) for t in times))
    diffs = [round(b - a, 3) for a, b in zip(ts, ts[1:]) if b - a > 1e-4]
    if not diffs:
        return None
    counts = {}
    for d in diffs:
        counts[d] = counts.get(d, 0) + 1
    step = max(counts, key=lambda d: (counts[d], -d))
    src = scene_fps / step
    best = min(_STD_FPS, key=lambda c: abs(c - src))
    return best if abs(best - src) / src < 0.02 else round(src, 3)


def cog_bone_rule(spine_parent, thigh_parent, pelvis):
    """RISO Rig와 같은 COG 판정(skeleton_analyzer: has_cog = thigh 부모 != spine 부모)(Maya판 그대로).
    · 다르면 COG 있음 — spine의 부모가 COG 뼈(COG_CTRL이 움직이는 뼈).
    · 같으면 COG 없음(root–pelvis 계층) — COG_CTRL은 뼈 없이 Pelvis 위치에 "빌려온" 컨트롤이라
      실제로 움직이는 뼈는 Pelvis. → (COG_CTRL이 움직이는 뼈, COG 뼈가 있는지)"""
    if spine_parent and thigh_parent and spine_parent != thigh_parent:
        return spine_parent, True
    return pelvis, False


def _transpose(a):
    return [[a[j][i] for j in range(3)] for i in range(3)]


def tracking_error(rs0, rs, rt0, rt):
    """휴식 자세 대비 회전 변화가 소스·타깃에서 얼마나 다른지(도). 행 관례: 월드 변화 D = A0⁻¹·A(Maya판 그대로)."""
    ds = _mat_mul(_transpose(rs0), rs)
    dt = _mat_mul(_transpose(rt0), rt)
    return _mat_angle(_mat_mul(_transpose(ds), dt))
