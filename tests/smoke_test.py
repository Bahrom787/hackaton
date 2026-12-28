"""Сквозной тест работающего backend: все эндпоинты, фильтры, Click/SSE, подтверждение/отклонение, CSV.
Запуск: сервер на :8000 (uvicorn backend.main:app), затем  python tests/smoke_test.py [base_url]
DEMO_MODE и DATA_DIR должны быть такими же, как у сервера."""
from __future__ import annotations
import io
import json
import sys
import threading
from pathlib import Path

import httpx
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.services.datasets import DATA, DEMO  # noqa: E402

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000"
c = httpx.Client(base_url=BASE, timeout=60)
results: list[tuple[str, bool, str]] = []


def check(name, cond, info=""):
    results.append((name, bool(cond), str(info)[:160]))


def get(path, **kw):
    r = c.get(path, **kw)
    check(f"GET {path}", r.status_code == 200, r.status_code if r.status_code != 200 else "")
    return r


def post(path, body=None, expect=200):
    r = c.post(path, json=body or {})
    check(f"POST {path}", r.status_code == expect, f"{r.status_code} {r.text[:120]}" if r.status_code != expect else "")
    return r


h = get("/api/health").json()
check("health loaded", h["loaded"] and h["rows"] > 0, h)
check("same dataset as server", h["demo"] == DEMO, h["demo"])
if DEMO:    # в демо видно, что данные синтетические, и посторонние файлы не принимаются
    check("demo badge", "все данные синтетические" in c.get("/").text)
    up = c.post("/api/upload", data={"stage": "2"}, files={"files": ("clients.csv", b"client_id\n")})
    check("demo upload blocked", up.status_code == 409, up.status_code)
d = get("/api/dashboard").json()
check("dashboard levels sum", d["safe"] + d["review"] + d["suspicious"] == d["total_tx"])
check("dashboard charts", all(len(d[k]) > 0 for k in ["by_day", "by_hour", "by_type", "risk_hist", "anomalies"]))
check("dashboard csv check", d["check"]["valid"], d["check"])

# transactions: filters / sort / pagination
t = get("/api/transactions", params={"size": 5}).json()
check("tx total", t["total"] == d["total_tx"])
scores = [x["risk_score"] for x in t["items"]]
check("tx default sort desc", scores == sorted(scores, reverse=True))
f = get("/api/transactions", params={"level": "suspicious", "size": 200}).json()
check("filter level", f["total"] == d["suspicious"] and all(x["risk_level"] == "suspicious" for x in f["items"]))
f = get("/api/transactions", params={"type": "p2p", "status": "failed", "size": 50}).json()
check("filter type+status", all(x["type"] == "p2p" and x["status"] == "failed" for x in f["items"]))
f = get("/api/transactions", params={"min_amount": 1_000_000, "max_amount": 2_000_000, "size": 50}).json()
check("filter amount", all(1_000_000 <= x["amount"] <= 2_000_000 for x in f["items"]))
DAY = d["by_day"][len(d["by_day"]) // 2]["date"]
f = get("/api/transactions", params={"date_from": DAY, "date_to": DAY, "size": 50}).json()
check("filter period", f["total"] > 0 and all(x["timestamp"].startswith(DAY) for x in f["items"]))
f = get("/api/transactions", params={"sort": "amount", "order": "asc", "size": 20}).json()
a = [x["amount"] for x in f["items"]]
check("sort amount asc", a == sorted(a))
p2 = get("/api/transactions", params={"page": 2, "size": 5}).json()
check("pagination", p2["items"][0]["transaction_id"] != t["items"][0]["transaction_id"])
tid = t["items"][0]["transaction_id"]
q = get("/api/transactions", params={"q": tid}).json()
check("search by id", q["total"] >= 1 and q["items"][0]["transaction_id"] == tid)
cid = t["items"][0]["client_id"]
q = get("/api/transactions", params={"client": cid, "size": 200}).json()
check("search by client", all(cid in (x["client_id"], x["cp"]) for x in q["items"]))
r = get("/api/transactions/export", params={"level": "suspicious"})
ex = pd.read_csv(io.BytesIO(r.content))
check("filtered export", len(ex) == min(d["suspicious"], 50000) and "reasons" in ex.columns)

det = get(f"/api/transactions/{tid}").json()
check("tx details blocks", all(k in det for k in ["reasons", "components", "sender", "recipient", "comparison", "related", "explanation"]))
check("explanation grounded", str(round(det["transaction"]["risk_score"])) in det["explanation"]["explanation"], det["explanation"]["explanation"][:80])
check("related within ±3 days", all(abs(pd.Timestamp(x["timestamp"]) - pd.Timestamp(det["transaction"]["timestamp"])) <= pd.Timedelta(days=3) for x in det["related"]))
r = c.get("/api/transactions/T000000000000")
check("unknown tx → 404", r.status_code == 404)
for dec in ["escalate", "confirm", "reject"]:
    rv = post(f"/api/transactions/{tid}/review", {"decision": dec}).json()
    check(f"review {dec}", rv["ok"] and rv["review"]["decision"] == dec)

cl = get("/api/clients", params={"size": 3}).json()
check("clients list", cl["total"] > 0)
cd = get(f"/api/clients/{cl['items'][0]['client_id']}").json()
check("client profile", len(cd["activity"]) > 0 and len(cd["hours"]) == 24)
ml = get("/api/merchants", params={"size": 3}).json()
check("merchants list", ml["total"] > 0 and len(ml["categories"]) > 0)
md = get(f"/api/merchants/{ml['items'][0]['merchant_id']}").json()
check("merchant profile", "anomalies" in md)
check("merchants geo", len(get("/api/merchants/geo").json()["items"]) > 0)
check("complaints 10", len(get("/api/complaints").json()["items"]) == 10)
post("/api/complaints/K01/analyze")
rings = get("/api/network/rings").json()["items"]
check("rings", len(rings) > 0)
g = get("/api/network", params={"node": rings[0]["hub"], "depth": 2, "min_risk": 30}).json()
check("network graph", g["found"] and len(g["nodes"]) > 1)
check("network unknown → 404", c.get("/api/network", params={"node": "C0"}).status_code == 404)
for qtext in ["Сформируй краткий отчёт", f"Почему операция {tid} подозрительная?", "Какие клиенты требуют проверки?",
              "Почему самая рискованная операция считается подозрительной?",
              "Какие операции связаны с жалобой K02?", "Как изменялась активность по неделям?"]:
    ans = post("/api/ai/chat", {"question": qtext}).json()
    check(f"chat: {qtext[:30]}", len(ans["answer"]) > 20)
e = post("/api/ai/explain", {"transaction_id": tid}).json()
check("ai explain fields", all(k in e for k in ["risk_score", "risk_level", "is_fraud", "confidence", "explanation", "detected_anomalies", "recommended_action"]))
check("ai explain keeps score", abs(e["risk_score"] - det["transaction"]["risk_score"]) < 0.01)

# settings / thresholds
s0 = get("/api/settings").json()
check("settings hide key", "key" not in json.dumps(s0["ai"]).lower().replace("key_set", ""))
s1 = post("/api/settings", {"t_fraud": 55}).json()
d55 = get("/api/dashboard").json()
check("threshold relevel", d55["suspicious"] < d["suspicious"] and d55["check"]["fraud"] == d55["suspicious"])
post("/api/settings", {"t_review": 60, "t_fraud": 50}, expect=400)
post("/api/settings", {"team": "bad name!!"}, expect=200)
post("/api/settings", {"t_review": s0["t_review"], "t_fraud": s0["t_fraud"], "team": s0["team"]})
check("threshold restored", get("/api/dashboard").json()["suspicious"] == d["suspicious"])
check("threshold preview", len(get("/api/threshold/preview").json()["items"]) > 5)
check("stages", len(get("/api/stages").json()["stages"]) == 2)
get("/api/analysis/status"); get("/api/logs"); get("/api/meta/components")

# CSV
r = get("/api/export")
sub = pd.read_csv(io.BytesIO(r.content))
ids = pd.read_csv(DATA / f"stage{d.get('stage', 1)}" / "transactions.csv", usecols=["transaction_id"])["transaction_id"]
check("csv columns", list(sub.columns) == ["transaction_id", "is_fraud"])
check("csv all ids", len(sub) == len(ids) and set(sub.transaction_id) == set(ids))
check("csv no dup/nan", sub.transaction_id.is_unique and not sub.isna().any().any())
check("csv values", set(sub.is_fraud.unique()) <= {0, 1} and sub.is_fraud.dtype.kind == "i")
check("csv = suspicious", int(sub.is_fraud.sum()) == d["suspicious"])

# Click / SSE
events = []
subscribed = threading.Event()     # сервер прислал hello: подписка открыта, событие уже не потеряется


def listen():
    with httpx.stream("GET", BASE + "/api/click/events", timeout=30) as s:
        for line in s.iter_lines():
            subscribed.set()
            if line.startswith("data:") and line != "data: {}":
                events.append(json.loads(line[5:]))
                return


th = threading.Thread(target=listen, daemon=True)
th.start(); subscribed.wait(20)
n = post("/api/click/simulate", {"level": "suspicious"}).json()
th.join(15)
check("SSE delivers click event", events and events[0]["alert_id"] == n["alert_id"], events[:1])
check("click payload", n["service"] == "Click" and n["demo"] and n["mode"] == "block" and n["explanation"])
r = post(f"/api/alerts/{n['alert_id']}/resolve", {"answer": "not_me"}).json()
check("answer not_me → blocked", r.get("status") == "blocked_fraud_confirmed", r)
rv = get(f"/api/transactions/{n['transaction_id']}").json()["review"]
check("not_me → review reject", rv and rv["decision"] == "reject")
n2 = post("/api/click/simulate", {"level": "suspicious"}).json()
r = post(f"/api/alerts/{n2['alert_id']}/resolve", {"answer": "me"}).json()
check("answer me → approved", r.get("status") == "approved_by_client", r)
n3 = post("/api/click/simulate", {"level": "review"}).json()
check("review → confirm mode + otp", n3["mode"] == "confirm" and len(n3["otp_demo"]) == 6)
bad = post(f"/api/click/{n3['alert_id']}/verify", {"code": "000000" if n3["otp_demo"] != "000000" else "111111"}).json()
check("wrong otp rejected", not bad["ok"])
good = post(f"/api/click/{n3['alert_id']}/verify", {"code": n3["otp_demo"]}).json()
check("right otp accepted", good["ok"])
al = get("/api/alerts", params={"status": "new", "size": 2}).json()
aid = al["items"][0]["id"]
post(f"/api/alerts/{aid}/resolve", {"read_only": True})
check("mark read", any(x["id"] == aid and x["is_read"] for x in get("/api/alerts", params={"size": 200}).json()["items"]))
post(f"/api/alerts/{aid}/resolve", {})
# одна операция — одно уведомление: показанные через демо Click числятся как live, остальные как batch
check("every suspicious tx has an alert", get("/api/alerts", params={"size": 1}).json()["total"] >= d["suspicious"])

ok = sum(r[1] for r in results)
for name, passed, info in results:
    if not passed:
        print("FAIL", name, info)
print(f"{ok}/{len(results)} checks passed")
sys.exit(0 if ok == len(results) else 1)
