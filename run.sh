#!/usr/bin/env bash
# Запуск ClickGuard AI: собирает frontend (если нужно) и поднимает backend на http://localhost:8000
# ./run.sh demo — то же на синтетических данных
set -e
cd "$(dirname "$0")"
if [ "$1" = "demo" ]; then export DEMO_MODE=1 DATA_DIR=data/demo; fi
pip install -r requirements.txt
if [ ! -d frontend/dist ]; then (cd frontend && npm install && npm run build); fi
uvicorn backend.main:app --host 0.0.0.0 --port 8000
