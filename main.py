"""
全体のワークフローを実行するエントリーポイント。
1. 画像選択（tkinter.filedialog）
2. OCR実行 & TEMPフォルダへカンマ区切りCSVを一時保存（BcsOcrFacade）
3. 成果物保存先選択（tkinter.filedialog） & 保存
"""

import logging
from pathlib import Path
from bcs_ocr import BcsOcrFacade, DEFAULT_SPEC_MD_PATH
from image_selector import select_jpeg_files
from save_selector import choose_output_csv_path, save_temp_csv_to_destination

BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = BASE_DIR / "logs"
LOG_FILE_PATH = LOG_DIR / "error.log"


def setup_logger() -> logging.Logger:
    """エラーログをファイルおよびコンソールへ出力するロガーを初期化する。"""
    LOG_DIR.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger("bcs_ocr_workflow")
    logger.setLevel(logging.DEBUG)

    # 重複ハンドラ防止
    if not logger.handlers:
        file_handler = logging.FileHandler(LOG_FILE_PATH, encoding="utf-8")
        file_handler.setLevel(logging.ERROR)
        file_formatter = logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
        )
        file_handler.setFormatter(file_formatter)

        stream_handler = logging.StreamHandler()
        stream_handler.setLevel(logging.INFO)
        stream_formatter = logging.Formatter("%(message)s")
        stream_handler.setFormatter(stream_formatter)

        logger.addHandler(file_handler)
        logger.addHandler(stream_handler)

    return logger


logger = setup_logger()


def main() -> None:
    # 1. 画像ファイルを選択
    image_paths = select_jpeg_files(initial_dir=BASE_DIR / "samples")
    if not image_paths:
        logger.info("画像選択がキャンセルされたため終了します。")
        return
    logger.info(
        f"選択された画像 ({len(image_paths)}枚): {[p.name for p in image_paths]}")

    # 2. OCRを実行し、一度 TEMP フォルダへ CSV を保存

    # 2-1 選択した画像ファイルをOCR実行ファイルに渡す
    facade = BcsOcrFacade(spec_md_path=DEFAULT_SPEC_MD_PATH)

    # 2-2 結果のCSVを受け取る
    temp_csv_path = facade.run_ocr_to_temp_csv(image_paths=image_paths)
    logger.info(f"TEMPフォルダに一時保存しました: {temp_csv_path}")

    # 3. 成果物の保存先を選択して保存
    dest_csv_path = choose_output_csv_path(
        default_filename="BCS.CSV",
        initial_dir=BASE_DIR / "output",
    )
    if dest_csv_path is None:
        logger.info("保存先選択がキャンセルされました")
    else:
        final_path = save_temp_csv_to_destination(temp_csv_path, dest_csv_path)
        logger.info(f"成果物を保存しました: {final_path}")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logger.exception("ワークフロー実行中に予期しないエラーが発生しました。")
        raise
