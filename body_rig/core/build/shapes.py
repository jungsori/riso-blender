# -*- coding: utf-8 -*-
"""
core/build/shapes.py — 컨트롤 셰이프 라이브러리 (Maya판 ControlCurveFactory 이식).

Maya판은 NURBS 커브로 컨트롤을 만들고, Blender판은 같은 모양의 "선만 있는 메시"를
위젯으로 만들어 본의 커스텀 셰이프로 쓴다.

· 좌표는 Maya판 create()와 같은 값(크기 1, 법선 Y). Blender 본은 Y가 뼈 방향이라,
  법선이 Y인 원은 본을 둘러싸는 고리가 된다(Maya판 axis="y"와 같은 모양).
· 3차 프리셋(헤어·리본 등)은 Maya판 knot 벡터 그대로 B-스플라인을 계산해 선으로 바꾼다.
· 위젯은 셰이프마다 하나만 만들어 모든 컨트롤이 공유한다(이름 WGT-RISO_<셰이프>).
· 크기·방향은 본의 custom_shape_scale_xyz / custom_shape_rotation_euler로 정한다.
"""
from __future__ import annotations

import math
from typing import List, Sequence, Tuple

import bpy

from .shape_data import PRESET_CURVES

Vec = Tuple[float, float, float]
Loop = Tuple[List[Vec], bool]          # (점들, 닫힘 여부)

WIDGET_PREFIX = "WGT-RISO_"
WIDGET_COLLECTION = "RISO_Widgets"
CIRCLE_SEGMENTS = 32


# ── 기본 도형 ──────────────────────────────────────────────
def _circle(normal: str = "y", r: float = 1.0, center: Vec = (0.0, 0.0, 0.0)) -> Loop:
    pts = []
    for i in range(CIRCLE_SEGMENTS):
        a = 2 * math.pi * i / CIRCLE_SEGMENTS
        c, s = math.cos(a) * r, math.sin(a) * r
        if normal == "y":
            p = (c, 0.0, s)
        elif normal == "z":
            p = (c, s, 0.0)
        else:  # x
            p = (0.0, c, s)
        pts.append((p[0] + center[0], p[1] + center[1], p[2] + center[2]))
    return pts, True


EYE_R = 7.096275 / 25.0           # Maya판 create_eye_set: 눈 원 반지름(크기 1 기준)
EYE_X = 15.0 / 25.0                # 눈 원 좌우 위치


def builtin_loops(name: str) -> List[Loop]:
    """Maya판 ControlCurveFactory.create()의 기본 셰이프(크기 1, 법선 Y)."""
    s = 1.0
    if name == "circle":
        return [_circle("y")]
    if name == "square":
        return [([(s, 0, s), (-s, 0, s), (-s, 0, -s), (s, 0, -s)], True)]
    if name == "cube":
        return [([(s, s, s), (s, s, -s), (-s, s, -s), (-s, s, s), (s, s, s),
                  (s, -s, s), (s, -s, -s), (s, s, -s), (-s, s, -s), (-s, -s, -s),
                  (s, -s, -s), (s, -s, s), (-s, -s, s), (-s, -s, -s), (-s, -s, s), (-s, s, s)], False)]
    if name == "sphere":
        # Maya판 코드는 원 하나만 만들지만 주석의 의도는 "직교하는 원 3개" — 의도대로 만든다
        return [_circle("y"), _circle("z"), _circle("x")]
    if name == "arrow":
        return [([(0, 0, s * 2), (s, 0, s * 0.5), (s * 0.4, 0, s * 0.5), (s * 0.4, 0, -s * 2),
                  (-s * 0.4, 0, -s * 2), (-s * 0.4, 0, s * 0.5), (-s, 0, s * 0.5)], True)]
    if name == "cross":
        t = s * 0.3
        return [([(-t, 0, s), (t, 0, s), (t, 0, t), (s, 0, t), (s, 0, -t), (t, 0, -t),
                  (t, 0, -s), (-t, 0, -s), (-t, 0, -t), (-s, 0, -t), (-s, 0, t), (-t, 0, t)], True)]
    if name == "diamond":
        return [([(0, 0, s), (s, 0, 0), (0, 0, -s), (-s, 0, 0)], True)]
    if name == "clavicle":
        # Maya판: 막대 (0,0,0)–(0,0,s), 고리는 z=−r, 그 뒤 피벗을 (0,0,s)로 옮김.
        # 피벗 기준으로 다시 쓰면 막대가 피벗에서 −Z로 s, 고리 중심은 −(s + r) — 고리가 막대 끝 너머
        r = s * 3.313365 / 20.0
        return [([(0, 0, 0), (0, 0, -s)], False), _circle("y", r, (0.0, 0.0, -(s + r)))]
    if name == "rectangle":
        w, d = 0.3 * s, 1.0 * s
        return [([(-w, 0, -d), (w, 0, -d), (w, 0, d), (-w, 0, d)], True)]
    if name == "octahedron":
        return [([(-s, 0, 0), (0, s, 0), (s, 0, 0), (0, -s, 0)], True),
                ([(-s, 0, 0), (0, 0, -s), (s, 0, 0), (0, 0, s)], True),
                ([(0, -s, 0), (0, 0, -s), (0, s, 0), (0, 0, s)], True)]
    if name == "finger_anim":
        return [_circle("y"), _circle("z"), _circle("x")]
    if name == "eyes":
        # 미리보기용(UI) — 실제 빌드는 eyes_all · eye_ring 세 컨트롤
        return builtin_loops("eyes_all") + [_circle("z", EYE_R, (-EYE_X, 0.0, 0.0)), _circle("z", EYE_R, (EYE_X, 0.0, 0.0))]
    if name == "eyes_all":
        # Maya판 create_eye_set의 Eye_all_CTRL — 로그 좌표(반경 25) ÷ 25, 일부 CV는 세로 0.655556배,
        # 열린 3차 커브(첫·끝 CV가 같은 점). 정면을 보도록 XY 평면(본 X 좌우·Y 위)
        raw = [(0, 10), (5, 10), (10, 10), (15, 10), (20, 10), (25, 5), (25, 0), (25, -5), (20, -10), (15, -10),
               (10, -10), (5, -10), (0, -10), (-5, -10), (-10, -10), (-15, -10), (-20, -10), (-25, -5), (-25, 0),
               (-25, 5), (-20, 10), (-15, 10), (-10, 10), (-5, 10), (0, 10)]
        sq = {11, 12, 13, 1, 0, 23, 24}
        pts = [(x / 25.0, (z * 0.655556 if i in sq else z) / 25.0, 0.0) for i, (x, z) in enumerate(raw)]
        n = len(pts)
        knots = [0.0] * 3 + [float(k) for k in range(1, n - 3)] + [float(n - 3)] * 3
        return [(_bspline(pts, 3, knots, 96), False)]
    if name == "eye_ring":
        # Maya판 Eye_l/r_CTRL — 반지름 7.096275 ÷ 25, 정면을 보는 원(본 원점이 원 중심)
        return [_circle("z", EYE_R)]
    if name == "locator":
        return [([(-1, 0, 0), (1, 0, 0)], False)]
    if name == "pv_line":
        # PV 연결선 — 본 길이만큼 Y로 뻗는 선(Stretch To로 늘어남, Maya판 PoleVector 커브)
        return [([(0, 0, 0), (0, 1, 0)], False)]
    return []


# ── 프리셋(B-스플라인) ─────────────────────────────────────
def _bspline(points: Sequence[Vec], degree: int, maya_knots: Sequence[float], samples: int) -> List[Vec]:
    """Maya 형식 knot(점 수 + 차수 − 1개)으로 B-스플라인을 계산."""
    if degree == 1:
        return [tuple(p) for p in points]
    knots = [maya_knots[0]] + list(maya_knots) + [maya_knots[-1]]
    n = len(points)
    t0, t1 = knots[degree], knots[n]

    def basis_point(t):
        # 드 부어 알고리즘
        k = degree
        while k < n - 1 and t >= knots[k + 1]:
            k += 1
        d = [list(points[j]) for j in range(k - degree, k + 1)]
        for r in range(1, degree + 1):
            for j in range(degree, r - 1, -1):
                i = j + k - degree
                den = knots[i + degree - r + 1] - knots[i]
                a = 0.0 if den == 0 else (t - knots[i]) / den
                d[j] = [(1 - a) * d[j - 1][c] + a * d[j][c] for c in range(3)]
        return tuple(d[degree])

    return [basis_point(t0 + (t1 - t0) * i / samples) for i in range(samples + 1)]


# Maya판 _apply_spine_ik_cv_shape 결과(척추 IK 사전등록 circle일 때 spine_01·03만 모양을 바꿈).
# Maya 결과 CV(3차 주기 커브 8점)를 컨트롤 로컬(X 좌우·Y 위·Z 앞)로 옮기고 spine_02 원의 반지름으로 나눈 값 —
# Maya판은 cm 고정값으로 바꾸지만, 원 크기 대비 비율로 두어 캐릭터 키와 상관없이 같은 모양이 되게 한다.
SPINE_IK_HIP_CVS = [(0.84260, -0.09643, 0.65839), (0.00000, 0.67361, 0.93110), (-0.84260, -0.09643, 0.65839), (-1.19163, -0.67353, 0.00000), (-0.84260, -0.09642, -0.65843), (0.00000, 0.67359, -0.93116), (0.84260, -0.09642, -0.65843), (1.19163, -0.67353, 0.00000)]
SPINE_IK_CHEST_CVS = [(0.75305, 0.22006, 0.83337), (1.06494, 1.02575, 0.00000), (0.75305, 0.22011, -0.83339), (0.00000, -1.02581, -1.17858), (-0.75305, 0.22011, -0.83339), (-1.06494, 1.02575, 0.00000), (-0.75305, 0.22006, 0.83337), (0.00000, -1.02583, 1.17854)]


def _closed_cubic(cvs, samples: int = 64) -> Loop:
    """주기 3차 B-스플라인(Maya 닫힌 커브)을 점으로."""
    n = len(cvs)
    out = []
    for k in range(samples):
        u = k / samples * n
        i = int(u)
        t = u - i
        b = ((1 - t) ** 3 / 6, (3 * t ** 3 - 6 * t ** 2 + 4) / 6, (-3 * t ** 3 + 3 * t ** 2 + 3 * t + 1) / 6, t ** 3 / 6)
        out.append(tuple(sum(b[j] * cvs[(i + j) % n][c] for j in range(4)) for c in range(3)))
    return (out, True)


def preset_loops(name: str) -> List[Loop]:
    out = []
    for spec in PRESET_CURVES.get(name, []):
        n = len(spec["points"])
        pts = _bspline(spec["points"], spec["degree"], spec["knots"], max(8, n * 6))
        closed = len(pts) > 2 and math.dist(pts[0], pts[-1]) < 1e-6
        if closed:
            pts = pts[:-1]
        out.append((pts, closed))
    return out


def shape_loops(name: str) -> List[Loop]:
    if name == "spine_ik_hip":
        return [_closed_cubic(SPINE_IK_HIP_CVS)]
    if name == "spine_ik_chest":
        return [_closed_cubic(SPINE_IK_CHEST_CVS)]
    return preset_loops(name) if name in PRESET_CURVES else builtin_loops(name)


def all_shape_names() -> List[str]:
    builtin = ["circle", "square", "cube", "sphere", "arrow", "cross", "diamond", "clavicle",
               "rectangle", "octahedron", "finger_anim", "eyes", "locator"]
    return builtin + [k for k in PRESET_CURVES if k != "hair"]


# ── 위젯 오브젝트 ─────────────────────────────────────────
def widget_collection(scene) -> bpy.types.Collection:
    col = bpy.data.collections.get(WIDGET_COLLECTION)
    if col is None:
        col = bpy.data.collections.new(WIDGET_COLLECTION)
        col.hide_viewport = True
        col.hide_render = True
    parents = [c for c in bpy.data.collections if col.name in c.children] + \
        [sc.collection for sc in bpy.data.scenes if col.name in sc.collection.children]
    if not parents:                                  # 어디에도 없을 때만 씬 최상위(빌드 후 리그 컬렉션 밑으로 옮김)
        scene.collection.children.link(col)
    return col


def get_widget(name: str, scene) -> Tuple[bpy.types.Object, bool]:
    """셰이프 위젯을 돌려준다. (오브젝트, 이번에 새로 만들었는지)"""
    obj_name = WIDGET_PREFIX + name
    ob = bpy.data.objects.get(obj_name)
    if ob is not None and ob.type == 'MESH':
        return ob, False
    loops = shape_loops(name) or builtin_loops("circle")
    verts, edges = [], []
    for pts, closed in loops:
        base = len(verts)
        verts.extend(pts)
        for i in range(len(pts) - 1):
            edges.append((base + i, base + i + 1))
        if closed and len(pts) > 2:
            edges.append((base + len(pts) - 1, base))
    me = bpy.data.meshes.new(obj_name)
    me.from_pydata(verts, edges, [])
    me.update()
    ob = bpy.data.objects.new(obj_name, me)
    widget_collection(scene).objects.link(ob)
    return ob, True


def custom_widget(src, scene, ctrl: str, mirror: bool = False, axis: str = "X"):
    """Maya판 사용자 지정 커브 처리의 Blender판. (위젯, 점 개수)
    · 복제 + 프리즈: 원본 데이터 사본에 원본의 이동·회전·스케일을 굳힘(원본은 그대로)
    · 피벗 = 원점: 원본 원점(Maya판 회전 피벗)만큼 반대로 옮겨, 그린 원점이 컨트롤 위치가 되게
    · 미러(L→R): 원점을 중심으로 X를 뒤집음(Maya판 '커브 자신의 월드 피벗' 기준 반사)
    · 크기: 그린 크기 그대로"""
    from mathutils import Matrix
    name = WIDGET_PREFIX + "custom_" + ctrl
    old = bpy.data.objects.get(name)
    if old is not None:
        data = old.data
        bpy.data.objects.remove(old)
        _remove_data(data)
    data = src.data.copy()
    data.name = name
    m = Matrix.Translation(-src.matrix_world.translation) @ src.matrix_world
    data.transform(m)
    if mirror:
        # Maya판 미러 축(X·Y·Z). Maya Y(위)·Z(앞)는 Blender Z(위)·Y(앞)
        vec = {"X": (1.0, 0.0, 0.0), "Y": (0.0, 0.0, 1.0), "Z": (0.0, 1.0, 0.0)}[axis]
        data.transform(Matrix.Scale(-1.0, 4, vec))
    ob = bpy.data.objects.new(name, data)
    widget_collection(scene).objects.link(ob)
    if src.type == 'MESH':
        n = len(data.vertices)
    else:
        n = sum(len(sp.bezier_points) or len(sp.points) for sp in data.splines)
    return ob, n


def _remove_data(data):
    if data is None or data.users:
        return
    if isinstance(data, bpy.types.Mesh):
        bpy.data.meshes.remove(data)
    elif isinstance(data, bpy.types.Curve):
        bpy.data.curves.remove(data)


def remove_unused_widgets() -> int:
    """어떤 본도 커스텀 셰이프로 쓰지 않는 RISO 위젯을 지운다. 지운 개수."""
    used = set()
    for ob in bpy.data.objects:
        if ob.type == 'ARMATURE' and ob.pose:
            for pb in ob.pose.bones:
                if pb.custom_shape is not None:
                    used.add(pb.custom_shape.name)
    n = 0
    for ob in list(bpy.data.objects):
        if ob.name.startswith(WIDGET_PREFIX) and ob.name not in used:
            data = ob.data
            bpy.data.objects.remove(ob)
            _remove_data(data)
            n += 1
    col = bpy.data.collections.get(WIDGET_COLLECTION)
    if col is not None and not col.objects:
        bpy.data.collections.remove(col)
    return n
