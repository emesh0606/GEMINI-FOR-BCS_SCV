"""
tkinter.filedialog を使って OCR 対象の JPEG 画像を選択するモジュール。
"""

from pathlib import Path
import tkinter as tk
from tkinter import filedialog


def select_jpeg_files(initial_dir: Path | None = None) -> list[Path]:
    """
    ファイル選択ダイアログを開き、選択された JPEG ファイルの Path リストを返す。
    キャンセルされた場合は空リストを返す。
    """
    root = tk.Tk()
    root.withdraw()          # メインウィンドウは表示しない
    root.attributes("-topmost", True)  # ダイアログを前面に出す

    try:
        selected = filedialog.askopenfilenames(
            title="OCRする手書き書類（JPEG）を選択してください（複数選択可）",
            initialdir=str(initial_dir) if initial_dir and initial_dir.exists() else None,
            filetypes=[
                ("JPEG画像", "*.jpg *.jpeg *.JPG *.JPEG"),
                ("すべてのファイル", "*.*"),
            ],
        )
    finally:
        root.destroy()

    return [Path(p) for p in selected]