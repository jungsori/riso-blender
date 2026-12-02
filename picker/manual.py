# -*- coding: utf-8 -*-
"""picker/manual.py — Picker 설명서(Body Rig · Retarget 설명서와 같은 형식: [(키, 그룹 제목, [글 상자])])."""

MANUAL = {
    "ko": [
        ("purpose", "", [
            "RISO Picker는 컨트롤을 버튼으로 골라 애니메이션하는 피커입니다. RISO Body Rig로 빌드한 리그는 "
            "버튼 배치를 자동으로 만들고, 그 밖의 아마추어는 빈 판에 직접 버튼을 만들어 쓸 수 있습니다.",
        ]),
        ("start", "빠른 시작", [
            "1. Picker 탭의 Armature 칸에서 리그를 고릅니다(목록에 없으면 Body Rig로 다시 빌드)\n"
            "2. 피커 열기 — 메인 창 안 Properties 위에 붙어 열립니다(Window 메뉴로 위치 변경)\n"
            "3. 버튼을 눌러 컨트롤을 고르고, 마우스를 뷰포트로 옮겨 G · R · S로 움직입니다\n"
            "4. File ▸ Save로 피커를 저장합니다(RISO 리그는 리그 파일 옆 .riso_picker.json)",
        ]),
        ("select", "고르기 · 화면", [
            "클릭: 바꾸기 / Shift: 토글 / Ctrl: 빼기 / Ctrl+Shift: 더하기\n"
            "탭: 클릭 전환 · ✕ 닫기 · 더블클릭·우클릭 이름 바꾸기\n"
            "빈 곳에서 끌기: 박스 선택(걸친 버튼 모두) / 빈 곳 클릭: 선택 해제\n"
            "휠: 확대 / 가운데 버튼 끌기: 이동 / F · Home: 전체 보기",
            "피커 위에서 누른 G · R · S · I · Alt+G/R/S는 3D 뷰로 넘어갑니다.\n"
            "숨겨진 컨트롤(예: IK 상태의 다리 FK)은 골라도 Blender가 움직이지 않으며, RISO Log에 알려 줍니다.",
        ]),
        ("edit", "편집", [
            "우클릭 메뉴: 이동 모드 · 이름 · 색 · 대상 교체 · 대상 출력 · 삭제 / 빈 곳: 버튼 만들기 · 스크립트 버튼\n"
            "이동 모드: 끌어 옮기기(격자 4) · 박스·Shift로 여러 개 · Delete 삭제 · Esc 끝내기 · "
            "Ctrl+Z / Ctrl+Y는 피커만 되돌림",
            "스크립트 버튼은 Text Editor 창에서 코드를 쓰고 머리줄의 '버튼에 적용'을 누릅니다. "
            "쓸 수 있는 이름: bpy · rig · pb(이름) · ns. Maya 전용(MEL · maya.cmds) 스크립트는 실행하지 않습니다.",
        ]),
        ("save", "저장", [
            "피커 편집은 Blender 되돌리기와 따로 관리되고, 사용자가 저장할 때만 JSON으로 저장됩니다.\n"
            "편집하면 .blend도 저장 안 됨(*)이 되어, 파일 열기·종료 때 Blender 경고 창이 뜹니다. "
            "그 창이나 Ctrl+S로 .blend를 저장하면 수정된 피커도 함께 저장됩니다(위치가 없는 탭은 .blend 옆).",
            "Maya판과 같은 피커 JSON을 씁니다 — 한쪽에서 저장한 피커를 다른 쪽에서 열 수 있습니다.",
        ]),
        ("language", "다국어 지원", [
            "한국어 · English · 日本語를 지원합니다. 언어는 피커 창의 Language 메뉴나 Plugin Setting 맨 위에서 "
            "바꿀 수 있습니다(모든 모듈이 같은 값).",
        ]),
    ],
    "en": [
        ("purpose", "", [
            "RISO Picker lets you select controls with buttons while animating. Rigs built with RISO Body Rig get "
            "an automatic button layout; for any other armature you can build your own buttons on an empty board.",
        ]),
        ("start", "Quick Start", [
            "1. Choose the rig in the Armature field of the Picker tab (if it is missing, rebuild it with Body Rig)\n"
            "2. Open Picker — it docks above Properties in the main window (change the spot in the Window menu)\n"
            "3. Click buttons to select controls, move the mouse to the viewport and use G, R, S\n"
            "4. Save the picker with File ▸ Save (RISO rigs: .riso_picker.json next to the rig file)",
        ]),
        ("select", "Selection and View", [
            "Click: replace / Shift: toggle / Ctrl: remove / Ctrl+Shift: add\n"
            "Tabs: click to switch, ✕ to close, double-click or right-click to rename\n"
            "Drag on empty space: box select (every touched button) / click on empty space: deselect\n"
            "Wheel: zoom / middle-button drag: pan / F, Home: frame all",
            "G, R, S, I and Alt+G/R/S pressed over the picker are sent to the 3D view.\n"
            "Hidden controls (e.g. leg FK while in IK) can be selected but Blender will not move them; "
            "the RISO Log tells you when this happens.",
        ]),
        ("edit", "Editing", [
            "Right-click menu: Move Mode, Rename, Color, Replace Targets, Print Targets, Delete / on empty space: "
            "Create Button, Script Button\n"
            "Move Mode: drag to move (grid 4), box or Shift for several, Delete to remove, Esc to finish, "
            "Ctrl+Z / Ctrl+Y undo only picker edits",
            "Script buttons are written in a Text Editor window; press 'Apply to Button' in its header. "
            "Available names: bpy, rig, pb(name), ns. Maya-only scripts (MEL, maya.cmds) are not run.",
        ]),
        ("save", "Saving", [
            "Picker edits are kept separate from Blender undo and are written to JSON only when you save.\n"
            "Editing marks the .blend as unsaved (*), so Blender warns before opening another file or quitting. "
            "Saving the .blend (from that dialog or Ctrl+S) also saves the edited pickers "
            "(tabs without a location are saved next to the .blend).",
            "The picker JSON is the same as in the Maya version — a picker saved in one can be opened in the other.",
        ]),
        ("language", "Languages", [
            "Korean · English · 日本語 are supported. Change the language from the picker's Language menu or at the "
            "top of Plugin Setting (all modules share it).",
        ]),
    ],
    "ja": [
        ("purpose", "", [
            "RISO Picker は、ボタンでコントローラーを選んでアニメーションするピッカーです。RISO Body Rig でビルドしたリグは"
            "ボタン配置を自動で作り、それ以外のアーマチュアは空のボードに自分でボタンを作って使えます。",
        ]),
        ("start", "クイックスタート", [
            "1. Picker タブの Armature 欄でリグを選びます(一覧にない場合は Body Rig で再ビルド)\n"
            "2. ピッカーを開く — メインウィンドウの Properties の上にドッキングして開きます(位置は Window メニューで変更)\n"
            "3. ボタンを押してコントローラーを選び、マウスをビューポートに移して G・R・S で動かします\n"
            "4. File ▸ Save でピッカーを保存します(RISO リグはリグファイルの隣の .riso_picker.json)",
        ]),
        ("select", "選択・表示", [
            "クリック: 置き換え / Shift: 切り替え / Ctrl: 除外 / Ctrl+Shift: 追加\n"
            "タブ: クリックで切り替え・✕ で閉じる・ダブルクリックか右クリックで名前変更\n"
            "空いた所でドラッグ: ボックス選択(かかったボタンすべて) / 空いた所でクリック: 選択解除\n"
            "ホイール: ズーム / 中ボタンドラッグ: 移動 / F・Home: すべてをフレーム",
            "ピッカーの上で押した G・R・S・I・Alt+G/R/S は 3D ビューに送られます。\n"
            "非表示のコントローラー(例: IK 状態の脚 FK)は選択できても Blender では動かせません。RISO Log でお知らせします。",
        ]),
        ("edit", "編集", [
            "右クリックメニュー: 移動モード・名前・色・対象の置き換え・対象の出力・削除 / 空いた所: ボタン作成・スクリプトボタン\n"
            "移動モード: ドラッグで移動(グリッド 4)・ボックスや Shift で複数・Delete で削除・Esc で終了・"
            "Ctrl+Z / Ctrl+Y はピッカーだけを元に戻す",
            "スクリプトボタンは Text Editor ウィンドウでコードを書き、ヘッダーの「ボタンに適用」を押します。"
            "使える名前: bpy・rig・pb(名前)・ns。Maya 専用(MEL・maya.cmds)のスクリプトは実行しません。",
        ]),
        ("save", "保存", [
            "ピッカーの編集は Blender の元に戻すとは別に管理され、保存したときだけ JSON に書き込まれます。\n"
            "編集すると .blend も未保存(*)になり、ファイルを開く・終了するときに Blender の警告が出ます。"
            "その画面か Ctrl+S で .blend を保存すると、編集したピッカーも一緒に保存されます(保存先のないタブは .blend の隣)。",
            "Maya 版と同じピッカー JSON を使います — どちらで保存したピッカーも、もう一方で開けます。",
        ]),
        ("language", "多言語対応", [
            "韓国語 · English · 日本語 に対応しています。言語はピッカーの Language メニューか Plugin Setting の一番上で"
            "切り替えられます(すべてのモジュールで共通)。",
        ]),
    ],
}
