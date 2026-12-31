@echo off
setlocal
cd /d "%~dp0"
python -B verify.py --full
if errorlevel 1 (
  pause
  exit /b 1
)
pause
