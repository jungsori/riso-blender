# -*- coding: utf-8 -*-
"""body_rig/unreal/rig_export.py — Blender판 언리얼 컨트롤릭 내보내기.

Maya판 body_rig/unreal/rig_export.py와 같은 리그 데이터(RIG_DATA, 스키마 riso.unreal_rig v0)를 만든다.
언리얼 빌더(riso_unreal_build.py)는 Maya판과 같은 파일을 그대로 쓴다.

Maya판                                   Blender판
  rig_GRP의 riso_ 속성(빌드 내역)         컨트롤 리그 아마추어(*_RIG)의 riso_ 사용자 속성 — 형식이 같다(core/manifest.py)
  커브 셰이프 CV                          커스텀 셰이프 메시 꼭짓점(포즈 본 행렬 × 셰이프 이동·회전·크기)
  visibility ← reverse·condition          hide 드라이버 식(v < 0.5 · m == 2 or (m == 0 and k <= 0) …)
  condition → blendMatrix·parentConstraint  Armature 컨스트레인트 대상 가중치 드라이버(f == i …)
  offset 그룹을 잡은 parentConstraint      컨트롤 위 숨김 본을 따라 올라가며 처음 만나는 컨트롤·스킨 뼈(대리 본)
좌표는 Blender 월드 그대로 넣는다 — 언리얼 빌더가 같은 이름의 뼈 위치로 축 대응·배율(m → cm)을 자동 보정한다.
"""
from __future__ import annotations

import datetime
import json
import os
import re

from ...common.i18n import get_language, tr

PREFIX = "riso_"
SEP = " "
SCHEMA = "riso.unreal_rig"
SCHEMA_VERSION = 0
PY_SUFFIX = "_RISO_ControlRig.py"
TEMPLATE = "riso_unreal_build.py"            # 이 파일 옆의 언리얼 빌더 원본(Maya판과 같은 파일)
_RIG_DATA_LINE = re.compile(r"^RIG_DATA = None\b.*$", re.M)
_BONE_SUFFIXES = ("_FK_CTRL", "_IK_CTRL", "_CTRL")   # 컨트롤 이름 → 스킨 뼈 이름(앞에서부터 시도)


# ── 순수 함수(Maya판과 같음) ───────────────────────────────────────────
def _split(v):
    return [n for n in (v or "").split(SEP) if n]


def _ctrl_attr(v):
    """"ctrl.attr" → {"ctrl","attr"}."""
    if not v or "." not in v:
        return None
    c, a = v.rsplit(".", 1)
    return {"ctrl": c, "attr": a}


def parse_manifest(attrs):
    """riso_ 속성 사전 → (globals, global_attrs, parts, addbone, 참조된 컨트롤 이름들). Maya판과 같은 함수."""
    get = lambda k: attrs.get(PREFIX + k)  # noqa: E731
    names = []

    def use(lst):
        for n in lst:
            if n not in names:
                names.append(n)
        return lst

    globals_, global_attrs = {}, {}
    for k, v in attrs.items():
        if not k.startswith(PREFIX + "global_"):
            continue
        role = k[len(PREFIX + "global_"):]
        ca = _ctrl_attr(v) if "." in (v or "") else None
        if ca:
            global_attrs[role] = ca
            use([ca["ctrl"]])
        else:
            globals_[role] = v
            use([v])

    parts = []
    for pid in _split(get("parts")):
        bits = pid.split("_")
        side = bits[-1] if bits[-1] in ("l", "r") and len(bits) > 1 else "c"
        part = {"id": pid, "kind": bits[0], "side": side, "roles": {}}
        fingers = _split(get(pid + "_fingers"))
        head = PREFIX + pid + "_"
        for k in sorted(attrs):
            if not k.startswith(head):
                continue
            rest = k[len(head):]
            if rest == "fingers":
                continue
            if rest == "switch":
                sw = _ctrl_attr(attrs[k])
                if sw:
                    sw.update({"fk": 0, "ik": 1})
                    part["switch"] = sw
                    use([sw["ctrl"]])
                continue
            if rest == "vis":
                part["vis"] = attrs[k]
                continue
            fkey = next((f for f in fingers if rest.startswith(f + "_")), None)
            if fkey:
                role = rest[len(fkey) + 1:]
                part.setdefault("fingers", {}).setdefault(fkey, {})[role] = use(_split(attrs[k]))
            else:
                part["roles"][rest] = use(_split(attrs[k]))
        parts.append(part)

    addbone = []
    for g in _split(get("addbone_groups")):
        grp = {"group": g, "set": get("addbone_%s_set" % g), "chains": []}
        if grp["set"]:
            use([grp["set"]])
        for c in _split(get("addbone_%s_chains" % g)):
            sw = _ctrl_attr(get("addbone_%s_%s_switch" % (g, c)))
            grp["chains"].append({
                "name": c,
                "fk": use(_split(get("addbone_%s_%s_fk" % (g, c)))),
                "ik": use(_split(get("addbone_%s_%s_ik" % (g, c)))),
                "switch": sw["attr"] if sw else None,
            })
        addbone.append(grp)
    return globals_, global_attrs, parts, addbone, names


def bone_candidates(ctrl):
    """컨트롤 이름에서 뼈 이름 후보(접미를 하나 떼어 낸 것)."""
    return [ctrl[:-len(s)] for s in _BONE_SUFFIXES if ctrl.endswith(s) and len(ctrl) > len(s)]


def plane_normal_of_points(pts, ratio=0.25):
    """점들이 한 평면에 놓였으면 그 면의 수직축(단위 벡터), 아니면 None — Maya판 plane_normal_from_loops와 같은 판정
    (두께 ≤ 폭 × ratio × 0.5). 메시 꼭짓점은 순서가 없어서 공분산의 가장 작은 고유벡터로 면을 찾는다."""
    if len(pts) < 3:
        return None
    try:
        import numpy as np
    except ImportError:                                  # pragma: no cover — Blender에는 numpy가 있다
        return None
    a = np.asarray(pts, dtype=float)
    c = a.mean(axis=0)
    d = a - c
    w, v = np.linalg.eigh(d.T @ d)
    nrm = v[:, 0]
    span = float(np.sqrt((d * d).sum(axis=1)).max())
    off = float(np.abs(d @ nrm).max())
    if span <= 1e-9 or off > span * ratio * 0.5:
        return None
    k = int(np.argmax(np.abs(nrm)))
    if nrm[k] < 0:                                        # 방향을 한쪽으로(가장 큰 성분이 +)
        nrm = -nrm
    return [round(float(x), 6) for x in nrm]


_VIS_IKFK = re.compile(r"\(?\s*(\w+)\s*==\s*2\s+or\s+\(\s*\1\s*==\s*0\s+and\s+(\w+)\s*(<=|>=)\s*([01](?:\.0+)?)\s*\)\s*\)?")
_VIS_ATTR = re.compile(r"\(?\s*(\w+)\s*<\s*0\.5\s*\)?")


def classify_hide_expr(expr, var_plug):
    """hide 드라이버 식 → 표시 조건 목록(Maya판 classify_vis_source와 같은 형식, 순수 함수).
    var_plug: 변수 이름 → "컨트롤.속성". 식은 'or'로 이은 숨김 조건이라 조건 하나하나가 '보임' 조건으로 바뀐다.
      m == 2 or (m == 0 and k <= 0) → {"type": "ikfk", "mode": m, "switch": k, "invert": False}  (IK)
      m == 2 or (m == 0 and k >= 1) → {"type": "ikfk", ..., "invert": True}                        (FK)
      v < 0.5                         → {"type": "attr", "plug": v, "invert": False}
    해석하지 못한 부분이 남으면 {"type": "unknown", "plug": 식}."""
    out, rest = [], expr
    for m in list(_VIS_IKFK.finditer(expr)):
        mv, kv, op = m.group(1), m.group(2), m.group(3)
        if mv in var_plug and kv in var_plug:
            out.append({"type": "ikfk", "mode": var_plug[mv], "switch": var_plug[kv], "invert": op == ">="})
            rest = rest.replace(m.group(0), " ", 1)
    for m in list(_VIS_ATTR.finditer(rest)):
        v = m.group(1)
        if v in var_plug:
            out.append({"type": "attr", "plug": var_plug[v], "invert": False})
            rest = rest.replace(m.group(0), " ", 1)
    left = re.sub(r"\bor\b|[()\s]", "", rest)
    if left:
        out.append({"type": "unknown", "plug": expr})
    # Master_Set(부위 전체 표시)를 앞에 — Maya판은 위 그룹 → 컨트롤 순서
    out.sort(key=lambda d: 0 if d.get("plug", "").startswith("Master_Set_CTRL.") else 1)
    return out


_FOLLOW_EQ = re.compile(r"^\s*(?:1\s+if\s+)?(\w+)\s*==\s*(\d+)(?:\s+else\s+0)?\s*$")
_FOLLOW_DYN = re.compile(r"^\s*\(?\s*(.+?)\s*\)?\s+if\s+(\w+)\s*==\s*(\d+)\s+else\s+0\s*$")


def classify_follow_weight(expr, follow_var):
    """Armature 대상 가중치 드라이버 식 → (번호, IKFK 연동 여부) 또는 None(순수 함수).
    f == 3 · 1 if f == 3 else 0 → (3, False) / (1 - k) if f == 2 else 0 · k if f == 2 else 0 → (2, True)"""
    m = _FOLLOW_EQ.match(expr)
    if m and m.group(1) == follow_var:
        return int(m.group(2)), False
    m = _FOLLOW_DYN.match(expr)
    if m and m.group(2) == follow_var:
        return int(m.group(3)), True
    return None


def build_script_text(data, template_text, source="", riso_version=""):
    """빌더 원본의 'RIG_DATA = None' 한 줄을 리그 데이터로 바꾼 스크립트 글(Maya판과 같은 방식)."""
    if len(_RIG_DATA_LINE.findall(template_text)) != 1:
        raise RuntimeError(tr("언리얼 빌더 원본에서 RIG_DATA 자리를 찾지 못했습니다. RISO를 다시 설치해 주십시오."))
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    line = "RIG_DATA = json.loads(%r)  # Blender RISO 리그 데이터" % payload
    body = _RIG_DATA_LINE.sub(lambda m: line, template_text, count=1)
    head = "\n".join("# " + x for x in (
        tr("RISO 언리얼 컨트롤릭 빌드 스크립트 — Blender 파일: {p0}", p0=source or "untitled"),
        tr("RISO {p0} · 내보낸 날짜 {p1}", p0=riso_version or "-",
           p1=datetime.datetime.now().strftime("%Y-%m-%d %H:%M")),
        tr("사용: 언리얼 콘텐츠 브라우저에서 SkeletalMesh 선택 → 툴 › Python 스크립트 실행 → 이 파일")))
    lines = body.split("\n", 1)
    if lines[0].startswith("#") and "coding" in lines[0]:
        return lines[0] + "\n" + head + "\n" + (lines[1] if len(lines) > 1 else "")
    return "# -*- coding: utf-8 -*-\n" + head + "\n" + body


def desktop_folder():
    """바탕화면 폴더. Windows는 시스템이 알려 주는 실제 바탕화면(OneDrive로 옮겨진 경우 포함)."""
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, buf) == 0 and os.path.isdir(buf.value):
                return buf.value
        except Exception:  # noqa: BLE001
            pass
    home = os.path.expanduser("~")
    roots = [os.environ[k] for k in ("OneDrive", "OneDriveConsumer", "OneDriveCommercial") if os.environ.get(k)]
    for r in roots + [os.path.join(home, "OneDrive"), home]:
        for d in ("Desktop", "바탕 화면", "바탕화면"):
            p = os.path.join(r, d)
            if os.path.isdir(p):
                return p
    return home


# ── Blender ────────────────────────────────────────────────────────────
def file_stem():
    """.blend 파일 이름(확장자 없이). 저장하지 않은 파일이면 "untitled"."""
    import bpy
    p = bpy.data.filepath
    return os.path.splitext(os.path.basename(p))[0] if p else "untitled"


def default_file_name():
    return file_stem() + PY_SUFFIX


def find_rig(context):
    """(스킨 뼈대, 컨트롤 리그) — Skeleton Analyzer가 고른 뼈대의 빌드된 리그. 없으면 (뼈대, None)."""
    from ..core.build import engine
    skel = getattr(context.scene.riso, "armature", None)
    rig = engine.rig_of(skel) if skel is not None else None
    if rig is not None and not rig.get(PREFIX + "parts"):
        rig = None
    return skel, rig


def _manifest(rig):
    return {k: str(rig[k]) for k in rig.keys() if k.startswith(PREFIX) and isinstance(rig[k], str)}


def _maya_matrix(m):
    """Blender 4×4(열 = 축) → Maya xform 16개(행 = 축, 마지막 행 = 위치)."""
    out = []
    for c in range(3):
        out += [round(m[0][c], 6), round(m[1][c], 6), round(m[2][c], 6), 0.0]
    return out + [round(m[0][3], 6), round(m[1][3], 6), round(m[2][3], 6), 1.0]


def _is_upright_frame(m, eps=1e-4):
    """뼈를 세운 월드 정렬 축(X = 오른쪽, Y = 위 +Z, Z = 앞 −Y)인지 — Maya판의 '회전 없음'과 같은 축."""
    ref = ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0), (0.0, -1.0, 0.0))
    for c in range(3):
        v = [m[0][c], m[1][c], m[2][c]]
        ln = sum(x * x for x in v) ** 0.5
        if ln <= 1e-9 or any(abs(x / ln - r) > eps for x, r in zip(v, ref[c])):
            return False
    return True


def _maya_world_matrix(m):
    """_maya_matrix와 같되, 회전이 세운 월드 정렬 축이면 Maya판처럼 회전 없음(단위)으로."""
    out = _maya_matrix(m)
    if _is_upright_frame(m):
        out[0:3], out[4:7], out[8:11] = [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]
    return out


def _shape_points(rig, pb):
    """커스텀 셰이프의 월드 점들(Blender가 그리는 그대로 — 포즈 행렬 × 이동 × 회전 × 크기[× 뼈 길이])."""
    from mathutils import Euler, Matrix
    ob = pb.custom_shape
    if ob is None:
        return []
    if ob.type == 'MESH':
        verts = [v.co.copy() for v in ob.data.vertices]
    else:
        try:
            me = ob.to_mesh()
            verts = [v.co.copy() for v in me.vertices]
            ob.to_mesh_clear()
        except (RuntimeError, AttributeError):
            return []
    src = pb.custom_shape_transform if pb.custom_shape_transform is not None else pb
    ln = pb.bone.length if pb.use_custom_shape_bone_size else 1.0
    s = pb.custom_shape_scale_xyz
    m = (rig.matrix_world @ src.matrix @ Matrix.Translation(pb.custom_shape_translation)
         @ Euler(pb.custom_shape_rotation_euler, 'XYZ').to_matrix().to_4x4()
         @ Matrix.Diagonal((s[0] * ln, s[1] * ln, s[2] * ln, 1.0)))
    return [m @ v for v in verts]


def _shape_info(rig, pb):
    """→ (크기=가장 긴 변의 절반, 중심, 면의 수직축, 변 길이, 점들) — Maya판 _shape_bbox·_shape_cvs와 같은 값."""
    pts = _shape_points(rig, pb)
    if not pts:
        return 1.0, None, None, None, None
    lo = [min(p[i] for p in pts) for i in range(3)]
    hi = [max(p[i] for p in pts) for i in range(3)]
    ext = [hi[i] - lo[i] for i in range(3)]
    center = [round((lo[i] + hi[i]) * 0.5, 6) for i in range(3)]
    tup = [tuple(p) for p in pts]
    return (round(max(ext) * 0.5, 6), center, plane_normal_of_points(tup), [round(v, 6) for v in ext],
            [[round(v, 6) for v in p] for p in tup])


def _color(pb):
    for c in (pb.color, pb.bone.color):
        if c.palette == 'CUSTOM':
            return [round(v, 4) for v in c.custom.normal]
    return [1.0, 1.0, 0.0]


def _ctrl_meta(rig):
    try:
        return json.loads(rig.data.get("riso_ctrl_meta", "{}"))
    except (TypeError, ValueError):
        return {}


def _user_attrs(pb, meta):
    """포즈 본 사용자 속성 → Maya판 user_attrs 형식. '_'로 시작하는 구분선·내부 값은 뺀다.
    정수 속성에 선택지 이름(riso_ctrl_meta enums)이 있으면 enum."""
    enums = (meta.get(pb.name) or {}).get("enums") or {}
    out = []
    for k in pb.keys():
        if k.startswith("_"):
            continue
        v = pb[k]
        if isinstance(v, bool):
            kind = "bool"
        elif isinstance(v, int):
            kind = "enum" if enums.get(k) else "int"
        elif isinstance(v, float):
            kind = "float"
        else:
            continue
        try:
            ui = pb.id_properties_ui(k).as_dict()
        except (TypeError, KeyError):
            ui = {}
        cast = float if kind == "float" else int
        item = {"name": k, "type": kind, "keyable": not k.endswith("_visibility"),
                "value": cast(v), "default": cast(ui.get("default", v))}
        lo, hi = ui.get("min"), ui.get("max")
        if kind == "enum":
            labels = list(enums[k])
            item["enum"] = [[str(lab), i] for i, lab in enumerate(labels)]
            lo, hi = 0, len(labels) - 1
        elif kind == "bool":
            lo, hi = 0, 1
        item["min"] = cast(lo) if lo is not None else None
        item["max"] = cast(hi) if hi is not None else None
        out.append(item)
    return out


_PATH_PROP = re.compile(r'^pose\.bones\["(.+?)"\]\["(.+?)"\]$')


def _var_plugs(drv):
    """드라이버 변수 이름 → "컨트롤.속성"(같은 리그의 포즈 본 사용자 속성만)."""
    out = {}
    for v in drv.variables:
        if v.type != 'SINGLE_PROP' or not v.targets:
            continue
        m = _PATH_PROP.match(v.targets[0].data_path or "")
        if m:
            out[v.name] = "%s.%s" % (m.group(1), m.group(2))
    return out


def _drivers(rig):
    """data_path → 드라이버(배열 속성은 data_path#번호로도)."""
    ad = rig.animation_data
    out = {}
    for fc in (ad.drivers if ad else []):
        out.setdefault(fc.data_path, fc)
        out["%s#%d" % (fc.data_path, fc.array_index)] = fc
    return out


def _vis_drivers(name, drivers):
    fc = drivers.get('pose.bones["%s"].hide' % name)
    if fc is None:
        return []
    return classify_hide_expr(fc.driver.expression, _var_plugs(fc.driver))


def _resolve_node(rig, bone_name, ctrl_set, skin_names):
    """숨김 본 → 그것이 따라가는 컨트롤·스킨 뼈. (이름, 컨트롤인지) 또는 (None, False)=World.
    Follow 대리 본(MCH-{컨트롤}_flatN)·world 정렬 MCH처럼 컨트롤 밑 숨김 본은 그 컨트롤로,
    스킨 대리 본({뼈}_CopyBone)은 그 뼈로. 전체 스케일 본(MCH-global_scale) 밑이면 World."""
    from ..core.build import engine
    from ..core.build.parts.root import GLOBAL_SCALE_BONE
    b = rig.data.bones.get(bone_name)
    while b is not None:
        if b.name in ctrl_set:
            return b.name, True
        if b.name.endswith(engine.PROXY_SUFFIX) and b.name[:-len(engine.PROXY_SUFFIX)] in skin_names:
            return b.name[:-len(engine.PROXY_SUFFIX)], False
        if b.name == GLOBAL_SCALE_BONE:
            return None, False
        b = b.parent
    return None, False


def _follow(rig, name, attrs, drivers, ctrl_set, skin_names):
    """enum 속성(Follow 등) → 그 값으로 켜지는 따라갈 대상(Maya판 trace_follow와 같은 형식).
    이 속성을 읽는 Armature 컨스트레인트 대상 가중치 드라이버를 찾는다(컨트롤 위 숨김 본 어디에 있든)."""
    out = []
    for a in attrs:
        if a["type"] != "enum":
            continue
        plug = "%s.%s" % (name, a["name"])
        targets, seen = [], set()
        for path, fc in drivers.items():
            if "#" in path:
                continue
            m = re.match(r'^pose\.bones\["(.+?)"\]\.constraints\["(.+?)"\]\.targets\[(\d+)\]\.weight$', path)
            if not m:
                continue
            var = next((vn for vn, p in _var_plugs(fc.driver).items() if p == plug), None)
            if var is None:
                continue
            got = classify_follow_weight(fc.driver.expression, var)
            if got is None:
                continue
            con = rig.pose.bones[m.group(1)].constraints.get(m.group(2))
            if con is None or con.type != 'ARMATURE':
                continue
            ti = int(m.group(3))
            if ti >= len(con.targets):
                continue
            node, _is_ctrl = _resolve_node(rig, con.targets[ti].subtarget, ctrl_set, skin_names)
            if node == name:
                continue
            key = (got[0], node)
            if key in seen:
                continue
            seen.add(key)
            targets.append({"index": got[0], "driver": node, "dynamic": got[1]})
        if targets:
            targets.sort(key=lambda t: (t["index"], t["driver"] or ""))
            out.append({"attr": a["name"], "targets": targets})
    return out


def _space_driver(rig, name, ctrl_set, skin_names):
    """컨트롤의 실제 공간 부모(Maya판 trace_space_driver와 같은 형식) — 위로 올라가며 처음 만나는 컨트롤이나
    스킨 뼈(대리 본). 중간 숨김 본이 Armature 컨스트레인트로 둘 이상을 따라가면 Follow·전환이라 None."""
    from ..core.build import engine
    b = rig.data.bones[name].parent
    via = b.name if b is not None else None
    while b is not None:
        if b.name in ctrl_set:
            return {"node": b.name, "via": via, "control": True}
        if b.name.endswith(engine.PROXY_SUFFIX) and b.name[:-len(engine.PROXY_SUFFIX)] in skin_names:
            return {"node": b.name[:-len(engine.PROXY_SUFFIX)], "via": via, "control": False}
        pb = rig.pose.bones[b.name]
        for con in pb.constraints:
            if con.type == 'ARMATURE' and len(con.targets) > 1:
                return None
        if b.parent is None:
            arm = next((c for c in pb.constraints if c.type == 'ARMATURE' and len(c.targets) == 1), None)
            if arm is not None:
                node, is_ctrl = _resolve_node(rig, arm.targets[0].subtarget, ctrl_set, skin_names)
                return {"node": node, "via": via, "control": is_ctrl} if node else None
            return None
        b = b.parent
    return None


# ── 손가락·에드본 SDK(Maya판 _finger_sdk · _addbone_sdk) ───────────────────
_ROT_ORDERS = {"xyz": 0, "yzx": 1, "zxy": 2, "xzy": 3, "yxz": 4, "zyx": 5}
SDK_DEPTH = 16


def expr_tree(expr, var_plug):
    """드라이버 식(라디안) → Maya판 식 트리(도) — {"attr": [컨트롤, 속성]} · {"const": v} ·
    {"op": "mul"|"div"|"add"|"sub", "a", "b"} · {"unknown": …}(순수 함수). 사칙연산·부호만 푼다."""
    import ast
    import math

    def walk(n):
        if isinstance(n, ast.Expression):
            return walk(n.body)
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return {"const": round(float(n.value), 12)}
        if isinstance(n, ast.Name):
            plug = var_plug.get(n.id)
            return {"attr": plug.split(".", 1)} if plug else {"unknown": "var:" + n.id}
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            inner = walk(n.operand)
            return inner if isinstance(n.op, ast.UAdd) else {"op": "mul", "a": inner, "b": {"const": -1.0}}
        if isinstance(n, ast.BinOp):
            op = {ast.Mult: "mul", ast.Div: "div", ast.Add: "add", ast.Sub: "sub"}.get(type(n.op))
            if op:
                return {"op": op, "a": walk(n.left), "b": walk(n.right)}
        return {"unknown": type(n).__name__}
    try:
        tree = walk(ast.parse(expr, mode="eval"))
    except SyntaxError:
        return {"unknown": "syntax"}
    return {"op": "mul", "a": tree, "b": {"const": round(180.0 / math.pi, 12)}}


def _unknowns(e, out=None):
    out = [] if out is None else out
    if "unknown" in e:
        out.append(e["unknown"])
    for k in ("a", "b"):
        if k in e:
            _unknowns(e[k], out)
    return out


def _sdk_chains(rig, ctrls, drivers):
    """FK 컨트롤마다 위로 올라가며(다른 컨트롤·스킨 대리 본을 만나면 멈춤) 회전 드라이버가 있는 숨김 본을 부모 먼저.
    axes = 지금 월드 축(열), order = 회전 순서, rest = 지금 회전(도). → {ctrl: [항목, …]}"""
    import math
    from ..core.build import engine
    mw = rig.matrix_world
    per = {}
    for ctrl in ctrls:
        if ctrl not in rig.data.bones:
            continue
        chain, b = [], rig.data.bones[ctrl].parent
        for _ in range(SDK_DEPTH):
            if b is None or b.name.endswith("_CTRL") or b.name.endswith(engine.PROXY_SUFFIX):
                break
            pb = rig.pose.bones[b.name]
            ch = {}
            for i, ax in enumerate("XYZ"):
                fc = drivers.get('pose.bones["%s"].rotation_euler' % b.name + "#%d" % i)
                if fc is not None:
                    ch[ax] = expr_tree(fc.driver.expression, _var_plugs(fc.driver))
            if ch and pb.rotation_mode.lower() in _ROT_ORDERS:
                m = mw @ pb.matrix
                chain.insert(0, {"name": b.name,
                                 "pivot": [round(v, 6) for v in m.translation],
                                 "axes": [[round(m[r][c], 6) for r in range(3)] for c in range(3)],
                                 "order": _ROT_ORDERS[pb.rotation_mode.lower()],
                                 "rest": [round(math.degrees(v), 6) for v in pb.rotation_euler],
                                 "channels": ch})
            b = b.parent
        if chain:
            per[ctrl] = chain
    return per


def _finger_sdk(rig, parts, drivers):
    out = {}
    for p in parts:
        if p.get("kind") != "finger":
            continue
        per = _sdk_chains(rig, [c for f in (p.get("fingers") or {}).values() for c in f.get("fk", [])], drivers)
        if per:
            out[p["id"]] = per
    return out


def _addbone_sdk(rig, addbone, drivers):
    out = {}
    for g in addbone or []:
        per = _sdk_chains(rig, [c for ch in g.get("chains", []) for c in ch.get("fk", [])], drivers)
        if per:
            out[g["group"]] = per
    return out


# ── 리버스풋(Maya판 _reverse_foot — 채널을 잠깐 바꿔 피벗 회전을 잰다) ───────────
REVERSE_FOOT_ATTRS = ("Toe_Heel_Roll", "Ball_Roll", "Bank_Roll", "Toe_Swivel", "Ball_Swivel", "Heel_Swivel")
REVERSE_FOOT_PROBE = 20.0


def rf_axis_angle(w0, w1):
    """Maya판 _rf_axis_angle과 같은 함수 — Maya 형식 월드 행렬 두 개(행 = 축) 사이 회전 → (단위 축, 각도 도)."""
    import math
    a0 = [w0[0:3], w0[4:7], w0[8:11]]
    a1 = [w1[0:3], w1[4:7], w1[8:11]]
    nz = lambda r: [c / (math.sqrt(sum(x * x for x in r)) or 1.0) for c in r]   # noqa: E731
    a0 = [nz(r) for r in a0]
    a1 = [nz(r) for r in a1]
    R = [[sum(a1[k][i] * a0[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    tr_ = R[0][0] + R[1][1] + R[2][2]
    ang = math.acos(max(-1.0, min(1.0, (tr_ - 1.0) / 2.0)))
    if ang < 1e-6:
        return None, 0.0
    ax = [R[2][1] - R[1][2], R[0][2] - R[2][0], R[1][0] - R[0][1]]
    n = math.sqrt(sum(c * c for c in ax))
    if n < 1e-9:
        return None, 0.0
    return [c / n for c in ax], math.degrees(ang)


def _ancestors(rig, name, stop):
    """name의 부모부터 stop 바로 아래까지(부모 먼저 순서로 돌려줌). stop을 못 만나면 None."""
    out, b = [], rig.data.bones[name].parent
    while b is not None and b.name != stop:
        out.insert(0, b.name)
        b = b.parent
    return out if b is not None else None


def _reverse_foot(context, rig, skel, parts, controls):
    import bpy
    mw = rig.matrix_world
    P = rig.pose.bones
    out = {}
    for p in parts:
        if p.get("kind") != "leg":
            continue
        r = p.get("roles", {})
        ctrl = (r.get("ik") or [None])[0]
        if not ctrl or ctrl not in P:
            continue
        attrs = [a for a in REVERSE_FOOT_ATTRS if a in P[ctrl]]
        fk = [n for n in r.get("fk", []) if n in controls]
        end_bone = controls[fk[-1]]["bone"] if fk else None
        if not attrs or not end_bone or end_bone not in skel.data.bones:
            continue
        ankle = skel.matrix_world @ skel.data.bones[end_bone].head_local
        under = set()
        stack = [rig.data.bones[ctrl]]
        while stack:
            b = stack.pop()
            under.add(b.name)
            stack.extend(b.children)
        handles = [(pb.name, c.subtarget) for pb in P for c in pb.constraints
                   if c.type == 'IK' and c.subtarget in under and c.subtarget != ctrl]
        if not handles:
            continue
        eff = min(handles, key=lambda h: ((mw @ P[h[1]].head) - ankle).length)[1]
        path = _ancestors(rig, eff, ctrl)
        if not path:
            continue
        # 발볼: 볼 컨트롤 위 Follow 본이 IK 쪽으로 따라가는 앞발 마디 → 그 마디가 조준하는 손잡이의 조상 중 path에 있는 것
        ball_par = None
        toe = [n for n in r.get("toe", []) if n in rig.data.bones]
        if toe and rig.data.bones[toe[0]].parent is not None:
            fol = P[rig.data.bones[toe[0]].parent.name]
            arm_c = next((c for c in fol.constraints if c.type == 'ARMATURE' and len(c.targets) > 1), None)
            seg = arm_c.targets[-1].subtarget if arm_c else None
            if seg in P:
                aim = next((c.subtarget for c in P[seg].constraints
                            if c.type in ('DAMPED_TRACK', 'IK', 'LOCKED_TRACK', 'TRACK_TO', 'STRETCH_TO')
                            and getattr(c, "subtarget", "")), None)
                b = rig.data.bones.get(aim) if aim else None
                while b is not None and b.name not in path:
                    b = b.parent
                ball_par = b.name if b is not None else None
        vl = context.view_layer

        def world(n):
            return _maya_matrix(mw @ P[n].matrix)

        def local(n):
            pb = P[n]
            par = pb.parent
            m = (par.matrix.inverted() @ pb.matrix) if par is not None else pb.matrix
            return m.to_quaternion()

        rest = {a: P[ctrl][a] for a in attrs}
        vl.update()
        loc0 = {x: local(x) for x in path}
        wm0 = {x: world(x) for x in path}
        drivers = {x: [] for x in path}
        try:
            for a in attrs:
                try:
                    ui = P[ctrl].id_properties_ui(a).as_dict()
                except (TypeError, KeyError):
                    ui = {}
                lo, hi = ui.get("min"), ui.get("max")
                for sign, when in ((1.0, "pos"), (-1.0, "neg")):
                    v = sign * REVERSE_FOOT_PROBE
                    if (lo is not None and v < lo) or (hi is not None and v > hi):
                        continue
                    P[ctrl][a] = v
                    rig.update_tag()
                    vl.update()
                    moved = []
                    for x in path:
                        if loc0[x].rotation_difference(local(x)).angle > 1e-5:
                            ax, ang = rf_axis_angle(wm0[x], world(x))
                            if ax:
                                g = ang / v
                                if g < 0:
                                    ax, g = [-c for c in ax], -g
                                moved.append((x, ax, g))
                    P[ctrl][a] = rest[a]
                    for x, ax, g in moved:
                        drivers[x].append({"attr": a, "when": when, "gain": round(g, 6),
                                           "axis": [round(c, 6) for c in ax]})
        finally:
            for a, v in rest.items():
                P[ctrl][a] = v
            rig.update_tag()
            vl.update()
        for x, ds in drivers.items():
            merged = []
            for d in ds:
                twin = next((m for m in merged if m["attr"] == d["attr"] and m["when"] != d["when"] and m["when"] != "all"
                             and abs(m["gain"] - d["gain"]) < 1e-3
                             and sum(a * b for a, b in zip(m["axis"], d["axis"])) > 0.999), None)
                if twin:
                    twin["when"] = "all"
                else:
                    merged.append(d)
            drivers[x] = merged
        chain = [{"name": x, "pivot": [round(c, 6) for c in (mw @ P[x].head)], "drivers": drivers[x]}
                 for x in path if drivers[x]]
        upto = None
        if ball_par:
            upto = sum(1 for x in path[:path.index(ball_par) + 1] if drivers[x])
        out[p["id"]] = {"ctrl": ctrl, "chain": chain, "ball_upto": upto,
                        "effector_parent": path[-1], "ball_parent": ball_par}
    return out


def _twist_ratios(rig, skel, parts, controls):
    """FK Auto_Rotate 롤 비율 — Master_Set_CTRL의 {뼈}_Roll 속성 값(Maya판 Leg_forLockKnee_loc_ratio.twist_ratio_{뼈}와
    같은 뜻). Maya판처럼 다리만."""
    ms = rig.pose.bones.get("Master_Set_CTRL")
    if ms is None:
        return {}
    legs = set()
    for p in parts:
        if p.get("kind") != "leg":
            continue
        fk = [n for n in p.get("roles", {}).get("fk", []) if n in controls and controls[n]["bone"]]
        if not fk:
            continue
        top = skel.data.bones.get(controls[fk[0]]["bone"])
        stack = [top] if top else []
        while stack:
            b = stack.pop()
            legs.add(b.name)
            stack.extend(b.children)
    vals = {}
    for k in ms.keys():
        if not k.endswith("_Roll") or k.startswith("_"):
            continue
        bone = k[:-len("_Roll")]
        hit = bone if bone in legs else next((b for b in legs if b.split(":")[-1] == bone), None)
        if hit:
            vals[hit] = round(float(ms[k]), 6)
    return {"leg": vals} if vals else {}


def collect_rig_data(context):
    """Blender 컨트롤 리그 → 언리얼 빌더가 읽는 리그 데이터(dict)."""
    skel, rig = find_rig(context)
    if rig is None:
        raise RuntimeError(tr("빌드된 RISO 리그가 없습니다. 먼저 전체 리그 빌드를 실행해 주십시오."))
    from ..core.build.engine import _addon_version
    lang = get_language()
    attrs = _manifest(rig)
    globals_, global_attrs, parts, addbone, names = parse_manifest(attrs)
    P = rig.pose.bones
    names = [n for n in names if n in P]
    ctrl_set = set(names)
    skin_names = set(b.name for b in skel.data.bones)
    for p in parts:
        sw = p.get("switch")
        if sw and sw["ctrl"] in P and sw["attr"] in P[sw["ctrl"]]:
            sw["value"] = float(P[sw["ctrl"]][sw["attr"]])
    drivers = _drivers(rig)
    meta = _ctrl_meta(rig)
    mw = rig.matrix_world
    controls, bones = {}, []
    for n in names:
        pb = P[n]
        bone = next((b for b in bone_candidates(n) if b in skin_names), None)
        if bone and bone not in bones:
            bones.append(bone)
        size, center, normal, extent, cvs = _shape_info(rig, pb)
        m = mw @ pb.matrix
        ua = _user_attrs(pb, meta)
        c = {
            "bone": bone,
            # Maya판은 컨트롤이 서로 부모-자식이 아니라 언제나 null(계층은 빌더가 역할·뼈 계층으로 만듦) — 같게
            "parent": None,
            # 뼈 없는 컨트롤(Set_parent·Master_Set·Eye 등)은 Maya판에 회전이 없음 → 언리얼에서 월드 정렬
            "maya_matrix": _maya_matrix(m) if bone else _maya_world_matrix(m),
            "maya_center": center,
            "maya_pivot": [round(v, 6) for v in m.translation],
            "maya_shape_normal": normal,
            "maya_extent": extent,
            "maya_cvs": cvs,
            "size": size,
            "color": _color(pb),
            "user_attrs": ua,
            "vis_drivers": _vis_drivers(n, drivers),
        }
        sd = _space_driver(rig, n, ctrl_set, skin_names)
        if sd:
            c["space_driver"] = sd
        fl = _follow(rig, n, ua, drivers, ctrl_set, skin_names)
        if fl:
            c["follow"] = fl
        controls[n] = c
    joints = {b.name: [round(v, 6) for v in (skel.matrix_world @ b.head_local)] for b in skel.data.bones}
    scale_len = context.scene.unit_settings.scale_length or 1.0
    data = {
        "schema": SCHEMA,
        "schema_version": SCHEMA_VERSION,
        "riso_version": _addon_version(),            # 애드온 배포 버전(리그의 riso_version은 피커용 형식 번호)
        "skeleton_source": attrs.get(PREFIX + "skeleton_source", ""),
        "hierarchy": attrs.get(PREFIX + "hierarchy", ""),
        # 참고용(빌더는 뼈 위치로 자동 보정) — Blender는 Z 위, 미터(장면 단위 배율 반영)
        "maya": {"up_axis": "Z", "unit": "m" if abs(scale_len - 1.0) < 1e-9 else "m*%g" % scale_len,
                 "rig_up_axis": attrs.get(PREFIX + "up_axis", ""), "dcc": "blender"},
        "lang": lang if lang in ("ko", "en", "ja") else "en",
        "globals": globals_,
        "global_attrs": global_attrs,
        "parts": parts,
        "addbone": addbone,
        "twist_ratios": _twist_ratios(rig, skel, parts, controls),
        "reverse_foot": _reverse_foot(context, rig, skel, parts, controls),
        "finger_sdk": _finger_sdk(rig, parts, drivers),
        "addbone_sdk": _addbone_sdk(rig, addbone, drivers),
        "controls": controls,
        "joints": joints,
    }
    return data


def report_lines(data, path):
    """내보낸 결과 요약(RISO Log)."""
    controls = data["controls"]
    n_attrs = sum(len(c["user_attrs"]) for c in controls.values())
    n_vis = sum(1 for c in controls.values() if c["vis_drivers"])
    out = [tr("언리얼 컨트롤릭: 컨트롤 {p0}개 · 뼈 {p1}개 · 사용자 속성 {p2}개 · 표시 조건 있는 컨트롤 {p3}개",
              p0=len(controls), p1=len(data["joints"]), p2=n_attrs, p3=n_vis)]
    unknown = sorted({d["plug"] for c in controls.values() for d in c["vis_drivers"] if d["type"] == "unknown"})
    if unknown:
        out.append(tr("경고: 해석하지 못한 표시 조건 {p0}개(언리얼에서는 항상 보임): {p1}",
                      p0=len(unknown), p1=", ".join(unknown[:6])))
    sds = ["%s ← %s" % (n, c["space_driver"]["node"]) for n, c in controls.items()
           if c.get("space_driver", {}).get("control")]
    if sds:
        out.append(tr("공간 부모 {p0}개: {p1}", p0=len(sds), p1=", ".join(sds[:10]) + (" …" if len(sds) > 10 else "")))
    for n, c in controls.items():
        for fl in c.get("follow", []):
            out.append("Follow: %s.%s → %s" % (n, fl["attr"], ", ".join(
                "%d %s%s" % (t["index"], t["driver"] or "World", " (IKFK)" if t["dynamic"] else "")
                for t in fl["targets"])))
    for pid, fs in data.get("finger_sdk", {}).items():
        unk = sorted({str(u) for c in fs.values() for sd in c for e in sd["channels"].values() for u in _unknowns(e)})
        out.append(tr("손가락 SDK({p0}): 컨트롤 {p1}개 · SDK 본 {p2}개", p0=pid, p1=len(fs), p2=sum(len(c) for c in fs.values()))
                   + (" — ? " + ", ".join(unk) if unk else ""))
    for grp, fs in data.get("addbone_sdk", {}).items():
        out.append(tr("에드본 SDK({p0}): 컨트롤 {p1}개 · SDK 본 {p2}개", p0=grp, p1=len(fs), p2=sum(len(c) for c in fs.values())))
    for pid, rf in data.get("reverse_foot", {}).items():
        out.append(tr("리버스풋({p0}): 피벗 {p1}개 — {p2}", p0=pid, p1=len(rf["chain"]), p2=", ".join(
            "%s(%s)" % (c["name"], "·".join("%s%s" % (d["attr"], {"pos": "+", "neg": "−", "all": ""}[d["when"]])
                                         for d in c["drivers"])) for c in rf["chain"])))
    for kind, vals in data.get("twist_ratios", {}).items():
        out.append(tr("FK Auto_Rotate 롤 비율({p0}): {p1}", p0=kind, p1=", ".join("%s %.3g" % kv for kv in sorted(vals.items()))))
    out.append(tr("저장: {p0}", p0=path))
    out.append(tr("언리얼에서 SkeletalMesh를 선택한 뒤 툴 › Python 스크립트 실행으로 이 파일을 엽니다."))
    return out


def _template_text():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), TEMPLATE)
    if not os.path.isfile(path):
        raise RuntimeError(tr("언리얼 빌더 원본이 없습니다: {p0} — RISO를 다시 설치해 주십시오.", p0=path))
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def export_control_rig_py(context, path):
    """언리얼 컨트롤릭 빌드 스크립트(.py) 하나로 저장 → (경로, 리그 데이터)."""
    if not path.lower().endswith(".py"):
        path += ".py"
    folder = os.path.dirname(path)
    if folder and not os.path.isdir(folder):
        raise RuntimeError(tr("저장 폴더가 없습니다: {p0}", p0=folder))
    template = _template_text()
    data = collect_rig_data(context)
    from ..core.build.engine import _addon_version
    text = build_script_text(data, template, file_stem(), _addon_version())
    compile(text, path, "exec")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    return path, data
