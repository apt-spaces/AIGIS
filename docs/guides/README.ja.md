# AIGIS クイックガイド (v1.5.0)

AIGIS は **APT.Spaces** 開発の **QGIS 3.40–3.44+**（Qt5 / Qt6 対応）向けオープンソース AI プラグインです。`@mention` 補完によるレイヤ確認、Processing 実行、背景地図の追加、OpenStreetMap データ取得、GeoPackage / PostGIS の SQL クエリ、Print Layout Designer 上でのレイアウト作成、マルチユーザー `memory.md` プロファイルへの作業設定保存に対応しています。

## インストール
`dist/aigis-1.5.0.zip` をダウンロードまたはビルドし、QGIS → *プラグイン → プラグインの管理とインストール → ZIP からインストール* から **AIGIS** を有効化してください。

## 使い方
- QGIS ツールバーまたは **Print Layout Designer** ツールバーの **AIGIS** アイコンをクリックします（同じバックエンド・履歴と、アクティブなレイアウト／Atlas コンテキストを共有します）。
- チャット欄で `@` を入力すると読み込み済みレイヤを補完でき、`Ctrl+V` でスクリーンショットを貼り付けられます（画像や添付チップをクリックするとフルサイズでプレビュー表示）。下部の動的コンテキストウィンドウ表示と **Compact** ボタンで長い会話も整理できます。
- **Local Agent CLI**、API キー、オフライン **Ollama**（`http://localhost:11434/v1`）をいつでも切り替えられ、アクティブな履歴から自動で **Context Handoff** が引き継がれます。ヘッダーの **Report a Bug** から GitHub Issue の作成や **Copy Debug Info** が行えます。
- **Settings** で **Users**（`memory.md` プロファイル）、**Light / Dark** テーマ、**13 言語** UI、**8 項目の折りたたみ式ヘルプ**を設定できます。

---
[← Back to main README](../../README.md) · **Author:** [APT.Spaces](https://github.com/apt-spaces) · **License:** GPL-3.0
