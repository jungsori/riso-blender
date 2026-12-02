# -*- coding: utf-8 -*-
"""common — RISO 모듈(Body Rig · Retarget · 이후 Picker)이 같이 쓰는 것: 번역 · 로그 · 선택 순서 ·
스킨 뼈대↔컨트롤 리그 연결 · 메인 패널(모듈 탭 + RISO Log). 모듈끼리는 서로를 직접 부르지 않고 이것만 통한다."""

ROOT = __package__.rsplit(".", 1)[0]          # 애드온 패키지 이름(확장 설치 경로 포함) — 환경설정 찾기용
