"""AI API integration (OpenAI-compatible chat/completions). Keys come from env only.
Retries, rate-limit, file cache and a deterministic fallback so the core pipeline never depends on the API."""
from __future__ import annotations
import hashlib
import re, json, logging, os, time, threading
from collections import deque
from pathlib import Path
import httpx

from .datasets import OUT

log = logging.getLogger("clickguard")
CACHE = OUT / "ai_cache"
CACHE.mkdir(parents=True, exist_ok=True)
_lock = threading.Lock()
_last_call = [0.0]
_recent_calls: deque[float] = deque()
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


def _within_budget() -> bool:
    """Не больше AI_MAX_CALLS_PER_HOUR платных вызовов в час на весь сервер (0 — без ограничения). Вызывать под _lock."""
    limit = int(os.getenv("AI_MAX_CALLS_PER_HOUR", "300"))
    now = time.time()
    while _recent_calls and now - _recent_calls[0] > 3600:
        _recent_calls.popleft()
    if limit and len(_recent_calls) >= limit:
        STATE["last_error"] = f"Достигнут лимит AI_MAX_CALLS_PER_HOUR={limit}"
        return False
    _recent_calls.append(now)
    return True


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
    url = c["url"] if c["url"].endswith("/chat/completions") else c["url"] + "/chat/completions"
    for attempt in range(3):
        with _lock:
            if not _within_budget():
                return None     # ответ построится локально по данным анализа
            wait = c["min_interval"] - (time.time() - _last_call[0])
            if wait > 0:
                time.sleep(wait)
            _last_call[0] = time.time()
        try:
            r = httpx.post(url, headers={"Authorization": f"Bearer {c['key']}"}, timeout=float(os.getenv("AI_TIMEOUT", "20")),
                           json={"model": c["model"], "messages": messages, "temperature": 0.1, "max_tokens": max_tokens})
            if r.status_code == 429 or r.status_code >= 500:
                raise httpx.HTTPStatusError(f"HTTP {r.status_code}", request=r.request, response=r)
            r.raise_for_status()
            content = r.json()["choices"][0]["message"]["content"]
            f.write_text(json.dumps({"content": content}))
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
    if facts.get("p2p_capped"):
        txt += (" Получатель не связан с сетью дропов и не пересылает деньги дальше, поэтому перевод не блокируется: "
                "достаточно подтверждения клиента по SMS.")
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


_NUM = re.compile(r"\d[\d\s\u00a0]*(?:[.,]\d+)?")


def _fact_numbers(facts) -> list[float]:
    out = []

    def walk(v):
        if isinstance(v, bool) or v is None:
            return
        if isinstance(v, (int, float)):
            out.append(float(v))
        elif isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, (list, tuple)):
            for x in v:
                walk(x)
        elif isinstance(v, str):
            for m in _NUM.findall(v):
                try:
                    out.append(float(m.replace(" ", "").replace("\u00a0", "").replace(",", ".")))
                except ValueError:
                    pass
    walk(facts)
    return out


_NUM_U = re.compile(r"(\d[\d\s\u00a0]*(?:[.,]\d+)?)\s*(млрд|млн|тыс|mln|mlrd|ming)?", re.I)
_MULT = {"тыс": 1e3, "ming": 1e3, "млн": 1e6, "mln": 1e6, "млрд": 1e9, "mlrd": 1e9}


def grounded(text: str, facts: dict) -> bool:
    """Каждое число в тексте AI (≥ 100 или с множителем тыс./млн/млрд) должно совпадать с фактом операции
    с точностью 3–5%. Иначе объяснение считается выдуманным и заменяется локальным."""
    allowed = _fact_numbers(facts) + [100.0, 24.0]   # шкала Risk Score и сутки
    for num, unit in _NUM_U.findall(text or ""):
        raw = num.replace(" ", "").replace("\u00a0", "").replace(",", ".").strip(".")
        try:
            x = float(raw)
        except ValueError:
            continue
        if unit:
            x *= _MULT[unit.lower()]
        elif x < 100:
            continue
        tol = 0.05 if unit else 0.03
        if not any(abs(x - a) <= tol * max(abs(a), 1) for a in allowed):
            return False
    return True


def _merge(facts: dict, data) -> dict | None:
    base = fallback_explanation(facts)
    if not data or not isinstance(data.get("explanation"), str) or not data["explanation"].strip():
        return None
    if not grounded(data["explanation"], facts):
        STATE["last_error"] = "AI-объяснение отклонено: числа не совпадают с фактами операции"
        STATE["rejected"] = STATE.get("rejected", 0) + 1
        return None
    known = {r["code"] for r in facts.get("reasons", [])} | set(base.get("detected_anomalies", []))
    base["explanation"] = data["explanation"].strip()
    if isinstance(data.get("recommended_action"), str) and data["recommended_action"].strip():
        base["recommended_action"] = data["recommended_action"].strip()
    try:
        base["confidence"] = round(min(max(float(data.get("confidence", base["confidence"])), 0.0), 1.0), 2)
    except (TypeError, ValueError):
        pass
    an = [a for a in data.get("detected_anomalies", []) if isinstance(a, str) and a in known]
    base["detected_anomalies"] = an or base["detected_anomalies"]
    base["source"] = "ai"   # risk_score / risk_level / is_fraud остаются от локальной модели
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
    if data and isinstance(data.get("answer"), str) and data["answer"].strip():
        if grounded(data["answer"], {"context": context, "question": question}):
            return {"answer": data["answer"].strip(), "source": "ai"}
        STATE["last_error"] = "Ответ AI отклонён: числа не совпадают с данными backend"
        STATE["rejected"] = STATE.get("rejected", 0) + 1
    return {"answer": None, "source": "local-rules"}
