"""Эксперименты ClickGuard AI (этап 1): чувствительность порогов, baseline организаторов, Isolation Forest,
гибрид, абляция компонентов Risk Score, вклад распространения риска.

Разметки нет, поэтому F2 здесь НЕ считается. Единственный доступный ориентир — 26 операций из 10 жалоб,
найденные вручную при расследовании (scratch/seeds.txt, в алгоритме не используются). Это прокси-проверка
полноты на известных эпизодах, а не оценка качества. Настоящий F2 — только по лидерборду организаторов.

Запуск из корня проекта:  python experiments.py      → outputs/experiments/
"""
from __future__ import annotations
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from backend.services import risk_scoring as rs                      # noqa: E402
from backend.services.data_loader import load_stage                   # noqa: E402
from backend.services.datasets import OUT as BASE_OUT                 # noqa: E402
from backend.services.feature_engineering import build_features, FEATURES  # noqa: E402

STAGE, TEAM = 1, "clickguard"
OUT = BASE_OUT / "experiments"
OUT.mkdir(parents=True, exist_ok=True)
SEEDS_FILE = ROOT / "scratch" / "seeds.txt"


def save(ids: pd.Series, flags: pd.Series, name: str) -> Path:
    sub = pd.DataFrame({"transaction_id": ids.values}).merge(
        pd.DataFrame({"transaction_id": flags.index, "is_fraud": flags.values.astype(int)}), on="transaction_id", how="left")
    sub["is_fraud"] = sub["is_fraud"].fillna(0).astype(int)
    assert len(sub) == len(ids) and sub["transaction_id"].is_unique
    p = OUT / f"team_{TEAM}_stage{STAGE}_{name}.csv"
    sub.to_csv(p, index=False)
    return p


def main():
    t0 = time.time()
    tx, stage_ids, clients, merchants, complaints = load_stage(STAGE)
    df = build_features(tx, clients, merchants)
    cur = df["stage"].values == STAGE

    seeds = set(SEEDS_FILE.read_text().split()) if SEEDS_FILE.exists() else set()
    seed_client = {}
    if seeds:
        s = df[df["transaction_id"].isin(seeds)]
        seed_client = dict(zip(s["transaction_id"], s["client_id"].astype(str)))
    comp_by_client = dict(zip(complaints["client_id"].astype(str), complaints["complaint_id"]))

    def proxy(flag: np.ndarray) -> dict:
        f = pd.Series(flag, index=df["transaction_id"].values)
        hit = [t for t in seeds if f.get(t, 0) == 1]
        comps = {comp_by_client.get(seed_client[t]) for t in hit} - {None}
        n = int(flag[cur].sum())
        return {"flagged": n, "flagged_pct": round(100 * n / int(cur.sum()), 2),
                "seed_tx_found": f"{len(hit)}/{len(seeds)}", "complaints_covered": f"{len(comps)}/{len(complaints)}"}

    rows = []
    # --- 1. baseline организаторов (два правила из sample_submission.ipynb, дословно) ---
    usual = df["client_id"].map(df.groupby("client_id", observed=True)["amount"].median()).astype(float)
    night = df["timestamp"].dt.hour < 6
    order = df.sort_values("timestamp").index
    new_recipient = (df["type"] == "p2p") & ~df.loc[order].duplicated(["client_id", "recipient_id"]).reindex(df.index)
    base = ((night & (df["amount"] > 5 * usual)) | (new_recipient & (df["amount"] > 10 * usual))).astype(int).values
    save(stage_ids, pd.Series(base[cur], index=df.loc[cur, "transaction_id"]), "baseline_organizers")
    rows.append({"method": "Baseline организаторов (2 правила)", **proxy(base)})

    # --- 2. гибрид (как в продукте) ---
    sc = rs.score(df, random_state=42)
    risk = sc["risk_score"].values
    hyb = (risk >= 50).astype(int)

    # --- 3. только Isolation Forest, тот же бюджет помеченных, что у гибрида ---
    X = df[FEATURES].astype(float).copy()
    for col in ["c_age_d", "r_age_d", "m_age_d", "r_in_deg", "m_clients", "gap_prev_h", "sum24_ratio", "amt_ratio"]:
        X[col] = np.log1p(X[col].clip(lower=0))
    from sklearn.ensemble import IsolationForest
    Xv = X.fillna(0).values
    rng = np.random.RandomState(42)
    iso = IsolationForest(n_estimators=150, max_samples=512, random_state=42, n_jobs=-1).fit(Xv[rng.choice(len(Xv), min(120_000, len(Xv)), replace=False)])
    iso_s = -iso.score_samples(Xv)
    k = int(hyb[cur].sum())
    thr = np.sort(iso_s[cur])[::-1][k - 1]
    iso_flag = (iso_s >= thr).astype(int)
    save(stage_ids, pd.Series(iso_flag[cur], index=df.loc[cur, "transaction_id"]), "isolation_forest_only")
    rows.append({"method": f"Только Isolation Forest (топ-{k})", **proxy(iso_flag)})
    save(stage_ids, pd.Series(hyb[cur], index=df.loc[cur, "transaction_id"]), "hybrid_t50")
    rows.append({"method": "Гибрид ClickGuard, порог 50", **proxy(hyb)})

    # --- 3a. варианты сетевого детектора (для проверки на лидерборде) ---
    variants = []
    for name, kw, label in [("no_laundering", {"flag_laundering": False}, "Гибрид без пометки вывода денег (только переводы жертв)"),
                            ("no_p2p_cap", {"cap_p2p": False}, "Гибрид без ограничения переводов вне сети"),
                            ("v1_before_network", {"flag_laundering": False, "cap_p2p": False, "_no_net": True}, "Версия до сетевого детектора")]:
        no_net = kw.pop("_no_net", False)
        if no_net:
            orig_w = {k: rs.COMPONENTS[k] for k in ("c_network", "c_launder", "c_shop")}
            for k in orig_w:
                rs.COMPONENTS[k] = (0, orig_w[k][1])
        r2 = rs.score(df, random_state=42, **kw)["risk_score"].values
        if no_net:
            rs.COMPONENTS.update(orig_w)
        f2 = (r2 >= 50).astype(int)
        if no_net:
            hot0 = r2 >= 50      # оценка до сетевого детектора — вход для построения сети
        save(stage_ids, pd.Series(f2[cur], index=df.loc[cur, "transaction_id"]), name)
        variants.append({"method": label, **proxy(f2)})
    rows += variants

    # --- 3b. устойчивость сети к параметрам ---
    from backend.services.graph_analysis import laundering_network
    net_grid = []
    for sk, ss, ns in [(3, 0.4, 0.5), (2, 0.4, 0.5), (4, 0.4, 0.5), (3, 0.3, 0.5), (3, 0.6, 0.5), (3, 0.4, 0.4), (3, 0.4, 0.7)]:
        n_ = laundering_network(df, hot0, seed_k=sk, seed_share=ss, net_share=ns)
        net_grid.append({"seed_k": sk, "seed_share": ss, "net_share": ns, "seed_mules": len(n_["seed"]), "mules": len(n_["mules"]),
                         "collectors": len(n_["collectors"]), "shells": len(n_["shells"]),
                         "victim_tx": int(n_["victim"][cur].sum()), "launder_tx": int(n_["launder"][cur].sum())})
    pd.DataFrame(net_grid).to_csv(OUT / "network_sensitivity.csv", index=False)

    # пересечения
    def jac(a, b):
        a, b = a[cur] == 1, b[cur] == 1
        return round((a & b).sum() / max((a | b).sum(), 1), 3)
    overlaps = {"hybrid∩baseline / hybrid∪baseline": jac(hyb, base), "hybrid∩IF / hybrid∪IF": jac(hyb, iso_flag),
                "baseline flagged also by hybrid": f"{int(((base == 1) & (hyb == 1))[cur].sum())}/{int(base[cur].sum())}"}

    # --- 4. чувствительность порога блокировки 35..75 ---
    sens = []
    for t in range(35, 80, 5):
        f = (risk >= t).astype(int)
        save(stage_ids, pd.Series(f[cur], index=df.loc[cur, "transaction_id"]), f"t{t}")
        sens.append({"threshold": t, **proxy(f)})

    # --- 5. абляция: вес компонента = 0, остальное как есть (IF не пересчитывается) ---
    ml = sc["c_ml"].values
    orig = dict(rs.COMPONENTS)
    real_iso = rs._isolation
    rs._isolation = lambda d, random_state=42: ml
    abl = []
    try:
        for comp in list(orig) + ["c_graph+c_session"]:
            names = comp.split("+")
            for nm in names:
                rs.COMPONENTS[nm] = (0, orig[nm][1])
            r2 = rs.score(df, random_state=42)["risk_score"].values
            f2 = (r2 >= 50).astype(int)
            lost = int(((hyb == 1) & (f2 == 0))[cur].sum())
            gained = int(((hyb == 0) & (f2 == 1))[cur].sum())
            abl.append({"component": comp, "weight": "+".join(str(orig[n][0]) for n in names), "description": " / ".join(orig[n][1] for n in names),
                        "flags_without": int(f2[cur].sum()), "lost_flags": lost, "new_flags": gained, **{"seed_tx_found": proxy(f2)["seed_tx_found"]}})
            for nm in names:
                rs.COMPONENTS[nm] = orig[nm]
    finally:
        rs.COMPONENTS.clear(); rs.COMPONENTS.update(orig)
        rs._isolation = real_iso

    # --- 6. распространение риска: сколько блокировок держится только на c_graph / c_session ---
    comps = sc[list(orig)]
    w = np.array([orig[c][0] for c in orig])
    cur_sc = sc[cur]
    contrib = comps[cur].values * w
    share_prop = (comps[cur][["c_graph", "c_session"]].values * np.array([orig["c_graph"][0], orig["c_session"][0]])).sum(1) / np.maximum(contrib.sum(1), 1e-9)
    flagged = cur_sc["risk_score"].values >= 50
    prop = {"flagged": int(flagged.sum()),
            "flags_where_propagation_>50%_of_score": int((flagged & (share_prop > 0.5)).sum()),
            "flags_with_any_propagation": int((flagged & (share_prop > 0)).sum())}

    pd.DataFrame(rows).to_csv(OUT / "methods.csv", index=False)
    pd.DataFrame(sens).to_csv(OUT / "threshold_sensitivity.csv", index=False)
    pd.DataFrame(abl).to_csv(OUT / "ablation.csv", index=False)
    summary = {"note": "F2 не рассчитывается: разметки нет. seed_tx_found — прокси-полнота на 26 операциях из жалоб.",
               "methods": rows, "overlaps": overlaps, "network_sensitivity": net_grid, "threshold_sensitivity": sens, "ablation": abl, "propagation": prop,
               "elapsed_s": round(time.time() - t0, 1)}
    (OUT / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1))
    print(pd.DataFrame(rows).to_string(index=False)); print(overlaps)
    print(pd.DataFrame(net_grid).to_string(index=False))
    print(pd.DataFrame(sens).to_string(index=False))
    print(pd.DataFrame(abl).drop(columns=["description"]).to_string(index=False)); print(prop)


if __name__ == "__main__":
    main()
