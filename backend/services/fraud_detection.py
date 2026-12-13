"""End-to-end pipeline: load -> features -> risk score -> levels -> profiles -> complaints -> alerts -> CSV."""
from __future__ import annotations
import json, logging, time
from datetime import datetime
from pathlib import Path
import numpy as np
import pandas as pd

from .data_loader import load_stage, ROOT
from .feature_engineering import build_features
from .risk_scoring import score, level, COMPONENTS
from .complaint_analysis import analyze_complaints
from .export_service import write_submission
from .graph_analysis import fraud_rings

log = logging.getLogger("clickguard")
OUT = ROOT / "outputs"
OUT.mkdir(exist_ok=True)

KEEP = ["transaction_id", "timestamp", "client_id", "merchant_id", "recipient_id", "amount", "status", "type", "stage",
        "hour", "night", "amt_z", "amt_ratio", "new_cp", "n_1h", "n_24h", "fail_1h", "small_3h", "same_cp_1h",
        "same_amt_24h", "c_age_d", "r_age_d", "r_in_deg", "m_age_d", "m_cat", "m_clients", "cp", "cp_victims",
        "cp_victim_share", "c_med_log", "c_p95", "c_cnt", "c_night_share", "c_p2p_share", "after_big_fail", "big_fail_1h",
        "fresh_pair", "above_p95", "r_fwd_ratio", "r_fwd_n", "dev_new", "geo_jump", "comment_sus", "same_cp_3d", "r_new_senders_7d", "m_new_share", "cat_seen", "risk_score", "n_signals", "p2p_capped", "net_role"] + list(COMPONENTS)


def run(stage: int = 1, team: str = "clickguard", t_review: float = 30, t_fraud: float = 50, progress=None) -> dict:
    def step(p, msg):
        log.info("[%d%%] %s", p, msg)
        if progress:
            progress(p, msg)

    t0 = time.time()
    step(5, "Загрузка CSV")
    tx, stage_ids, clients, merchants, complaints = load_stage(stage)
    step(20, "Построение признаков (поведение, скорость, граф, магазины)")
    df = build_features(tx, clients, merchants)
    step(55, "Isolation Forest + правила + графовое распространение риска")
    sc = score(df)
    df = pd.concat([df, sc[[c for c in sc.columns if c not in df.columns]]], axis=1)
    df["risk_level"] = level(df["risk_score"].values, t_review, t_fraud)
    df["is_fraud"] = (df["risk_level"] == "suspicious").astype(int)

    step(70, "Профили клиентов и магазинов")
    res = df[df["stage"] == stage][[c for c in KEEP if c in df.columns] + ["risk_level", "is_fraud"]].copy()
    for c in ["client_id", "merchant_id", "recipient_id", "status", "type"]:
        res[c] = res[c].astype(str).replace("nan", "")
    res = res.sort_values("timestamp").reset_index(drop=True)
    res.to_parquet(OUT / f"results_stage{stage}.parquet", index=False)

    all_tx = df[["client_id", "amount", "risk_score", "is_fraud", "timestamp", "type", "merchant_id", "recipient_id", "stage"]].copy()
    all_tx["client_id"] = all_tx["client_id"].astype(str)
    cp_ = all_tx.groupby("client_id").agg(tx_count=("amount", "size"), total_amount=("amount", "sum"),
                                          avg_amount=("amount", "mean"), median_amount=("amount", "median"),
                                          suspicious=("is_fraud", "sum"), max_risk=("risk_score", "max"),
                                          first_tx=("timestamp", "min"), last_tx=("timestamp", "max"),
                                          p2p_share=("type", lambda s: (s == "p2p").mean()))
    cp_ = cp_.join(clients.set_index("client_id")["registration_date"], how="outer")
    cp_["tx_count"] = cp_["tx_count"].fillna(0).astype(int)
    cp_["suspicious"] = cp_["suspicious"].fillna(0).astype(int)
    cp_["client_risk"] = np.where(cp_["suspicious"] > 0, "suspicious", np.where(cp_["max_risk"].fillna(0) >= t_review, "review", "low"))
    cp_.reset_index(names="client_id").to_parquet(OUT / f"clients_stage{stage}.parquet", index=False)

    pay = all_tx[all_tx["type"] == "payment"].copy()
    pay["merchant_id"] = pay["merchant_id"].astype(str)
    mp = pay.groupby("merchant_id").agg(tx_count=("amount", "size"), clients=("client_id", "nunique"),
                                        volume=("amount", "sum"), avg_amount=("amount", "mean"),
                                        suspicious=("is_fraud", "sum"), mean_risk=("risk_score", "mean"),
                                        first_tx=("timestamp", "min"), last_tx=("timestamp", "max"))
    mp = mp.join(merchants.set_index("merchant_id")[["registration_date", "merchant_category", "latitude", "longitude"]], how="outer")
    mp["tx_count"] = mp["tx_count"].fillna(0).astype(int)
    mp["suspicious"] = mp["suspicious"].fillna(0).astype(int)
    vict = df[df["type"] == "payment"].groupby(df["merchant_id"].astype(str))[["cp_victims", "cp_victim_share"]].max()
    mp = mp.join(vict)
    share = mp["suspicious"] / mp["tx_count"].clip(lower=1)
    mp["merchant_risk"] = np.where((mp["suspicious"] >= 3) & (share >= 0.2), "suspicious",
                                   np.where(mp["suspicious"] >= 1, "review", "low"))
    mp.reset_index(names="merchant_id").to_parquet(OUT / f"merchants_stage{stage}.parquet", index=False)

    step(80, "Анализ жалоб")
    comp = analyze_complaints(complaints, df)
    (OUT / f"complaints_stage{stage}.json").write_text(json.dumps(comp, ensure_ascii=False, default=str, indent=1))

    step(85, "Графовый анализ: группы связанных подозрительных операций (NetworkX)")
    rings = fraud_rings(res)
    (OUT / f"rings_stage{stage}.json").write_text(json.dumps(rings, ensure_ascii=False, default=str, indent=1))

    step(90, "Итоговый CSV и уведомления")
    path, check = write_submission(stage_ids, res, team, stage)
    elapsed = round(time.time() - t0, 1)
    meta = {"stage": stage, "team": team, "t_review": t_review, "t_fraud": t_fraud, "finished_at": datetime.now().isoformat(timespec="seconds"),
            "elapsed_s": elapsed, "n_tx": int(len(res)), "n_fraud": int(res["is_fraud"].sum()),
            "n_review": int((res["risk_level"] == "review").sum()), "submission": path.name, "check": check}
    (OUT / f"meta_stage{stage}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
    step(100, f"Готово за {elapsed} с")
    return meta
