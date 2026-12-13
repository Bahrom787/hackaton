from __future__ import annotations
import pandas as pd
from fastapi import APIRouter, HTTPException, Query

from ..state import S
from .common import need, records, rec, TX_COLS
from .clients import _page, _activity

router = APIRouter()


@router.get("/api/merchants")
def merchants(page: int = 1, size: int = Query(25, le=200), q: str | None = None, risk: str | None = None,
              category: str | None = None, sort: str = "suspicious", order: str = "desc"):
    need()
    m = S.merchants
    if q:
        m = m[m["merchant_id"].str.contains(q.strip(), case=False, regex=False)]
    if risk:
        m = m[m["merchant_risk"].isin(risk.split(","))]
    if category not in (None, ""):
        m = m[m["merchant_category"].astype(str).str.replace(".0", "", regex=False) == str(category)]
    total, items = _page(m, page, size, sort, order, ["suspicious", "tx_count", "volume", "clients", "mean_risk", "registration_date"])
    cats = S.merchants["merchant_category"].dropna().astype(int).value_counts().sort_index()
    return {"total": total, "page": page, "size": size, "categories": [{"category": int(k), "count": int(v)} for k, v in cats.items()],
            "items": records(items, ["merchant_id", "merchant_category", "registration_date", "clients", "tx_count", "volume",
                                     "avg_amount", "suspicious", "mean_risk", "merchant_risk", "latitude", "longitude", "cp_victims"])}


@router.get("/api/merchants/geo")
def merchants_geo():
    need()
    m = S.merchants.dropna(subset=["latitude", "longitude"])
    return {"items": records(m, ["merchant_id", "latitude", "longitude", "merchant_category", "tx_count", "suspicious", "merchant_risk"])}


@router.get("/api/merchants/{mid}")
def merchant(mid: str):
    need()
    if mid not in S.merchants.index:
        raise HTTPException(404, f"Магазин {mid} не найден")
    prof = rec(S.merchants.loc[mid].to_dict())
    r = S.res
    d = r[(r["cp"] == mid)].sort_values("timestamp")
    anomalies = []
    if len(d):
        age = (d["timestamp"].min() - pd.to_datetime(prof.get("registration_date"))).days if prof.get("registration_date") else None
        first_share = float(d["new_cp"].mean())
        night = float(d["night"].mean())
        if age is not None and age < 45:
            anomalies.append(f"Магазин начал принимать платежи через {age} дн. после регистрации")
        if first_share > 0.7 and len(d) >= 5:
            anomalies.append(f"{first_share:.0%} платежей — первые покупки клиентов в этом магазине")
        if night > 0.25:
            anomalies.append(f"{night:.0%} операций ночью (0–6)")
        if prof.get("suspicious", 0) > 0:
            anomalies.append(f"{prof['suspicious']} операций помечены как подозрительные "
                             f"({prof['suspicious'] / max(len(d), 1):.0%} от всех)")
        vict = int(d["cp_victims"].max())
        if vict >= 2:
            anomalies.append(f"{vict} клиентов совершили здесь нетипично крупную первую покупку")
    return {"profile": prof, "activity": _activity(d), "anomalies": anomalies,
            "transactions": records(d.sort_values("risk_score", ascending=False).head(200), TX_COLS),
            "top_clients": records(d.groupby("client_id").agg(n=("amount", "size"), amount=("amount", "sum"),
                                                              max_risk=("risk_score", "max")).sort_values("amount", ascending=False).head(10).reset_index())}
