@echo off
cd /d "%~dp0"
if exist "venv\Scripts\python.exe" (
  "venv\Scripts\python.exe" pipeline.py %*
) else (
  python pipeline.py %*
)
echo.
pause
