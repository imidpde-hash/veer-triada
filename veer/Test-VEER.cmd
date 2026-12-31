@echo off
setlocal
cd /d "%~dp0"
if exist "release\veer\test_task.py" cd /d "release\veer"
python -B test_task.py --full
if errorlevel 1 (
  pause
  exit /b 1
)
pause
