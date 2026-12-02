# -*- coding: utf-8 -*-
"""retarget/manual.py — Retarget 설명서(Maya판 RISO Retarget manual_content.py와 같은 구조)."""

# Retarget 모듈 설명서(Maya판 RISO Retarget manual_content.py와 같은 구조, Blender판 내용 — Namespace 단계 없음)
MANUAL = {
    "ko": [
        ("purpose", "", [
            "RISO Retarget은 Mixamo 애니메이션을, RISO Body Rig로 만든 Mixamo · Tripo · Custom 리그의 컨트롤에 "
            "자동으로 옮겨 굽는 모듈입니다.",
        ]),
        ("contents", "", [
            "빠른 시작\n"
            "1. Body Rig로 빌드까지 마친 장면을 열고 저장합니다\n"
            "2. Skeleton Analyzer에 그 캐릭터의 아마추어가 잡혀 있는지 확인합니다(Retarget-Mixamo 맨 위에 표시)\n"
            "3. Retarget-Mixamo에서 Mixamo FBX를 지정합니다\n"
            "4. 매핑 확인으로 매핑을 점검합니다\n"
            "5. 리타겟 실행\n"
            "6. 확인할 항목이 나오면 RISO Log와 함께 확인합니다",
            "장면 FPS는 불러온 FBX에 맞춰 자동으로 바뀝니다.\n"
            "점프처럼 발이 땅에 닿지 않는 동작은 Plugin Setting에서 발 접지 높이 보정을 꺼 주십시오.",
        ]),
        ("language", "다국어 지원", [
            "한국어 · English · 日本語를 지원합니다. 언어는 Plugin Setting 맨 위에서 바꿀 수 있습니다(Body Rig · Retarget 어느 쪽이든 같이 바뀝니다).",
            "화면 문구와 설명서는 한국어로 작성되었습니다.\n"
            "English · 日本語 번역에는 AI 번역을 일부 사용했으며, 어색한 표현이 있을 수 있습니다.",
        ]),
    ],
    "en": [
        ("purpose", "", [
            "RISO Retarget automatically transfers and bakes Mixamo animation onto the controls of Mixamo · Tripo · "
            "Custom rigs built with RISO Body Rig.",
        ]),
        ("contents", "", [
            "Quick Start\n"
            "1. Open a scene whose rig has been built with Body Rig, and save it\n"
            "2. Make sure the character's armature is set in Skeleton Analyzer (shown at the top of Retarget-Mixamo)\n"
            "3. In Retarget-Mixamo, set the Mixamo FBX\n"
            "4. Check the mapping with Check Mapping\n"
            "5. Run Retarget\n"
            "6. If items to check appear, review them together with the RISO Log",
            "The scene FPS automatically changes to match the loaded FBX.\n"
            "For motions where the feet do not touch the ground, such as jumps, turn off Foot ground height "
            "correction in Plugin Setting.",
        ]),
        ("language", "Languages", [
            "Korean · English · 日本語 are supported. You can change the language at the top of Plugin Setting (Body Rig and Retarget share it).",
            "The interface and manual were originally written in Korean.\n"
            "The English and Japanese translations were partly produced with AI translation and may contain "
            "awkward expressions.",
        ]),
    ],
    "ja": [
        ("purpose", "", [
            "RISO Retarget は、Mixamo のアニメーションを RISO Body Rig で作った Mixamo · Tripo · Custom リグの"
            "コントロールに自動で転送してベイクするモジュールです。",
        ]),
        ("contents", "", [
            "クイックスタート\n"
            "1. Body Rig でビルドまで済ませたシーンを開いて保存します\n"
            "2. Skeleton Analyzer にそのキャラクターのアーマチュアが指定されているか確認します(Retarget-Mixamo の一番上に表示)\n"
            "3. Retarget-Mixamo で Mixamo FBX を指定します\n"
            "4. マッピング確認でマッピングを点検します\n"
            "5. リターゲット実行\n"
            "6. 確認する項目が出たら、RISO Log と合わせて確認します",
            "シーン FPS は読み込んだ FBX に合わせて自動で変わります。\n"
            "ジャンプのように足が地面に着かない動作では、Plugin Setting で足の接地高さ補正をオフにしてください。",
        ]),
        ("language", "多言語対応", [
            "韓国語 · English · 日本語 に対応しています。言語は Plugin Setting の一番上で切り替えられます(Body Rig・Retarget のどちらでも共通)。",
            "画面の文言とマニュアルは韓国語で作成されました。\n"
            "English · 日本語の翻訳には AI 翻訳を一部使用しているため、不自然な表現がある場合があります。",
        ]),
    ],
}
