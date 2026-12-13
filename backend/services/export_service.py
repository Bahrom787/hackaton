"""Builds and validates the competition CSV: exactly transaction_id,is_fraud for every stage transaction."""
from __future__ import annotations
import re
import pandas as pd
from .data_loader import ROOT

OUT = ROOT / "outputs"


def write_submission(stage_ids: pd.Series, res: pd.DataFrame, team: str, stage: int):
    team = re.sub(r"[^A-Za-z0-9_-]", "", team) or "clickguard"
    ids = stage_ids.drop_duplicates().to_frame("transaction_id")
    sub = ids.merge(res[["transaction_id", "is_fraud"]].drop_duplicates("transaction_id"), on="transaction_id", how="left")
    sub["is_fraud"] = sub["is_fraud"].fillna(0).astype(int)
    check = validate(sub, ids["transaction_id"])
    path = OUT / f"team_{team}_stage{stage}.csv"
    sub.to_csv(path, index=False)
    return path, check


def validate(sub: pd.DataFrame, ids: pd.Series) -> dict:
    c = {
        "columns_ok": list(sub.columns) == ["transaction_id", "is_fraud"],
        "all_ids_present": set(ids) == set(sub["transaction_id"]),
        "no_missing": not sub.isna().any().any(),
        "no_duplicates": not sub["transaction_id"].duplicated().any(),
        "values_ok": set(sub["is_fraud"].unique()) <= {0, 1},
        "rows": int(len(sub)),
        "fraud": int(sub["is_fraud"].sum()),
    }
    c["valid"] = all(v for k, v in c.items() if k.endswith("ok") or k.startswith("no_") or k == "all_ids_present")
    return c
