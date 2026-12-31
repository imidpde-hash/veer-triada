@echo off
setlocal
cd /d "%~dp0"
docker compose -p veer-triada-stand up --build -d --wait --wait-timeout 75
if errorlevel 1 (
  echo Docker failed. For offline mode use python -B app.py
  pause
  exit /b 1
)
start "" "http://127.0.0.1:8766/"
