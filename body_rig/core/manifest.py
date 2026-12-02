# -*- coding: utf-8 -*-
"""body_rig/core/manifest.py — RISO Picker가 읽는 빌드 내역(Maya판 core/manifest.py의 Blender판).

· ManifestData(이름 모으기 → riso_ 속성 문자열)는 Maya판 그대로 — 키 이름·값 형식이 한 글자도 다르지 않게.
· Maya판은 rig_GRP 노드의 문자열 속성, Blender판은 **컨트롤 리그 아마추어 오브젝트(*_RIG)의 사용자 속성**.
· 판별 표식 riso_rig = True(참/거짓). 스킨 뼈대의 riso_rig(→ 리그 오브젝트 참조, common/link.py)와 이름이 같아,
  피커는 "값이 참/거짓이고 _RIG 표식(riso_skeleton)이 있는 아마추어"만 RISO 리그로 본다.
"""

RIG_GROUP = "rig_GRP"
PREFIX = "riso_"
ATTR_MARK = "riso_rig"
ATTR_DEFORM_MARK = "riso_deform"
SEP = " "


class ManifestData(object):
    """부위·역할·컨트롤 이름을 모으고 번호로 바꾼다(순수)."""

    def __init__(self):
        self.globals = {}            # 역할 → 이름
        self.global_attrs = {}       # 역할 → {"ctrl": 이름, "attr": 속성}
        self.parts = []              # [{"id","kind","side","vis","switch","roles":{역할:[이름]}, ...}]
        self._part_by_id = {}
        self.addbone = []            # [{"group","set","chains":[...]}]
        self.master_set_attrs = []
        self.extra_other = []        # 규칙이 일부러 other로 보내는 이름(지원하지 않는 구조 등)

    # ── 모으기 ──
    def set_global(self, role, name):
        if name:
            self.globals[role] = name

    def set_global_attr(self, role, ctrl, attr):
        if ctrl and attr:
            self.global_attrs[role] = {"ctrl": ctrl, "attr": attr}

    def part(self, pid, kind, side="c"):
        p = self._part_by_id.get(pid)
        if p is None:
            p = {"id": pid, "kind": kind, "side": side.lower(), "roles": {}}
            self._part_by_id[pid] = p
            self.parts.append(p)
        return p

    @staticmethod
    def add_role(part, role, names):
        lst = part["roles"].setdefault(role, [])
        for n in names:
            if n and n not in lst:
                lst.append(n)

    @staticmethod
    def set_switch(part, ctrl, attr, fk=0, ik=1):
        part["switch"] = {"ctrl": ctrl, "attr": attr, "fk": fk, "ik": ik}

    @staticmethod
    def set_vis(part, attr):
        if attr:
            part["vis"] = attr

    @staticmethod
    def add_finger(part, finger, role, names):
        f = part.setdefault("fingers", {}).setdefault(finger, {})
        lst = f.setdefault(role, [])
        for n in names:
            if n and n not in lst:
                lst.append(n)

    def addbone_group(self, group, set_ctrl):
        for g in self.addbone:
            if g["group"] == group:
                return g
        g = {"group": group, "set": set_ctrl, "chains": []}
        self.addbone.append(g)
        return g

    # ── 속성으로 바꾸기 ──
    def to_attrs(self, scene_ctrls, exclude=()):
        """scene_ctrls: 장면의 컨트롤 짧은 이름들(순서 유지). exclude: Deform 쪽 컨트롤(other에서 뺌).
        → (attrs{속성 이름: 문자열}, used(역할에 쓰인 이름), missing, other)
        · 장면에 없는 이름은 버리고 missing에 남긴다.  · 어느 역할에도 안 잡힌 장면 컨트롤은 other."""
        present = set(scene_ctrls)
        used, missing, attrs = [], [], {}

        def keep(names):
            out = []
            for n in names:
                if not n:
                    continue
                if n not in present:
                    if n not in missing:
                        missing.append(n)
                    continue
                out.append(n)
                if n not in used:
                    used.append(n)
            return out

        def put(key, names):
            names = keep(names)
            if names:
                attrs[PREFIX + key] = SEP.join(names)
            return names

        for role, name in self.globals.items():
            put("global_" + role, [name])
        for role, v in self.global_attrs.items():
            if keep([v["ctrl"]]):
                attrs[PREFIX + "global_" + role] = "%s.%s" % (v["ctrl"], v["attr"])
        part_ids = []
        for p in self.parts:
            pid, wrote = p["id"], False
            for role, names in p["roles"].items():
                wrote |= bool(put("%s_%s" % (pid, role), names))
            fingers = []                       # 역할을 하나 이상 쓴 손가락 키(빌드가 모은 순서)
            for fname, frs in p.get("fingers", {}).items():
                f_wrote = False
                for role, names in frs.items():
                    f_wrote |= bool(put("%s_%s_%s" % (pid, fname, role), names))
                if f_wrote:
                    fingers.append(fname)
                wrote |= f_wrote
            if not wrote:
                continue
            part_ids.append(pid)
            # 손가락 키 목록 — 키에 밑줄이 있으면(extra_tip 등) 속성 이름만으로는 키·역할 경계가
            # 모호하므로, 피커는 이 목록의 키로 riso_{부위}_{키}_{역할}을 조립해 읽는다
            if fingers:
                attrs[PREFIX + pid + "_fingers"] = SEP.join(fingers)
            sw = p.get("switch")
            if sw and keep([sw["ctrl"]]):
                attrs[PREFIX + pid + "_switch"] = "%s.%s" % (sw["ctrl"], sw["attr"])
            if p.get("vis"):
                attrs[PREFIX + pid + "_vis"] = p["vis"]
        if part_ids:
            attrs[PREFIX + "parts"] = SEP.join(part_ids)
        groups = []
        for g in self.addbone:
            gk, chains = g["group"], []
            set_ok = bool(g.get("set")) and bool(keep([g["set"]]))
            for c in g["chains"]:
                wrote = False
                for role in ("fk", "ik"):
                    wrote |= bool(put("addbone_%s_%s_%s" % (gk, c["name"], role), c.get(role, [])))
                if not wrote:
                    continue
                chains.append(c["name"])
                if c.get("switch") and set_ok:
                    attrs[PREFIX + "addbone_%s_%s_switch" % (gk, c["name"])] = "%s.%s" % (g["set"], c["switch"])
            if chains:
                groups.append(gk)
                attrs[PREFIX + "addbone_%s_chains" % gk] = SEP.join(chains)
                if set_ok:
                    attrs[PREFIX + "addbone_%s_set" % gk] = g["set"]
        if groups:
            attrs[PREFIX + "addbone_groups"] = SEP.join(groups)
        if self.master_set_attrs:
            attrs[PREFIX + "master_set_attrs"] = SEP.join(self.master_set_attrs)
        excl = set(exclude)
        other = [n for n in scene_ctrls if n not in used and n not in excl]
        other += [n for n in self.extra_other if n in present and n not in used and n not in other and n not in excl]
        if other:
            attrs[PREFIX + "other"] = SEP.join(other)
        return attrs, used, missing, other

# ── Blender 동작 ──────────────────────────────────────────────────────
def _riso_keys(ob):
    return [k for k in ob.keys() if k.startswith(PREFIX)]


def delete_rig_attrs(ob):
    """오브젝트의 매니페스트 속성(riso_ 문자열·표식)을 지운다 — 링크용 riso_skeleton 등 다른 RISO 키는 둔다."""
    keep = {"riso_skeleton", "riso_connected", "riso_helper"}
    for k in _riso_keys(ob):
        if k not in keep:
            del ob[k]


def write_rig_attrs(ob, attrs, risoversion, skeleton_source, hierarchy):
    """컨트롤 리그 오브젝트에 판별 속성 + attrs를 새로 쓴다(있던 매니페스트는 지우고). → 쓴 속성 수."""
    delete_rig_attrs(ob)
    ob[ATTR_MARK] = True
    ob[PREFIX + "version"] = risoversion or ""
    ob[PREFIX + "skeleton_source"] = skeleton_source or ""
    ob[PREFIX + "hierarchy"] = hierarchy or ""
    for k in sorted(attrs):
        ob[k] = attrs[k]
    return len(attrs) + 4


def read_rig_attrs(ob):
    """{속성 이름: 문자열} — 피커 판별기(reader.parse)·시험용. 표식은 Maya처럼 참/거짓 그대로."""
    out = {}
    for k in _riso_keys(ob):
        v = ob[k]
        if k == ATTR_MARK:
            if isinstance(v, (bool, int)):
                out[k] = bool(v)
            continue
        if isinstance(v, str):
            out[k] = v
    return out


def is_manifest_rig(ob) -> bool:
    """매니페스트가 있는 RISO 컨트롤 리그인지 — 표식이 참/거짓 값(오브젝트 참조 아님)이고 _RIG 표식이 있음."""
    if ob is None or ob.type != 'ARMATURE' or "riso_skeleton" not in ob.keys():
        return False
    v = ob.get(ATTR_MARK)
    return isinstance(v, (bool, int)) and bool(v)


ATTR_DEFORM = "riso_deform"


def write_deform_attrs(ob, kind, mode, mesh, ctrls, risoversion):
    """Deform 도구의 오브젝트(Blender판: 라티스 오브젝트 — 컨트롤 리그의 자식)에 피커용 속성
    (Maya판 write_deform_attrs와 같은 키·값). 오브젝트를 지우면(라티스 초기화) 같이 사라진다."""
    for k in [k for k in ob.keys() if k.startswith(PREFIX)]:
        del ob[k]
    ob[ATTR_DEFORM] = True
    ob[PREFIX + "deform_kind"] = kind
    ob[PREFIX + "deform_mode"] = int(mode)
    ob[PREFIX + "deform_mesh"] = mesh or ""
    ob[PREFIX + "deform_ctrls"] = SEP.join(ctrls)
    ob[PREFIX + "version"] = risoversion or ""
