# -*- coding: utf-8 -*-
"""
ui/panels.py — 3D 뷰포트 N 사이드바 [RISO] 탭.

최상위는 탭 전환 방식. 이번 테스트 빌드에서는 Analyzer 탭만 동작하고,
나머지 탭은 자리만 잡아 둔다. 화면 문구는 모두 draw()에서 tr()로 넘긴다
(언어를 바꾸면 즉시 반영되게).
"""
import re

import bpy

from ...common.i18n import tr, retr



class RISO_UL_components(bpy.types.UIList):
    def draw_filter(self, context, layout):
        """검색·정렬 영역을 그리지 않는다(Maya판 목록에는 없음)."""
        pass

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        h = context.scene.riso.hierarchy
        disp = display_name_for_list(item, h)
        total = len(item.joints) + len(item.sub_joints)
        layout.label(text=tr("{p0} [{p1}] {p2}개{p3}", p0=disp, p1=display_tag(item, h),
                             p2=total, p3=""))


class RISO_UL_names(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        layout.label(text=item.name, icon='BONE_DATA')


# ── 컴포넌트 표시 이름 (Maya판 _get_display_name / _get_display_tag /
#    _get_display_name_for_list 이식). 분석 결과의 comp_type은 Root·COG·Pelvis가
#    모두 "root"라서, 표시 직전에 notes로 구분해 바꾼다. ──
_SIDE_STRIP_RE = re.compile(r"(?i)^(l|r|left|right)[_.]?|[_.]?(l|r|left|right)$")


def _strip_bone_suffix(name: str) -> str:
    return name[:-5] if name.lower().endswith("_bone") else name


def _is_special_root_case(h) -> bool:
    """"이름은 root인데 구조는 COG(또는 Pelvis)를 겸하는" 경우."""
    return ((h.root_cog_same_node or h.root_pelvis_same_node)
            and bool(h.global_scale_target) and not h.global_scale_target_is_root)


def display_name(c) -> str:
    t = c.comp_type
    if t == "root":
        return {"COG": "COG", "pelvis": "Pelvis"}.get(c.notes, "Root")
    if t == "prop":
        return f"Prop_{c.comp_name}"
    if t == "extra":
        return f"Addbone_{c.comp_name}"
    if t == "excluded":
        return tr("제외됨")
    if t == "end_bone":
        return "End_Bone"
    if t == "spine":
        return "Spine"
    if t == "head":
        return "Head/Neck"
    if t == "corrective":
        raw = c.comp_name
        while True:
            stripped = _SIDE_STRIP_RE.sub("", raw)
            if stripped == raw:
                break
            raw = stripped
        return f"{c.side}_CorrectiveJoint_{raw}"
    if t == "bend":
        return f"{c.side}_Bend"
    if t == "twist":
        return f"{c.side}_Twist"
    return f"{c.side}_{c.comp_name}"   # Maya판 comp.prefix


def _special_root_label(c, h):
    if (c.comp_type == "root" and _is_special_root_case(h)
            and c.notes in ("", "COG", "pelvis") and len(c.joints)):
        return _strip_bone_suffix(c.joints[0].name.split("|")[-1])
    return None


def display_name_for_list(c, h) -> str:
    return _special_root_label(c, h) or display_name(c)


def display_tag(c, h) -> str:
    special = _special_root_label(c, h)
    if special:
        return special
    disp = display_name(c)
    if disp == "Root":
        return "root"
    if disp == "COG":
        return "Center Of Gravity"
    if disp == "Pelvis":
        return "pelvis"
    t = c.comp_type
    if t == "prop":
        return "prop"
    if t == "extra":
        return "addbone"
    if t == "excluded":                         # 분석 때 언어로 저장된 설명 → 지금 언어로
        return retr(c.notes) if c.notes else "excluded"
    if t == "end_bone":
        return retr(c.notes) if c.notes else "end bone"
    if t == "limb" and c.comp_name == "clavicle":
        return "clavicle"
    return t


def _platform_label(key: str, game: str = "") -> str:
    from ..props import PLATFORMS
    if key == "GAME":                                   # 게임 에셋은 게임 이름으로(예: ③ Genshin 스켈레톤 일반화)
        from ..core.game_assets import GAMES
        return next((n for k, n, _m in GAMES if k == game), dict(PLATFORMS)[key])
    return dict(PLATFORMS).get(key, key)


# Maya판 Guide Build Locator 목록(라벨, 컨트롤로 변환되지 않는 발 피벗 전용인지)
GUIDE_LOCATORS = (
    ("foot_l Heel locator", True), ("foot_l Toe locator", True),
    ("foot_l BankOut locator", True), ("foot_l BankIn locator", True),
    ("foot_l IK PoleVector locator", False), ("hand_l IK PoleVector locator", False),
    ("Spine Set locator", False),            # 척추 5마디 이상일 때만 보임(Maya판 setVisible)
    ("foot_l Set locator", False), ("hand_l Set locator", False), ("Eye locator", False),
)


def _panel(layout, states, sid, default_closed):
    """열림 상태가 있으면 그 속성에 묶고(전체 펼치기·접기용), 없으면 기본 패널."""
    it = states.get(sid)
    if it is not None:
        return layout.panel_prop(it, "open")
    return layout.panel(f"RISO_{sid}", default_closed=default_closed)


from ...common.ui import wrap_lines as _wrap_lines  # noqa: E402,F401 — 공용(설명서·로그·Retarget도 씀)


def _box_panel(layout, states, sid, title=None):
    """Maya판 그룹 상자(QGroupBox) 머리 — 꺾쇠, (체크박스 등), 제목(왼쪽 정렬), 남은 폭. 제목과 남은 폭이 모두 접기
    버튼이라 머리 줄 어디를 눌러도 접히고 펴진다. 제목 앞에 체크박스·색 점이 들어가는 섹션은 title 없이 부르고
    _box_title로 제목을 붙인다. (머리 줄, 내용 레이아웃 또는 None)"""
    it = states.get(sid)
    box = layout.box()
    head = box.row(align=True)
    head.scale_y = 1.15                              # Maya판처럼 줄 높이에 여유
    if it is None:                                   # 열림 상태가 아직 없으면 — 누르면 만들고 펼침
        sub = head.row(align=True)
        sub.alignment = 'LEFT'
        sub.operator("riso.open_section", text=title or "", icon='RIGHTARROW', emboss=False).section = sid
        return head, None
    arrow = head.row(align=True)                     # 꺾쇠 칸은 폭 고정(왼쪽 정렬) — 남는 폭 분배에서 빠지게.
    arrow.alignment = 'LEFT'                          # 상자 하나를 펼쳐 패널 폭 계산이 바뀌어도 제목이 밀리지 않음
    arrow.prop(it, "open", text="", emboss=False,               # Blender 패널과 같은 꺾쇠
               icon='DOWNARROW_HLT' if it.open else 'RIGHTARROW')
    if title is not None:
        _box_title(head, states, sid, title)
    return head, (box.column() if it.open else None)


def _box_title(head, states, sid, text, icon_value=0):
    """섹션 제목(왼쪽 정렬) + 오른쪽 남은 폭 — 둘 다 접기·펴기 버튼. 색 점이 있으면 아이콘으로."""
    it = states.get(sid)
    sub = head.row(align=True)
    sub.alignment = 'LEFT'                           # 글자 폭만큼 — 토글 버튼이 글자를 가운데 두지 않게
    if it is None:
        sub.label(text=text, icon_value=icon_value)
        return
    if icon_value:
        sub.prop(it, "open", text=text, icon_value=icon_value, emboss=False)
    else:
        sub.prop(it, "open", text=text, toggle=True, emboss=False)
    head.prop(it, "open", text=" ", toggle=True, emboss=False)      # 남은 폭(보이지 않는 같은 버튼)


# Maya판 색깔 라벨 — 칸 이름을 붙이는 칸("FK 색깔 선택" 등). 나머지는 "색깔 선택"
def _color_label(lab):
    return {"FK": tr("FK 색깔 선택"), "IK": tr("IK 색깔 선택"), "Set": tr("Set 색깔 선택"),
            "Neck": tr("Neck 색깔 선택"), "Head": tr("Head 색깔 선택"), "Eye": tr("Eye 색깔 선택"),
            "Hand Set": tr("Hand Set 색깔 선택"), "Foot Set": tr("Foot Set 색깔 선택"),
            "PV": tr("PV 색깔 선택"), "Finger": tr("Finger 색깔 선택")}.get(lab, tr("색깔 선택"))


def _key_labels(k, it):
    """칸 → (셰이프 라벨, 색 라벨) — Maya판 CTRL Build 문구 그대로."""
    if k == "master_set":
        return tr("Master_Set_CTRL 셰이프"), tr("Master_Set_CTRL 색깔")
    if k == "addbone_set":
        return tr("Addbone_Set_CTRL 셰이프"), tr("Addbone_Set_CTRL 색깔")
    if k.startswith("addbone_group_"):
        gk = k[len("addbone_group_"):]
        return tr("{p0}_Set_CTRL 셰이프", p0=gk), tr("{p0}_Set_CTRL 색깔", p0=gk)
    if k.startswith(("twist_", "toe_", "clavicle_")):
        return tr("컨트롤 셰이프"), tr("색깔 선택")
    if k.startswith("root_"):
        return tr("{p0} 컨트롤 셰이프", p0=it.label), tr("색깔 선택")
    if k.startswith("finger_cup_"):
        return tr("Cup Bone CTRL 셰이프"), tr("Cup Bone CTRL 색깔")
    if k.startswith("finger_anim_"):
        return tr("Finger Anim CTRL 셰이프"), tr("Finger Anim CTRL 색깔")
    for pre, lab in (("finger_ik_", "Finger IK CTRL"), ("finger_pv_", "Finger PV CTRL")):
        if k.startswith(pre):
            return tr("{p0} 셰이프", p0=lab), tr("{p0} 색깔", p0=lab)
    lab = "Finger" if k.startswith("finger_") else it.label
    return tr("{p0} 컨트롤 셰이프", p0=lab), _color_label(lab)


def _draw_per_row(col, st, pk):
    """개별 지정 한 행 — 관절 이름 | 오브젝트 | 선택 (Maya판 라벨 + 커브 이름 + 선택)."""
    pit = st.ctrl_shapes.get(pk)
    if pit is None:
        return
    sp = col.split(factor=OPT_SPLIT)                 # 관절 이름 왼쪽 칸 + 오브젝트·선택은 오른쪽 칸(모드 버튼과 같은 시작선)
    sp.label(text=pit.label, translate=False)
    r = sp.row(align=True)
    r.prop(pit, "custom", text="")
    r.operator("riso.custom_pick", text=tr("선택")).key = pk


def _bulk_button(col, key, group=-1):
    r = col.row()
    r.alignment = 'RIGHT'
    op = r.operator("riso.custom_bulk", text=tr("선택 목록 일괄 불러오기"))
    op.key, op.group = key, group


def _draw_ctrl_keys(layout, st, keys, sec=None):
    """칸마다 Maya판 "○○ 컨트롤 셰이프" 아래 [사전 등록 | 사용자 지정] — 사전 등록이면 셰이프 버튼,
    사용자 지정이면 오브젝트 | 선택. 개별 지정 칸(Maya판 MultiShapeSelector)은 사용자 지정일 때
    '셰이프 개별 지정' 체크가 같은 줄에 보이고, 켜면 공용 오브젝트 칸 대신 관절별 행
    (체인 하나면 일괄 불러오기 하나, Finger는 손가락 그룹마다 구분선 + 일괄 불러오기)."""
    sec = sec or {}
    per, groups = sec.get("per", {}), sec.get("groups", {})
    per_on, per_show = sec.get("per_on", {}), sec.get("per_show", {})
    preset_only = sec.get("preset_only", set())
    col = layout.column(align=True)
    first = True
    for k in keys:
        it = st.ctrl_shapes.get(k)
        if it is None:
            continue
        if not first:
            col.label(text="")                     # 묶음 사이 빈 행(색깔 선택 아래 구분)
        first = False
        shape_lab, color_lab = _key_labels(k, it)
        head = col.split(factor=OPT_SPLIT)          # 옵션 줄처럼: 이름 왼쪽 + 모드 버튼·개별 지정 오른쪽 칸
        head.label(text=shape_lab)
        if k in preset_only:                       # Maya판 PresetOnlyShapeSelector(Eye) — 모드 버튼 없음
            head.label(text="")
            _preset_grid(col, it)
            _draw_palette(col, it, k, color_lab)
            continue
        can_per = bool(per.get(k)) and (k not in per_on or per_on[k](st))
        custom = it.mode == 'CUSTOM'
        if custom and can_per:
            row = head.split(factor=0.62)
            modes = row.row(align=True)
            row.prop(it, "per_joint", text=tr("셰이프 개별 지정"))
        else:
            modes = head.row(align=True)
        modes.prop_enum(it, "mode", 'PRESET', text=tr("사전 등록"))
        modes.prop_enum(it, "mode", 'CUSTOM', text=tr("사용자 지정"))
        if not custom:
            _preset_grid(col, it)
        elif can_per and it.per_joint:
            if k in groups:
                for gi, (_g, pks) in enumerate(groups[k]):
                    if gi:
                        col.separator(factor=0.8, type='LINE')
                    _bulk_button(col, k, gi)
                    for pk in pks:
                        _draw_per_row(col, st, pk)
            else:
                _bulk_button(col, k)
                for pk in per[k]:
                    if pk in per_show and not per_show[pk](st):
                        continue
                    _draw_per_row(col, st, pk)
        else:
            sp = col.split(factor=OPT_SPLIT)             # 공용 오브젝트 줄도 오른쪽 칸 안에
            sp.label(text="")
            row = sp.row(align=True)
            row.prop(it, "custom", text="")
            row.operator("riso.custom_pick", text=tr("선택")).key = k
        _draw_palette(col, it, k, color_lab)


def _preset_grid(col, it):
    """사전 등록 셰이프 버튼 — 모드 버튼([사전 등록 | 사용자 지정])과 같은 오른쪽 칸 폭 안에 3개씩."""
    sp = col.split(factor=OPT_SPLIT)
    sp.label(text="")
    grid = sp.grid_flow(row_major=True, columns=3, even_columns=True, align=True)
    grid.prop(it, "shape", expand=True)


def _draw_palette(col, it, key, label=None):
    """Maya판 ColorSelector '색깔 선택' — 이름 왼쪽 + 8칸 오른쪽 한 줄(가운데 기본, L 파랑 계열, R 빨강 계열)."""
    from .swatches import palette_for, icon, rgb
    side = "L" if key.endswith("_L") else "R" if key.endswith("_R") else "C"
    sp = col.split(factor=OPT_SPLIT)
    sp.label(text=label or tr("색깔 선택"))
    row = sp.row(align=True)
    cur = tuple(it.color)
    for hx in palette_for(side):
        c = rgb(hx)
        sel = max(abs(a - b) for a, b in zip(c, cur)) < 0.01
        op = row.operator("riso.set_color", text="", icon_value=icon(hx), depress=sel)
        op.key, op.hexcode = key, hx


def _draw_section(layout, st, states, sec, depth=0):
    from .ctrl_layout import color_icon
    if sec.get("mirror"):
        # Maya판 MirrorToggleSection: 체크 + 제목, 펼치면 안내 문구와 미러 축
        hd, bd = _box_panel(layout, states, "mirror")
        fix = hd.row(align=True)
        fix.alignment = 'LEFT'
        # 애드본 섹션과 같은 모양: 테두리 없는 체크 아이콘 + 제목(제목은 접기·펴기)
        fix.prop(st, "ctrl_mirror", text="", emboss=False,
                 icon='CHECKBOX_HLT' if st.ctrl_mirror else 'CHECKBOX_DEHLT')
        _box_title(hd, states, "mirror", tr("L → R 미러링"))
        if bd:
            note = bd.column(align=True)
            note.active = False
            text = tr("[L → R 미러링 기능 안내]\n"
                      "이 옵션을 켜면 오른쪽(R) 파츠의 설정이 왼쪽(L)을 자동으로 따라가며 "
                      "동기화됩니다.\n"
                      "단, 색상은 자동으로 복사되지 않으므로 직접 지정해야 합니다.\n\n"
                      "데이터 속성에 따라 다음과 같이 복사 방식이 다르게 적용됩니다.\n\n"
                      "셰이프 데이터 : 사전등록 및 사용자 지정 형태는 선택한 미러 축"
                      "(X, Y, Z)을 기준으로 대칭 반전되어 적용됩니다.\n\n"
                      "옵션 데이터 : Offset 개수, IK 컨트롤 정렬 등 드롭다운이나 숫자로 "
                      "지정하는 값은 반전 없이 왼쪽(L) 값과 동일하게 복사됩니다.")
            for line in _wrap_lines(text):
                note.label(text=line)
            row = bd.row(align=True)
            row.label(text=tr("미러 축"))
            row.prop(st, "mirror_axis", expand=True)
        return
    first = st.ctrl_shapes.get(sec["color"]) if sec["color"] else None
    hd, bd = _box_panel(layout, states, sec["id"])
    # 켜기·끄기 — 애드본만(선택적인 부위). 나머지 계층·팔다리 섹션은 항상 빌드
    comps = [c for c in (sec.get("comps") or []) if c.comp_type in ("extra", "prop")]   # 생성 켜기·끄기 칸
    on = True
    if comps:                                        # 켜기·끄기 칸도 폭 고정(꺾쇠 칸과 같은 이유)
        fix = hd.row(align=True)
        fix.alignment = 'LEFT'
    if comps:                                        # 개수와 상관없이 같은 모양(애드본 기준 아이콘 버튼)
        on = any(c.enabled for c in comps)           # 하나라도 켜져 있으면 켜짐 — 일부만 끈 묶음을 통째로 흐리지 않음
        op = fix.operator("riso.toggle_section", text="", emboss=False,
                          icon='CHECKBOX_HLT' if on else 'CHECKBOX_DEHLT')
        op.section, op.value = sec["id"], not on
    from .swatches import dot_icon
    # 트위스트에 스킨 웨이트가 없으면 빌드하지 않는다(Maya판과 같은 표시) — 줄을 흐리게 + 오른쪽 안내
    no_skin = bool(sec["id"].endswith(("_arm_twist", "_leg_twist")) and sec.get("comps")
                   and not any(c.has_weights for c in sec["comps"]))
    if no_skin:
        hd.active = False
    if first is not None:
        _box_title(hd, states, sec["id"], sec["title"], dot_icon(tuple(first.color), depth))
    else:
        _box_title(hd, states, sec["id"], sec["title"])
    if no_skin:
        nr = hd.row(align=True)
        nr.alignment = 'RIGHT'
        nr.alert = True
        nr.label(text=tr("스킨 페인트 없음 — 트위스트 없는 구조로 빌드"))
        if bd:
            bd.active = False
            bd.label(text=tr("이 트위스트 뼈에 스킨 웨이트가 없어 컨트롤을 만들지 않습니다."))
        return
    if not bd:
        return
    if comps or sec.get("flag"):
        bd.active = on
    if st.ctrl_mirror and sec["side"] == "R":
        r = bd.row()
        r.separator(factor=1.6)                          # 묶음 안 섹션과 같은 들여쓰기
        r.label(text=tr("◀ L 미러링 적용됨"))
        return
    if sec.get("iktype"):
        sp = bd.split(factor=OPT_SPLIT)                    # 이름 왼쪽 + 드롭다운(Lattice 분할과 같은 표시)
        sp.label(text=tr("전환 어트리뷰트 타입"))
        enum_dropdown(sp, st, sec["iktype"])
    if sec["id"].endswith("_armsec"):
        _draw_leg_numbers(bd, st, sec["side"], "arm")
        from .ctrl_layout import twist_split
        if not twist_split(st, weighted_only=True).get((sec["side"], "arm")):
            _draw_twist_ratios(bd, st, sec["side"], "arm")   # 트위스트 없는 구조 — 아래팔 롤 칸만
    if sec["id"].endswith("_legsec"):
        _draw_leg_numbers(bd, st, sec["side"])
        from .ctrl_layout import twist_split
        if not twist_split(st, weighted_only=True).get((sec["side"], "leg")):
            _draw_twist_ratios(bd, st, sec["side"])     # 트위스트 없는 구조 — 종아리 롤 칸만
    if sec["id"].endswith("_leg_twist"):
        _draw_twist_ratios(bd, st, sec["side"])
    if sec["id"].endswith("_arm_twist"):
        _draw_twist_ratios(bd, st, sec["side"], "arm")
    if sec.get("align"):
        sp = bd.split(factor=OPT_SPLIT)                    # 이름 왼쪽 + 드롭다운(전환 어트리뷰트 타입과 같은 표시)
        sp.label(text=tr("컨트롤 정렬"))
        enum_dropdown(sp, st, sec["align"])
    show = sec.get("opt_show", {})
    for prop, text in sec.get("opts", []):
        if prop in show and not show[prop](st):
            continue
        _opt_row(bd, text, st, prop)
    if sec.get("note"):                                    # 안내 문구 — Maya판처럼 옵션 줄 아래·셰이프 칸 위(회색, 사이드바 폭에 맞춰 줄바꿈)
        nc = bd.column(align=True)
        nc.active = False
        for line in _wrap_lines(sec["note"]):
            nc.label(text=line)
    keys_active = True
    if sec.get("addbone_root"):
        _draw_addbone_root(bd, st)
    if sec.get("addbone_group"):
        keys_active = _draw_addbone_group(bd, st, sec["addbone_group"])
    if sec.get("addbone_member"):
        _draw_addbone_member(bd, st, sec["addbone_member"])
    hide = sec.get("hide", {})
    keys = [k for k in sec["keys"] if not (k in hide and hide[k](st))]
    if keys:
        kcol = bd.column()
        kcol.active = keys_active
        _draw_ctrl_keys(kcol, st, keys, sec)
    # 묶음 안 섹션은 Maya판처럼 한 단계 들여서(왼쪽 여백), 상자 사이 간격
    indent = bd.row()
    indent.separator(factor=1.6)
    kids = indent.column(align=False)
    for child in sec["children"]:
        _draw_section(kids, st, states, child, depth + 1)


def _hier_rows(h):
    """Maya판과 같은 규칙으로, 실제로 존재하고 연동되는 행만 돌려준다.

    (Platform 행은 드롭다운이라 draw_analyzer에서 따로 그린다)
    · GlobalScale: 연결 대상이 있을 때만(글로벌 스케일을 끄면 숨김)
    · Root: 존재할 때만
    · COG: 존재하고, 바이패드가 아니고, Root가 COG를 겸하지 않을 때만
    · Pelvis: 존재하고, Root가 Pelvis를 겸하지 않을 때만
    """
    rows = []
    if h.global_scale_target:
        rows.append(("GlobalScale", h.global_scale_target))
    if h.root_exists and h.root:
        rows.append(("Root", h.root))
    show_cog = h.cog_exists and bool(h.cog)
    show_pelvis = h.pelvis_exists and bool(h.pelvis)
    if h.lineage_detected:
        if h.has_cog != "YES" or h.root_cog_same_node:
            show_cog = False
        if h.root_pelvis_same_node:
            show_pelvis = False
    if show_cog:
        rows.append(("COG", h.cog))
    if show_pelvis:
        rows.append(("Pelvis", h.pelvis))
    return rows


def _status_line(st) -> str:
    """Maya판 _refresh_count_label과 같은 상태 줄: '계보 상태   ·   감지 개수'."""
    h = st.hierarchy
    status = ""
    if h.checked and h.lineage_detected:
        if h.has_cog == "YES" and not h.root_cog_same_node:
            status = tr("자동 감지됨: 애니메이션용 — COG 있음")
        elif h.has_cog == "YES" and h.root_cog_same_node:
            status = tr("자동 감지됨: 애니메이션용 — COG 있음, 최상위 조인트가 COG 역할 겸함")
        else:
            status = tr("자동 감지됨: 바이패드 — COG 없음")
        if h.is_mixamo:
            status += tr(" · Mixamo 리그 감지됨")
    status = status or tr("계층 검사 전")
    if st.scan_done:
        count = tr("감지 : {p0}개", p0=len(st.components))
    else:
        count = tr("컴포넌트 분석 전")
    return f"{status}   ·   {count}"


# root 컴포넌트의 notes("", "COG", "pelvis")는 분석기·빌더가 비교하는 내부 값이라
# 그대로 보여 주지 않고 역할 이름으로 바꾼다(Maya판 _get_display_name과 같은 대응).
_ROOT_ROLE = {"": "Root", "COG": "COG", "pelvis": "Pelvis"}


def _note_text(comp) -> str:
    if comp.comp_type == "root":
        role = _ROOT_ROLE.get(comp.notes)
        return tr("역할: {p0}", p0=role) if role else ""
    return comp.notes   # 그 밖의 notes는 분석기가 tr()로 만든 설명 문구


def _yes(v: bool) -> str:
    return tr("있음") if v else tr("없음")


class BodyUI:
    """Body Rig 모듈 화면 — 공용 메인 패널(common/panel.py)이 모듈 탭에서 Body Rig를 고르면 그린다.
    하위 탭: 설명서 · Skeleton Builder · Skeleton Analyzer · Ctrl Builder · Plugin Setting."""

    def draw(self, context, layout):
        ui = context.window_manager.riso_ui
        layout.row().prop(ui, "tab", expand=True)
        layout.separator()
        tab = ui.tab
        if tab == "ANALYZER":
            self.draw_analyzer(context, layout)
        elif tab == "MANUAL":
            from ...common.ui import draw_manual
            from . import manual_content as mc
            from .skeleton_section import draw_supported_skeleton
            draw_manual(layout, mc.MANUAL, special={"skeleton": lambda box: draw_supported_skeleton(context, box)})
        elif tab == "BUILDER":
            self.draw_builder(context, layout)
        elif tab == "SETTING":
            self.draw_setting(context, layout)
        elif tab == "CTRL":
            self.draw_ctrl(context, layout)

    # ── Skeleton Builder(Maya판 _make_empty_tab) — 지금은 Rigging Utilities ──
    UTILS = (
        # (상태 id, 제목, 연산자, 설명, 버튼 글자, 옵션 없음 → 머리에 ▶ 바로 실행)
        ("util_rto", "Rotate To Orient Manager", "riso.util_rotate_to_orient",
         "선택한 본의 지금 포즈 회전을 레스트(본 방향)에 적용하고 회전은 0으로 초기화합니다.", "Rotate → Orient 적용", True),
        ("util_lra", "LRA Toggle Manager", "riso.util_lra_toggle",
         "선택한 아마추어의 본 축(Local Rotation Axis) 표시를 켜고 끕니다.", "LRA 표시 토글", True),
        ("util_dump", "Hierarchy Export Manager", "riso.util_hierarchy_dump",
         "선택한 최상위부터 전체 계층 구조를 텍스트 트리로 출력합니다(Text Editor의 RISO_Hierarchy.txt).", "계층 구조 출력", False),
        ("util_e2c", "Edge To Curve Manager", "riso.util_edge_to_curve",
         "선택한 메시나 모서리로, 메시와 같은 원점·회전의 커브를 만듭니다.", "커브 컨트롤 만들기", True),
    )

    def draw_builder(self, context, layout):
        st = context.scene.riso
        states = context.window_manager.riso_ui.panels
        # Skeleton Build
        layout.label(text="Skeleton Build", icon='ARMATURE_DATA', translate=False)
        hd, bd = _box_panel(layout, states, "skb_import", "Skeleton Importer")
        if bd:
            for line in _wrap_lines(tr("절차적으로 기본 스켈레톤(L)을 생성합니다. 1단계 후 원(GlobalScale_CTRL)의 크기를 "
                                       "캐릭터에 맞춘 다음 2단계를 눌러 주십시오.")):
                bd.label(text=line)
            bd.label(text="Center Settings", translate=False)
            row = bd.row(align=True)
            for p in ("skb_root", "skb_cog", "skb_eye"):
                row.prop(st, p, toggle=True)
            bd.label(text="Spine & Neck", translate=False)
            _opt_row(bd, "Spine Count", st, "skb_spine")
            _opt_row(bd, "Neck Count", st, "skb_neck")
            bd.label(text="Limbs", translate=False)
            _opt_row(bd, "Finger Segments", st, "skb_finger")
            _opt_row(bd, "Toe Segments", st, "skb_toe")
            row = bd.row(align=True)
            row.prop(st, "skb_ball", toggle=True)
            row.prop(st, "skb_toechains", toggle=True)
            bd.label(text="Naming", translate=False)
            _opt_row(bd, "Naming Rule", st, "skb_case")
            col = bd.column(align=True)
            col.operator("riso.skel_import", text=tr("① 기본 스켈레톤 생성"))
            col.operator("riso.skel_import_finalize", text=tr("② 크기 적용 · L → R 미러"))
        self._draw_skb2(layout, st, states)
        self._draw_skb3(layout, st, states)
        layout.separator(factor=0.6)
        layout.label(text="Rigging Utilities", icon='TOOL_SETTINGS', translate=False)
        for sid, title, op, desc, btn, quick in self.UTILS:
            hd, bd = _box_panel(layout, states, sid, title)
            if quick:
                r = hd.row(align=True)
                r.alignment = 'RIGHT'
                r.operator(op, text="", icon='PLAY')             # Maya판 머리의 ▶ 바로 실행
            if not bd:
                continue
            col = bd.column(align=True)
            for line in _wrap_lines(tr(desc)):
                col.label(text=line)
            if sid == "util_dump":
                _opt_row(bd, tr("조인트만 표시"), st, "util_dump_bones_only")
                _opt_row(bd, tr("노드 타입 표시"), st, "util_dump_show_type")
            bd.operator(op, text=tr(btn))

    @staticmethod
    def _joint_head(col, all_create, all_parent, op_id, **op_args):
        """관절 줄과 같은 칸 구성(체크 · 이름 · 가이드 · 체크 · 부모)의 머리 줄 — 전체 체크가 각 칸 바로 위에."""
        rr = col.row(align=True)
        o = rr.operator(op_id, text="", icon='CHECKBOX_HLT' if all_create else 'CHECKBOX_DEHLT', emboss=False)
        for k, v in op_args.items():
            setattr(o, k, v)
        o.kind, o.value = "create", not all_create
        rr.label(text="Name", translate=False)
        rr.label(text="Guide", translate=False)
        o = rr.operator(op_id, text="", icon='CHECKBOX_HLT' if all_parent else 'CHECKBOX_DEHLT', emboss=False)
        for k, v in op_args.items():
            setattr(o, k, v)
        o.kind, o.value = "parent", not all_parent
        rr.label(text="Parent", translate=False)

    @staticmethod
    def _draw_skb2(layout, st, states):
        """Maya판 Skeleton Builder — 설정 + Center·Arm·Leg 섹션(관절마다 만들기 · 이름 · 가이드 · 부모)."""
        hd, bd = _box_panel(layout, states, "skb_builder", "Skeleton Builder")
        if not bd:
            return
        for line in _wrap_lines(tr("가이드 오브젝트 위치를 기준으로 표준 부위(Center/Arm/Leg) 스켈레톤을 생성합니다.")):
            bd.label(text=line)
        bd.label(text="Center Toggles", translate=False)
        r = bd.row(align=True)
        for p in ("skb2_root", "skb2_cog", "skb2_eye"):
            r.prop(st, p, toggle=True)
        bd.label(text="Spine & Neck", translate=False)
        for p, lab in (("skb2_spine", "Spine Count"), ("skb2_neck", "Neck Count")):
            _opt_row(bd, lab, st, p)
        bd.label(text="Arm / Hand Segments", translate=False)
        for p, lab in (("skb2_ua", "UpperArm"), ("skb2_la", "LowerArm"), ("skb2_hd", "Hand"), ("skb2_finger", "Finger")):
            _opt_row(bd, lab, st, p)
        r = bd.split(factor=OPT_SPLIT)
        r.prop(st, "skb2_armtwist", toggle=True)
        sub = r.row()
        sub.active = st.skb2_armtwist
        sub.prop(st, "skb2_armtwist_n", text=tr("개수"))
        bd.label(text="Leg / Toe Segments", translate=False)
        for p, lab in (("skb2_th", "Thigh"), ("skb2_ca", "Calf"), ("skb2_ft", "Foot")):
            _opt_row(bd, lab, st, p)
        for flag, cnt, lab in (("skb2_ball", "skb2_ba", "Ball"), ("skb2_toechain", "skb2_toechain_segs", "Toe Chains"),
                               ("skb2_legtwist", "skb2_legtwist_n", "Leg Twist")):
            r = bd.split(factor=OPT_SPLIT)
            r.prop(st, flag, text=lab, toggle=True)
            sub = r.row()
            sub.active = getattr(st, flag)
            sub.prop(st, cnt, text=tr("개수"))
        _opt_row(bd, "Toe", st, "skb2_to")
        bd.label(text="Naming", translate=False)
        _opt_row(bd, "Arm Naming", st, "skb2_arm_naming")
        _opt_row(bd, "Leg Naming", st, "skb2_leg_naming")
        _opt_row(bd, "Naming Rule", st, "skb2_case")
        if not len(st.skb2_rows):
            bd.operator("riso.skb2_refresh", text=tr("관절 목록 만들기"), icon='FILE_REFRESH')
            return
        rows = {}
        for rw in st.skb2_rows:
            rows.setdefault(rw.section, []).append(rw)
        cur = {n.name for n in st.skb2_names}
        for sec in ("center", "arm", "leg"):
            lst = [rw for rw in rows.get(sec, []) if rw.name in cur]
            if not lst:
                continue
            box = bd.box()
            h = box.row(align=True)
            h.label(text=f"--- {sec.capitalize()} ---", translate=False)
            h.operator("riso.skb2_fill", text="Select Guide").section = sec
            col = box.column(align=True)
            BodyUI._joint_head(col, all(rw.create for rw in lst), all(rw.parent_on for rw in lst),
                                     "riso.skb2_master", section=sec)
            for rw in lst:
                rr = col.row(align=True)
                rr.prop(rw, "create", text="")
                nm = rr.row(align=True)
                nm.active = rw.create
                nm.label(text=rw.name, translate=False)
                g = rr.row(align=True)
                g.active = rw.create
                g.prop(rw, "guide", text="")
                rr.prop(rw, "parent_on", text="")
                pp = rr.row(align=True)
                pp.active = rw.parent_on
                pp.prop_search(rw, "parent_name", st, "skb2_names", text="")
        bd.operator("riso.skb2_build", text="BUILD SKELETON FROM GUIDES", icon='ARMATURE_DATA')

    @staticmethod
    def _draw_skb3(layout, st, states):
        """Maya판 Bone Builder — 체인 추가(이름·개수) · 체인마다 Select · + · − · 지우기 · 관절 줄 · BUILD."""
        hd, bd = _box_panel(layout, states, "skb_bones", "Bone Builder")
        if not bd:
            return
        for line in _wrap_lines(tr("이름과 개수만 정하면 늘어나는 임의 체인(치마·꼬리·머리카락 등)을 가이드 위치에 만듭니다.")):
            bd.label(text=line)
        _opt_row(bd, tr("Analyzer 아마추어에 추가"), st, "skb3_into_armature")
        r = bd.row(align=True)
        r.prop(st, "skb3_new_name", text="")
        r.prop(st, "skb3_new_count", text="")
        r.operator("riso.skb3_add", text="Add Chain", icon='ADD')
        r.operator("riso.skb3_chain", text="Clear All", icon='TRASH').action = "clear_all"
        from ..core import skeleton_builder as sb
        rows = {}
        for rw in st.skb3_rows:
            rows.setdefault(rw.section, []).append(rw)
        for ch in st.skb3_chains:
            box = bd.box()
            h = box.row(align=True)
            h.prop(ch, "expanded", text="", emboss=False, icon='DOWNARROW_HLT' if ch.expanded else 'RIGHTARROW')
            lst = rows.get(str(ch.uid), [])
            h.label(text=f"{sb.chain_unique(st, ch)}  ({ch.count})", translate=False)
            h.operator("riso.skb3_fill", text="Select").uid = ch.uid
            for act, ic in (("plus", 'ADD'), ("minus", 'REMOVE'), ("remove", 'X')):
                o = h.operator("riso.skb3_chain", text="", icon=ic)
                o.uid, o.action = ch.uid, act
            if not ch.expanded:
                continue
            col = box.column(align=True)
            BodyUI._joint_head(col, bool(lst) and all(x.create for x in lst),
                                     bool(lst) and all(x.parent_on for x in lst), "riso.skb3_master", uid=ch.uid)
            for rw in sorted(lst, key=lambda x: int(x.key.split("_")[1])):
                rr = col.row(align=True)
                rr.prop(rw, "create", text="")
                nm = rr.row(align=True)
                nm.active = rw.create
                nm.label(text=rw.name, translate=False)
                g = rr.row(align=True)
                g.active = rw.create
                g.prop(rw, "guide", text="")
                rr.prop(rw, "parent_on", text="")
                pp = rr.row(align=True)
                pp.active = rw.parent_on
                pp.prop_search(rw, "parent_name", st, "skb3_names", text="")
        if len(st.skb3_chains):
            bd.operator("riso.skb3_build", text="BUILD BONES FROM GUIDES", icon='BONE_DATA')

    # ── Analyzer ──
    def draw_analyzer(self, context, layout):
        st = context.scene.riso
        arm = st.armature

        col = layout.column(align=True)
        col.prop(st, "armature", text="")
        row = col.row(align=True)
        if arm is not None:
            row.prop_search(st, "root_bone", arm.data, "bones", text="")
        else:
            row.enabled = False
            row.prop(st, "root_bone", text="")


        steps = layout.column(align=True)                 # ①② 줄과 ③ 버튼을 붙여서(사이 여백 없음)
        row = steps.row(align=True)
        row.scale_y = 1.3
        row.operator("riso.check_hierarchy", text=tr("① 계층 검사"))
        row.operator("riso.analyze", text=tr("② 컴포넌트 분석"))

        h = st.hierarchy
        # ③ — 항상 보이게(①②와 같은 높이). 켜짐: ① 뒤 ②, ② 뒤 ③(실행 조건이 정함)
        r = steps.row()
        r.scale_y = 1.3
        r.operator("riso.mixamo_generalize",
                   text=tr("③ {p0} 스켈레톤 일반화", p0=_platform_label(st.platform, st.game_asset)))

        rows = _hier_rows(h) if h.checked else []
        info = layout                                     # 묶음 상자 없이(간결하게) — 구역 사이는 구분선
        if h.checked:
            # 계층 구조 — 줄마다 테두리 칸(로케이터 목록 스타일)
            col = info.column(align=True)
            # Platform 행 — Maya판처럼 드롭다운 + 일반화 상태. 일반화가 끝나면 소스 고정
            done = h.mixamo_orient_done      # 고른 플랫폼 기준(_run_check에서 계산)
            row = col.box().split(factor=0.3)
            row.label(text="Platform:")
            sub = row.row(align=True)
            pick = sub.row(align=True)
            pick.enabled = not done
            pick.prop(st, "platform", text="")
            sub.label(text=tr("일반화 완료") if done else tr("일반화 필요"))
            if st.platform == "GAME":
                # 게임 에셋 — Platform 바로 아래에 게임 선택 칸(게임마다 이름 규칙이 달라서)
                row = col.box().split(factor=0.3)
                row.label(text="Game:")
                gp = row.row(align=True)
                gp.enabled = not done
                gp.prop(st, "game_asset", text="")
            for key, val in rows:
                row = col.box().split(factor=0.3)
                row.label(text=f"{key}:")
                row.label(text=val)

        if not len(st.components):
            info.label(text=_status_line(st))           # 목록이 없을 땐 상태 줄만

        if len(st.components):
            # 컴포넌트 목록 — 칸을 누르면 선택. Blender는 창을 넓힐 수 없어 상태 줄을 머리에 합치고,
            # 계층 구조 / 목록 / 선택한 컴포넌트의 조인트 체인을 한 상자 안에서 구분선으로 나눈다
            box = info
            if h.checked:
                box.separator(factor=0.6, type='LINE')
            hr = box.row()
            hr.scale_y = 1.15                              # 다른 상자 머리와 같은 높이 — 글자가 세로 가운데
            hr.label(text=f"{tr('컴포넌트')} : {_status_line(st)}")
            # Maya판 QListWidget처럼 선택한 줄 전체가 파랗게(목록 위젯), 전부 보이게
            # rows는 Blender 목록의 '기본이자 최소' 줄 수 — 작게 두고 아래 손잡이로 늘린다
            box.template_list("RISO_UL_components", "", st, "components", st, "components_index",
                              rows=min(len(st.components), 8))
            if 0 <= st.components_index < len(st.components):
                comp = st.components[st.components_index]
                box.separator(factor=0.6, type='LINE')     # 같은 상자 안 — 목록 / 조인트 체인 구분
                head = box.row()
                head.scale_y = 1.15                        # 다른 상자 머리와 같은 높이 — 글자가 세로 가운데
                # Maya판 _on_row_changed: "{컴포넌트}  조인트 체인  (N개)" — Blender는 글자 색을 못 넣어 이름 색은 생략
                import re as _re
                title = tr("<span style=\"color:{p0};\">{p1}</span>  조인트 체인  ({p2}개)",
                           p0="", p1=display_name_for_list(comp, h), p2=len(comp.joints))
                head.label(text=_re.sub(r"<[^>]+>", "", title))
                head.operator("riso.select_component", text="", icon='RESTRICT_SELECT_OFF')
                col = box.column(align=True)
                for j in comp.joints:
                    col.box().label(text=j.name)
                if len(comp.sub_joints):
                    sep = col.box()
                    sep.active = False                 # Maya판 회색 구분줄
                    sep.label(text=tr("── 보조 본 ({p0}개) ──", p0=len(comp.sub_joints)))
                    for j in comp.sub_joints:
                        col.box().label(text=j.name)


    # ── Ctrl Builder ──
    def draw_ctrl(self, context, layout):
        """Maya판 Ctrl Builder 탭 구성: Guide Build · CTRL Build · Deform Build · 빌드/초기화."""
        from ..core import normalizer as nz
        from .ctrl_layout import build_sections
        st = context.scene.riso
        arm, h = st.armature, st.hierarchy
        states = context.window_manager.riso_ui.panels
        # 분석 전 안내(Maya판 _get_analysis_status_message와 같은 문구)
        if not h.checked:
            layout.label(text=tr("Skeleton Analyzer 탭에서 Root 조인트를 지정하고 "
                                 "'계층 검사'를 먼저 실행해 주십시오."), icon='INFO')
            return
        if not st.scan_done:
            layout.label(text=tr("계층 검사는 완료됐습니다. Skeleton Analyzer 탭에서 "
                                 "'컴포넌트 분석'을 실행해 주십시오."), icon='INFO')
            return
        if arm is not None and not nz.orient_done_for(arm, st.platform.lower()):
            layout.label(text=tr("③ 스켈레톤 일반화를 먼저 실행해 주십시오."), icon='ERROR')

        # Guide Build
        layout.separator(factor=0.3)                       # 탭과 첫 상자 사이
        hd, bd = _box_panel(layout, states, "guide_build", "Guide Build")     # 빌드 단계마다 그룹 상자(한 겹)
        if bd:
            box = bd.box().column(align=True)
            for line in tr("Guide Build를 실행하면 아래 locator가 연결된 뼈 위치에 생성됩니다.<br>"
                           "위치를 옮기면 CTRL Build 시 그 위치를 기준으로 해당 컨트롤이 만들어집니다.<br>"
                           "heel / toe / bank locator는 컨트롤로 변환되지 않는 발 동작 전용 보조 가이드입니다."
                           ).split("<br>"):
                box.label(text=line)
            bd.label(text=tr("Locator 목록"))
            col = bd.column(align=True)
            spine = next((c for c in st.components if c.comp_type == "spine"), None)
            show_spine_set = spine is not None and len(spine.joints) >= 5
            for name, pivot_only in GUIDE_LOCATORS:
                if name == "Spine Set locator" and not show_spine_set:
                    continue
                row = col.box().row()
                row.alignment = 'LEFT'                    # 설명을 이름 바로 옆에(한 칸 띄고)
                row.label(text=name)
                if pivot_only:
                    sub = row.row()
                    sub.active = False
                    sub.label(text=tr("(컨트롤로 변환되지 않음)"))
            for op_id, label in (("riso.guide_build", tr("▶  Guide Locator 생성")),
                                 ("riso.guide_print", tr("▶  Guide Locator 위치 출력"))):
                r = bd.row()
                r.scale_y = 1.4                            # 전체 리그 빌드 버튼과 같은 높이
                r.operator(op_id, text=label)
            # 위치 출력 전용 로그(Maya판 버튼 아래 텍스트 박스) — RISO Log와 따로
            if len(st.guide_out):
                out = bd.box()
                out.label(text=tr("Guide Locator 위치 출력"), icon='TEXT')
                out.template_list("RISO_UL_log", "guide_out", st, "guide_out", st, "guide_out_index", rows=6)
                row = out.row(align=True)
                row.operator("riso.guide_out_copy", text=tr("복사"), icon='COPYDOWN')
                row.operator("riso.guide_out_clear", text="", icon='TRASH')

        # CTRL Build — 머리에 저장·불러오기, 전체 펼치기·접기(상자 사이는 기본 간격만)
        hd, bd = _box_panel(layout, states, "ctrl_build", "CTRL Build")     # 빌드 단계마다 그룹 상자(한 겹)
        tools = hd.row(align=True)
        tools.alignment = 'RIGHT'
        tools.operator("riso.save_ctrl", text="", icon='EXPORT')
        tools.operator("riso.load_ctrl", text="", icon='FILEBROWSER')
        tools.operator("riso.ctrl_sections", text="", icon='DISCLOSURE_TRI_DOWN').open = True
        tools.operator("riso.ctrl_sections", text="", icon='DISCLOSURE_TRI_RIGHT').open = False
        if bd:
            secs = bd.column(align=False)              # Maya판처럼 섹션 상자 사이에 간격
            for sec in build_sections(st):
                _draw_section(secs, st, states, sec)
            self._draw_build_buttons(bd, st, arm)      # Maya판처럼 CTRL Build 상자 안 맨 아래(Deform Build와 무관)

        # Deform Build(상자 사이는 기본 간격만)
        hd, bd = _box_panel(layout, states, "deform_build", "Deform Build")     # 빌드 단계마다 그룹 상자(한 겹)
        if bd:
            # Deform Build 안의 요소마다 그룹 상자(Maya판 Deform Build ▸ Lattice Deform)
            from .swatches import dot_icon
            indent = bd.row()                              # 묶음 안 섹션(Leg·skirt)처럼 한 단계 들여서
            indent.separator(factor=1.6)
            dcol = indent.column(align=False)
            hl, bl = _box_panel(dcol, states, "lattice_deform")
            _box_title(hl, states, "lattice_deform", "Lattice Deform", dot_icon(tuple(st.lat_color), 1))
            if bl:
                # CTRL Build와 독립: 선택한 메시 + 머리 컨트롤 이름
                bl.label(text=tr("선택한 메쉬에 라티스 디포머(Squash&Stretch 포함)를 생성합니다."))
                for prop, label in (("lat_head_ctrl", tr("Head CTRL 이름")), ("lat_divisions", tr("Lattice 세로 분할")),
                                    ("lat_mode", tr("Lattice 제어 방식")), ("lat_ctrl_count", tr("컨트롤 개수"))):
                    _opt_row(bl, label, st, prop)
                # 컨트롤 색상 — CTRL Build와 같은 색깔 선택 견본(Maya판 ColorSelector palette="default")
                from types import SimpleNamespace
                _draw_palette(bl, SimpleNamespace(color=st.lat_color), "lattice")
                bl.operator("riso.lattice_build", text=tr("Lattice Deform 생성"), icon='MOD_LATTICE')
                from ..core import lattice_deform as _ld
                if _ld.has_records(st):
                    bl.operator("riso.lattice_reset", text=tr("↺  Lattice Deform 초기화 (되돌리기)"), icon='LOOP_BACK')


    @staticmethod
    def _draw_build_buttons(layout, st, arm):
        """전체 리그 빌드 · 리그 초기화 — CTRL Build 전용(Deform Build는 각자 생성·초기화 버튼이 있음)."""
        from ..core.build import guides as _g
        from ..ops.build_ops import _guide_comps
        from ..core.build import engine as _eng
        missing = _g.missing_guides(_guide_comps(st)) if st.scan_done else []
        blocked = bool(missing)                            # 가이드가 없으면 빌드 버튼은 계속 잠금
        if missing and arm is not None and _eng.has_build(arm):
            missing = []                                   # 빌드된 상태 — 빨간 경고 없이
        layout.separator(factor=0.5)
        if missing:
            warn = layout.column(align=True)
            warn.alert = True
            for line in _wrap_lines(tr("⚠ Guide를 설정해 주십시오. Guide Build를 먼저 실행해야 CTRL Build를 진행할 수 있습니다.")):
                warn.label(text=line)
        row = layout.row()
        row.scale_y = 1.4
        row.enabled = not blocked
        row.operator("riso.build_rig", text=tr("▶  전체 리그 빌드"))
        r = layout.row()
        r.scale_y = 1.4                                    # 전체 리그 빌드 버튼과 같은 높이
        r.operator("riso.reset_rig", text=tr("↺  리그 초기화 (되돌리기)"))

    # ── Setting ──
    def draw_setting(self, context, layout):
        """Maya판 Plugin Setting 순서: 언어 · 로그 출력 · 가이드 로케이터 · 글로벌 스케일 · 축 판정 방식 ·
        컨트롤 설정 · 컨트롤 채널 잠금 · 계층 네이밍 방식 · 리그 점검 (+ Blender판 전용: 개발자).
        아직 기능이 연결되지 않은 항목은 흐리게(누를 수 없음) — 값은 Maya판 기본값으로 저장된다."""
        st = context.scene.riso
        prefs = _prefs(context)

        def section(title, boxed=True):
            """제목 + 상자. 버튼만 있는 구역(boxed=False)은 상자 없이 — 간결하게. 구역 사이는 여백으로 띄운다."""
            layout.separator(factor=1.2)
            head = layout.column(align=True)        # 제목과 상자를 붙여서(제목-상자 사이 여백 좁게)
            head.label(text=title)
            return head.box() if boxed else head.column()

        from ...common.ui import draw_common_settings
        draw_common_settings(context, layout)          # 언어 · 로그 출력(공용 — Retarget Plugin Setting과 같은 값)
        box = section(tr("가이드 로케이터"))
        box.prop(st, "delete_guides", text=tr("가이드 로케이터 함께 지우기"))
        box = section(tr("스킨 본 이름"))
        box.prop(st, "strip_def_prefix", text=tr("스킨 본 접두사 지우기 (DEF- · Def_ …)"))
        # 리그 기준 — 글로벌 스케일 · 업벡터 · 굽힘 축(업벡터·굽힘 축은 애드온 환경설정에 기억)
        box = section(tr("리그 기준"))
        box.prop(st, "global_scale_on", text=tr("글로벌 스케일 사용"))
        if prefs is not None:
            row = box.split(factor=0.3)
            row.label(text=tr("업벡터"))
            row.row(align=True).prop(prefs, "up_axis", expand=True)
            row = box.split(factor=0.3)
            row.label(text=tr("굽힘 축"))
            row.row(align=True).prop(prefs, "bend_axis", expand=True)
        # 엔진 내보내기 — 한 상자 안에서 연한 소제목(FBX · 언리얼 컨트롤릭)으로 나눔
        box = section(tr("엔진 내보내기"))
        sub = box.column(align=True)                   # 소제목과 버튼을 붙여서(사이 여백 좁게)
        _sub_heading(sub, "FBX")
        sub.operator("riso.export_engine_fbx", text=tr("엔진용 FBX 내보내기"), icon='EXPORT')
        box.separator(factor=0.8, type='LINE')
        self._draw_unreal_export(context, box, prefs)
        # 축 판정 방식(Maya판 Primary·Secondary 판정)은 Blender판에서 쓰지 않음 — 뼈 방향은 Blender가 Y로 고정하고,
        # 굽힘 축은 위 '굽힘 축 (실험)'이 정한다(속성은 설정 파일 호환을 위해 남겨 둠)
        # 컨트롤 설정
        box = section(tr("컨트롤 설정"))
        for prop, text in (("thigh_ik_ctrl", "Thigh IK CTRL 생성"), ("calf_ik_ctrl", "Calf IK CTRL 생성"),
                           ("upperarm_ik_ctrl", "UpperArm IK CTRL 생성"), ("lowerarm_ik_ctrl", "LowerArm IK CTRL 생성")):
            box.prop(st, prop, text=tr(text))           # M5 G2a(다리) · H1(팔) 연결
        box.prop(st, "ik_length_offset", text=tr("IK Length Offset 활성화"))        # M5 G4 연결(다리)
        box.prop(st, "squash_enabled", text=tr("Squash 활성화"))
        r = box.row()
        r.separator(factor=2.0)
        r.active = st.squash_enabled                 # Maya판: Volume Offset은 Squash 하위(꺼지면 무시)
        r.prop(st, "ik_volume_offset", text=tr("IK Volume Offset 활성화"))
        box.prop(st, "lockknee_pv_scale", text=tr("LockKnee/Elbow PV Scale 활성화"))      # M5 G3 연결(다리)
        box.prop(st, "pv_curve_enabled", text=tr("PoleVector Visibility 활성화"))
        box.prop(st, "gizmo_local_after_build", text=tr("빌드 후 기즈모 Local 전환"))
        box.prop(st, "rig_in_front", text=tr("컨트롤 리그 앞에 표시(In Front)"))
        # 컨트롤 채널 잠금
        box = section(tr("컨트롤 채널 잠금"))
        box.prop(st, "ctrl_lock_enabled", text=tr("컨트롤 채널 자동 잠금"))
        col = box.column()
        col.active = st.ctrl_lock_enabled
        for prop, key, side in (("lowerarm_rot_axis_L", "LowerArm_FK({p0}) 회전 축 설정", "L"),
                                ("lowerarm_rot_axis_R", "LowerArm_FK({p0}) 회전 축 설정", "R"),
                                ("calf_rot_axis_L", "Calf_FK({p0}) 회전 축 설정", "L"),
                                ("calf_rot_axis_R", "Calf_FK({p0}) 회전 축 설정", "R")):
            row = col.split(factor=0.5)
            row.label(text=tr(key, p0=side))                  # 번역표 키는 자리표시 형태
            enum_dropdown(row, st, prop)
        col.separator(factor=0.5)
        sc = col.column(align=True)
        for prop, text in (("pelvis_scale_lock", "Pelvis 스케일 잠금"), ("spinefk_scale_lock", "SpineFK 스케일 잠금"),
                           ("neck_scale_lock", "Neck 스케일 잠금"), ("head_scale_lock", "Head 스케일 잠금"),
                           ("clav_scale_lock", "Clavicle 스케일 잠금"), ("finger_scale_lock", "Finger 스케일 잠금"),
                           ("forefoot_scale_lock", "ForeFoot 스케일 잠금")):
            sc.prop(st, prop, text=tr(text))
        # 계층 네이밍 방식 — Maya판: 구조 방식(root-COG / root-pelvis) 또는 Master-root
        box = section(tr("계층 네이밍 방식"), boxed=False)
        if st.scan_done:
            has_cog = any(c.comp_type == "root" and c.notes == "COG" for c in st.components)
            if has_cog:
                box.label(text=tr("계층 네이밍 방식(COG 구조)"))
            row = box.row(align=True)
            row.prop_enum(st, "hierarchy_naming", 'STRUCT', text="root-COG" if has_cog else "root-pelvis")
            row.prop_enum(st, "hierarchy_naming", 'MASTER', text="Master-root")
        else:
            box.label(text=tr("먼저 Skeleton Analyzer에서 컴포넌트 분석을 실행해 주십시오."))
        # 리그 점검(Maya판 Plugin Setting의 버튼) — 결과는 RISO Log
        box = section(tr("리그 점검"), boxed=False)
        box.operator("riso.rig_check", text=tr("리그 점검"), icon='CHECKMARK')
        # 리그 테스트 — 엔진 스케일 애니메이션 확인 · 드라이버 구성 공개
        box = section(tr("리그 테스트"), boxed=False)
        col = box.column(align=True)
        col.operator("riso.scale_test", text=tr("스케일 애니메이션 테스트"), icon='FULLSCREEN_ENTER')
        col.operator("riso.scale_test_clear", text=tr("스케일 애니메이션 테스트 지우기"), icon='X')
        box.operator("riso.list_drivers", text=tr("드라이버 목록 출력"), icon='DRIVER')
        info = box.row()
        info.active = False
        info.label(text=tr("데이터 버전: {p0}", p0=st.data_version))


    @staticmethod
    def _draw_unreal_export(context, box, prefs):
        """언리얼 컨트롤릭 내보내기(Maya판 Plugin Setting '언리얼 컨트롤릭'과 같은 항목) — 엔진 내보내기 상자의 둘째 소제목. 저장 위치는 버튼을 누르면 파일 창에서(엔진용 FBX와 같게)."""
        col = box.column(align=True)                   # 소제목과 버튼을 붙여서(사이 여백 좁게)
        _sub_heading(col, tr("언리얼 컨트롤릭"))
        col.operator("riso.export_unreal_control_rig", text=tr("언리얼 컨트롤릭 내보내기"), icon='FILE_SCRIPT')



def _sub_heading(layout, text):
    """상자 안 소제목 — 연한 회색 글씨(누를 수 없는 라벨)."""
    r = layout.row()
    r.active = False
    r.label(text=text)


def _ctrl_meta(arm):
    """컨트롤별 Set·enum 이름(arm.data["riso_ctrl_meta"]). 예전 빌드(뼈에 _RISO_* 저장)도 읽는다."""
    import json
    try:
        return json.loads(arm.data.get("riso_ctrl_meta", "{}"))
    except (TypeError, ValueError):
        return {}


def _bone_meta(arm, pb):
    import json
    m = _ctrl_meta(arm).get(pb.name)
    if m is None and ("_RISO_set" in pb or "_RISO_enums" in pb):        # 0.5.x 이전 빌드
        m = {"set": pb.get("_RISO_set"), "enums": json.loads(pb.get("_RISO_enums", "{}"))}
    return m or {}


# Maya enum 대응 속성 — 이름 메뉴(드롭다운)로 보여 줄 것들
# 새 enum 속성을 만들면 여기에 이름을 더한다(빌드 쪽 set_enum_labels와 짝)
ENUM_PROPS = ("Follow",
              "Arm_IK_visibility", "Arm_FK_visibility", "Leg_FK_visibility", "Leg_IK_visibility",
              "Spine_FK_visibility", "Spine_IK_visibility", "IK_Stretch_AND_Squash", "Softness_Dir")


def _enum_label(data, prop, ident):
    """열거형 항목 이름을 지금 언어로 — 등록 시점 번역(다시 시작해야 바뀜) 대신 원문(한국어)에서 그때그때 번역."""
    orig = (getattr(type(data), "_riso_ko", {}) or {}).get(prop, {}).get("items")
    if isinstance(orig, (list, tuple)):
        for e in orig:
            if isinstance(e, tuple) and e[0] == ident:
                return tr(e[1])
    try:
        return tr(data.bl_rna.properties[prop].enum_items[ident].name)
    except (KeyError, AttributeError):
        return ident


def _enum_items(data, prop):
    return [it.identifier for it in data.bl_rna.properties[prop].enum_items]


def enum_dropdown(layout, data, prop):
    """드롭다운 — 닫힌 칸과 펼친 목록 모두 지금 언어로(RISO_MT_enum_prop)."""
    layout.context_pointer_set("riso_enum_data", data)
    layout.context_string_set("riso_enum_prop", prop)
    layout.menu("RISO_MT_enum_prop", text=_enum_label(data, prop, getattr(data, prop)))


def enum_expand(layout, data, prop):
    """펼친 선택 버튼 — 항목 이름을 지금 언어로."""
    for ident in _enum_items(data, prop):
        layout.prop_enum(data, prop, ident, text=_enum_label(data, prop, ident))


class RISO_MT_enum_prop(bpy.types.Menu):
    bl_idname = "RISO_MT_enum_prop"
    bl_label = "Option"

    def draw(self, context):
        data = getattr(context, "riso_enum_data", None)
        prop = getattr(context, "riso_enum_prop", None)
        if data is None or not prop:
            return
        col = self.layout.column()
        for ident in _enum_items(data, prop):
            col.prop_enum(data, prop, ident, text=_enum_label(data, prop, ident))


OPT_SPLIT = 0.4      # 옵션 줄 이름 칸 폭 — 애드본 카드(Set_CTRL 생성 · 세부 그룹)와 같은 규칙으로 통일


def _opt_row(layout, label, data, prop):
    """이름(왼쪽 40%, 콜론 없음) + 오른쪽 칸 하나. 켜고 끄기는 오른쪽 칸 전체가 체크 버튼(애드본 줄과 같음)."""
    sp = layout.split(factor=OPT_SPLIT)
    sp.label(text=label.rstrip(":").rstrip())
    v = getattr(data, prop)
    if isinstance(v, bool):
        sp.prop(data, prop, text="", toggle=True, icon='CHECKBOX_HLT' if v else 'CHECKBOX_DEHLT')
    elif data.bl_rna.properties[prop].type == 'ENUM' and not data.bl_rna.properties[prop].is_enum_flag:
        enum_dropdown(sp, data, prop)
    else:
        sp.prop(data, prop, text="")
    return sp


def _draw_leg_numbers(bd, st, side, limb="leg"):
    """Maya판 Leg·Arm 섹션 숫자 칸 — IK Softness 최댓값은 항상, 나머지는 Plugin Setting 토글이 켜질 때만."""
    def row(label):
        sp = bd.split(factor=OPT_SPLIT)                 # 이름 40% + 오른쪽은 이름표가 든 숫자 칸(칸 시작이 줄마다 같게)
        sp.label(text=label)
        return sp.row(align=True)
    r = row("IK Softness")
    r.prop(st, f"{limb}_ik_softness_max_{side}", text=tr("최댓값"))
    pairs = []
    if st.ik_length_offset:
        pairs += [("Length offset Upper", "lo_upper"), ("Length offset Lower", "lo_lower")]
    if st.ik_volume_offset and st.squash_enabled:
        pairs += [("Volume Offset Upper", "vo_upper"), ("Volume Offset Lower", "vo_lower")]
    for label, key in pairs:
        r = row(label)
        r.prop(st, f"{limb}_{key}_min_{side}", text=tr("최솟값"))
        r.prop(st, f"{limb}_{key}_max_{side}", text=tr("최댓값"))
    if st.lockknee_pv_scale:                          # Maya판: 팔도 같은 전역 토글
        lk = "lockknee" if limb == "leg" else "lockelbow"
        r = row("LockKnee PV Scale" if limb == "leg" else "LockElbow PV Scale")
        r.prop(st, f"{limb}_{lk}_scaleblend_factor_{side}", text=tr("배율"))


def _draw_twist_ratios(bd, st, side, limb="leg"):
    """Maya판 Leg·Arm Twist 섹션 롤 비율 칸(끝 롤을 Auto_Rotate가 켜졌을 때 나눠 받는 비율)."""
    from .ctrl_layout import leg_twist_rows
    for key, label, _dflt, active in leg_twist_rows(st, side, limb):
        it = st.twist_ratios.get(key)
        sp = bd.split(factor=OPT_SPLIT)
        sp.label(text=label, translate=False)
        sub = sp.row()
        sub.active = active
        if it is None:
            sub.label(text=tr("② 분석을 다시 실행해 주십시오"))
        else:
            sub.prop(it, "value", text="")


def _make_enum_menu(prop):
    def draw(self, context):
        pb = getattr(context, "riso_pose_bone", None)
        if pb is None:
            return
        labels = _bone_meta(pb.id_data, pb).get("enums", {}).get(prop, [])
        cur = int(pb.get(prop, 0))
        for i, lab in enumerate(labels):
            op = self.layout.operator("riso.set_enum", text=lab, translate=False,
                                      icon='CHECKMARK' if i == cur else 'BLANK1')
            op.bone, op.prop, op.value = pb.name, prop, i
    return type(f"RISO_MT_enum_{prop}", (bpy.types.Menu,),
                {"bl_idname": f"RISO_MT_enum_{prop}", "bl_label": prop, "draw": draw})


class RISO_MT_enum_any(bpy.types.Menu):
    # 라벨(빌드 메타)이 있는 정수 속성의 이름 메뉴 — 속성 이름은 context_string_set으로 받는다
    # (세부 키가 앞에 붙는 애드본 속성 skirt_FK_visibility 등도).
    bl_description = ""          # 툴팁 없음(개발 메모가 툴팁으로 새지 않게)
    bl_idname = "RISO_MT_enum_any"
    bl_label = "Option"

    def draw(self, context):
        pb = getattr(context, "riso_pose_bone", None)
        prop = getattr(context, "riso_enum_prop", None)
        if pb is None or not prop:
            return
        labels = _bone_meta(pb.id_data, pb).get("enums", {}).get(prop, [])
        cur = int(pb.get(prop, 0))
        for i, lab in enumerate(labels):
            op = self.layout.operator("riso.set_enum", text=lab, translate=False,
                                      icon='CHECKMARK' if i == cur else 'BLANK1')
            op.bone, op.prop, op.value = pb.name, prop, i


ENUM_MENUS = tuple(_make_enum_menu(p) for p in ENUM_PROPS) + (RISO_MT_enum_any, RISO_MT_enum_prop)


class RISO_PT_ctrl_name(bpy.types.Panel):
    # Item 탭에 선택한 컨트롤 이름 — Maya 채널 박스 맨 위 이름처럼, 읽기 전용. 패널 머리 자리에 이름, 본문은 비움.
    # Transform(C 내장 패널)보다 위로는 순서값으로 올릴 수 없어, 사용자가 머리의 점 여섯 개를 끌어 올리면
    # Blender가 그 순서를 화면 설정에 기억한다.
    bl_description = ""          # 툴팁 없음(개발 메모가 툴팁으로 새지 않게)
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Item"
    bl_label = ""
    bl_options = {'DEFAULT_CLOSED'}
    bl_order = -1000

    @classmethod
    def poll(cls, context):
        ob = context.object
        return (context.mode == 'POSE' and context.active_pose_bone is not None and ob is not None
                and ob.type == 'ARMATURE' and "riso_skeleton" in ob.keys())

    def draw_header(self, context):
        self.layout.label(text=context.active_pose_bone.name, icon='BONE_DATA', translate=False)

    def draw(self, context):
        pass


class RISO_PT_rig_controls(bpy.types.Panel):
    # 애니메이터 패널(Item 탭, 기본 펼침) — 선택한 컨트롤의 RISO 속성만(Maya 채널 박스와 같음).
    # Blender 커스텀 속성에는 enum이 없어, Maya판 enum 속성(Follow·visibility)은 이름 메뉴로 고르고
    # 옆의 숫자 칸으로 키프레임(I)을 넣는다. 값은 커스텀 속성 하나라 RISO가 없어도 리그는 동작한다.
    bl_description = ""          # 툴팁 없음(개발 메모가 툴팁으로 새지 않게)
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Item"
    bl_label = "RISO Rig Attr"

    @classmethod
    def poll(cls, context):
        pb = context.active_pose_bone
        if context.mode != 'POSE' or pb is None:
            return False
        # RISO가 빌드한 아마추어에서만(다른 리그의 커스텀 속성에는 반응하지 않게):
        # 분리 구조 리그 = riso_skeleton 표식, 예전 한 덩어리 빌드 = 빌드 기록
        from ..core.build import engine as _eng
        ob = pb.id_data
        if not (_eng.is_rig(ob) or ob.get(_eng.REG_KEY)):
            return False
        return any(not k.startswith("_") for k in pb.keys())

    @staticmethod
    def _draw_props(layout, pb):
        enums = _bone_meta(pb.id_data, pb).get("enums", {})
        col = layout.column(align=True)
        for k in pb.keys():
            if k.startswith("_sep_"):                       # Maya판 구분선 속성(Foot_Roll 등)
                # Maya 채널 박스는 폭이 고정이라 "-" 12개였지만, 패널 폭에 맞춰 늘어나는 선으로
                col.separator(factor=0.4)
                name = k[5:]
                # 이름 칸 폭을 실제 픽셀로 계산해 split 비율로(행 안의 고정 폭 칸은 선 칸을 밀어내 선이 사라졌음)
                try:
                    import bpy as _bpy
                    w = max(_bpy.context.region.width, 1)
                    px = (len(name) * 6.6 + 14) * _bpy.context.preferences.system.ui_scale
                    fac = min(0.85, max(0.08, px / w))
                except Exception:  # noqa: BLE001
                    fac = 0.38
                sp = col.split(factor=fac, align=False)
                lab = sp.row()
                lab.active = False
                lab.label(text=name, translate=False)
                line = sp.column()
                line.separator(factor=0.9)
                line.separator(type='LINE')
                continue
            if k.startswith("_"):
                continue
            if k in enums and enums[k]:
                labels = enums[k]
                v = int(pb[k])
                row = col.row(align=True)
                row.label(text=k)
                row.context_pointer_set("riso_pose_bone", pb)
                row.context_string_set("riso_enum_prop", k)
                row.menu("RISO_MT_enum_any", text=labels[v] if 0 <= v < len(labels) else str(v))
                sub = row.row(align=True)
                sub.scale_x = 0.5
                sub.prop(pb, f'["{k}"]', text="")          # 키프레임(I)용 값 칸
            else:
                col.prop(pb, f'["{k}"]', text=k)

    def draw(self, context):
        # Maya 채널 박스처럼 선택한 컨트롤의 속성만(IKFK 등은 Set_CTRL을 선택하면 보임)
        self._draw_props(self.layout, context.active_pose_bone)


def _prefs(context):
    from ...common import ROOT as pkg
    addon = context.preferences.addons.get(pkg)
    return addon.preferences if addon else None


classes = (
    RISO_PT_ctrl_name,
    RISO_UL_components,
    RISO_UL_names,
    RISO_PT_rig_controls,
) + ENUM_MENUS


from ...common.i18n import register_class as _i18n_register


def register():
    for c in classes:
        _i18n_register(c)


def unregister():
    from .manual_images import free
    free()                                      # 설명서 그림 미리보기 해제
    for c in reversed(classes):
        bpy.utils.unregister_class(c)


# ── 애드본(Maya판 Addbone 섹션의 칩·토글·세부 키 줄) ──────────────────
def _ab_layout(st):
    from ..core import addbone as ab
    return ab, ab.layout(st, getattr(st, "armature", None))


def _ab_toggle(layout, action, key, value_now, text, enabled=True):
    op = layout.operator("riso.addbone_toggle", text=text, depress=value_now,
                         icon='CHECKBOX_HLT' if value_now else 'CHECKBOX_DEHLT')
    op.action, op.key, op.value = action, key, not value_now
    return op


def _ab_chips(layout, label, items):
    """라벨 + 토글 칩(Maya판 '그룹 묶기'·'독립 그룹' 줄)."""
    box = layout.box()
    split = box.split(factor=0.22)
    split.label(text=label)
    grid = split.grid_flow(row_major=True, columns=3, even_columns=False, align=False)
    for action, key, on in items:
        op = grid.operator("riso.addbone_toggle", text=key, depress=on)
        op.action, op.key, op.value = action, key, not on


def _draw_addbone_root(bd, st):
    ab, lay = _ab_layout(st)
    if lay["merge_cands"]:
        _ab_chips(bd, tr("그룹 묶기"), [("merge", pf, pf in lay["merge_active"]) for pf in lay["merge_cands"]])
    if lay["indep_cands"]:
        _ab_chips(bd, tr("독립 그룹"), [("indep", gk, gk in lay["independent"]) for gk in lay["indep_cands"]])


def _draw_addbone_group(bd, st, gk):
    """그룹 카드 — Set_CTRL 생성 · 세부 그룹 · 세부 키 줄(IK·솔버, 번호뿐인 그룹은 선택·배정·이름·삭제).
    돌려주는 값 = 셰이프·색 칸을 켤지(Set_CTRL 생성을 끄면 회색)."""
    ab, lay = _ab_layout(st)
    arm = getattr(st, "armature", None)
    single = gk == ab.SOLO_SET
    comps = lay["standalone"] if single else lay["groups"].get(gk, [])
    mk = ab.member_key
    if not single and all(len(lay["eff"][c.name]) < 2 for c in comps):
        if all(not lay["eff"][c.name] for c in comps):
            bd.label(text=tr("웨이트 없음 — 미지원(빌드하지 않습니다)"), icon='ERROR')
        return True
    s = lay["state"]
    set_on = gk not in s["set_off"]                    # 제목 줄 체크(체인 생성)와 따로 — 끄면 Set_CTRL만 빠짐
    row = bd.split(factor=0.4)
    row.label(text=tr("Set_CTRL 생성"))
    _ab_toggle(row, "set", gk, set_on, "")
    col = bd.column()
    col.active = set_on
    spatial = None if single else lay["spatial_groups"].get(gk)
    if not single:
        names = {ab.sub_key(c.comp_name) for c in comps}
        if len(names) > 1 or any(mk(c) in lay["spatial_auto"] for c in comps) or len(comps) > 1:
            on = s["subdivide"].get(gk, ab.preset_for_group(gk, [c.comp_name for c in comps]) in ab.HAIR_PRESETS)
            row = col.split(factor=0.4)
            row.label(text=tr("세부 그룹"))
            _ab_toggle(row, "subdivide", gk, on, "")
    sks = []
    if spatial:
        base, labels = spatial
        sks = [f"{base}_{l}" for l in labels]
        if lay["subkey_members"].get(base):
            sks.append(base)
        op = col.operator("riso.addbone_subgroup", text=tr("+ 세부 그룹"), icon='ADD')
        op.action, op.group, op.label = "add", gk, ""
    else:
        for c in comps:
            sk = lay["subkey_of"].get(mk(c))
            if sk and sk not in sks:
                sks.append(sk)
    for sk in sks:
        members = lay["subkey_members"].get(sk, [])
        capable = [c for c in comps if mk(c) in members and ab.ik_capable(c, lay["extras"], arm)]
        on, solver = s["sk_ik"].get(sk, [False, "spline"])
        on = bool(on) and bool(capable)
        lab = None
        if spatial:
            lab = sk[len(spatial[0]) + 1:] if sk != spatial[0] else None
        text = f"{sk} IK" if (not spatial or lab is not None) else tr("{p0} (미배정) IK", p0=sk)
        row = col.row(align=True)
        sp = row.split(factor=0.4)
        sp.label(text=text)
        r2 = sp.row(align=True)
        sub = r2.row(align=True)
        sub.enabled = bool(capable)
        _ab_toggle(sub, "sk_ik", sk, on, "")
        if on:
            for val, t in (("spline", "Spline IK"), ("sc", tr("SC 솔버"))):
                o = r2.operator("riso.addbone_solver", text=t, depress=(solver == val))
                o.key, o.value = sk, val
        if spatial:
            r3 = col.row(align=True)
            r3.separator(factor=2.0)
            o = r3.operator("riso.addbone_subgroup_select", text=tr("세부 그룹 선택"))
            o.key = sk
            a = r3.row(align=True)
            a.enabled = lab is not None
            o = a.operator("riso.addbone_subgroup_assign", text=tr("세부 그룹에 추가"))
            o.group, o.label = gk, lab or ""
            if lab is not None:
                o = r3.operator("riso.addbone_subgroup", text=tr("이름 수정"))
                o.action, o.group, o.label = "rename", gk, lab
                o = r3.operator("riso.addbone_subgroup", text=tr("삭제"))
                o.action, o.group, o.label = "delete", gk, lab
    return set_on


def _draw_addbone_member(bd, st, cname):
    ab, lay = _ab_layout(st)
    c = next((x for x in lay["extras"] if x.name == cname), None)
    if c is None:
        return
    if not lay["eff"].get(c.name):
        bd.label(text=tr("웨이트 없음 — 미지원"), icon='ERROR')
    k = ab.member_key(c)
    if k in lay["spatial_auto"]:
        gk = next((g for g, cs in lay["groups"].items() if c in cs), None)
        labels = lay["spatial_groups"].get(gk, (None, []))[1]
        cur = lay["state"]["override"].get(k, "auto")
        sp = bd.split(factor=0.4)
        sp.label(text=tr("세부 그룹"))
        row = sp.row(align=True)
        o = row.operator("riso.addbone_override", text=tr("자동 ({p0})", p0=lay["spatial_auto"][k]),
                         depress=(cur == "auto"))
        o.member, o.value = k, "auto"
        for lab in labels:
            o = row.operator("riso.addbone_override", text=lab, depress=(cur == lab))
            o.member, o.value = k, lab
