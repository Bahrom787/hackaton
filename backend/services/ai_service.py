"""AI API integration (OpenAI-compatible chat/completions). Keys come from env only.
Retries, rate-limit, file cache and a deterministic fallback so the core pipeline never depends on the API."""
from __future__ import annotations
import hashlib, json, logging, os, time, threading
from pathlib import Path
import httpx

from .data_loader import ROOT

log = logging.getLogger("clickguard")
CACHE = ROOT / "outputs" / "ai_cache"
CACHE.mkdir(parents=True, exist_ok=True)
_lock = threading.Lock()
_last_call = [0.0]
STATE = {"last_error": None, "calls": 0, "cache_hits": 0}

SYSTEM = ("Ты аналитик антифрод-службы платёжного сервиса Click. Отвечай только на основе переданных фактов, "
          "не выдумывай данные. Отвечай строго JSON без markdown.")


def config():
    return {"url": os.getenv("AI_API_URL", "").rstrip("/"), "key": os.getenv("AI_API_KEY", ""),
            "model": os.getenv("AI_MODEL", "gpt-4o-mini"), "min_interval": float(os.getenv("AI_MIN_INTERVAL", "0.5"))}


def status():
    c = config()
    return {"configured": bool(c["url"] and c["key"]), "model": c["model"], "url_host": c["url"].split("/")[2] if "//" in c["url"] else "",
            "key_set": bool(c["key"]), **STATE}


def _cache_file(messages: list[dict]) -> Path:
    key = hashlib.sha256(json.dumps([config()["model"], messages], ensure_ascii=False, default=str).encode()).hexdigest()[:24]
    return CACHE / f"{key}.json"


def _cached(messages: list[dict]) -> str | None:
    f = _cache_file(messages)
    return json.loads(f.read_text())["content"] if f.exists() else None


def _call(messages: list[dict], max_tokens=600) -> str | None:
    c = config()
    f = _cache_file(messages)
    if f.exists():
        STATE["cache_hits"] += 1
        return json.loads(f.read_text())["content"]
    if not (c["url"] and c["key"]):
        return None
    if f.exists():
        STATE["cache_hits"] += 1
        return json.loads(f.read_text())["content"]
    url = c["url"] if c["url"].endswith("/chat/completions") else c["url"] + "/chat/completions"
    for attempt in range(3):
        with _lock:
            wait = c["min_interval"] - (time.time() - _last_call[0])
            if wait > 0:
                time.sleep(wait)
            _last_call[0] = time.time()
        try:
            r = httpx.post(url, headers={"Authorization": f"Bearer {c['key']}"}, timeout=40,
                           json={"model": c["model"], "messages": messages, "temperature": 0.1, "max_tokens": max_tokens})
            if r.status_code == 429 or r.status_code >= 500:
                raise httpx.HTTPStatusError(f"HTTP {r.status_code}", request=r.request, response=r)
            r.raise_for_status()
            content = r.json()["choices"][0]["message"]["content"]
            f.write_text(json.dumps({"content": content}, ensure_ascii=False))
            STATE["calls"] += 1
            STATE["last_error"] = None
            return content
        except Exception as e:  # noqa
            STATE["last_error"] = str(e)[:200]
            log.warning("AI API error (attempt %d): %s", attempt + 1, e)
            time.sleep(1.5 * (attempt + 1))
    return None


def _parse(content: str | None):
    if not content:
        return None
    s = content.strip().strip("`")
    if s.startswith("json"):
        s = s[4:]
    i, j = s.find("{"), s.rfind("}")
    try:
        return json.loads(s[i:j + 1])
    except Exception:
        return None


def _action(level):
    return {"suspicious": "Заблокировать операцию и связаться с клиентом", "review": "Запросить подтверждение по SMS/Push",
            "low": "Разрешить, записать в журнал"}[level]


def fallback_explanation(facts: dict) -> dict:
    reasons = facts.get("reasons", [])
    parts = [r["description"] for r in reasons] or ["Существенных отклонений от обычного поведения не выявлено"]
    txt = (f"Risk Score {facts['risk_score']:.0f}/100. Сумма {facts['amount']:,.0f} сум "
           f"(обычная сумма клиента ≈ {facts.get('client_median', 0):,.0f}). Причины: " + "; ".join(parts) + ".").replace(",", " ")
    return {"transaction_id": facts["transaction_id"], "risk_score": facts["risk_score"], "risk_level": facts["risk_level"],
            "is_fraud": int(facts["risk_level"] == "suspicious"), "confidence": round(min(0.99, 0.5 + facts["risk_score"] / 200), 2),
            "explanation": txt, "detected_anomalies": [r["code"] for r in reasons],
            "recommended_action": _action(facts["risk_level"]), "source": "local-rules"}


def _explain_msgs(facts: dict) -> list[dict]:
    prompt = ("Объясни решение антифрод-системы по операции. Факты (JSON):\n" + json.dumps(facts, ensure_ascii=False, default=str) +
              "\nВерни JSON с полями: transaction_id, risk_score, risk_level, is_fraud, confidence (0..1), explanation (2-4 предложения "
              "на русском, только по фактам), detected_anomalies (список кодов), recommended_action. "
              "Не меняй risk_score и risk_level, можешь скорректировать confidence.")
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]


def _merge(facts: dict, data) -> dict | None:
    base = fallback_explanation(facts)
    if not data or "explanation" not in data:
        return None
    base.update({k: data[k] for k in ("explanation", "confidence", "recommended_action", "detected_anomalies") if k in data})
    base["source"] = "ai"
    return base


def explain_transaction(facts: dict) -> dict:
    """AI explanation (JSON) with local fallback; the AI cannot change score/level."""
    return _merge(facts, _parse(_call(_explain_msgs(facts)))) or fallback_explanation(facts)


def cached_explanation(facts: dict) -> dict | None:
    return _merge(facts, _parse(_cached(_explain_msgs(facts))))


def _complaint_msgs(c: dict) -> list[dict]:
    facts = {k: c[k] for k in ("complaint_id", "text", "client_median_amount", "schemes")}
    facts["related"] = [{k: x[k] for k in ("transaction_id", "timestamp", "amount", "type", "status", "risk_score", "counterparty")}
                        for x in c["related"][:8]]
    prompt = ("Проанализируй жалобу клиента и связанные с ней операции. Факты:\n" + json.dumps(facts, ensure_ascii=False, default=str) +
              "\nВерни JSON: scheme (кратко тип схемы), summary (2-3 предложения), likely_fraud_transactions (список transaction_id "
              "только из переданных), features (список признаков для поиска похожих случаев).")
    return [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]


def cached_complaint(c: dict) -> dict | None:
    data = _parse(_cached(_complaint_msgs(c)))
    if data:
        data["source"] = "ai"
    return data


def analyze_complaint(c: dict) -> dict:
    data = _parse(_call(_complaint_msgs(c)))
    if data:
        ids = {r["transaction_id"] for r in c["related"]}
        data["likely_fraud_transactions"] = [t for t in data.get("likely_fraud_transactions", []) if t in ids]
        data["source"] = "ai"
        return data
    return {"scheme": ", ".join(s["description"] for s in c["schemes"]) or "не определена",
            "summary": f"Найдено {len(c['related'])} операций с повышенным риском за 30 дней до жалобы; "
                       f"модель пометила {c['found_by_model']} как мошеннические.",
            "likely_fraud_transactions": [r["transaction_id"] for r in c["related"] if r["is_fraud"]],
            "features": [s["code"] for s in c["schemes"]], "source": "local-rules"}


def chat(question: str, context: dict) -> dict:
    prompt = ("Контекст — реальные результаты анализа (JSON):\n" + json.dumps(context, ensure_ascii=False, default=str)[:12000] +
              f"\n\nВопрос аналитика: {question}\nОтветь на русском, только по контексту; если данных нет — скажи об этом. "
              "Верни JSON: {\"answer\": \"...\"}")
    data = _parse(_call([{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}], max_tokens=900))
    if data and "answer" in data:
        return {"answer": data["answer"], "source": "ai"}
    return {"answer": None, "source": "local-rules"}
