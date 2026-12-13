"""Проверка AI API организаторов перед защитой (ничего не меняет в проекте).
1) впишите в .env: AI_API_URL, AI_API_KEY, AI_MODEL   2) python scripts/check_ai.py
Скрипт делает один запрос к OpenAI-совместимому /chat/completions и, если сервер запущен, одно объяснение через backend."""
import json, os, sys, time
from pathlib import Path
import httpx
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
url, key, model = os.getenv("AI_API_URL", "").rstrip("/"), os.getenv("AI_API_KEY", ""), os.getenv("AI_MODEL", "gpt-4o-mini")
print(f"AI_API_URL = {url or '— не задан'}\nAI_API_KEY = {'задан (' + key[:4] + '…' + key[-2:] + ')' if key else '— не задан'}\nAI_MODEL   = {model}")
if not (url and key):
    sys.exit("\nКлюч не задан: проект работает в резервном режиме (локальные объяснения). Впишите значения в .env.")
endpoint = url if url.endswith("/chat/completions") else url + "/chat/completions"
print(f"\nЗапрос: POST {endpoint}")
t0 = time.time()
try:
    r = httpx.post(endpoint, headers={"Authorization": f"Bearer {key}"}, timeout=30,
                   json={"model": model, "temperature": 0, "max_tokens": 60,
                         "messages": [{"role": "user", "content": 'Ответь строго JSON: {"ok": true}'}]})
except Exception as e:
    sys.exit(f"Нет соединения: {e}\nПроверьте адрес и интернет. Проект продолжит работать в резервном режиме.")
dt = time.time() - t0
print(f"HTTP {r.status_code}, {dt:.1f} с")
if r.status_code == 401 or r.status_code == 403:
    sys.exit("Ключ отклонён (401/403): проверьте AI_API_KEY.")
if r.status_code == 404:
    sys.exit("Адрес не найден (404): AI_API_URL должен быть базой OpenAI-совместимого API, например https://host/v1")
if r.status_code >= 400:
    sys.exit(f"Ошибка API: {r.text[:300]}")
try:
    content = r.json()["choices"][0]["message"]["content"]
except Exception:
    sys.exit(f"Ответ не в формате OpenAI chat/completions: {r.text[:300]}\nНужен OpenAI-совместимый endpoint (так работают OpenAI, OpenRouter, Groq, DeepSeek, Gemini и Claude через OpenAI-совместимый режим).")
print(f"Ответ модели: {content[:120]!r}")
print("OK: AI API подключается. Перезапустите backend, чтобы он прочитал .env.")
try:
    h = httpx.get("http://localhost:8000/api/health", timeout=5).json()
    print(f"\nBackend: AI configured = {h['ai']['configured']}, model = {h['ai']['model']}")
    e = httpx.post("http://localhost:8000/api/ai/explain", json={"transaction_id": httpx.get("http://localhost:8000/api/transactions", params={"level": "suspicious", "size": 1}, timeout=30).json()["items"][0]["transaction_id"]}, timeout=90).json()
    print(f"Объяснение через backend: source = {e['source']} (ai — от модели, local-rules — резерв)\n  {e['explanation'][:200]}")
    if e["source"] != "ai":
        h = httpx.get("http://localhost:8000/api/health", timeout=5).json()
        print(f"  last_error: {h['ai'].get('last_error')}")
except Exception as ex:
    print(f"\nBackend не запущен или недоступен ({ex.__class__.__name__}) — проверка через backend пропущена.")
