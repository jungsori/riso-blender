# -*- coding: utf-8 -*-
"""
core/build/parts/prt.py — 스파인·넥·헤드 받는 본(Prt)·조준 (Maya판 _build_spine_prt_locs · _bind_spine_prt_locs ·
_build_head_prt · _aim_follow_scale).

Maya판 구조                                         Blender판
  {뼈}_Prt_loc ← FK 카피본(·IK 카피본, IKFK 섞기)      MCH-{뼈}_Prt(부모 없음) ← 실제 뼈와 같은 Copy Transforms
                                                     (FK 컨트롤 RISO_Follow · IK 카피본 RISO_IKBlend, IKFK)
  스킨 뼈 위치 = Prt_loc(point)                       MCH-{뼈}_Aim: 머리 = 뼈 머리, 꼬리 = 다음 마디 머리,
  스킨 뼈 회전 = 다음 마디 Prt_loc을 조준하는 널         Prt의 자식, 다음 마디 Prt를 Damped Track
    (spine 끝 → 첫 neck, neck → 다음 neck → head)     MCH-{뼈}_AimOut: 뼈와 같은 레스트, Aim의 자식
  조준 축 × 뼈 scale(_aim_follow_scale)              실제 뼈 ← AimOut(Copy Transforms, 맨 끝)
                                                     Aim은 Prt의 스케일을 그대로 물려받아 조준 축이 뼈 스케일대로
                                                     늘어난 방향에서 시작한다(= 조준 축 × 뼈 scale) — 축에서 비켜 있는
                                                     조준(spine 끝 → 앞쪽 neck)도 늘릴 때 기울지 않고, AimOut에서
                                                     Aim의 레스트 회전이 상쇄되어 전단이 남지 않는다.
  마지막 마디(head)                                   Prt만(앞 마디의 조준 대상), 실제 뼈는 그대로
"""
from __future__ import annotations

from .. import naming
from ..engine import tr

AIM_MIN = 1e-5          # 다음 마디 머리가 이보다 가까우면 조준하지 않음(m)


class PrtPart:
    def __init__(self):
        self.rows = []          # (뼈, Prt, Aim | None, AimOut | None, 다음 Prt | None)

    def _sequence(self, ctx):
        """스파인 → 넥 → 헤드 순서의 실제 뼈(컨트롤이 있는 것만)."""
        out = []
        for t in ("spine", "head"):
            c = next((c for c in ctx.comps if c["type"] == t and c["joints"]), None)
            if c is not None:
                out += [j for j in c["joints"] if j in ctx.def_ctrl]
        return out

    def edit(self, ctx):
        self.rows = []
        ebs = ctx.arm.data.edit_bones
        seq = [j for j in self._sequence(ctx) if j in ebs]
        if len(seq) < 2:
            return
        prts = {}
        for j in seq:
            pn = naming.mch(f"{j}_Prt")
            ctx.copy_rest(pn, j, None, "MCH")
            prts[j] = pn
        n_aim = 0
        for i, j in enumerate(seq):
            nxt = seq[i + 1] if i + 1 < len(seq) else None
            aim = out = None
            if nxt is not None and (ebs[nxt].head - ebs[j].head).length > AIM_MIN:
                aim = naming.mch(f"{j}_Aim")
                eb = ctx.new_bone(aim, ebs[j].head.copy(), ebs[nxt].head.copy(), 0.0, prts[j], "MCH")
                eb.align_roll(ebs[j].z_axis)
                out = naming.mch(f"{j}_AimOut")
                ctx.copy_rest(out, j, aim, "MCH")
                n_aim += 1
                d = (ebs[nxt].head - ebs[j].head).normalized()
                loc = ebs[j].matrix.to_3x3().inverted() @ d
                ctx.log(tr("Prt Aim: {p0} → {p1} 조준 (로컬 조준 ({p2:.3f}, {p3:.3f}, {p4:.3f}))",
                           p0=j, p1=prts[nxt], p2=loc.x, p3=loc.y, p4=loc.z))
            self.rows.append((j, prts[j], aim, out, prts[nxt] if nxt else None))
        ctx.log(tr("Spine·Head Prt: 받는 본 {p0}개, 조준 {p1}개", p0=len(prts), p1=n_aim))

    def pose(self, ctx):
        pass

    def finalize(self, ctx):
        """모든 부위의 Pose·마무리 뒤 — 실제 뼈에 붙은 섞기(FK RISO_Follow · IK RISO_IKBlend)를 Prt에 그대로 옮겨 걸고,
        실제 뼈는 맨 끝에 AimOut을 따라가게 한다(앞의 섞기 결과를 덮어씀 — 위치·스케일은 같고 회전만 조준)."""
        if not self.rows:
            return
        A = ctx.arm
        P = A.pose.bones
        drivers = {}
        if A.animation_data:
            for fc in A.animation_data.drivers:
                drivers[fc.data_path] = fc
        for j, prt, aim, out, nxt in self.rows:
            for con in P[j].constraints:
                if con.type != 'COPY_TRANSFORMS' or con.name not in ("RISO_Follow", "RISO_IKBlend"):
                    continue
                c = ctx.add_constraint(prt, 'COPY_TRANSFORMS', con.name)
                c.target, c.subtarget = A, con.subtarget
                c.mix_mode = con.mix_mode
                c.target_space, c.owner_space = con.target_space, con.owner_space
                c.influence = con.influence
                src = drivers.get(f'pose.bones["{j}"].constraints["{con.name}"].influence')
                if src is not None:
                    vs = [(v.name, v.targets[0].data_path) for v in src.driver.variables
                          if v.type == 'SINGLE_PROP']
                    ctx.add_driver(prt, f'constraints["{con.name}"].influence', -1, src.driver.expression, vs)
            if aim is None:
                continue
            dt = ctx.add_constraint(aim, 'DAMPED_TRACK', "RISO_PrtAim")
            dt.target, dt.subtarget = A, nxt
            ct = ctx.add_constraint(j, 'COPY_TRANSFORMS', "RISO_PrtAim")
            ct.target, ct.subtarget = A, out
        ctx.log(tr("빌드: Spine·Head 받는 본 연결 — 섞기는 Prt, 실제 뼈는 다음 마디 Prt 조준"))
