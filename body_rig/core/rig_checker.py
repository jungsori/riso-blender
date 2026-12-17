# -*- coding: utf-8 -*-
"""
core/rig_checker.py — 리그 점검(Maya판 core/rig_checker.py 이식). 빌드한 리그를 한 번에 진단한다.

기본 점검(읽기 전용)
  1. 바인드 구동     웨이트 있는 뼈가 리그(컨스트레인트·드라이버)로 구동되는지 — 부모만 따라가면 '주의'
                   (눈 뼈는 Eye 컨트롤을 연결하지 않는 설계라 머리를 따라가는 것이 정상 — 주의에서 뺌)
  2. 바인드 자세     컨트롤이 기본값일 때 뼈 = 레스트(Blender는 레스트가 바인드 자세)
  3. 손가락          뼈 위치 = FK 컨트롤 / IK 마디(IKFK), 01·02 조준, 스케일 = FK·IK 섞기
  4. 팔·다리·Prt     Maya판 Prt_loc 점검의 Blender판 — 마디 끝이 다음 마디 머리에 닿는지(늘어나도), 조준.
                   스파인·넥·헤드는 받는 본(MCH-{뼈}_Prt) 위치와 다음 마디 Prt 조준(실제 조준 축 × 뼈 스케일 기준)
  5. 컨트롤 기본값   잠기지 않고 드라이버 없는 채널에 남은 값(이동·회전 0, 스케일 1)
  6. 스킨 영향       웨이트 있는 버텍스 그룹이 컨트롤·MCH 본인지, 컨트롤·MCH 본의 Deform이 켜졌는지
  7. 사이클          Blender 의존 그래프 자신의 순환 판정(debug_relations_graphviz의 순환 관계 = red4)
동작 점검(끝나면 반드시 원래 값으로 되돌린다)
  8. 글로벌 스케일   Global_Scale 1 → 2 → 0.1 → 1, 두 지점에서 Global Scale 피벗 기준으로 정확히 비례하는지
  9. IKFK 전환       IKFK를 0 ↔ 1로 — 바인드 자세에서 튀지 않는지
결과: [(번호, 제목, 상태, 요약, [상세 줄...]), ...]  상태는 "통과"·"주의"·"실패"·"건너뜀".
허용 오차는 Maya판과 같은 값을 cm로(Blender 기본 단위 m × 100).
"""
import math
import os
import re
import tempfile

import bpy

from ...common.i18n import tr
from . import addbone as ab

PASS, WARN, FAIL, SKIP = "통과", "주의", "실패", "건너뜀"
POS_TOL = 1e-3          # 위치 오차(cm) — Maya판 씬 단위(cm)와 같은 값
ANG_TOL = 0.05          # 방향 오차(도)
SCL_TOL = 1e-3          # 스케일 오차
CM = 100.0
COLL_CTRL, COLL_MCH = "RISO_CTRL", "RISO_MCH"
GLOBAL_SCALE_BONE = "MCH-global_scale"


# ── 공용 도우미 ────────────────────────────────────────────────────────
def _real(arm):
    """RigView면 (스킨 뼈대, 리그), 아니면 (arm, arm)."""
    return (getattr(arm, "skel", arm), getattr(arm, "rig", arm))


def _update(arm):
    arm.update_tag()
    bpy.context.view_layer.update()


def _axes(m3):
    return [m3.col[k].normalized() for k in range(3)]


def _rot_err(m1, m2):
    a1, a2 = _axes(m1), _axes(m2)
    return max(math.degrees(a1[k].angle(a2[k])) if a1[k].length and a2[k].length else 0.0 for k in range(3))


def _scale(m3):
    return [m3.col[k].length for k in range(3)]


def _coll_bones(arm, name):
    c = arm.data.collections.get(name)
    return [b.name for b in c.bones] if c is not None else []


def _driven_paths(arm):
    ad = arm.animation_data
    return {(fc.data_path, fc.array_index) for fc in ad.drivers} if ad else set()


def _snapshot(arm):
    """컨트롤 본의 변형 채널과 사용자 속성(밑줄로 시작하지 않는 것)을 모두 기록."""
    snap = {}
    for n in _coll_bones(arm, COLL_CTRL):
        pb = arm.pose.bones[n]
        props = {k: pb[k] for k in pb.keys() if not k.startswith("_") and isinstance(pb[k], (int, float))}
        snap[n] = (tuple(pb.location), tuple(pb.rotation_euler), tuple(pb.rotation_quaternion), tuple(pb.scale), props)
    return snap


def _restore(arm, snap):
    for n, (loc, eul, quat, scl, props) in snap.items():
        pb = arm.pose.bones.get(n)
        if pb is None:
            continue
        pb.location, pb.rotation_euler, pb.rotation_quaternion, pb.scale = loc, eul, quat, scl
        for k, v in props.items():
            try:
                pb[k] = v
            except (TypeError, KeyError):
                pass
    _update(arm)


def _infl(arm):
    """웨이트 있는 본(실제 뼈 = 스킨 뼈대) — 매번 새로 읽는다."""
    skel, _rig = _real(arm)
    ab.clear_weight_cache()
    w = ab.weighted_bones(skel)
    return [b.name for b in skel.data.bones if b.name in w]


# ── 기본 점검 ──────────────────────────────────────────────────────────
def _eye_bones(st):
    """눈 뼈(head 컴포넌트의 sub_joints 중 eye 이름) — Eye 컨트롤은 설계상 눈 뼈에 연결하지 않는다(Maya판과 같음).
    머리를 그대로 따라가는 것이 정상이라 바인드 구동 점검의 '주의'에서 뺀다."""
    from .build.guides import _eye_joints
    out = set()
    for c in getattr(st, "components", []) or []:
        if c.comp_type == "head":
            out.update(_eye_joints({"sub_joints": [j.name for j in c.sub_joints]}))
    return out


def check_drive(arm, infl, st=None):
    if not infl:
        return (1, tr("바인드 구동"), SKIP, tr("스킨이 없습니다"), [])
    drv = _driven_paths(arm)
    skel, rig = _real(arm)
    eyes = _eye_bones(st) if st is not None else set()
    und, eye_ok = [], []
    for n in infl:
        pb = skel.pose.bones[n]
        if rig is not skel:                               # 분리 구조: 스킨 뼈 → 리그 대리 본이 실제로 구동되는지
            from .build import engine as _eng
            bind = pb.constraints.get(_eng.BIND_CON)
            pp = rig.pose.bones.get(_eng.proxy(n))
            if bind is None or bind.mute or pp is None:
                und.append(n)
                continue
            pb, n_chk = pp, pp.name
        else:
            n_chk = n
        if any(not c.mute for c in pb.constraints):
            continue
        if any(p.startswith(f'pose.bones["{n_chk}"].') for p, _i in drv):
            continue
        (eye_ok if n in eyes else und).append(n)
    st_ = PASS if not und else WARN
    detail = [tr("{p0} — 부모만 따라감(직접 구동 없음)", p0=n) for n in sorted(und)]
    detail += [tr("{p0} — 눈 뼈: 머리를 따라감(Eye 컨트롤은 연결하지 않음)", p0=n) for n in sorted(eye_ok)]
    return (1, tr("바인드 구동"), st_,
            tr("웨이트 있는 뼈 {p0}개 중 직접 구동 {p1}개", p0=len(infl), p1=len(infl) - len(und) - len(eye_ok))
            + (tr(", 부모만 따라감 {p0}개", p0=len(und)) if und else "")
            + (tr(", 눈 뼈 {p0}개(머리를 따라감)", p0=len(eye_ok)) if eye_ok else ""),
            detail)


def check_bind_pose(arm, infl, ctrl_dirty):
    wp = wr = ws = 0.0
    bad = []
    for n in infl:
        pm, rm = arm.pose.bones[n].matrix, arm.data.bones[n].matrix_local
        dp = (pm.translation - rm.translation).length * CM
        dr = _rot_err(pm.to_3x3(), rm.to_3x3())
        ds = max(abs(a - b) for a, b in zip(_scale(pm.to_3x3()), _scale(rm.to_3x3())))
        wp, wr, ws = max(wp, dp), max(wr, dr), max(ws, ds)
        if dp > POS_TOL or dr > ANG_TOL or ds > SCL_TOL:
            bad.append(tr("{p0} — 위치 {p1:.4f} / 회전 {p2:.3f}도 / 스케일 {p3:.4f}", p0=n, p1=dp, p2=dr, p3=ds))
    st = PASS if not bad else (WARN if ctrl_dirty else FAIL)
    note = tr(" (컨트롤에 남은 값이 있어 참고용)") if (bad and ctrl_dirty) else ""
    return (2, tr("바인드 자세"), st,
            tr("최대 위치 {p0:.4f} / 회전 {p1:.3f}도 / 스케일 {p2:.4f}{p3}", p0=wp, p1=wr, p2=ws, p3=note), bad)


def check_fingers(arm, st):
    P = arm.pose.bones
    rows = []
    for c in st.components:
        if c.comp_type == "finger":
            segs = [j.name for j in c.joints if j.name in P]
            if segs:
                rows.append((c.comp_name.replace("finger_", ""), c.side.lower(), segs))
    if not rows:
        return (3, tr("손가락"), SKIP, tr("손가락 뼈가 없습니다"), [])
    bad, wp, wa, ws = [], 0.0, 0.0, 0.0
    for f, lr, segs in rows:
        setb = P.get(f"hand_{lr}_Set_CTRL")
        k = float(setb.get(f"{f}_IKFK", 0.0)) if setb is not None else 0.0
        for i, b in enumerate(segs):
            fk = next((x for x in (f"{b}_CTRL",) if x in P), None)
            ik = f"MCH-{b}_IK_def" if f"MCH-{b}_IK_def" in P else None
            src = ik if (k >= 0.5 and ik) else fk
            if src:
                d = (P[b].head - P[src].head).length * CM
                wp = max(wp, d)
                if d > POS_TOL:
                    bad.append(tr("{p0} — {p1} 위치 오차 {p2:.4f}", p0=b, p1="IK" if src == ik else "FK", p2=d))
            if i + 1 < len(segs):
                v = P[segs[i + 1]].head - P[b].head
                if v.length > 1e-9:
                    ang = math.degrees(P[b].matrix.to_3x3().col[1].normalized().angle(v.normalized()))
                    wa = max(wa, ang)
                    if ang > ANG_TOL:
                        bad.append(tr("{p0} — 조준 방향 오차 {p1:.3f}도", p0=b, p1=ang))
            if fk:
                sf = _scale(P[fk].matrix.to_3x3())
                si = _scale(P[ik].matrix.to_3x3()) if ik else sf
                w = k if ik else 0.0
                exp = [sf[q] * (1 - w) + si[q] * w for q in range(3)]
                got = _scale(P[b].matrix.to_3x3())
                ds = max(abs(exp[q] - got[q]) for q in range(3))
                ws = max(ws, ds)
                if ds > SCL_TOL:
                    bad.append(tr("{p0} — 스케일 오차 {p1:.4f}", p0=b, p1=ds))
    return (3, tr("손가락"), PASS if not bad else FAIL,
            tr("{p0}개 손가락 — 위치 {p1:.4f} / 조준 {p2:.3f}도 / 스케일 {p3:.4f}", p0=len(rows), p1=wp, p2=wa, p3=ws), bad)


def check_chain(arm, st):
    """Maya판 4. 팔·다리·Prt — 체인 마디의 끝이 다음 마디 머리에 닿는지(레스트에서 닿아 있던 곳만 — 늘어나도
    유지돼야 함), 다음 마디를 조준하는지. 스파인·넥·헤드는 받는 본(Prt)이 있으면 그 기준으로: 뼈 머리 = Prt 머리,
    조준 = 다음 마디 Prt 쪽. 조준 축은 뼈 축이 아니라 레스트에서 다음 마디를 향하던 뼈 로컬 방향 × 지금 뼈 스케일
    (spine 끝 → 앞쪽 neck처럼 축에서 비켜 있어도 — Maya판 조준 축 aimVector 비교와 같음)."""
    P, B = arm.pose.bones, arm.data.bones
    bad, wp, wa, n = [], 0.0, 0.0, 0
    prt_of = {}
    for c in st.components:
        if c.comp_type in ("spine", "head"):
            for j in c.joints:
                if j.name in P and f"MCH-{j.name}_Prt" in P:
                    prt_of[j.name] = f"MCH-{j.name}_Prt"
    for c in st.components:
        if c.comp_type not in ("limb", "finger", "spine", "extra"):
            continue
        js = [j.name for j in c.joints if j.name in P]
        for a, b in zip(js, js[1:]):
            if a in prt_of:
                continue                                  # 받는 본이 있는 뼈는 아래 Prt 점검에서
            if B[b].parent is None or B[b].parent.name != a:
                continue
            if (B[a].tail_local - B[b].head_local).length * CM > POS_TOL:
                continue                                  # 레스트에서 안 닿던 마디(끝 본 등)는 제외
            n += 1
            d = (P[a].tail - P[b].head).length * CM
            v = P[b].head - P[a].head
            ang = math.degrees(P[a].matrix.to_3x3().col[1].normalized().angle(v.normalized())) if v.length > 1e-9 else 0
            wp, wa = max(wp, d), max(wa, ang)
            if d > POS_TOL:
                bad.append(tr("{p0} — 다음 마디({p1})와 위치 오차 {p2:.4f}", p0=a, p1=b, p2=d))
            if ang > ANG_TOL:
                bad.append(tr("{p0} — 다음 마디 조준 오차 {p1:.3f}도", p0=a, p1=ang))
    n_prt = 0
    for b, prt in prt_of.items():
        n_prt += 1
        d = (P[b].head - P[prt].head).length * CM
        wp = max(wp, d)
        if d > POS_TOL:
            bad.append(tr("{p0} — Prt_loc과 위치 오차 {p1:.4f}", p0=b, p1=d))
        aim = P.get(f"MCH-{b}_Aim")
        con = aim.constraints.get("RISO_PrtAim") if aim is not None else None
        nxt = con.subtarget if con is not None else None
        nb = nxt[len("MCH-"):-len("_Prt")] if nxt and nxt.startswith("MCH-") and nxt.endswith("_Prt") else None
        if not nb or nb not in B:
            continue
        rest = B[b].matrix_local.to_3x3().inverted() @ (B[nb].head_local - B[b].head_local)
        v = P[nxt].head - P[b].head
        exp = P[b].matrix.to_3x3() @ rest
        if v.length > 1e-9 and exp.length > 1e-9:
            ang = math.degrees(exp.angle(v))
            wa = max(wa, ang)
            if ang > ANG_TOL:
                bad.append(tr("{p0} — 다음 마디 조준 오차 {p1:.3f}도", p0=b, p1=ang))
    if not n and not n_prt:
        return (4, tr("팔·다리·Prt"), SKIP, tr("검사할 체인이 없습니다"), [])
    return (4, tr("팔·다리·Prt"), PASS if not bad else FAIL,
            tr("마디 {p0}개 · Prt 뼈 {p1}개 — 위치 {p2:.4f} / 조준 {p3:.3f}도", p0=n, p1=n_prt, p2=wp, p3=wa), bad)


def check_ctrl_defaults(arm):
    drv = _driven_paths(arm)
    dirty = []
    for n in _coll_bones(arm, COLL_CTRL):
        pb = arm.pose.bones[n]
        chans = [("location", i, 0.0, pb.lock_location[i]) for i in range(3)] + \
                [("scale", i, 1.0, pb.lock_scale[i]) for i in range(3)]
        if pb.rotation_mode == 'QUATERNION':
            chans += [("rotation_quaternion", i, (1.0 if i == 0 else 0.0), False) for i in range(4)]
        elif pb.rotation_mode == 'AXIS_ANGLE':
            chans += [("rotation_axis_angle", i, (0.0 if i != 2 else 1.0), False) for i in range(4)]
        else:
            chans += [("rotation_euler", i, 0.0, pb.lock_rotation[i]) for i in range(3)]
        for path, i, dv, locked in chans:
            if locked or (f'pose.bones["{n}"].{path}', i) in drv:
                continue
            v = getattr(pb, path)[i]
            if abs(v - dv) > 1e-4:
                dirty.append(f"{n}.{path}[{i}] = {v:.4f}")
    return (5, tr("컨트롤 기본값"), PASS if not dirty else WARN,
            tr("남은 값 없음") if not dirty else tr("기본값이 아닌 채널 {p0}개", p0=len(dirty)), dirty), bool(dirty)


def check_skin_influences(arm):
    rig = set(_coll_bones(arm, COLL_CTRL)) | set(_coll_bones(arm, COLL_MCH))
    skel, rig_ob = _real(arm)
    meshes = [ob for ob in bpy.data.objects if ob.type == 'MESH'
              and any(m.type == 'ARMATURE' and m.object in (skel, rig_ob) for m in ob.modifiers)]
    if not meshes:
        return (6, tr("스킨 영향"), SKIP, tr("스킨이 없습니다"), [])
    bad = []
    for ob in meshes:
        names = {g.index: g.name for g in ob.vertex_groups}
        used = set()
        for v in ob.data.vertices:
            for g in v.groups:
                if g.weight > 1e-6:
                    used.add(names.get(g.group))
        bad += [f"{ob.name}: {n}" for n in sorted(used & rig)]
    bad += [tr("{p0} — 리그 본인데 Deform이 켜져 있음", p0=n) for n in sorted(rig) if arm.data.bones[n].use_deform]
    if rig_ob is not skel:                                 # 분리 구조: 메시는 스킨 뼈대만 따라야 함
        bad += [tr("{p0}: 컨트롤 리그를 직접 따르는 Armature 모디파이어", p0=ob.name) for ob in meshes
                if any(m.type == 'ARMATURE' and m.object == rig_ob for m in ob.modifiers)]
    return (6, tr("스킨 영향"), PASS if not bad else FAIL,
            tr("스킨 {p0}개 — 바인드 뼈가 아닌 영향 {p1}개", p0=len(meshes), p1=len(bad)), bad)


def _dot_cycles(path):
    """debug_relations_graphviz 결과에서 순환 관계(color=red4)를 (보낸 쪽, 받는 쪽, 이유)로."""
    stack, label_of, out = [], {}, []
    node_re = re.compile(r'^"(\d+)"\s*\[.*?label="([^"]*)"')
    edge_re = re.compile(r'^"(\d+)"\s*->\s*"(\d+)"\s*\[(.*)\]')
    for line in open(path, encoding="utf-8", errors="replace"):
        s = line.strip()
        if s.startswith("subgraph"):
            stack.append("")
            continue
        if s.startswith("graph [") and stack:
            m = re.search(r'label="([^"]*)"', s)
            if m:
                stack[-1] = m.group(1)
            continue
        if s == "}" and stack:
            stack.pop()
            continue
        m = edge_re.match(s)
        if m:
            if 'color="red4"' in m.group(3):
                why = re.search(r'id="([^"]*)"', m.group(3))
                out.append((m.group(1), m.group(2), why.group(1) if why else ""))
            continue
        m = node_re.match(s)
        if m:
            comp = next((x for x in reversed(stack) if x), "")
            label_of[m.group(1)] = (comp, m.group(2))
    nice = []
    for a, b, why in out:
        def nm(i):
            comp, op = label_of.get(i, ("?", "?"))
            cm = re.search(r"'([^']*)'", comp)
            return f"{cm.group(1) if cm else comp}/{op}"
        nice.append(tr("{p0} → {p1} ({p2})", p0=nm(a), p1=nm(b), p2=why))
    return nice


def check_cycles():
    try:
        dg = bpy.context.evaluated_depsgraph_get()
        fd, path = tempfile.mkstemp(suffix=".dot")
        os.close(fd)
        try:
            dg.debug_relations_graphviz(filepath=path)
            cyc = _dot_cycles(path)
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
    except Exception as e:  # noqa: BLE001 — debug 형식이 바뀌면 건너뜀
        return (7, tr("사이클"), SKIP, tr("검사할 수 없습니다({p0})", p0=e), [])
    return (7, tr("사이클"), PASS if not cyc else FAIL,
            tr("없음") if not cyc else tr("순환 관계 {p0}개", p0=len(cyc)), cyc[:200])


# ── 동작 점검(원복 보장) ───────────────────────────────────────────────
def check_global_scale(arm, infl):
    P = arm.pose.bones
    src = next((n for n in _coll_bones(arm, COLL_CTRL) if "Global_Scale" in P[n].keys()), None)
    if src is None:
        return (8, tr("글로벌 스케일"), SKIP, tr("Global_Scale 속성이 없습니다"), [])
    if (f'pose.bones["{src}"]["Global_Scale"]', -1) in _driven_paths(arm) or GLOBAL_SCALE_BONE not in P:
        # 글로벌 스케일을 끄고 빌드하면 Global_Scale은 1로 고정(범위 1~1)이고 구동하는 본이 없다
        return (8, tr("글로벌 스케일"), SKIP, tr("글로벌 스케일 꺼짐(Global_Scale 잠김)"), [])
    orig = float(P[src]["Global_Scale"])
    piv = (P[GLOBAL_SCALE_BONE].head if GLOBAL_SCALE_BONE in P else P[src].head).copy()
    before = {n: P[n].matrix.copy() for n in infl}
    bad, wp, ws = [], 0.0, 0.0
    try:
        for f in (2.0, 0.1):
            P[src]["Global_Scale"] = orig * f
            _update(arm)
            for n, m0 in before.items():
                m1 = P[n].matrix
                exp = piv + (m0.translation - piv) * f
                dp = (m1.translation - exp).length * CM
                s0, s1 = _scale(m0.to_3x3()), _scale(m1.to_3x3())
                ds = max(abs(s1[k] - s0[k] * f) for k in range(3))
                wp, ws = max(wp, dp), max(ws, ds)
                if dp > POS_TOL * max(f, 1.0) * 2 or ds > SCL_TOL * max(f, 1.0) * 2:
                    bad.append(tr("×{p0:g} {p1} — 위치 {p2:.4f} / 스케일 {p3:.4f}", p0=f, p1=n, p2=dp, p3=ds))
    finally:
        P[src]["Global_Scale"] = orig
        _update(arm)
    return (8, tr("글로벌 스케일"), PASS if not bad else FAIL,
            tr("{p0} 1 → 2 → 0.1 → 1 — 최대 위치 {p1:.4f} / 스케일 {p2:.4f} (원복 완료)",
               p0=f"{src}.Global_Scale", p1=wp, p2=ws), bad)


def check_ikfk(arm, infl):
    P = arm.pose.bones
    drv = _driven_paths(arm)
    plugs = []
    for n in _coll_bones(arm, COLL_CTRL):
        for k in P[n].keys():
            if k.endswith("IKFK") and not k.startswith("_") and (f'pose.bones["{n}"]["{k}"]', -1) not in drv:
                plugs.append((n, k))
    if not plugs:
        return (9, tr("IKFK 전환"), SKIP, tr("IKFK 속성이 없습니다"), [])
    orig = {p: P[p[0]][p[1]] for p in plugs}
    bad, wp, wr = [], 0.0, 0.0
    try:
        for (n, k) in plugs:
            P[n][k] = type(orig[(n, k)])(0)
        _update(arm)
        m0 = {j: P[j].matrix.copy() for j in infl}
        for (n, k) in plugs:
            P[n][k] = type(orig[(n, k)])(1)
        _update(arm)
        for j in infl:
            m1 = P[j].matrix
            dp = (m0[j].translation - m1.translation).length * CM
            dr = _rot_err(m0[j].to_3x3(), m1.to_3x3())
            wp, wr = max(wp, dp), max(wr, dr)
            if dp > POS_TOL or dr > ANG_TOL:
                bad.append(tr("{p0} — FK↔IK 위치 {p1:.4f} / 회전 {p2:.3f}도", p0=j, p1=dp, p2=dr))
    finally:
        for (n, k), v in orig.items():
            P[n][k] = v
        _update(arm)
    return (9, tr("IKFK 전환"), PASS if not bad else WARN,
            tr("IKFK {p0}개 — 최대 위치 {p1:.4f} / 회전 {p2:.3f}도 (원복 완료)", p0=len(plugs), p1=wp, p2=wr), bad)


# ── 실행 ───────────────────────────────────────────────────────────────
def run(scene, active: bool = True, log=None):
    """점검 1~9. 모든 컨트롤 값을 시작 전 기록해 끝·오류에 전부 되돌린다. 단위: 위치 cm."""
    L = log or (lambda m: None)
    st = scene.riso
    arm = st.armature
    if arm is None or arm.type != 'ARMATURE':
        return [(0, tr("점검"), SKIP, tr("아마추어가 없습니다"), [])]
    from .build import engine as _eng
    arm = _eng.view(arm)                                   # 분리 구조: 스킨 뼈대 + 컨트롤 리그
    results = []
    infl = _infl(arm)
    snap = _snapshot(arm)
    prev_mode = arm.mode
    try:
        r5, dirty = check_ctrl_defaults(arm)
        for fn in (lambda: check_drive(arm, infl, st), lambda: check_bind_pose(arm, infl, dirty),
                   lambda: check_fingers(arm, st), lambda: check_chain(arm, st), lambda: r5,
                   lambda: check_skin_influences(arm), check_cycles):
            try:
                results.append(fn())
            except Exception as e:  # noqa: BLE001
                results.append((0, tr("점검"), FAIL, tr("점검 중 오류: {p0}", p0=e), []))
        if active and infl:
            for fn in (lambda: check_global_scale(arm, infl), lambda: check_ikfk(arm, infl)):
                try:
                    results.append(fn())
                except Exception as e:  # noqa: BLE001
                    results.append((0, tr("동작 점검"), FAIL, tr("점검 중 오류: {p0}", p0=e), []))
    finally:
        _restore(arm, snap)
    results.sort(key=lambda r: r[0])
    for no, title, stt, summary, detail in results:
        L(tr("리그 점검 {p0}. {p1}: {p2} — {p3}", p0=no, p1=title, p2=tr(stt), p3=summary))
        for d in detail[:40]:
            L(f"    {d}")
        if len(detail) > 40:
            L(tr("    … 외 {p0}개", p0=len(detail) - 40))
    return results


def counts(results):
    return {s: sum(1 for r in results if r[2] == s) for s in (PASS, WARN, FAIL, SKIP)}


# ── 동작 범위 시연(ROM, Maya판 _discover · _channel_tests · rom_demo) ─────────────
VISUAL_SECONDS = 10.0   # 시연 전체 시간(초) — Maya판과 같은 기본값(나중에 Plugin Setting에서)
_SKIP_ATTR_RE = re.compile(r"(?i)(ikfk|vis|follow|weight|scale|global|offset|stretch|soft)")
_FOOT_ATTR_RE = re.compile(r"(?i)(toe|ball|heel|bank|roll|tilt|tap|twist)")
_GROUP_RULES = (
    ("루트", re.compile(r"(?i)^(root|master)($|[_.\d])")),
    ("COG", re.compile(r"(?i)^cog($|[_.\d])")),
    ("몸통", re.compile(r"(?i)(pelvis|hip|spine|chest|neck|head)")),
    ("손", re.compile(r"(?i)(thumb|index|middle|ring|pinky|metacarpal|cup|palm)")),
    ("팔", re.compile(r"(?i)(clav|shoulder|arm|elbow|hand|wrist)")),
    ("다리", re.compile(r"(?i)(thigh|calf|knee|leg|foot|ankle|ball|toe|heel)")),
)
_IK_RE = re.compile(r"(?i)(_IK_CTRL$|_PV_|PV_.*_CTRL$)")
GROUP_ORDER = ("루트", "COG", "몸통", "팔", "손", "다리", "애드본")


def _skeleton_order(arm, infl):
    """웨이트 있는 뼈를 루트부터 계층 순서로(깊이 우선, 같은 단계는 이름순) — 원래 뼈만."""
    skel, _r = _real(arm)
    rig = set(_coll_bones(arm, COLL_CTRL)) | set(_coll_bones(arm, COLL_MCH))
    roots = sorted({b.name for b in skel.data.bones if b.parent is None and b.name not in rig})
    order = []

    def walk(b):
        order.append(b.name)
        for c in sorted(b.children, key=lambda x: x.name):
            if c.name not in rig:
                walk(c)
    for r in roots:
        walk(skel.data.bones[r])
    return order


def _discover(arm, infl):
    """[(뼈 또는 None, 컨트롤)] — 뼈 이름이 들어간 컨트롤을 그 뼈에(가장 긴 일치), 루트·COG 먼저."""
    bones = _skeleton_order(arm, infl)
    names = sorted(set(bones), key=len, reverse=True)
    by_bone, orphan = {}, []
    for c in _coll_bones(arm, COLL_CTRL):
        cs = c.lower()
        cs2 = re.sub(r"(?i)_(pv|ik|fk)(?=_)", "", cs)
        hit = next((n for n in names if n.lower() in cs or n.lower() in cs2), None)
        (by_bone.setdefault(hit, []) if hit else orphan).append(c)
    out = [(None, c) for c in sorted(orphan)]
    seen = set()
    for n in bones:
        if n in by_bone and n not in seen:
            seen.add(n)
            out += [(n, c) for c in sorted(by_bone[n])]

    def prio(item):
        if re.search(r"(?i)^(root|master)", item[1]):
            return 0
        if re.search(r"(?i)^cog", item[1]):
            return 1
        return 2
    return sorted(out, key=prio)


def _channel_tests(arm, ctrl, move_d, drv):
    """[(종류, 경로, 인덱스, 정점)] — 'rot'(라디안 증분)·'trans'(증분)·'attr'(절댓값)."""
    pb = arm.pose.bones[ctrl]
    tests = []
    if ctrl.endswith("_Set_CTRL"):
        return tests
    full = 360.0 if (re.search(r"(?i)(root|master|cog)", ctrl) and not re.search(r"(?i)(spine|pelvis)", ctrl)) else 90.0
    if pb.rotation_mode not in ('QUATERNION', 'AXIS_ANGLE'):
        for i in range(3):
            if not pb.lock_rotation[i] and (f'pose.bones["{ctrl}"].rotation_euler', i) not in drv:
                tests.append(("rot", "rotation_euler", i, math.radians(full)))
    if _IK_RE.search(ctrl):
        for i in range(3):
            if not pb.lock_location[i] and (f'pose.bones["{ctrl}"].location', i) not in drv:
                tests.append(("trans", "location", i, move_d))
    keys = [k for k in pb.keys() if not k.startswith("_")]
    for at in keys:
        if _SKIP_ATTR_RE.search(at):
            continue
        if any(at != b_ and at.startswith(b_ + "_") for b_ in keys) and not any(o_.startswith(at + "_") for o_ in keys):
            continue                                     # 몫 속성(Spread_index 등)
        v = pb[at]
        if not isinstance(v, float) or (f'pose.bones["{ctrl}"]["{at}"]', -1) in drv:
            continue
        try:
            ui = pb.id_properties_ui(at).as_dict()
        except Exception:  # noqa: BLE001
            ui = {}
        lo, hi = ui.get("min"), ui.get("max")
        if lo is None or hi is None or abs(lo) > 1e30 or abs(hi) > 1e30:
            if not _FOOT_ATTR_RE.search(at):
                continue
            lo, hi = v - 30.0, v + 30.0
        lo, hi = max(lo, -90.0), min(hi, 90.0)
        if hi - lo < 1e-6:
            continue
        tests.append(("attr", at, -1, hi))
    return tests


def _group_of(st, bone, ctrl):
    extra = {j.name for c in st.components if c.comp_type == "extra" for j in c.joints}
    if bone in extra:
        return "애드본"
    name = bone or ctrl
    for g, rx in _GROUP_RULES:
        if rx.search(name):
            return g
    return "애드본" if bone else "루트"


def rom_phases(arm, st, infl):
    """시연 단계 [(제목, [(본, 종류, 경로, 인덱스, 시작값, 증분)], IKFK값)] — Maya판 rom_demo와 같은 묶음·순서."""
    drv = _driven_paths(arm)
    P = arm.pose.bones
    zs = [(arm.matrix_world @ arm.data.bones[j].head_local).z for j in infl] or [0.0, 1.8]
    move_d = (max(zs) - min(zs)) * 0.11
    groups = {g: [] for g in GROUP_ORDER}
    items = _discover(arm, infl)
    for bone, ctrl in items:
        groups[_group_of(st, bone, ctrl)].append(ctrl)
    phases = []
    for g in GROUP_ORDER:
        cs = groups[g]
        if not cs:
            continue
        tests = {c: _channel_tests(arm, c, move_d, drv) for c in cs}
        for i, ax in enumerate("XYZ"):
            pv = [(c, k, p, idx, getattr(P[c], p)[idx], pk) for c in cs for (k, p, idx, pk) in tests[c]
                  if k == "rot" and idx == i]
            if pv:
                phases.append((f"{tr(g)} R{ax.lower()}", pv, 0.0))
        tv = []
        for c in cs:
            for k, p, idx, pk in tests[c]:
                if k == "trans":
                    tv.append((c, k, p, idx, getattr(P[c], p)[idx], pk))
                elif k == "attr":
                    s0 = float(P[c][p])
                    tv.append((c, k, p, idx, s0, pk - s0))
        if tv:
            phases.append((tr("{p0} IK·속성", p0=tr(g)), tv, 1.0))
    return phases, len(items)


def ikfk_plugs(arm):
    drv = _driven_paths(arm)
    return [(n, k) for n in _coll_bones(arm, COLL_CTRL) for k in arm.pose.bones[n].keys()
            if k.endswith("IKFK") and not k.startswith("_") and (f'pose.bones["{n}"]["{k}"]', -1) not in drv]


def rom_apply(arm, phase, t, ikplugs):
    """단계 하나를 t(0 → 1 → 0의 삼각 값)만큼."""
    P = arm.pose.bones
    _title, pv, ikv = phase
    for n, k in ikplugs:
        P[n][k] = type(P[n][k])(ikv)
    for c, kind, path, idx, s0, d in pv:
        if kind == "attr":
            P[c][path] = s0 + d * t
        else:
            arr = getattr(P[c], path)
            arr[idx] = s0 + d * t
    _update(arm)
