# -*- coding: utf-8 -*-
"""common/log.py — RISO Log(모든 모듈 공용). 저장은 scene.riso_common.log(마지막 LOG_MAX줄)."""

LOG_MAX = 300


def log(scene, msg: str, level: str = "INFO"):
    lines = scene.riso_common.log
    item = lines.add()
    item.name = msg
    item.level = level
    while len(lines) > LOG_MAX:
        lines.remove(0)
    scene.riso_common.log_index = len(lines) - 1
    print(f"[RISO] {msg}")


def logger(scene):
    """한 줄 로거 — '경고'로 시작하는 문장은 WARN."""
    def _fn(msg):
        lvl = "WARN" if msg.startswith(("경고", "Warning", "警告")) else "INFO"
        log(scene, msg, lvl)
    return _fn


def diag_on(scene) -> bool:
    """진단 로그 표시(Plugin Setting) — 공용 설정."""
    return bool(scene.riso_common.show_diag_log)
