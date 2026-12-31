@echo off
setlocal
cd /d "%~dp0"
if exist "release\veer\control.py" cd /d "release\veer"
python -B control.py stop
if errorlevel 1 (
  pause
  exit /b 1
)
