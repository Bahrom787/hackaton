"""Сравнение данных этапов 1 и 2: структура, новые/старые клиенты и магазины, дубликаты, дрейф.
Только описательная статистика — разметки нет, метрик качества здесь нет.

    python scripts/analyze_stage2.py            # -> outputs/stage2_analysis/report.json
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.services.datasets import DATA, OUT as BASE_OUT, ensure_demo_data  # noqa: E402

D1, D2 = DATA / "stage1", DATA / "stage2"
OUT = BASE_OUT / "stage2_analysis"


def psi(a, b, bins):
    """Population Stability Index по общим границам бинов (квантили этапа 1)."""
    ca = np.histogram(a, bins)[0] / max(len(a), 1)
    cb = np.histogram(b, bins)[0] / max(len(b), 1)
    ca, cb = np.clip(ca, 1e-6, None), np.clip(cb, 1e-6, None)
    return float(np.sum((cb - ca) * np.log(cb / ca)))


def share(s):
    return {str(k): round(float(v), 4) for k, v in s.value_counts(normalize=True).sort_index().items()}


def main():
    r = {}
    ensure_demo_data()
    t1 = pd.read_csv(D1 / "transactions.csv", parse_dates=["timestamp"])
    t2 = pd.read_csv(D2 / "transactions.csv", parse_dates=["timestamp"])
    c1, c2 = pd.read_csv(D1 / "clients.csv"), pd.read_csv(D2 / "clients.csv")
    m1, m2 = pd.read_csv(D1 / "merchants.csv"), pd.read_csv(D2 / "merchants.csv")

    r["columns"] = {
        "transactions_same": list(t1.columns) == list(t2.columns), "transactions": list(t2.columns),
        "clients_same": list(c1.columns) == list(c2.columns), "merchants_same": list(m1.columns) == list(m2.columns),
        "log_fields": [c for c in t2.columns if c not in t1.columns],
        "dtypes_stage2": {c: str(t) for c, t in t2.dtypes.items()},
    }
    r["size"] = {"tx1": len(t1), "tx2": len(t2), "clients1": len(c1), "clients2": len(c2), "merchants1": len(m1), "merchants2": len(m2)}
    r["period"] = {"stage1": [str(t1.timestamp.min()), str(t1.timestamp.max())],
                   "stage2": [str(t2.timestamp.min()), str(t2.timestamp.max())],
                   "days2": round((t2.timestamp.max() - t2.timestamp.min()).total_seconds() / 86400, 2),
                   "overlap": bool(t2.timestamp.min() <= t1.timestamp.max())}

    # Дубликаты и пересечения
    r["duplicates"] = {
        "tx2_dup_ids": int(t2.transaction_id.duplicated().sum()),
        "tx2_full_dup_rows": int(t2.duplicated().sum()),
        "tx_ids_in_both_stages": int(t2.transaction_id.isin(t1.transaction_id).sum()),
        "clients2_dup_ids": int(c2.client_id.duplicated().sum()),
        "merchants2_dup_ids": int(m2.merchant_id.duplicated().sum()),
        "tx2_null": {c: int(v) for c, v in t2.isna().sum().items() if v},
    }
    # Изменились ли атрибуты старых клиентов/магазинов
    cm = c1.merge(c2, on="client_id", suffixes=("_1", "_2"))
    mm = m1.merge(m2, on="merchant_id", suffixes=("_1", "_2"))
    r["changed_attributes"] = {
        "clients_registration_changed": int((cm.registration_date_1 != cm.registration_date_2).sum()),
        "merchants_category_changed": int((mm.merchant_category_1 != mm.merchant_category_2).sum()),
        "merchants_registration_changed": int((mm.registration_date_1 != mm.registration_date_2).sum()),
    }

    # Новые и старые сущности
    old_c, old_m = set(c1.client_id), set(m1.merchant_id)
    hist_c = set(t1.client_id) | set(t1.recipient_id.dropna())
    hist_m = set(t1.merchant_id.dropna())
    new_c, new_m = set(c2.client_id) - old_c, set(m2.merchant_id) - old_m
    tx_c = set(t2.client_id)
    r["entities"] = {
        "clients_new_in_file": len(new_c), "clients_old_in_file": len(set(c2.client_id) & old_c),
        "clients_dropped_from_file": len(old_c - set(c2.client_id)),
        "merchants_new_in_file": len(new_m), "merchants_old_in_file": len(set(m2.merchant_id) & old_m),
        "merchants_dropped_from_file": len(old_m - set(m2.merchant_id)),
        "senders2": len(tx_c), "senders2_with_s1_history": len(tx_c & hist_c),
        "senders2_without_history": len(tx_c - hist_c),
        "tx2_by_senders_without_history": int((~t2.client_id.isin(hist_c)).sum()),
        "tx2_by_new_clients": int(t2.client_id.isin(new_c).sum()),
        "merchants_in_tx2": int(t2.merchant_id.nunique()),
        "tx2_at_new_merchants": int(t2.merchant_id.isin(new_m).sum()),
        "tx2_at_merchants_without_history": int((t2.merchant_id.notna() & ~t2.merchant_id.isin(hist_m)).sum()),
        "tx2_senders_missing_in_clients": int((~t2.client_id.isin(c2.client_id)).sum()),
        "tx2_merchants_missing_in_merchants": int((t2.merchant_id.notna() & ~t2.merchant_id.isin(m2.merchant_id)).sum()),
        "tx2_recipients_missing_in_clients": int((t2.recipient_id.notna() & ~t2.recipient_id.isin(c2.client_id)).sum()),
    }
    reg = pd.to_datetime(c2.set_index("client_id").registration_date, errors="coerce")
    nc = reg[reg.index.isin(new_c)]
    r["entities"]["new_clients_registered_during_stage2"] = int((nc >= t2.timestamp.min()).sum())
    regm = pd.to_datetime(m2.set_index("merchant_id").registration_date, errors="coerce")
    r["entities"]["new_merchants_registered_during_stage2"] = int((regm[regm.index.isin(new_m)] >= t2.timestamp.min()).sum())

    # Распределения и дрейф
    q = [0.01, 0.1, 0.25, 0.5, 0.75, 0.9, 0.99]
    r["amount_quantiles"] = {"stage1": t1.amount.quantile(q).round(0).tolist(), "stage2": t2.amount.quantile(q).round(0).tolist(), "q": q}
    r["amount_by_type_median"] = {"stage1": t1.groupby("type").amount.median().to_dict(), "stage2": t2.groupby("type").amount.median().to_dict()}
    r["type_share"] = {"stage1": share(t1.type), "stage2": share(t2.type)}
    r["status_share"] = {"stage1": share(t1.status), "stage2": share(t2.status)}
    mc1 = t1.merge(m1[["merchant_id", "merchant_category"]], on="merchant_id").merchant_category
    mc2 = t2.merge(m2[["merchant_id", "merchant_category"]], on="merchant_id").merchant_category
    r["merchant_category_share"] = {"stage1": share(mc1), "stage2": share(mc2)}
    r["tx_per_day"] = {"stage1": round(len(t1) / max((t1.timestamp.max() - t1.timestamp.min()).days, 1), 0),
                       "stage2": round(len(t2) / max((t2.timestamp.max() - t2.timestamp.min()).total_seconds() / 86400, 1), 0)}
    r["night_share_0_6"] = {"stage1": round(float((t1.timestamp.dt.hour < 6).mean()), 4), "stage2": round(float((t2.timestamp.dt.hour < 6).mean()), 4)}
    la1, la2 = np.log1p(t1.amount), np.log1p(t2.amount)
    edges = np.unique(np.quantile(la1, np.linspace(0, 1, 11)))
    edges[0], edges[-1] = -np.inf, np.inf
    hb = np.arange(-0.5, 24.5, 1)

    def cat_psi(a, b):
        sa, sb = a.value_counts(normalize=True), b.value_counts(normalize=True)
        idx = sa.index.union(sb.index)
        sa, sb = sa.reindex(idx).fillna(1e-6).clip(1e-6), sb.reindex(idx).fillna(1e-6).clip(1e-6)
        return float(((sb - sa) * np.log(sb / sa)).sum())

    r["psi"] = {"log_amount": round(psi(la1, la2, edges), 4), "hour": round(psi(t1.timestamp.dt.hour, t2.timestamp.dt.hour, hb), 4),
                "type": round(cat_psi(t1.type, t2.type), 4), "status": round(cat_psi(t1.status, t2.status), 4),
                "merchant_category": round(cat_psi(mc1, mc2), 4),
                "note": "PSI < 0.1 — сдвига нет, 0.1–0.25 — умеренный, > 0.25 — сильный"}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "report.json").write_text(json.dumps(r, ensure_ascii=False, indent=1, default=str))
    print(json.dumps(r, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    sys.exit(main())
