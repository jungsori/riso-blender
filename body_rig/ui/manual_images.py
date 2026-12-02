# -*- coding: utf-8 -*-
"""ui/manual_images.py — 설명서 그림(resources/manual/*.png)을 미리보기 아이콘으로.

패널을 그리는 중에는 bpy.data에 이미지를 불러올 수 없고, previews.load는 256px 썸네일이라 글자가 흐려서,
PNG를 직접 풀어(zlib + Blender 내장 numpy) 미리보기 픽셀로 넣는다. .blend 파일에는 아무것도 남지 않는다.
그림은 애드온 밖 생성 도구가 'RGBA 8비트 · 줄마다 필터 0'으로 쓴다(그 형식만 읽음).
"""
import os
import struct
import zlib

import bpy
import bpy.utils.previews

DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "resources", "manual")
_pc = None


def _decode(path):
    """→ (너비, 높이, 아래쪽 줄부터 RGBA float32 평면 배열) · 형식이 다르면 None."""
    import numpy as np
    data = open(path, "rb").read()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos, w, h, idat = 8, 0, 0, []
    while pos < len(data):
        n, t = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + n]
        if t == b"IHDR":
            w, h, depth, ctype = struct.unpack(">IIBB", body[:10])
            if depth != 8 or ctype != 6:
                return None
        elif t == b"IDAT":
            idat.append(body)
        pos += 12 + n
    raw = np.frombuffer(zlib.decompress(b"".join(idat)), dtype=np.uint8).reshape(h, w * 4 + 1)
    if raw[:, 0].any():                       # 필터 0이 아닌 줄이 있으면(다른 도구로 저장) 읽지 않음
        return None
    px = raw[::-1, 1:].astype(np.float32) / 255.0      # Blender 미리보기는 아래쪽 줄부터
    return w, h, px.ravel()


_base = {}          # 그림 이름 → (너비, 높이, (높이, 너비, 4) float32 배열 — 아래쪽 줄부터)
_joints = None
MARK = (1.0, 0.416, 0.169)   # 강조 색 = RISO 주황(#FF6A2B) — 기본 점은 진한 회색


def joints(spines):
    """그림 생성 도구가 쓴 관절 픽셀 좌표(왼쪽 위 원점) — {키: [x, y], "_ring": [...]}."""
    global _joints
    if _joints is None:
        import json
        try:
            _joints = json.load(open(os.path.join(DIR, "skel_ring_joints.json"), encoding="utf-8"))
        except (OSError, ValueError):
            _joints = {}
    return _joints.get(str(spines), {})


def icon_marked(name, pts):
    """그림 name에 관절들을 주황으로 강조한 미리보기 → 아이콘 번호(못 만들면 None).
    pts = [(x, y, 큰 관절인지)] — 픽셀, 왼쪽 위 원점."""
    global _pc
    key = name + "@" + ";".join("%d,%d" % (round(x), round(y)) for x, y, _b in pts)
    if _pc is None:
        _pc = bpy.utils.previews.new()
    if key in _pc:
        return _pc[key].icon_id
    if icon(name) is None or name not in _base:
        return None
    import numpy as np
    w, h, base = _base[name]
    img = base.copy()
    yy, xx = np.ogrid[0:h, 0:w]

    def paint(mask_a, col):
        a = np.clip(mask_a, 0.0, 1.0)[..., None]
        img[..., :3] = img[..., :3] * (1 - a) + np.array(col, dtype=np.float32) * a
        img[..., 3:] = np.maximum(img[..., 3:], a)
    many = len(pts) > 3                                            # 손가락 전체처럼 많으면 작게
    for x, y, big in pts:
        d = np.sqrt((xx - x) ** 2 + ((h - 1 - yy) - y) ** 2)      # 배열은 아래쪽 줄부터
        if big:
            r_out, r_in, r_dot = 17.0, 11.5, 5.0
        elif many:
            r_out, r_in, r_dot = 7.0, 0.0, 0.0                     # 꽉 찬 주황 점
        else:
            r_out, r_in, r_dot = 11.0, 6.0, 0.0
        paint(r_out + 0.5 - d, MARK)                               # 바깥 원(부드러운 가장자리)
        if r_in:
            paint(np.minimum(r_in + 0.5 - d, 1.0), (0.11, 0.11, 0.11))  # 안쪽을 어둡게 → 고리
        if r_dot:
            paint(r_dot + 0.5 - d, MARK)                           # 가운데 점
    p = _pc.new(key)
    p.image_size = (w, h)
    p.image_pixels_float.foreach_set(img.ravel())
    return p.icon_id


def icon(name):
    """그림 이름(확장자 없이) → 아이콘 번호. 없거나 못 읽으면 None(화면이 없는 환경에선 번호가 0일 수 있음)."""
    global _pc
    if _pc is None:
        _pc = bpy.utils.previews.new()
    if name in _pc:
        return _pc[name].icon_id
    path = os.path.join(DIR, name + ".png")
    try:
        got = _decode(path) if os.path.isfile(path) else None
    except (OSError, ValueError, zlib.error, ImportError):
        got = None
    if got is None:
        return None
    w, h, px = got
    _base[name] = (w, h, px.reshape(h, w, 4))
    p = _pc.new(name)
    p.image_size = (w, h)
    p.image_pixels_float.foreach_set(px)
    return p.icon_id


def free():
    global _pc, _joints
    _base.clear()
    _joints = None
    if _pc is not None:
        bpy.utils.previews.remove(_pc)
        _pc = None
