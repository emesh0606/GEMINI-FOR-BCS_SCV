"""
tkinter.filedialog を使って成果物（BCS.CSV）の保存先を選び、
TEMP フォルダの中間 CSV を指定先へ保存するモジュール。
"""

from pathlib import Path
import shutil
import tkinter as tk
from tkinter import filedialog


def choose_output_csv_path(
    default_filename: str = "BCS.CSV",
    initial_dir: Path | None = None,
) -> Path | None:
    """
    保存先選択ダイアログを開き、保存先の Path を返す。
    キャンセルされた場合は None を返す。
    """
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)

    try:
        chosen = filedialog.asksaveasfilename(
            title="BCS.CSV の保存先を指定してください",
            initialdir=str(initial_dir) if initial_dir and initial_dir.exists() else None,
            initialfile=default_filename,
            defaultextension=".CSV",
            filetypes=[
                ("CSVファイル", "*.csv *.CSV"),
                ("すべてのファイル", "*.*"),
            ],
        )
    finally:
        root.destroy()

    if not chosen:
        return None
    return Path(chosen)


def save_temp_csv_to_destination(temp_csv_path: Path, dest_csv_path: Path) -> Path:
    """TEMP フォルダの中間 CSV を指定された保存先へコピー保存する。"""
    temp_csv_path = Path(temp_csv_path)
    dest_csv_path = Path(dest_csv_path)

    if not temp_csv_path.exists():
        raise FileNotFoundError(f"TEMP の中間CSVが見つかりません: {temp_csv_path}")

    #親フォルダが存在場合には自動で作成する
    dest_csv_path.parent.mkdir(parents=True, exist_ok=True)
    #もとのメタデータを保持したまま移動する
    shutil.copy2(temp_csv_path, dest_csv_path)
    return dest_csv_path