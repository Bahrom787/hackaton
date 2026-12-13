from __future__ import annotations
import numpy as np
import pandas as pd
from fastapi import APIRouter

from ..state import S
from ..services import ai_service, alert_service
from ..services.risk_scoring import COMPONENTS
from .common import need, clean

router = APIRouter()


@router.get("/api/dashboard")
def dashboard():
    r = need()
    if S._dash_cache is not None:
        d = dict(S._dash_cache)
        d["active_alerts"] = alert_service.list_alerts(S.stage, size=1)["active"]
        d["ai"] = ai_service.status()
        d["job"] = S.job
        return d
    lv = r["risk_level"].value_counts()
    susp = r[r["is_fraud"] == 1]

    daily = r.groupby(["date", "risk_level"]).size().unstack(fill_value=0).reindex(columns=["low", "review", "suspicious"], fill_value=0)
    daily_amt = susp.groupby("date")["amount"].sum()
    by_day = [{"date": d, "low": int(x.low), "review": int(x.review), "suspicious": int(x.suspicious),
               "total": int(x.low + x.review + x.suspicious), "suspicious_amount": float(daily_amt.get(d, 0))}
              for d, x in daily.iterrows()]

    hours = r.groupby(["hour", "risk_level"]).size().unstack(fill_value=0).reindex(columns=["low", "review", "suspicious"], fill_value=0)
    by_hour = [{"hour": int(h), "low": int(x.low), "review": int(x.review), "suspicious": int(x.suspicious)} for h, x in hours.iterrows()]

    types = r.groupby(["type", "risk_level"]).size().unstack(fill_value=0).reindex(columns=["low", "review", "suspicious"], fill_value=0)
    by_type = [{"type": t, "low": int(x.low), "review": int(x.review), "suspicious": int(x.suspicious), "total": int(x.sum())} for t, x in types.iterrows()]

    bins = np.arange(0, 105, 5)
    hist, _ = np.histogram(r["risk_score"].values, bins=bins)
    risk_hist = [{"bin": f"{int(b)}–{int(b + 5)}", "from": int(b), "count": int(c)} for b, c in zip(bins[:-1], hist)]

    comps = list(COMPONENTS)
    anomalies = []
    for k in comps:
        if k in susp.columns:
            m = susp[k] >= 0.5
            anomalies.append({"code": k, "description": COMPONENTS[k][1], "count": int(m.sum()),
                              "amount": float(susp.loc[m, "amount"].sum())})
    anomalies.sort(key=lambda x: -x["count"])

    d = {
        "stage": S.stage, "team": S.settings.get("team"),
        "total_tx": int(len(r)), "safe": int(lv.get("low", 0)), "review": int(lv.get("review", 0)), "suspicious": int(lv.get("suspicious", 0)),
        "total_amount": float(r["amount"].sum()), "suspicious_amount": float(susp["amount"].sum()),
        "failed_tx": int((r["status"] == "failed").sum()),
        "clients": int(len(S.clients)), "merchants": int(len(S.merchants)),
        "clients_flagged": int(susp["client_id"].nunique()),
        "period": {"from": clean(r["timestamp"].min()), "to": clean(r["timestamp"].max())},
        "thresholds": {"review": S.settings["t_review"], "fraud": S.settings["t_fraud"]},
        "last_analysis": S.meta.get("finished_at"), "elapsed_s": S.meta.get("elapsed_s"),
        "submission": S.meta.get("submission"), "check": S.meta.get("check"),
        "by_day": by_day, "by_hour": by_hour, "by_type": by_type, "risk_hist": risk_hist, "anomalies": anomalies,
        "rings": len(S.rings),
    }
    S._dash_cache = d
    return dashboard()
