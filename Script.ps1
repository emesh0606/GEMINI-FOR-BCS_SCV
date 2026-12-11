# スクリプトのあるディレクトリに移動
Set-Location $PSScriptRoot

# 仮想環境のアクティベート
.venv\Scripts\Activate.ps1

# Pythonの実行
python main.py

#スクリプトを終了
deactivate