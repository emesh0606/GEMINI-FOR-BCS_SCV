"""
全体のワークフローを実行するエントリーポイント。
1. 画像選択（tkinter.filedialog）
2. OCR実行 & TEMPフォルダへカンマ区切りCSVを一時保存（BcsOcrFacade）
3. 成果物保存先選択（tkinter.filedialog） & 保存
"""

from pathlib import Path
from bcs_ocr import BcsOcrFacade, DEFAULT_SPEC_MD_PATH
from image_selector import select_jpeg_files
from save_selector import choose_output_csv_path, save_temp_csv_to_destination
import shutil

BASE_DIR = Path(__file__).resolve().parent


def main() -> None:
    # 1. 画像ファイルを選択
    image_paths = select_jpeg_files(initial_dir=BASE_DIR / "samples")
    if not image_paths:
        print("画像選択がキャンセルされたため終了します。")
        return
    print(f"選択された画像 ({len(image_paths)}枚): {[p.name for p in image_paths]}")

    # 2. OCRを実行し、一度 TEMP フォルダへ CSV を保存
    
    # 2-1 選択した画像ファイルをOCR実行ファイルに渡す
    facade = BcsOcrFacade(spec_md_path=DEFAULT_SPEC_MD_PATH)
    
    # 2-2 結果のCSVを受け取る
    temp_csv_path = facade.run_ocr_to_temp_csv(image_paths=image_paths)
    print(f"TEMPフォルダに一時保存しました: {temp_csv_path}")

    # 3. 成果物の保存先を選択して保存
    dest_csv_path = choose_output_csv_path(
        default_filename="BCS.CSV",
        initial_dir=BASE_DIR / "output",
    )
    if dest_csv_path is None:
        print(f"保存先選択がキャンセルされました")
    else:
        final_path = save_temp_csv_to_destination(temp_csv_path, dest_csv_path)
        print(f"成果物を保存しました: {final_path}")


if __name__ == "__main__":
    main()