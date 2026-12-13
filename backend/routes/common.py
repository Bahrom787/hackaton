from __future__ import annotations
import math
import numpy as np
import pandas as pd
from fastapi import HTTPException

from ..state import S, ACTION
from ..services.risk_scoring import COMPONENTS, reasons_for

LEVEL_RU = {"low": "Лёгкий", "review": "Простой", "suspicious": "Подозрительный"}
TX_COLS = ["transaction_id", "timestamp", "client_id", "merchant_id", "recipient_id", "cp", "amount", "type", "status",
           "risk_score", "risk_level", "is_fraud"]


def clean(v):
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating, float)):
        f = float(v)
        return None if math.isnan(f) or math.isinf(f) else f
    if isinstance(v, (pd.Timestamp,)):
        return v.isoformat(sep=" ")
    if isinstance(v, np.bool_):
        return bool(v)
    if v is pd.NaT:
        return None
    if isinstance(v, str) and v in ("nan", "None"):
        return ""
    return v


def rec(d: dict) -> dict:
    return {k: clean(v) for k, v in d.items()}


def records(df: pd.DataFrame, cols=None) -> list[dict]:
    if cols:
        df = df[[c for c in cols if c in df.columns]]
    return [rec(r) for r in df.to_dict("records")]


def need():
    if S.res is None:
        raise HTTPException(409, "Анализ ещё не выполнен. Запустите POST /api/analyze")
    return S.res


def tx_row(tx_id: str) -> pd.Series:
    r = need()
    if tx_id not in r.index:
        raise HTTPException(404, f"Транзакция {tx_id} не найдена")
    return r.loc[tx_id]


def facts(row: pd.Series) -> dict:
    """Only real numbers of the operation — passed to the AI and to the local explanation."""
    cmed = float(np.expm1(row["c_med_log"])) if pd.notna(row.get("c_med_log")) else 0.0
    cl = S.clients.loc[row["client_id"]] if row["client_id"] in S.clients.index else None
    return rec({
        "transaction_id": row["transaction_id"], "timestamp": row["timestamp"], "type": row["type"], "status": row["status"],
        "amount": float(row["amount"]), "counterparty": row["cp"], "risk_score": float(row["risk_score"]),
        "risk_level": row["risk_level"], "client_median": cmed, "amount_to_median": float(row["amount"]) / max(cmed, 1),
        "client_p95": row.get("c_p95"), "client_tx_count": int(cl["tx_count"]) if cl is not None else None,
        "client_account_age_days": float(row["c_age_d"]) if row["c_age_d"] < 9000 else None,
        "hour": int(row["hour"]), "night": int(row["night"]), "client_night_share": row.get("c_night_share"),
        "first_time_counterparty": int(row["new_cp"]), "ops_last_1h": int(row["n_1h"]), "ops_last_24h": int(row["n_24h"]),
        "failed_last_1h": int(row["fail_1h"]), "after_failed_bigger_attempt": int(row.get("after_big_fail", 0) or 0),
        "counterparty_victims": int(row.get("cp_victims", 0) or 0),
        "merchant_age_days": float(row["m_age_d"]) if row["m_age_d"] < 9000 else None,
        "recipient_account_age_days": float(row["r_age_d"]) if row["r_age_d"] < 9000 else None,
        "p2p_capped": int(row.get("p2p_capped", 0) or 0), "network_role": str(row.get("net_role", "") or ""),
        "reasons": reasons_for(row, top=5),
    })


def components(row) -> list[dict]:
    return [{"code": k, "description": t, "weight": w, "value": round(float(row.get(k, 0) or 0), 3),
             "contribution": round(float(row.get(k, 0) or 0) * w, 2)} for k, (w, t) in COMPONENTS.items()]
