@echo off
setlocal
cd /d "%~dp0"
python -B run.py %*
set "status=%errorlevel%"
if not "%status%"=="0" echo For standalone Python, run: python -B run.py --engine python
if "%~1"=="" pause
exit /b %status%
