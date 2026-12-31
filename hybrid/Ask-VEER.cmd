@echo off
setlocal
cd /d "%~dp0"
set "PYTHONUTF8=1"
docker image inspect veer-hybrid:1.0 >nul 2>nul
if errorlevel 1 (
  docker build --network none --pull=false -t veer-hybrid:1.0 .
  if errorlevel 1 exit /b 2
)
if "%~1"=="" (
  python -B ask_veer.py --cluster
  pause
) else (
  python -B ask_veer.py %*
)
