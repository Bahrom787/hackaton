@echo off
rem run.bat demo - the same app on synthetic data
rem Only this computer can open it by default. To show it on the network: set HOST=0.0.0.0 and API_TOKEN=your-password first
cd /d %~dp0
if /i "%~1"=="demo" set "DEMO_MODE=1"
if /i "%~1"=="demo" set "DATA_DIR=data/demo"
pip install -r requirements.txt
if not exist frontend\dist (cd frontend && call npm install && call npm run build && cd ..)
if not defined HOST set "HOST=127.0.0.1"
if not defined PORT set "PORT=8000"
uvicorn backend.main:app --host %HOST% --port %PORT%
