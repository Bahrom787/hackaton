"""Alert centre + demo Click notification channel (Backend -> Frontend events via SSE)."""
from __future__ import annotations
import asyncio, json, random
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from ..state import S, ACTION
from ..services import alert_service, ai_service
from ..services.risk_scoring import reasons_for
from .common import need, tx_row, facts, rec, LEVEL_RU

router = APIRouter()
OTP: dict[int, str] = {}


@router.get("/api/alerts")
def alerts(status: str | None = None, kind: str | None = None, page: int = 1, size: int = 50):
    return alert_service.list_alerts(S.stage, status, kind, page, size)


class ResolveIn(BaseModel):
    answer: str | None = None      # me | not_me | None
    read_only: bool = False


@router.post("/api/alerts/{alert_id}/resolve")
def resolve(alert_id: int, body: ResolveIn | None = None):
    body = body or ResolveIn()
    a = alert_service.get(alert_id)
    if not a:
        raise HTTPException(404, "Уведомление не найдено")
    out = alert_service.resolve(alert_id, body.answer, body.read_only)
    if body.answer in ("me", "not_me"):
        alert_service.set_review(a["transaction_id"], "confirm" if body.answer == "me" else "reject",
                                 "Клиент ответил в Click: " + ("«Да, это я»" if body.answer == "me" else "«Нет, это не я»"))
    return out


class SimIn(BaseModel):
    transaction_id: str | None = None
    level: str = "suspicious"   # suspicious | review


def _notification(alert_id: int, row, expl: dict) -> dict:
    lvl = row["risk_level"]
    return rec({
        "alert_id": alert_id, "service": "Click", "demo": True, "transaction_id": row["transaction_id"],
        "amount": float(row["amount"]), "timestamp": row["timestamp"], "type": row["type"], "counterparty": row["cp"],
        "client_id": row["client_id"], "risk_score": float(row["risk_score"]), "risk_level": lvl, "risk_level_ru": LEVEL_RU[lvl],
        "mode": "block" if lvl == "suspicious" else ("confirm" if lvl == "review" else "info"),
        "explanation": expl["explanation"], "explanation_source": expl.get("source"),
        "action": ACTION[lvl], "otp_demo": OTP.get(alert_id),
    })


@router.post("/api/click/simulate")
def simulate(body: SimIn | None = None):
    """Demo: an operation arrives, is scored, and a Click notification is pushed to the frontend."""
    body = body or SimIn()
    r = need()
    if body.transaction_id:
        row = tx_row(body.transaction_id.strip())
    else:
        pool = r[r["risk_level"] == (body.level if body.level in ("suspicious", "review") else "suspicious")]
        if pool.empty:
            raise HTTPException(404, "Нет операций такого уровня")
        row = pool.iloc[random.randrange(len(pool))]
    f = facts(row)
    expl = ai_service.cached_explanation(f) or ai_service.fallback_explanation(f)
    reason = "; ".join(x["description"] for x in reasons_for(row, 2)) or "Совокупность признаков"
    aid = alert_service.add_live(S.stage, {"transaction_id": row["transaction_id"], "tx_time": str(row["timestamp"]),
                                           "amount": float(row["amount"]), "risk_score": float(row["risk_score"]),
                                           "risk_level": row["risk_level"], "reason": reason, "action": ACTION[row["risk_level"]]})
    if row["risk_level"] == "review":
        OTP[aid] = f"{random.randint(0, 999999):06d}"
    return _notification(aid, row, expl)


@router.get("/api/click/notification/{alert_id}")
def notification(alert_id: int):
    a = alert_service.get(alert_id)
    if not a:
        raise HTTPException(404, "Уведомление не найдено")
    row = tx_row(a["transaction_id"])
    f = facts(row)
    n = _notification(alert_id, row, ai_service.cached_explanation(f) or ai_service.fallback_explanation(f))
    n["status"] = a["status"]
    return n


class OtpIn(BaseModel):
    code: str


@router.post("/api/click/{alert_id}/verify")
def verify(alert_id: int, body: OtpIn):
    a = alert_service.get(alert_id)
    if not a:
        raise HTTPException(404, "Уведомление не найдено")
    ok = OTP.get(alert_id) == body.code.strip()
    if ok:
        alert_service.resolve(alert_id, "me")
        alert_service.set_review(a["transaction_id"], "confirm", "Подтверждено SMS-кодом (демо)")
    return {"ok": ok, "message": "Операция подтверждена, перевод выполнен" if ok else "Неверный код"}


@router.get("/api/click/events")
async def events(request: Request, since: int = 0):
    """Server-Sent Events: new live Click notifications."""
    async def gen():
        last = since
        if last == 0:
            items = alert_service.list_alerts(S.stage, kind="live", size=1)["items"]
            last = items[0]["id"] if items else 0
        yield "event: hello\ndata: {}\n\n"
        while True:
            if await request.is_disconnected():
                break
            items = alert_service.list_alerts(S.stage, kind="live", size=5)["items"]
            new = sorted([i for i in items if i["id"] > last], key=lambda x: x["id"])
            for i in new:
                last = i["id"]
                try:
                    payload = notification(i["id"])
                except Exception:  # noqa
                    payload = i
                yield f"event: click\ndata: {json.dumps(payload, ensure_ascii=False, default=str)}\n\n"
            yield ": ping\n\n"
            await asyncio.sleep(1.0)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
