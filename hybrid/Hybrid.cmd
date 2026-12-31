@echo off
setlocal
cd /d "%~dp0"
docker image inspect veer-hybrid:1.0 >nul 2>nul
if errorlevel 1 (
  docker build --network none --pull=false -t veer-hybrid:1.0 .
  if errorlevel 1 exit /b 2
)
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges --pids-limit 32 --memory 512m --pull=never -i veer-hybrid:1.0 %*
set "status=%errorlevel%"
if "%~1"=="" pause
exit /b %status%
