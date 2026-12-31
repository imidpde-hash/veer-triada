@echo off
setlocal
cd /d "%~dp0"
if exist "release\veer\control.py" cd /d "release\veer"
python -B control.py start --open
if errorlevel 1 (
  echo Start Docker Desktop and try again. See README.md for offline mode.
  pause
  exit /b 1
)
