# 手書き内訳書 OCR → BCS.CSV 変換システム 仕様書

## 1. システム概要

### 1.1 目的
手書きの建築内訳書（JPEG画像・単一または複数ページ）を Gemini API で OCR（文字起こし・構造化）し、建築業界標準フォーマットである **BCS.CSV**（19項目・Shift_JIS/CP932・CRLF・引用符なし）として出力するデスクトップツールである。

### 1.2 処理フロー
ユーザー操作（GUIダイアログ）と OCR・CSV変換処理を分離し、以下の4ステップで動作する。

```text
[1. 画像選択] (image_selector.py)
      │  tkinter.filedialog で JPEG を1枚〜複数枚選択
      ▼
[2. OCR実行 & 構造化] (bcs_ocr.py / BcsOcrFacade -> BcsOcrEngine)
      │  JPEG画像 ＋ CSV.md を Gemini API へ送信し JSON 配列を取得
      │  BCS.CSV 仕様（バイト数制限・A行繰り越し・禁止文字除去）を適用
      ▼
[3. TEMP 一時保存] (bcs_ocr.py / BcsOcrFacade)
      │  カレントディレクトリに中間 CSV（BCS_temp.CSV）を書き出し
      ▼
[4. 成果物保存] (save_selector.py)
         tkinter.filedialog で保存先を選択し、中間 CSV をコピー保存
```

---

## 2. 動作環境・前提条件

| 項目 | 内容 |
| :--- | :--- |
| **言語** | Python 3.10 以上 |
| **外部ライブラリ** | `google-genai`, `python-dotenv` |
| **標準ライブラリ** | `tkinter`, `pathlib`, `tempfile`, `shutil`, `json`, `re`, `dataclasses`, `typing`, `logging` |
| **AIモデル** | `gemini-3.5-flash-lite` |
| **APIキー管理** | スクリプトと同階層の `.env` ファイルに `GEMINI_API_KEY` を記載 |

### ディレクトリ構成
```text
bcs_ocr_app/
├── .env                  # 環境変数定義（GEMINI_API_KEY=...）
├── LICENSE               # MIT License 条文ファイル（配布時推奨）
├── CSV.md                # BCS.CSV ファイル仕様書（プロンプトの参照資料）
├── Script.ps1            # ファイル実行のためのpowershellスプリクトファイル。
├── bcs_ocr.py            # OCRコアロジック（クラス群）＋ ファサード
├── image_selector.py     # 入力画像選択UIモジュール
├── save_selector.py      # 出力先選択・保存モジュール
├── main.py               # 全体制御エントリーポイント
├── log/                  # エラー発生時のログを書き出すフォルダ
├── samples/              # （任意）入力画像の初期フォルダ
└── output/               # （任意）成果物保存先の初期フォルダ
```

---

## 3. モジュール・クラス設計

### 3.1 モジュール一覧

| ファイル名 | 役割 | 主な公開関数・クラス |
| :--- | :--- | :--- |
| `main.py` | ワークフロー全体の制御・起動口 | `main()` |
| `image_selector.py` | `tkinter.filedialog` による入力 JPEG 選択 | `select_jpeg_files()` |
| `bcs_ocr.py` | OCR 実行、BCS.CSV 仕様変換、TEMP 書き出し | `BcsOcrFacade`, `BcsOcrEngine`, `BcsRecord` |
| `save_selector.py` | `tkinter.filedialog` による保存先指定・コピー保存 | `choose_output_csv_path()`, `save_temp_csv_to_destination()` |

### 3.2 クラス構成（ファサードパターン）

外部モジュール（`main.py` 等）は `BcsOcrFacade` のみを呼び出し、内部の API 通信・バイト計算・CSV フォーマット処理の詳細を意識しない構造としている。

```text
main.py
   │
   ▼ 呼び出し
BcsOcrFacade（窓口クラス）
   ├── run_ocr_to_temp_csv(image_paths, temp_filename) -> Path
   │
   └── 内部保持: BcsOcrEngine（処理実装クラス）
         ├── load_spec_text() -> str
         ├── recognize_raw_items(image_paths, spec_text) -> list[dict]
         ├── build_records(raw_items) -> list[BcsRecord]
         └── write_csv(records, output_csv_path) -> Path
```

#### `BcsOcrFacade`（`bcs_ocr.py`）
* **責務:** OCR から一時ファイル出力までの一連の手順を単一メソッドに集約する。
* **初期化引数:**
  * `spec_md_path: Path = BASE_DIR / "readme.md"`
  * `model: str = "gemini-3.5-flash-lite"`
  * `temp_subdir: str = "bcs_ocr_temp"`（`tempfile.gettempdir()` 配下に作成）
* **主要メソッド:**
  * `run_ocr_to_temp_csv(image_paths: list[Path], temp_filename: str = "BCS_temp.CSV") -> Path`
    画像リストを受け取り、OCR・変換後に一時フォルダへ保存した CSV のパスを返す。

#### `BcsOcrEngine`（`bcs_ocr.py`）
* **責務:** Gemini API の呼び出し、応答 JSON の抽出、Shift_JIS バイト単位での文字列分割・整形、CSV ファイル生成を行う。
* **主要メソッド:**
  * `recognize_raw_items()`: 複数枚の画像をページ順ラベル付きで `Part.from_bytes` 化し、`readme.md` 全文とともに `response_mime_type="application/json"` 指定で送信する。
  * `build_records()`: 辞書配列を `BcsRecord` に変換し、文字数超過時の `A` 行（補助行）自動生成などを適用する。
  * `write_csv()`: 19項目をカンマ区切り・引用符なし・`cp932`・`CRLF` で書き出す。

#### `BcsRecord`（`bcs_ocr.py`）
* **責務:** BCS.CSV の 1 レコード（19項目）を保持するデータクラス。`to_19_fields()` により必ず要素数 19 のリストを返す。

---

## 4. データ変換・仕様準拠ルール（`readme.md` 準拠）

`BcsOcrEngine` は `readme.md` の規定に基づき、以下の変換・バリデーションを自動で行う。

### 4.1 ファイル基本仕様
* **フィールド数:** 19項目固定（データ有無に関わらず維持）
* **文字コード:** Shift_JIS（Windows 拡張 `cp932`）。CP932 で表現できない文字は置換（`errors="replace"`）してエンコード例外を防止
* **改行コード:** `CRLF`（`\r\n`）
* **ヘッダー行・引用符:** なし（単純カンマ結合）
* **空白行:** 全19項目が空文字の行は書き出し時に除外

### 4.2 文字列・数値の正規化
* **禁止文字処理:** データ内の `"` は全角 `”` に、`,` は全角 `，` に置換し、改行コードは半角スペースへ変換する。
* **立方メートル表記:** `㎥` / `m³` / `M3` を半角 `m3` に統一する。
* **数量（No.13）:** 小数点以下第3位まで整形（不要な末尾の `0` は除去）。空欄は `0` にせず空欄のまま保持する。
* **単価（No.15）:** 四捨五入して整数化。空欄は空欄のまま保持する。
* **行種別制限:** 行種が `A`（補助行）・`N`（QBE計行）・`S`（小計行）・`T`（合計行）の場合、数量・称呼・単価は強制的に空欄とする。

### 4.3 Shift_JIS バイト数制限と超過時の繰り越し処理
各項目は Shift_JIS（半角1バイト／全角2バイト）換算で最大バイト数を判定し、マルチバイト文字の途中で切れないよう文字単位で分割する。

| No. | 項目名 | 最大バイト | 超過時の挙動 |
| :---: | :--- | :---: | :--- |
| 1〜7 | 階層（1層〜7層） | 各4 | 超過分を切り捨て |
| 8 | 層番号 | 1 | 超過分を切り捨て |
| 9 | 通番号 | 4 | 超過分を切り捨て |
| 10 | 行種 | 1 | `D,A,P,Q,B,E,N,S,T` 以外は `D` に補正 |
| 11 | 名称（下段） | 32 | **超過分を次行（行種 `A`）の「名称（上段）」へ繰り越し** |
| 12 | 仕様（下段） | 30 | **超過分を次行（行種 `A`）の「仕様（上段）」へ繰り越し** |
| 13 | 数量 | 10 | 超過分を切り捨て |
| 14 | 称呼 | 4 | 超過分を切り捨て |
| 15 | 単価 | 12 | 超過分を切り捨て |
| 16 | 備考（下段） | 16 | **超過分を次行（行種 `A`）の「備考（上段）」へ繰り越し** |
| 17 | 名称（上段） | 32 | 超過分を切り捨て（`A` 行繰り越し分も同様） |
| 18 | 仕様（上段） | 30 | 超過分を切り捨て（`A` 行繰り越し分も同様） |
| 19 | 備考（上段） | 16 | 超過分を切り捨て（`A` 行繰り越し分も同様） |

---

## 5. エラーハンドリング・運用上の注意点

* **ダイアログのキャンセル時:**
  * 画像選択ダイアログでキャンセルした場合：OCR を実行せず正常終了する。
  * 保存先選択ダイアログでキャンセルした場合：カレントォルダ内の `BCS_temp.CSV` は削除せず残して終了する。
* **例外送出条件:**
  * `readme.md` または指定された画像ファイルが存在しない場合（`FileNotFoundError`）
  * Gemini の応答が JSON 配列としてパースできない場合（`json.JSONDecodeError` / `ValueError`）
* **複数ページの順序:**
  * `tkinter.filedialog.askopenfilenames` で選択された順序で `1/Nページ目` 〜 `N/Nページ目` として API に送信されるため、ページ順に選択・ファイル名採番しておくこと。
* **カスタマイズ指針:**
  * **帳票固有の読み取りルール変更:** `bcs_ocr.py` 内の `SYSTEM_PROMPT` を編集する。
  * **実ファイル互換（15項目形式）への変更:** `BcsOcrEngine.write_csv()` 内の `fields = rec.to_19_fields()` を `fields[:15]` に変更する。

## 6. ライセンスについて
本ソフトウェアおよび関連ドキュメントは MIT License の下で公開・提供される。著作権表示および本許諾表示をソフトウェアのすべての複製または重要な部分に記載することを条件として、無償で制限なく使用・複製・変更・結合・掲載・頒布・サブライセンス・販売することができる。

なお、依存する外部パッケージのライセンスは以下の通りである。
  * google-genai: Apache License 2.0
  * python-dotenv: BSD-3-Clause License