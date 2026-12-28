"""Диагностика решения на этапе 2 (без разметки — только структура решений, не качество).

1. Из чего складываются блокировки этапа 2 (сеть, магазины-однодневки, поведение).
2. Перенос старых подозрений: опирается ли роль «дропа»/«сборщика»/магазина на активность этапа 2
   или только на историю этапа 1.
3. Новые клиенты и магазины без истории.
4. Isolation Forest: доля этапа 2 в верхних 5% аномальности (при отсутствии дрейфа ≈ 5%).
5. Устойчивость: изменились ли решения по этапу 1 после добавления данных этапа 2.

    python scripts/stage2_diagnostics.py   # -> outputs/stage2_analysis/diagnostics.json
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.services.data_loader import load_stage  # noqa: E402
from backend.services.datasets import OUT as BASE_OUT  # noqa: E402
from backend.services.feature_engineering import build_features  # noqa: E402
from backend.services.risk_scoring import score, COMPONENTS  # noqa: E402
from backend.services.graph_analysis import laundering_network, scam_shops, HOT  # noqa: E402

OUT = BASE_OUT / "stage2_analysis"
NET = ("c_network", "c_launder", "c_shop")


def main():
    tx, stage_ids, clients, merchants, _ = load_stage(2)
    df = build_features(tx, clients, merchants)
    sc = score(df)
    df = pd.concat([df, sc[[c for c in sc.columns if c not in df.columns]]], axis=1)
    df["flag"] = df["risk_score"] >= 50
    s2 = df["stage"].values == 2
    r = {}

    # оценка до сетевого слоя (как в score): нужна для «горячих» переводов
    w = {k: v[0] for k, v in COMPONENTS.items()}
    raw = sum(df[k].values * w[k] for k in COMPONENTS if k not in NET)
    n_strong = (df[[k for k in COMPONENTS if k not in NET]].values >= 0.5).sum(axis=1)
    raw = raw * np.where((n_strong >= 2) | (df["c_logs"].values >= 0.75), 1.0, 0.6)
    pre = 100 * (1 - np.exp(-raw / 30.0))
    hot = pre >= HOT

    # 1. состав блокировок
    f2 = df[s2 & df["flag"].values]
    net_only = f2[(f2[list(NET)].sum(axis=1) > 0) & (pre[s2 & df["flag"].values] < 50)]
    r["flags_stage2"] = {
        "total": int(len(f2)), "p2p": int((f2["type"] == "p2p").sum()), "payment": int((f2["type"] == "payment").sum()),
        "net_role_victim": int((f2["net_role"] == "victim").sum()), "net_role_launder": int((f2["net_role"] == "launder").sum()),
        "scam_shop": int((f2["c_shop"] > 0).sum()),
        "flag_only_because_of_network_or_shop": int(len(net_only)),
        "behavioural_without_network": int((f2[list(NET)].sum(axis=1) == 0).sum()),
        "review": int(((df["risk_score"] >= 30) & ~df["flag"])[s2].sum()),
        "p2p_capped_to_review": int(df.loc[s2, "p2p_capped"].sum()),
    }

    # 2. перенос подозрений: сеть, найденная по всем данным, против сети только по этапу 2
    net_all = laundering_network(df, hot)
    d2 = df[s2].reset_index(drop=True)
    net_s2 = laundering_network(d2, hot[s2])
    roles_all = net_all["mules"] | net_all["collectors"]
    roles_s2 = net_s2["mules"] | net_s2["collectors"]
    # роль «актуальна», если у счёта на этапе 2 есть горячий входящий перевод или он сам на этапе 2
    # пересылает деньги внутрь сети
    p2 = df[s2 & (df["is_p2p"].values == 1)]
    hot2 = hot[s2 & (df["is_p2p"].values == 1)]
    hot_in_s2 = set(p2.loc[hot2, "cp"].astype(str))
    fwd_s2 = set(p2.loc[p2["cp"].astype(str).isin(roles_all), "client_id"].astype(str))
    active = {a for a in roles_all if a in hot_in_s2 or a in fwd_s2}
    rec = f2["cp"].astype(str)
    snd = f2["client_id"].astype(str)
    netf = f2[f2["net_role"] != ""]
    involved = np.where(netf["net_role"] == "victim", netf["cp"].astype(str), netf["cp"].astype(str))
    stale_mask = ~pd.Series(involved).isin(active).values & ~netf["client_id"].astype(str).isin(active).values
    r["carry_over"] = {
        "network_accounts_all_data": len(roles_all), "mules_all": len(net_all["mules"]), "collectors_all": len(net_all["collectors"]),
        "shells_all": len(net_all["shells"]),
        "network_accounts_stage2_only": len(roles_s2), "mules_stage2_only": len(net_s2["mules"]),
        "network_accounts_active_in_stage2": len(active),
        "network_accounts_seen_in_stage2_tx": len(roles_all & (set(d2["client_id"].astype(str)) | set(d2["cp"].astype(str)))),
        "stage2_network_flags": int(len(netf)),
        "stage2_network_flags_on_accounts_without_stage2_evidence": int(stale_mask.sum()),
        "stage2_victim_flags_also_found_by_stage2_only_network": int(net_s2["victim"][d2.index[(d2["net_role"] == "victim").values]].sum()) if len(d2) else 0,
    }
    shops_all, shops_s2 = scam_shops(df), scam_shops(d2)
    r["scam_shops"] = {"all_data": len(shops_all), "stage2_only": len(shops_s2),
                       "stage2_payments_to_them": int(((df["c_shop"] > 0) & s2).sum()),
                       "shops_with_stage2_payments": int(df.loc[s2 & (df["c_shop"].values > 0), "cp"].nunique())}

    # 3. новые клиенты / магазины
    t1 = df[~s2]
    hist_c = set(t1["client_id"].astype(str)) | set(t1["cp"].astype(str))
    hist_m = set(t1.loc[t1["is_p2p"] == 0, "cp"].astype(str))
    d2f = df[s2]
    no_hist = ~d2f["client_id"].astype(str).isin(hist_c)
    new_m = (d2f["is_p2p"] == 0) & ~d2f["cp"].astype(str).isin(hist_m)
    rate = lambda m: {"tx": int(m.sum()), "flag": int(d2f.loc[m, "flag"].sum()),
                      "flag_rate": round(float(d2f.loc[m, "flag"].mean()) if m.sum() else 0, 4),
                      "review_rate": round(float(((d2f.loc[m, "risk_score"] >= 30) & ~d2f.loc[m, "flag"]).mean()) if m.sum() else 0, 4)}
    r["new_entities"] = {"senders_without_history": rate(no_hist.values), "senders_with_history": rate(~no_hist.values),
                         "payments_new_merchants": rate(new_m.values), "payments_known_merchants": rate(((d2f["is_p2p"] == 0) & ~new_m).values)}

    # 4. Isolation Forest
    r["isolation_forest"] = {"share_top5_stage1": round(float((df.loc[~s2, "c_ml"] > 0).mean()), 4),
                             "share_top5_stage2": round(float((df.loc[s2, "c_ml"] > 0).mean()), 4),
                             "mean_risk_stage1": round(float(df.loc[~s2, "risk_score"].mean()), 3),
                             "mean_risk_stage2": round(float(df.loc[s2, "risk_score"].mean()), 3),
                             "flag_rate_stage1": round(float(df.loc[~s2, "flag"].mean()), 4),
                             "flag_rate_stage2": round(float(df.loc[s2, "flag"].mean()), 4)}

    # 5. устойчивость решений этапа 1
    p1 = BASE_OUT / "team_clickguard_stage1.csv"
    if p1.exists():
        a = pd.read_csv(p1).set_index("transaction_id")["is_fraud"]
        b = df.loc[~s2].set_index("transaction_id")["flag"].astype(int).reindex(a.index)
        r["stage1_stability"] = {"stage1_flags_original": int(a.sum()), "stage1_flags_with_stage2_data": int(b.sum()),
                                 "changed": int((a != b).sum())}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "diagnostics.json").write_text(json.dumps(r, ensure_ascii=False, indent=1, default=str))
    print(json.dumps(r, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
