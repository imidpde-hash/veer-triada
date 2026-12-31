@echo off
setlocal
cd /d "%~dp0"
docker compose -p veer-triada-stand stop
if errorlevel 1 pause
