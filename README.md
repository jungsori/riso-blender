# RISO Rig for Blender

[English](#english) · [한국어](#한국어) · [日本語](#日本語)

---

## English

**Body Rig · Retarget · Picker** — a rigging add-on that creates controllers for humanoid characters.

- Blender 5.0 or later
- License: code GPL-3.0-or-later · bundled images and data CC0-1.0
- Maya version: [jungsori/riso-maya](https://github.com/jungsori/riso-maya)

### Features

- **Body Rig** — analyzes a weighted skeleton and builds a control rig.
- **Retarget** — applies Mixamo FBX animation to a RISO rig.
- **Picker** — a picker for the controllers built with a RISO rig. You can also edit it or make your own.
- **Unreal Control Rig export** — exports a single .py file that rebuilds the rig as an Unreal Control Rig (Body Rig → Plugin Setting → Engine export). Run it in the Unreal Editor (5.4 or later).

### Not supported yet

- Only standard humanoid skeletons (two arms, two legs). Characters with four arms or four legs are not supported yet.
- Facial rigs are not supported yet.
- Deform Build offers only Lattice Deform (head squash & stretch). Other deformers such as Bend are not supported yet.

### Install

1. Download `riso_rig.zip` from [Releases](../../releases). Do not unzip it.
2. In Blender, open *Edit › Preferences › Get Extensions*, click *⌄* at the top right, and choose *Install from Disk…*. Select the zip.
   - You can also drag the zip onto the Blender window.
3. The **RISO** tab appears in the 3D Viewport sidebar (N).

The add-on opens in English the first time. You can change the language (한국어 · English · 日本語) at the top of the **Plugin Setting** tab in Body Rig or Retarget, or in the add-on's preferences.

### A note on picker scripts

You can add script buttons to the picker. A script button runs the Python code saved in the picker file.

### Feedback

- Bugs and questions: [Issues](../../issues) — please include your Blender version and the steps to reproduce.

### Translation

Some of the English and Japanese text was translated with AI.
The implementation was built with help from Claude (Anthropic).

### License

The code is GPL-3.0-or-later. See [LICENSE](LICENSE). You are free to use, modify and sell it; if you distribute a modified version, release its source under the same GPL.
The picker body image, manual images and test key data are CC0-1.0. See [LICENSE-ASSETS.txt](LICENSE-ASSETS.txt).
Characters and motions you rig or retarget follow their own licenses.

---

## 한국어

**Body Rig · Retarget · Picker** — 인간형 캐릭터에 컨트롤러를 생성하는 리깅 애드온입니다.

- Blender 5.0 이상
- 라이선스: 코드 GPL-3.0-or-later · 함께 든 그림·데이터 CC0-1.0
- Maya판: [jungsori/riso-maya](https://github.com/jungsori/riso-maya)

### 주요 기능

- **Body Rig** — 웨이트가 있는 스켈레톤을 분석하고 컨트롤 리그를 만듭니다.
- **Retarget** — Mixamo FBX 애니메이션을 RISO 리그에 입힙니다.
- **Picker** — RISO 리그로 생성한 컨트롤러를 위한 피커입니다. 직접 피커를 수정하거나, 만들 수도 있습니다.
- **Unreal Control Rig 내보내기** — 빌드한 리그를 언리얼 Control Rig로 옮기는 .py 파일 하나를 내보냅니다(Body Rig → Plugin Setting → 엔진 내보내기). 언리얼 에디터(5.4 이상)에서 실행하면 Control Rig가 만들어집니다.

### 아직 지원하지 않는 것

- 표준 인간형 스켈레톤(팔 둘, 다리 둘)만 지원합니다. 팔이나 다리가 4개인 캐릭터는 아직 지원하지 않습니다.
- 페이셜 리그는 아직 지원하지 않습니다.
- Deform Build는 Lattice Deform(머리 스쿼시 & 스트레치)만 있습니다. Bend 같은 다른 디포머는 아직 지원하지 않습니다.

### 설치

1. [Releases](../../releases)에서 `riso_rig.zip`을 받습니다. 압축은 풀지 않습니다.
2. Blender에서 *Edit › Preferences › Get Extensions*를 열고, 오른쪽 위 *⌄*에서 *Install from Disk…*를 눌러 zip을 고릅니다.
   - zip을 Blender 창에 끌어다 놓아도 설치됩니다.
3. 3D 뷰포트 사이드바(N)에 **RISO** 탭이 생깁니다.

처음 애드온을 열면 언어가 영어로 설정되어 있습니다. 언어(한국어 · English · 日本語)는 Body Rig나 Retarget의 **Plugin Setting** 탭 맨 위, 또는 애드온 환경설정에서 바꿀 수 있습니다.

### 피커 스크립트 주의

피커에는 스크립트 버튼을 넣을 수 있습니다. 스크립트 버튼은 피커 파일에 저장된 Python 코드를 실행합니다.

### 의견

- 버그와 문의: [Issues](../../issues) — Blender 버전과 재현 순서를 함께 적어 주세요.

### 번역

영어와 일본어 번역에는 일부 AI 번역을 사용했습니다.
구현에는 Claude(Anthropic)의 도움을 받았습니다.

### 라이선스

코드는 GPL-3.0-or-later입니다. [LICENSE](LICENSE)를 확인해주세요. 사용, 수정, 판매 모두 자유이며, 수정한 것을 다른 사람에게 줄 때는 같은 GPL로 소스를 함께 공개해 주세요.
피커 바디 그림, 설명서 그림, 테스트 키 데이터는 CC0-1.0입니다. [LICENSE-ASSETS.txt](LICENSE-ASSETS.txt)를 확인해주세요.
리깅하거나 리타겟하는 캐릭터와 모션의 사용 조건은 각자의 라이선스를 따릅니다.

---

## 日本語

**Body Rig · Retarget · Picker** — 人型キャラクターにコントローラーを作成するリギングアドオンです。

- Blender 5.0 以降
- ライセンス: コード GPL-3.0-or-later · 同梱の画像・データ CC0-1.0
- Maya 版: [jungsori/riso-maya](https://github.com/jungsori/riso-maya)

### できること

- **Body Rig** — ウェイトのあるスケルトンを解析し、コントロールリグを作ります。
- **Retarget** — Mixamo の FBX アニメーションを RISO リグに適用します。
- **Picker** — RISO リグで作成したコントローラーのためのピッカーです。ピッカーを編集したり、自分で作ったりすることもできます。
- **Unreal Control Rig 書き出し** — ビルドしたリグを Unreal の Control Rig に移す .py ファイルを 1 つ書き出します(Body Rig → Plugin Setting → エンジン書き出し)。Unreal エディタ(5.4 以降)で実行すると Control Rig が作成されます。

### まだ対応していないもの

- 標準的な人型スケルトン(腕 2 本、脚 2 本)のみ対応しています。腕や脚が 4 本あるキャラクターにはまだ対応していません。
- フェイシャルリグにはまだ対応していません。
- Deform Build は Lattice Deform(頭のスクワッシュ & ストレッチ)のみです。Bend などほかのデフォーマーにはまだ対応していません。

### インストール

1. [Releases](../../releases) から `riso_rig.zip` をダウンロードします。解凍はしません。
2. Blender で *Edit › Preferences › Get Extensions* を開き、右上の *⌄* から *Install from Disk…* を選んで zip を指定します。
   - zip を Blender のウィンドウにドラッグ&ドロップしてもインストールできます。
3. 3D ビューポートのサイドバー(N)に **RISO** タブが表示されます。

最初にアドオンを開いたときの言語は英語です。言語(한국어 · English · 日本語)は Body Rig や Retarget の **Plugin Setting** タブの一番上、またはアドオンの設定で変更できます。

### ピッカースクリプトの注意

ピッカーにはスクリプトボタンを追加できます。スクリプトボタンは、ピッカーファイルに保存された Python コードを実行します。

### ご意見

- バグやお問い合わせ: [Issues](../../issues) — Blender のバージョンと再現手順を添えてください。

### 翻訳

英語と日本語の翻訳には一部 AI 翻訳を使用しています。
実装には Claude(Anthropic)の協力を得ました。

### ライセンス

コードは GPL-3.0-or-later です。[LICENSE](LICENSE) をご覧ください。使用・改変・販売はすべて自由ですが、改変したものを配布するときは、同じ GPL でソースも公開してください。
ピッカーのボディ画像、マニュアルの画像、テスト用キーデータは CC0-1.0 です。[LICENSE-ASSETS.txt](LICENSE-ASSETS.txt) をご覧ください。
リギングやリターゲットを行うキャラクターとモーションの利用条件は、それぞれのライセンスに従います。
