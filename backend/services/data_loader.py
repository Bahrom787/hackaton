"""Loading and preprocessing of hackathon CSVs (stage-aware, tolerant to optional columns)."""
from __future__ import annotations
import logging
from pathlib import Path
import pandas as pd
import numpy as np

from .datasets import DATA, ROOT, complaints_file, ensure_demo_data  # noqa: F401  (ROOT и DATA импортируют отсюда)

log = logging.getLogger("clickguard")

ALIASES = {"sender_id": "client_id", "receiver_id": "recipient_id"}
REQUIRED = ["timestamp", "transaction_id", "client_id", "amount", "status", "type"]
OPTIONAL = ["merchant_id", "recipient_id", "currency", "device_id", "channel", "ip_address", "geo_city", "comment"]


def _read(path: Path, **kw) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(f"Файл не найден: {path}")
    return pd.read_csv(path, **kw)


def load_stage(stage: int = 1):
    """Returns (tx_all, stage_ids, clients, merchants, complaints).
    tx_all includes history of earlier stages (as in the organisers' notebook)."""
    ensure_demo_data()
    frames = []
    for s in range(1, stage + 1):
        p = DATA / f"stage{s}" / "transactions.csv"
        if p.exists():
            f = _read(p).rename(columns=ALIASES)
            f["stage"] = s
            frames.append(f)
    if not frames:
        raise FileNotFoundError(f"Нет transactions.csv для этапа {stage}")
    tx = pd.concat(frames, ignore_index=True)
    stage_ids = _read(DATA / f"stage{stage}" / "transactions.csv", usecols=["transaction_id"])["transaction_id"]

    missing = [c for c in REQUIRED if c not in tx.columns]
    if missing:
        raise ValueError(f"Нет обязательных столбцов: {missing}")
    for c in OPTIONAL:
        if c not in tx.columns:
            tx[c] = np.nan

    tx["timestamp"] = pd.to_datetime(tx["timestamp"], errors="coerce")
    tx["amount"] = pd.to_numeric(tx["amount"], errors="coerce").fillna(0).clip(lower=0)
    tx["status"] = tx["status"].astype(str).str.lower().str.strip()
    tx["type"] = tx["type"].astype(str).str.lower().str.strip()
    tx = tx.dropna(subset=["timestamp"])
    tx = tx.drop_duplicates("transaction_id", keep="last")
    tx = tx.sort_values(["timestamp", "transaction_id"]).reset_index(drop=True)
    for c in ["client_id", "merchant_id", "recipient_id", "status", "type"]:
        tx[c] = tx[c].astype("category")

    def _cm(name):
        p = DATA / f"stage{stage}" / name
        if not p.exists():
            p = DATA / "stage1" / name
        return _read(p)

    clients = _cm("clients.csv")
    clients["registration_date"] = pd.to_datetime(clients["registration_date"], errors="coerce")
    merchants = _cm("merchants.csv")
    merchants["registration_date"] = pd.to_datetime(merchants["registration_date"], errors="coerce")
    for c in ["latitude", "longitude", "merchant_category"]:
        if c not in merchants.columns:
            merchants[c] = np.nan
    cp = complaints_file()
    complaints = _read(cp) if cp.exists() else pd.DataFrame(columns=["complaint_id", "client_id", "complaint_date", "text"])
    log.info("loaded stage %s: tx=%d stage_tx=%d clients=%d merchants=%d", stage, len(tx), len(stage_ids), len(clients), len(merchants))
    return tx, stage_ids, clients, merchants, complaints
