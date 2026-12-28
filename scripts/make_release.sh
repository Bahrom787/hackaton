#!/usr/bin/env bash
# Сборка архива для сдачи организаторам: код, ноутбук, итоговый CSV, README, зависимости, .env.example.
# Запуск из корня проекта: bash scripts/make_release.sh   → ../clickguard-ai_submission.zip
set -e
cd "$(dirname "$0")/.."
TEAM=$(python3 -c "from backend.config import load_settings; print(load_settings().get('team','clickguard'))")
for s in 2 1; do [ -f "outputs/team_${TEAM}_stage${s}.csv" ] && python3 scripts/check_submission.py "outputs/team_${TEAM}_stage${s}.csv" "$s" | tail -1; done
[ -f "outputs/team_${TEAM}_stage2.csv" ] || echo "ВНИМАНИЕ: outputs/team_${TEAM}_stage2.csv ещё нет — сначала обработайте этап 2 (scripts/check_stage2.py --run)"
NAME=clickguard-ai_submission
OUT="$(cd .. && pwd)/${NAME}.zip"
rm -f "$OUT"
zip -rq "$OUT" . -x "data/demo/*" "outputs/demo/*" "frontend/node_modules/*" "scratch/*" "*/__pycache__/*" ".env" ".venv/*" "venv/*" "outputs/ai_cache/*" "outputs/app_state.db" "outputs/errors.log" "outputs/settings.json" "outputs/*.parquet" "outputs/experiments/*" ".git/*" "backup/*" "outputs/team_badname_*"
cp outputs/team_${TEAM}_stage*.csv "$(dirname "$OUT")/" 2>/dev/null || true
echo "Готово: $OUT ($(du -h "$OUT" | cut -f1))"
