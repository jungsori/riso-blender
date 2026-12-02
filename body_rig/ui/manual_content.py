# -*- coding: utf-8 -*-
"""
ui/manual_content.py — 설명서 탭 본문(Maya판 ui/manual_content.py와 같은 구조, Blender판 내용).

MANUAL[언어] = [(섹션 키, 그룹 제목, [글 상자 본문, ...]), ...] — 그룹 제목이 ""이면 그룹 없이 상자만.
Blender 라벨은 서식 글자가 없어 강조 없이 평문, 줄바꿈은 "\\n"(화면 폭에 맞춰 다시 나눔). 문장은 합니다체.
"""

MANUAL = {
    "ko": [
        ("purpose", "", [
            "RISO Rig는 스켈레톤을 분석해, 컨트롤 리그를 자동으로 만드는 애드온입니다.\n"
            "원래 아마추어(스킨 뼈대)는 그대로 두고, 컨트롤 리그를 별도 아마추어({이름}_RIG)로 만듭니다. "
            "스킨 뼈대의 뼈는 리그를 따라 움직입니다.",
        ]),
        ("skeleton", "", []),             # 표만 — body_rig/ui/skeleton_section.py가 그림
        ("limits", "아직 지원하지 않는 것", [
            "• 표준 인간형 스켈레톤(팔 2개, 다리 2개)만 지원합니다. 팔이나 다리가 4개인 캐릭터는 아직 지원하지 않습니다.\n"
            "• 페이셜 리그(얼굴 표정)는 아직 지원하지 않습니다.\n"
            "• Deform Build는 Lattice Deform(머리 Squash & Stretch) 한 가지만 제공합니다. "
            "Bend·Twist 같은 다른 디포머는 아직 없습니다.",
        ]),
        ("contents", "", [
            "빠른 시작\n"
            "1. Skeleton Analyzer에서 아마추어와 최상위 뼈를 고르고 ① 계층 검사\n"
            "2. ② 컴포넌트 분석으로 부위를 찾습니다\n"
            "3. ③ 스켈레톤 일반화로 뼈 방향을 정리합니다\n"
            "4. Ctrl Builder에서 Guide Locator 생성 후 필요하면 위치를 다듬습니다\n"
            "5. ▶ 전체 리그 빌드 — {이름}_RIG가 생깁니다\n"
            "6. Plugin Setting → 리그 점검으로 결과를 확인합니다",
            "글로벌 스케일 사용 여부는 ① 계층 검사 전에 정해 주십시오.\n"
            "빌드가 마음에 들지 않으면 ↺ 리그 초기화로 빌드 전 상태로 되돌릴 수 있습니다(스킨 뼈대는 원래대로).",
            "애니메이션은 {이름}_RIG의 컨트롤로 잡습니다.\n"
            "게임 엔진(언리얼 등)으로 보낼 때는 스킨 뼈대 아마추어와 메시를 그대로 FBX로 내보내고 "
            "애니메이션을 Bake 하면 됩니다 — 리그 본은 다른 오브젝트라 섞이지 않습니다.",
            "리그 테스트(Plugin Setting)\n"
            "스케일 테스트 애니메이션으로 엔진에 보내기 전 스케일 애니메이션을 바로 확인할 수 있습니다. "
            "스케일 테스트 애니메이션 지우기로 넣기 전 상태로 돌아갑니다. 드라이버 목록 출력은 리그의 드라이버 구성을 Text Editor에 보여 줍니다.",
        ]),
        ("language", "다국어 지원", [
            "한국어 · English · 日本語를 지원합니다. 언어는 Plugin Setting 맨 위에서 바꿀 수 있습니다.",
            "화면 문구와 설명서는 한국어로 작성되었습니다.\n"
            "English · 日本語 번역에는 AI 번역을 일부 사용했으며, 어색한 표현이 있을 수 있습니다.",
        ]),
    ],
    "en": [
        ("purpose", "", [
            "RISO Rig analyzes a skeleton and automatically creates a control rig.\n"
            "The original armature (skin skeleton) is kept as is, and the control rig is created as a "
            "separate armature ({name}_RIG). The skin skeleton's bones follow the rig.",
        ]),
        ("skeleton", "", []),             # 표만 — body_rig/ui/skeleton_section.py가 그림
        ("limits", "Not supported yet", [
            "• Only standard humanoid skeletons (two arms, two legs) are supported. "
            "Characters with four arms or four legs are not supported yet.\n"
            "• Facial rigs are not supported yet.\n"
            "• Deform Build offers only Lattice Deform (head squash & stretch). "
            "Other deformers such as Bend or Twist are not available yet.",
        ]),
        ("contents", "", [
            "Quick Start\n"
            "1. In Skeleton Analyzer, pick the armature and the top bone, then run ① Hierarchy Check\n"
            "2. ② Component Analysis finds each body part\n"
            "3. ③ Skeleton Normalize cleans up the bone orientations\n"
            "4. In Ctrl Builder, create the Guide Locators and adjust them if needed\n"
            "5. ▶ Build Full Rig — {name}_RIG is created\n"
            "6. Check the result with Plugin Setting → Rig Check",
            "Decide whether to use Global Scale before ① Hierarchy Check.\n"
            "If you are not happy with the build, ↺ Reset Rig returns the scene to its state before the build "
            "(the skin skeleton is restored).",
            "Animate with the controls of {name}_RIG.\n"
            "To send to a game engine (Unreal etc.), export the skin skeleton armature and meshes as FBX "
            "and bake the animation — the rig bones are in a separate object and are not mixed in.",
            "Rig Test (Plugin Setting)\n"
            "Scale Test Animation lets you check scale animation right away before sending it to an engine. "
            "Clear Scale Test Animation returns to the state before the test. Print Driver List shows the rig's driver setup in the Text Editor.",
        ]),
        ("language", "Languages", [
            "Korean · English · 日本語 are supported. You can change the language at the top of Plugin Setting.",
            "The interface and manual were originally written in Korean.\n"
            "The English and Japanese translations were partly produced with AI translation and may contain "
            "awkward expressions.",
        ]),
    ],
    "ja": [
        ("purpose", "", [
            "RISO Rig はスケルトンを解析し、コントロールリグを自動で作成するアドオンです。\n"
            "元のアーマチュア(スキン骨格)はそのまま残し、コントロールリグを別のアーマチュア({名前}_RIG)として作成します。"
            "スキン骨格のボーンはリグに追従します。",
        ]),
        ("skeleton", "", []),             # 표만 — body_rig/ui/skeleton_section.py가 그림
        ("limits", "まだ対応していないもの", [
            "• 標準的な人型スケルトン(腕2本・脚2本)のみ対応しています。腕や脚が4本あるキャラクターにはまだ対応していません。\n"
            "• フェイシャルリグ(表情)にはまだ対応していません。\n"
            "• Deform Build は Lattice Deform(頭の Squash & Stretch)のみです。"
            "Bend・Twist などの他のデフォーマーはまだありません。",
        ]),
        ("contents", "", [
            "クイックスタート\n"
            "1. Skeleton Analyzer でアーマチュアと最上位ボーンを選び、① 階層チェック\n"
            "2. ② コンポーネント解析で各部位を検出します\n"
            "3. ③ スケルトン一般化でボーンの向きを整えます\n"
            "4. Ctrl Builder で Guide Locator を作成し、必要に応じて位置を調整します\n"
            "5. ▶ リグ全体をビルド — {名前}_RIG が作成されます\n"
            "6. Plugin Setting → リグチェックで結果を確認します",
            "グローバルスケールを使うかどうかは ① 階層チェックの前に 決めてください。\n"
            "ビルド結果が気に入らない場合は、↺ リグのリセット でビルド前の状態に戻せます(スキン骨格も元どおり)。",
            "アニメーションは {名前}_RIG のコントローラーで付けます。\n"
            "ゲームエンジン(Unreal など)へ送るときは、スキン骨格のアーマチュアとメッシュをそのまま FBX で書き出し、"
            "アニメーションをベイクしてください — リグのボーンは別オブジェクトなので混ざりません。",
            "リグテスト(Plugin Setting)\n"
            "「スケールテストアニメーション」で、エンジンに送る前にスケールアニメーションをすぐ確認できます。"
            "「スケールテストアニメーションを消去」でテスト前の状態に戻ります。「ドライバー一覧を出力」は、リグのドライバー構成を Text Editor に表示します。",
        ]),
        ("language", "多言語対応", [
            "韓国語 · English · 日本語 に対応しています。言語は Plugin Setting の一番上で変更できます。",
            "画面の文言とマニュアルは韓国語で作成されています。\n"
            "英語・日本語の翻訳には一部AI翻訳を使用しているため、不自然な表現が含まれる場合があります。",
        ]),
    ],
}
