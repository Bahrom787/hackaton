from __future__ import annotations
import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException, Query

from ..state import S
from .common import need, records, rec, TX_COLS

router = APIRouter()


def _page(df, page, size, sort, order, allowed):
    sort = sort if sort in allowed else allowed[0]
    df = df.sort_values(sort, ascending=(order == "asc"), na_position="last", kind="stable")
    page = max(page, 1)
    return int(len(df)), df.iloc[(page - 1) * size: page * size]


def _activity(d: pd.DataFrame):
    a = d.groupby("date").agg(count=("amount", "size"), amount=("amount", "sum"), suspicious=("is_fraud", "sum"),
                              max_risk=("risk_score", "max")).reset_index()
    return records(a)


@router.get("/api/clients")
def clients(page: int = 1, size: int = Query(25, le=200), q: str | None = None, risk: str | None = None,
            sort: str = "suspicious", order: str = "desc", active_only: int = 0):
    need()
    c = S.clients
    if q:
        c = c[c["client_id"].str.contains(q.strip(), case=False, regex=False)]
    if risk:
        c = c[c["client_risk"].isin(risk.split(","))]
    if active_only:
        c = c[c["tx_count"] > 0]
    total, items = _page(c, page, size, sort, order, ["suspicious", "max_risk", "tx_count", "total_amount", "avg_amount", "registration_date"])
    return {"total": total, "page": page, "size": size,
            "counts": c["client_risk"].value_counts().to_dict() if not risk else None,
            "items": records(items, ["client_id", "registration_date", "tx_count", "total_amount", "avg_amount", "median_amount",
                                     "suspicious", "max_risk", "client_risk", "p2p_share", "last_tx"])}


@router.get("/api/clients/{cid}")
def client(cid: str):
    need()
    if cid not in S.clients.index:
        raise HTTPException(404, f"Клиент {cid} не найден")
    prof = rec(S.clients.loc[cid].to_dict())
    r = S.res
    d = r[r["client_id"] == cid].sort_values("timestamp")
    inc = r[(r["cp"] == cid)]
    hours = d.groupby("hour").size().reindex(range(24), fill_value=0)
    top_cp = d.groupby("cp").agg(n=("amount", "size"), amount=("amount", "sum"), max_risk=("risk_score", "max")).sort_values("amount", ascending=False).head(10)
    prof.update({
        "unique_recipients": int(d.loc[d["type"] == "p2p", "cp"].nunique()),
        "unique_merchants": int(d.loc[d["type"] == "payment", "cp"].nunique()),
        "failed": int((d["status"] == "failed").sum()),
        "night_share": float(d["night"].mean()) if len(d) else 0,
        "incoming_tx": int(len(inc)), "incoming_senders": int(inc["client_id"].nunique()),
        "incoming_amount": float(inc["amount"].sum()), "incoming_suspicious": int(inc["is_fraud"].sum()),
        "review_ops": int((d["risk_level"] == "review").sum()),
    })
    return {"profile": prof, "activity": _activity(d), "hours": [{"hour": int(h), "count": int(v)} for h, v in hours.items()],
            "top_counterparties": records(top_cp.reset_index()),
            "transactions": records(d.sort_values("risk_score", ascending=False).head(200), TX_COLS),
            "incoming": records(inc.sort_values("risk_score", ascending=False).head(50), TX_COLS)}
