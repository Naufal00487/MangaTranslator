@echo off
rem Pakai virtual environment terpisah (venv_zyddnys) supaya tidak bentrok dengan MangaTranslator.
cd /d "%~dp0"
if exist "venv_zyddnys\Scripts\python.exe" (
  "venv_zyddnys\Scripts\python.exe" pipeline.py --engine zyddnys %*
) else (
  python pipeline.py --engine zyddnys %*
)
echo.
pause
