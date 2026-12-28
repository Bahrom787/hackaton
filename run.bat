@echo off
rem run.bat demo - the same app on synthetic data
cd /d %~dp0
if /i "%~1"=="demo" set "DEMO_MODE=1"
if /i "%~1"=="demo" set "DATA_DIR=data/demo"
pip install -r requirements.txt
if not exist frontend\dist (cd frontend && call npm install && call npm run build && cd ..)
uvicorn backend.main:app --host 0.0.0.0 --port 8000
