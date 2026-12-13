"""Matches complaints to the client's operations and extracts scheme features (local NLP; AI adds summaries)."""
from __future__ import annotations
import pandas as pd

SCHEMES = [
    ("night", ["ночью", "спал", "ночь"], "Операции ночью, когда клиент неактивен"),
    ("card_testing", ["мелких", "пару тысяч", "мелкие"], "Пробные мелкие списания перед крупными"),
    ("fail_retry", ["отказ", "отклон"], "Отказ на крупную сумму, затем меньшие списания"),
    ("new_merchant", ["никогда", "не пользовался", "ни разу", "где я"], "Оплата в новом для клиента сервисе"),
    ("stolen_device", ["украли", "телефон", "потерял"], "Кража устройства: серия переводов незнакомцу"),
    ("social_engineering", ["сотрудник банка", "безопасный счёт", "безопасный счет", "под угрозой"], "Социальная инженерия: «безопасный счёт»"),
    ("relative_scam", ["родственник", "в беду", "срочно"], "Мошенничество «родственник в беде»: повторные переводы"),
    ("structuring", ["частями", "лимит", "несколькими"], "Дробление крупной суммы на части"),
    ("scam_shop", ["интернет-магазин", "товар", "не пришёл", "не пришел", "не отвечает"], "Недобросовестный новый магазин"),
    ("p2p_stranger", ["незнаком", "перевели", "переводила", "перевод"], "Переводы незнакомому получателю"),
]


def detect_schemes(text: str) -> list[dict]:
    t = (text or "").lower()
    return [{"code": c, "description": d} for c, keys, d in SCHEMES if any(k in t for k in keys)]


def analyze_complaints(complaints: pd.DataFrame, df: pd.DataFrame, window_days: int = 30) -> list[dict]:
    out = []
    if complaints is None or complaints.empty:
        return out
    cid = df["client_id"].astype(str)
    for _, k in complaints.iterrows():
        d = pd.to_datetime(k["complaint_date"], errors="coerce")
        rows = df[(cid == str(k["client_id"]))]
        hist = rows[(rows["timestamp"] <= d + pd.Timedelta(days=1)) & (rows["timestamp"] >= d - pd.Timedelta(days=window_days))]
        cand = hist[hist["risk_score"] >= 30].sort_values("risk_score", ascending=False).head(12)
        med = float(rows.loc[rows["status"] == "success", "amount"].median()) if len(rows) else 0.0
        out.append({
            "complaint_id": k["complaint_id"], "client_id": str(k["client_id"]), "complaint_date": str(k["complaint_date"]),
            "text": k["text"], "schemes": detect_schemes(k["text"]),
            "client_tx_total": int(len(rows)), "client_median_amount": med,
            "window_tx": int(len(hist)),
            "related": [{"transaction_id": r.transaction_id, "timestamp": str(r.timestamp), "amount": float(r.amount),
                         "type": str(r.type), "status": str(r.status), "risk_score": float(r.risk_score),
                         "counterparty": str(r.cp), "is_fraud": int(r.is_fraud)} for r in cand.itertuples()],
            "found_by_model": int((cand["is_fraud"] == 1).sum()),
            "status": "confirmed_pattern" if (cand["is_fraud"] == 1).any() else ("needs_review" if len(cand) else "no_match"),
        })
    return out
