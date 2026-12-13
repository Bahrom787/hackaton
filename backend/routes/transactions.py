from __future__ import annotations
import io
import numpy as np
import pandas as pd
from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from ..state import S, ACTION
from ..services import alert_service, ai_service
from ..services.risk_scoring import reasons_for
from .common import need, tx_row, records, rec, facts, components, TX_COLS, LEVEL_RU

router = APIRouter()
SORTABLE = {"timestamp", "amount", "risk_score", "client_id", "type", "status"}


def _filter(q=None, client=None, min_amount=None, max_amount=None, date_from=None, date_to=None,
            level=None, type=None, status=None, fraud=None):
    r = need()
    m = np.ones(len(r), dtype=bool)
    if q:
        q = q.strip()
        m &= (r["transaction_id"].str.contains(q, case=False, regex=False)).values
    if client:
        c = client.strip()
        m &= ((r["client_id"] == c) | (r["cp"] == c)).values
    if min_amount is not None:
        m &= (r["amount"] >= min_amount).values
    if max_amount is not None:
        m &= (r["amount"] <= max_amount).values
    if date_from:
        m &= (r["timestamp"] >= pd.to_datetime(date_from)).values
    if date_to:
        m &= (r["timestamp"] < pd.to_datetime(date_to) + pd.Timedelta(days=1)).values
    if level:
        m &= r["risk_level"].isin(level.split(",")).values
    if type:
        m &= (r["type"] == type).values
    if status:
        m &= (r["status"] == status).values
    if fraud is not None:
        m &= (r["is_fraud"] == fraud).values
    return r[m]


@router.get("/api/transactions")
def list_transactions(page: int = 1, size: int = Query(25, le=200), q: str | None = None, client: str | None = None,
                      min_amount: float | None = None, max_amount: float | None = None, date_from: str | None = None,
                      date_to: str | None = None, level: str | None = None, type: str | None = None, status: str | None = None,
                      fraud: int | None = None, sort: str = "risk_score", order: str = "desc"):
    f = _filter(q, client, min_amount, max_amount, date_from, date_to, level, type, status, fraud)
    sort = sort if sort in SORTABLE else "risk_score"
    f = f.sort_values(sort, ascending=(order == "asc"), kind="stable")
    page = max(page, 1)
    items = f.iloc[(page - 1) * size: page * size]
    return {"total": int(len(f)), "page": page, "size": size, "amount_sum": float(f["amount"].sum()),
            "items": records(items, TX_COLS + ["n_signals"])}


@router.get("/api/transactions/export")
def export_filtered(q: str | None = None, client: str | None = None, min_amount: float | None = None, max_amount: float | None = None,
                    date_from: str | None = None, date_to: str | None = None, level: str | None = None, type: str | None = None,
                    status: str | None = None, fraud: int | None = None):
    """Analyst export with scores and reasons (NOT the competition file)."""
    f = _filter(q, client, min_amount, max_amount, date_from, date_to, level, type, status, fraud).sort_values("risk_score", ascending=False)
    f = f.head(50000)
    out = f[["transaction_id", "timestamp", "client_id", "cp", "amount", "type", "status", "risk_score", "risk_level", "is_fraud"]].copy()
    out["reasons"] = [" | ".join(x["description"] for x in reasons_for(row, 3)) for _, row in f.iterrows()]
    buf = io.StringIO()
    out.to_csv(buf, index=False)
    return StreamingResponse(iter([buf.getvalue().encode("utf-8-sig")]), media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename=clickguard_stage{S.stage}_filtered.csv"})


@router.get("/api/transactions/{tx_id}")
def transaction(tx_id: str):
    row = tx_row(tx_id)
    r = S.res
    cid = row["client_id"]
    hist = r[r["client_id"] == cid]
    near = hist[(hist["ts"] - row["ts"]).abs() <= 3 * 86400].sort_values("timestamp")
    same_cp = r[(r["cp"] == row["cp"])].sort_values("risk_score", ascending=False).head(15)
    ok = hist[hist["status"] == "success"]
    cmed = float(np.expm1(row["c_med_log"]))
    hours = hist["hour"].value_counts(normalize=True)
    usual_hours = sorted(int(h) for h in hours[hours >= 0.06].index)
    comparison = [
        {"metric": "Сумма операции, сум", "value": float(row["amount"]), "usual": cmed, "note": f"в {float(row['amount']) / max(cmed, 1):.1f} раза больше медианы"},
        {"metric": "95-й перцентиль сумм клиента", "value": float(row["amount"]), "usual": float(row["c_p95"]) if pd.notna(row["c_p95"]) else None,
         "note": "выше обычного максимума" if row["amount"] > (row["c_p95"] or 0) else "в пределах обычного"},
        {"metric": "Час операции", "value": int(row["hour"]), "usual": ", ".join(map(str, usual_hours[:10])) or "—",
         "note": "ночь (0–6)" if row["night"] else "дневное время"},
        {"metric": "Операций за 24 ч", "value": int(row["n_24h"]), "usual": round(len(hist) / 100, 2), "note": "среднее в день за период"},
        {"metric": "Новый контрагент", "value": "да" if row["new_cp"] else "нет", "usual": f"{hist['cp'].nunique()} контрагентов в истории", "note": ""},
    ]
    sender = rec(S.clients.loc[cid].to_dict()) if cid in S.clients.index else {"client_id": cid}
    sender["median_amount_success"] = float(ok["amount"].median()) if len(ok) else None
    if row["type"] == "p2p":
        rid = row["recipient_id"]
        recipient = rec(S.clients.loc[rid].to_dict()) if rid in S.clients.index else {"client_id": rid}
        recipient["kind"] = "client"
        inc = r[r["cp"] == rid]
        recipient.update({"incoming_tx": int(len(inc)), "incoming_senders": int(inc["client_id"].nunique()),
                          "incoming_suspicious": int(inc["is_fraud"].sum())})
    else:
        mid = row["merchant_id"]
        recipient = rec(S.merchants.loc[mid].to_dict()) if mid in S.merchants.index else {"merchant_id": mid}
        recipient["kind"] = "merchant"
    base = ai_service.fallback_explanation(facts(row))
    cached = ai_service.cached_explanation(facts(row))
    return {
        "transaction": rec({k: row[k] for k in TX_COLS + ["n_signals", "hour", "amt_z", "amt_ratio", "new_cp", "n_1h", "n_24h", "fail_1h"]}),
        "risk_level_ru": LEVEL_RU[row["risk_level"]], "recommended_action": ACTION[row["risk_level"]],
        "reasons": reasons_for(row, top=6), "components": components(row),
        "sender": sender, "recipient": recipient, "comparison": comparison,
        "related": records(near, TX_COLS), "same_counterparty": records(same_cp, TX_COLS),
        "explanation": cached or base, "review": alert_service.get_review(tx_id),
    }


class ReviewIn(BaseModel):
    decision: str  # confirm | reject | escalate
    note: str = ""


@router.post("/api/transactions/{tx_id}/review")
def review(tx_id: str, body: ReviewIn):
    tx_row(tx_id)
    labels = {"confirm": "Подтверждена (не мошенничество)", "reject": "Отклонена / заблокирована", "escalate": "Отправлена на доп. проверку"}
    if body.decision not in labels:
        return {"ok": False, "error": "decision должен быть confirm | reject | escalate"}
    alert_service.set_review(tx_id, body.decision, body.note or labels[body.decision])
    return {"ok": True, "review": alert_service.get_review(tx_id), "label": labels[body.decision]}
