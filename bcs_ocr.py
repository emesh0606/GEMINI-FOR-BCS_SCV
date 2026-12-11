"""
BCS.CSV 向け OCR エンジン（クラス）とファサード（BcsOcrFacade）。
外部からは原則として BcsOcrFacade のメソッドだけを呼び出す構成にしている。
"""

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import tempfile
from typing import Any
from dotenv import load_dotenv
from google import genai
from google.genai import types

# スクリプトと同じフォルダの .env を読み込む
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

MODEL_NAME = "gemini-3.5-flash-lite"
DEFAULT_SPEC_MD_PATH = BASE_DIR / "CSV.md"

CSV_ENCODING = "cp932"
CSV_LINE_ENDING = "\r\n"
CSV_FIELD_COUNT = 19

# Shift_JIS (CP932) 換算の最大バイト数（仕様書 2章）
MAX_BYTES = {
    "hierarchy": 4,
    "layer_no": 1,
    "seq_no": 4,
    "row_type": 1,
    "name_lower": 32,
    "spec_lower": 30,
    "quantity": 10,
    "unit": 4,
    "unit_price": 12,
    "note_lower": 16,
    "name_upper": 32,
    "spec_upper": 30,
    "note_upper": 16,
}

VALID_ROW_TYPES = {"D", "A", "P", "Q", "B", "E", "N", "S", "T"}
NO_AMOUNT_ROW_TYPES = {"A", "N", "S", "T"}

SYSTEM_PROMPT = """\
あなたは建築積算・内訳書のOCR（文字起こし）を行う専門アシスタントです。
提供される「手書き内訳書の画像（1ページまたは複数ページ）」と「BCS.CSV ファイル仕様書（Markdown）」を読み取り、
仕様書のルールに従った構造化JSONデータを出力してください。

【重要ルール】
1. 出力は必ず JSON 配列（`[ {...}, {...} ]`）のみとし、前置きや解説文は一切書かないでください。
2. 複数枚の画像が渡された場合は、提示された順番を連続した一連の内訳書として読み込み、
   ページをまたぐ明細・階層・通番号を途切れさせず深さ優先で統合出力してください。
3. 行種（row_type）: D, A, P, Q, B, E, N, S, T を仕様書に従って適切に付与してください。
4. 表記ルール:
   - 立方メートルは半角の `m3` に変換してください。
   - `"` と `,` はデータに含めないでください（全角 `”` `，` にするか除去）。
   - 通常の1行は `name_lower` / `spec_lower` に入れ、2段書きの上段がある場合のみ `name_upper` 等に入れてください。
   - 判読できない文字は `[判読不明]` または `[判読不明:候補]` としてください。
5. 各要素は `hierarchies`（長さ7の配列）, `layer_no`, `seq_no`, `row_type`,
   `name_lower`, `spec_lower`, `quantity`, `unit`, `unit_price`,
   `note_lower`, `name_upper`, `spec_upper`, `note_upper` を持たせてください。
6. 単位が「か所」「箇所」「個所」「カ所」など読み取れるところは「ヶ所」に統一すること。
"""


@dataclass
class BcsRecord:
    """BCS.CSV の1行（19項目）を表すレコード。"""
    hierarchies: list[str] = field(default_factory=lambda: ["", "", "", "", "", "", ""])
    layer_no: str = ""
    seq_no: str = ""
    row_type: str = "D"
    name_lower: str = ""
    spec_lower: str = ""
    quantity: str = ""
    unit: str = ""
    unit_price: str = ""
    note_lower: str = ""
    name_upper: str = ""
    spec_upper: str = ""
    note_upper: str = ""

    def to_19_fields(self) -> list[str]:
        """必ず19要素のリストにして返す。"""
        h = (self.hierarchies + ["", "", "", "", "", "", ""])[:7]
        return [
            *h,
            self.layer_no,
            self.seq_no,
            self.row_type,
            self.name_lower,
            self.spec_lower,
            self.quantity,
            self.unit,
            self.unit_price,
            self.note_lower,
            self.name_upper,
            self.spec_upper,
            self.note_upper,
        ]


class BcsOcrEngine:
    """Gemini を使ったOCR実行と、BCS.CSV 仕様に基づく整形・書き出しを担当するエンジン。"""

    def __init__(self, spec_md_path: Path = DEFAULT_SPEC_MD_PATH, model: str = MODEL_NAME) -> None:
        self.spec_md_path = Path(spec_md_path)
        self.model = model
        self._client: genai.Client | None = None

    @property
    def client(self) -> genai.Client:
        """初回利用時にのみ GenAI クライアントを生成する（遅延初期化）。"""
        if self._client is None:
            self._client = genai.Client()
        return self._client

    def load_spec_text(self) -> str:
        """仕様書 Markdown を読み込む。"""
        if not self.spec_md_path.exists():
            raise FileNotFoundError(f"仕様書MDが見つかりません: {self.spec_md_path}")
        return self.spec_md_path.read_text(encoding="utf-8")

    @staticmethod
    def sanitize_text(value: Any) -> str:
        """禁止文字（", ,）・改行の除去、m3 統一、CP932 適合化を行う。"""
        if value is None:
            return ""
        text = str(value).strip()
        if not text:
            return ""

        text = text.replace("㎥", "m3").replace("m³", "m3").replace("M3", "m3")
        text = text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ")
        text = text.replace('"', "”").replace(",", "，")
        return text.encode(CSV_ENCODING, errors="replace").decode(CSV_ENCODING)

    @staticmethod
    def split_sjis(text: str, max_bytes: int) -> tuple[str, str]:
        """Shift_JIS 換算で max_bytes 以内の先頭部分と超過部分に分割する。"""
        if not text:
            return "", ""
        used = 0
        idx = 0
        for i, ch in enumerate(text):
            ch_len = len(ch.encode(CSV_ENCODING, errors="replace"))
            if used + ch_len > max_bytes:
                break
            used += ch_len
            idx = i + 1
        return text[:idx], text[idx:]

    @classmethod
    def truncate_sjis(cls, text: str, max_bytes: int) -> str:
        """Shift_JIS 換算で max_bytes 以内に切り詰める。"""
        head, _ = cls.split_sjis(text, max_bytes)
        return head

    @classmethod
    def format_quantity(cls, value: Any) -> str:
        """数量を小数点以下3位まで（最大10バイト）に整形する。空欄は維持する。"""
        if value is None or str(value).strip() == "":
            return ""
        try:
            num = float(str(value).replace(",", "").strip())
            formatted = f"{num:.3f}".rstrip("0").rstrip(".")
            if formatted == "-0":
                formatted = "0"
            return cls.truncate_sjis(formatted, MAX_BYTES["quantity"])
        except ValueError:
            return cls.truncate_sjis(cls.sanitize_text(value), MAX_BYTES["quantity"])

    @classmethod
    def format_unit_price(cls, value: Any) -> str:
        """単価を整数（最大12バイト）に整形する。空欄は維持する。"""
        if value is None or str(value).strip() == "":
            return ""
        try:
            num = round(float(str(value).replace(",", "").strip()))
            return cls.truncate_sjis(str(num), MAX_BYTES["unit_price"])
        except ValueError:
            return cls.truncate_sjis(cls.sanitize_text(value), MAX_BYTES["unit_price"])

    @staticmethod
    def detect_mime_type(image_path: Path) -> str:
        """画像拡張子から MIME タイプを返す。"""
        suffix = image_path.suffix.lower()
        if suffix in {".jpg", ".jpeg"}:
            return "image/jpeg"
        if suffix == ".png":
            return "image/png"
        if suffix == ".webp":
            return "image/webp"
        return "image/jpeg"

    @staticmethod
    def extract_json_array(raw_text: str) -> list[dict[str, Any]]:
        """応答テキストから JSON 配列を抽出する。"""
        cleaned = raw_text.strip()
        fenced = re.search(r"```(?:json)?\s*\n(.*?)```", cleaned, flags=re.DOTALL | re.IGNORECASE)
        if fenced:
            cleaned = fenced.group(1).strip()
        parsed = json.loads(cleaned)
        if not isinstance(parsed, list):
            raise ValueError("Gemini の応答が JSON 配列ではありませんでした。")
        return parsed

    def recognize_raw_items(self, image_paths: list[Path], spec_text: str) -> list[dict[str, Any]]:
        """複数枚の画像と仕様書を Gemini に渡し、構造化 JSON 配列を取得する。"""
        contents: list[object] = []
        total = len(image_paths)

        for idx, img_path in enumerate(image_paths, start=1):
            if not img_path.exists():
                raise FileNotFoundError(f"画像ファイルが見つかりません: {img_path}")
            contents.append(f"[{idx}/{total}ページ目: {img_path.name}]")
            contents.append(
                types.Part.from_bytes(
                    data=img_path.read_bytes(),
                    mime_type=self.detect_mime_type(img_path),
                )
            )

        contents.append(
            "添付した手書き内訳書の画像をOCRし、以下の『BCS.CSV ファイル仕様書』に従って"
            "構造化JSON配列を出力してください。\n\n"
            f"=== BCS.CSV ファイル仕様書 ===\n{spec_text}"
        )
        print("ただいま処理中です...")
        response = self.client.models.generate_content(
            model=self.model,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                temperature=0.1,
                response_mime_type="application/json",
            ),
        )
        return self.extract_json_array(response.text or "[]")

    def build_records(self, raw_items: list[dict[str, Any]]) -> list[BcsRecord]:
        """生データから BcsRecord 列を生成し、文字数超過時は補助行（A行）へ繰り越す。"""
        records: list[BcsRecord] = []

        for item in raw_items:
            row_type = self.sanitize_text(item.get("row_type", "D")).upper()[:1]
            if row_type not in VALID_ROW_TYPES:
                row_type = "D"

            raw_h = item.get("hierarchies") or []
            if not isinstance(raw_h, list):
                raw_h = []
            hierarchies = [
                self.truncate_sjis(
                    self.sanitize_text(raw_h[i]) if i < len(raw_h) else "",
                    MAX_BYTES["hierarchy"],
                )
                for i in range(7)
            ]

            layer_no = self.truncate_sjis(self.sanitize_text(item.get("layer_no", "")), MAX_BYTES["layer_no"])
            seq_no = self.truncate_sjis(self.sanitize_text(item.get("seq_no", "")), MAX_BYTES["seq_no"])

            name_upper = self.truncate_sjis(self.sanitize_text(item.get("name_upper", "")), MAX_BYTES["name_upper"])
            spec_upper = self.truncate_sjis(self.sanitize_text(item.get("spec_upper", "")), MAX_BYTES["spec_upper"])
            note_upper = self.truncate_sjis(self.sanitize_text(item.get("note_upper", "")), MAX_BYTES["note_upper"])

            name_lower, name_overflow = self.split_sjis(
                self.sanitize_text(item.get("name_lower", "")), MAX_BYTES["name_lower"]
            )
            spec_lower, spec_overflow = self.split_sjis(
                self.sanitize_text(item.get("spec_lower", "")), MAX_BYTES["spec_lower"]
            )
            note_lower, note_overflow = self.split_sjis(
                self.sanitize_text(item.get("note_lower", "")), MAX_BYTES["note_lower"]
            )

            if row_type in NO_AMOUNT_ROW_TYPES:
                quantity = ""
                unit = ""
                unit_price = ""
            else:
                quantity = self.format_quantity(item.get("quantity", ""))
                unit = self.truncate_sjis(self.sanitize_text(item.get("unit", "")), MAX_BYTES["unit"])
                unit_price = self.format_unit_price(item.get("unit_price", ""))

            records.append(
                BcsRecord(
                    hierarchies=hierarchies,
                    layer_no=layer_no,
                    seq_no=seq_no,
                    row_type=row_type,
                    name_lower=name_lower,
                    spec_lower=spec_lower,
                    quantity=quantity,
                    unit=unit,
                    unit_price=unit_price,
                    note_lower=note_lower,
                    name_upper=name_upper,
                    spec_upper=spec_upper,
                    note_upper=note_upper,
                )
            )

            # 下段超過分は次行の補助行（A行）の上段へ格納
            if name_overflow or spec_overflow or note_overflow:
                records.append(
                    BcsRecord(
                        hierarchies=hierarchies.copy(),
                        layer_no=layer_no,
                        seq_no=seq_no,
                        row_type="A",
                        name_upper=self.truncate_sjis(name_overflow, MAX_BYTES["name_upper"]),
                        spec_upper=self.truncate_sjis(spec_overflow, MAX_BYTES["spec_upper"]),
                        note_upper=self.truncate_sjis(note_overflow, MAX_BYTES["note_upper"]),
                    )
                )

        return records

    def write_csv(self, records: list[BcsRecord], output_csv_path: Path) -> Path:
        """19項目・カンマ区切り・引用符なし・CP932・CRLF で CSV を書き出す。"""
        output_csv_path = Path(output_csv_path)
        output_csv_path.parent.mkdir(parents=True, exist_ok=True)

        lines: list[str] = []
        for rec in records:
            fields = rec.to_19_fields()
            if not any(f.strip() for f in fields):
                continue
            lines.append(",".join(fields))

        csv_text = CSV_LINE_ENDING.join(lines)
        if lines:
            csv_text += CSV_LINE_ENDING

        output_csv_path.write_bytes(csv_text.encode(CSV_ENCODING, errors="replace"))
        return output_csv_path


class BcsOcrFacade:
    """
    OCR 処理の窓口となるファサードクラス。
    「画像リストを渡す -> OCR実行 -> TEMPフォルダに中間CSVを保存」までを1メソッドで提供する。
    """

    def __init__(
        self,
        spec_md_path: Path = DEFAULT_SPEC_MD_PATH,
        model: str = MODEL_NAME
    ) -> None:
        self.engine = BcsOcrEngine(spec_md_path=spec_md_path, model=model)
        self.temp_dir = BASE_DIR
        self.temp_dir.mkdir(parents=True, exist_ok=True)

    def run_ocr_to_temp_csv(
        self,
        image_paths: list[Path],
        temp_filename: str = "BCS_temp.CSV",
    ) -> Path:
        """
        画像パスのリストを受け取り、OCRを実行して TEMP フォルダ内の CSV パスを返す。
        """
        if not image_paths:
            raise ValueError("画像ファイルが1件も指定されていません。")

        normalized_paths = [Path(p) for p in image_paths]
        spec_text = self.engine.load_spec_text()
        raw_items = self.engine.recognize_raw_items(normalized_paths, spec_text)
        records = self.engine.build_records(raw_items)

        temp_csv_path = self.temp_dir / temp_filename
        return self.engine.write_csv(records, temp_csv_path)