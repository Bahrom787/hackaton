"""Hybrid Risk Score: behavioural rules + Isolation Forest + graph propagation (mules / scam merchants).
Every component is in [0,1]; the final score is 0..100."""
from __future__ import annotations
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

import os
from pathlib import Path

from dotenv import load_dotenv

from .feature_engineering import FEATURES

load_dotenv(Path(__file__).resolve().parents[2] / ".env")   # переключатели доступны и в ноутбуке, и в backend

# Переключатели для экспериментов на лидерборде (см. AUDIT.md, раздел 7):
#   FLAG_LAUNDERING=0  — не помечать движение денег внутри сети дропов (только переводы жертв)
#   CAP_P2P=0          — не ограничивать оценку переводов получателям вне сети
FLAG_LAUNDERING = os.getenv("FLAG_LAUNDERING", "1") != "0"
CAP_P2P = os.getenv("CAP_P2P", "1") != "0"
P2P_CAP = 34.0   # уровень «Простой»: подтверждение по SMS вместо блокировки


def sig(x):
    x = np.clip(x, -50, 50)
    return 1.0 / (1.0 + np.exp(-x))


# component -> (weight, human-readable reason)
COMPONENTS = {
    "c_amount":     (14, "Сумма значительно выше обычной для клиента"),
    "c_new_cp":     (6,  "Первая операция с этим получателем/магазином"),
    "c_night":      (6,  "Операция ночью, нетипично для клиента"),
    "c_card_test":  (16, "Серия мелких «пробных» списаний перед крупной операцией"),
    "c_fail_retry": (14, "Отказ на крупную сумму и сразу повтор меньшими суммами"),
    "c_structuring":(14, "Дробление: повторяющиеся крупные одинаковые переводы"),
    "c_burst_new":  (12, "Несколько крупных переводов новому получателю за короткое время"),
    "c_mule":       (16, "Получатель похож на «дропа» (много новых отправителей / молодой аккаунт)"),
    "c_scam_merch": (18, "Новый магазин с массовыми первыми покупками разных клиентов"),
    "c_new_cat":    (6,  "Покупка в категории, где клиент раньше не платил"),
    "c_velocity":   (6,  "Резкий рост частоты операций"),
    "c_graph":      (14, "Контрагент связан с другими подозрительными операциями"),
    "c_session":    (12, "Входит в серию операций клиента рядом с высокорисковой операцией"),
    "c_ml":         (6,  "Isolation Forest: статистически аномальная операция"),
    "c_passthru":   (12, "Получатель сразу переслал деньги дальше (транзитный счёт)"),
    "c_logs":       (14, "Логи: новое устройство/канал, смена города за минуты или подозрительный комментарий"),
    "c_network":    (45, "Получатель — «дроп»: собирает переводы жертв и пересылает их сборщикам сети"),
    "c_launder":    (45, "Вывод денег: перевод внутри сети дропов или платёж в подставной магазин"),
    "c_shop":       (45, "Магазин-однодневка: только разовые покупки сразу после подключения"),
}


def _components(df: pd.DataFrame) -> pd.DataFrame:
    c = pd.DataFrame(index=df.index)
    z = df["amt_z"].values
    big = sig(2.2 * (z - 1.2))  # «крупно для этого клиента»
    c["c_amount"] = big * np.where(df["above_p95"] == 1, 1.0, 0.6)
    c["c_new_cp"] = df["new_cp"].values * (0.3 + 0.7 * big)
    c["c_night"] = df["night"].values * np.clip(1.0 - 4 * df["c_night_share"].values, 0, 1)
    burst_small = np.clip((df["small_3h"].values - 1) / 3.0, 0, 1)
    probe = df["night"].values * (df["same_cp_1h"].values >= 1) * (z < 0) * np.clip(1.0 - 4 * df["c_night_share"].values, 0, 1)
    c["c_card_test"] = np.maximum(burst_small * np.maximum(big, 0.5 * (df["same_cp_1h"].values >= 2)), probe)
    c["c_fail_retry"] = np.maximum(df["after_big_fail"].values * sig(2.0 * (z - 0.5)),
                                   0.6 * np.clip(df["big_fail_1h"].values, 0, 1) * big * (1 - df["failed"].values))
    c["c_structuring"] = np.clip(df["same_amt_24h"].values / 2.0, 0, 1) * big * df["is_p2p"].values
    young_pair = (df["fresh_pair"].values == 1) & (df["same_cp_3d"].values >= 1)
    c["c_burst_new"] = young_pair * df["is_p2p"].values * big
    small_hub = (df["r_in_deg"].values < 80)
    r_young = sig((60 - df["r_age_d"].values) / 15.0) * small_hub
    r_vict = np.clip((df["cp_victims"].values - 1) / 3.0, 0, 1) * np.clip(df["cp_victim_share"].values / 0.4, 0, 1) * small_hub
    fresh = np.maximum(df["new_cp"].values, df["fresh_pair"].values)
    c["c_mule"] = df["is_p2p"].values * np.maximum(0.6 * r_young, r_vict) * (0.3 + 0.7 * big) * fresh
    m_young = sig((45 - df["m_age_d"].values) / 10.0)
    m_vict = np.clip((df["cp_victims"].values - 1) / 3.0, 0, 1) * np.clip(df["cp_victim_share"].values / 0.4, 0, 1)
    m_new = m_young * np.clip((df["m_new_share"].values - 0.5) / 0.4, 0, 1) * np.clip(df["m_clients"].values / 10.0, 0, 1)
    fresh_m = np.maximum(df["new_cp"].values, df["fresh_pair"].values)
    c["c_scam_merch"] = (1 - df["is_p2p"].values) * np.maximum(m_new, m_vict * fresh_m)
    c["c_new_cat"] = (1 - df["cat_seen"].values) * df["new_cp"].values * big
    c["c_velocity"] = np.clip((df["vel_ratio"].values - 3) / 6.0, 0, 1)
    # транзит: получатель с малым кругом отправителей за сутки пересылает ≥ полученного (≥2 исходящих)
    fwd = np.clip((df["r_fwd_ratio"].values - 0.7) / 0.8, 0, 1) * (df["r_fwd_n"].values >= 2)
    c["c_passthru"] = df["is_p2p"].values * fwd * (df["r_in_deg"].values <= 20) * fresh * big
    # необязательные поля логов (на этапе 1 отсутствуют — компонент равен 0)
    c["c_logs"] = np.maximum.reduce([
        df["dev_new"].values * 0.8,
        np.where(df["geo_jump"].values == 2, 1.0, (df["geo_jump"].values == 1) * (0.5 + 0.5 * big)),
        df["comment_sus"].values * 1.0,
        0.5 * df["chan_new"].values * big,
        0.4 * df["ip_new"].values * big,
    ])
    return c


def _isolation(df: pd.DataFrame, random_state=42) -> np.ndarray:
    X = df[FEATURES].astype(float).copy()
    for col in ["c_age_d", "r_age_d", "m_age_d"]:
        X[col] = np.log1p(X[col].clip(lower=0))
    for col in ["r_in_deg", "m_clients", "gap_prev_h", "sum24_ratio", "amt_ratio"]:
        X[col] = np.log1p(X[col].clip(lower=0))
    X = X.fillna(0).values
    rng = np.random.RandomState(random_state)
    fit_idx = rng.choice(len(X), size=min(120_000, len(X)), replace=False)
    iso = IsolationForest(n_estimators=150, max_samples=512, contamination="auto", random_state=random_state, n_jobs=-1)
    iso.fit(X[fit_idx])
    s = -iso.score_samples(X)  # higher = more anomalous
    ranks = pd.Series(s).rank(pct=True).values
    return np.clip((ranks - 0.95) / 0.05, 0, 1)  # only the top 5% contributes


def _graph_propagation(df: pd.DataFrame, base: np.ndarray) -> np.ndarray:
    """Counterparties that receive several independent high-risk operations are suspicious;
    other operations to them inherit that suspicion (mule accounts, scam shops)."""
    hot = (base >= np.quantile(base, 0.995)).astype(float)
    cp = df["cp"].values
    tmp = pd.DataFrame({"cp": cp, "client": df["client_id"].astype(str).values, "hot": hot})
    hot_clients = tmp[tmp.hot == 1].groupby("cp")["client"].nunique()
    all_clients = tmp.groupby("cp")["client"].nunique()
    share = (hot_clients / all_clients).reindex(all_clients.index).fillna(0)
    strength = np.clip((hot_clients.reindex(all_clients.index).fillna(0) - 1) / 3.0, 0, 1) * np.clip(share * 3, 0, 1)
    g = pd.Series(cp).map(strength).fillna(0).values
    big = sig(2.2 * (df["amt_z"].values - 1.0))
    return g * np.maximum(df["new_cp"].values, 0.5) * (0.4 + 0.6 * big)


def _session(df: pd.DataFrame, pre: np.ndarray, window_h: float = 3.0, k: int = 8) -> np.ndarray:
    """df is sorted by (client, time). Max pre-score of the client's neighbours within ±window."""
    cl = df["client_id"].cat.codes.values
    t = df["t"].values
    best = np.zeros(len(df))
    for sh in range(1, k + 1):
        for sgn in (1, -1):
            j = np.arange(len(df)) + sgn * sh
            valid = (j >= 0) & (j < len(df))
            jj = np.clip(j, 0, len(df) - 1)
            ok = valid & (cl[jj] == cl) & (np.abs(t[jj] - t) <= window_h * 3600)
            best = np.where(ok, np.maximum(best, pre[jj]), best)
    hot = np.clip((best - 55) / 20.0, 0, 1)
    fresh = np.maximum(df["new_cp"].values, df["fresh_pair"].values)
    unusual = np.maximum(fresh, (df["amt_z"].values > 0.6) | (df["night"].values == 1) | (df["after_big_fail"].values == 1))
    return hot * unusual * (pre < best)


def score(df: pd.DataFrame, random_state: int = 42, flag_laundering: bool | None = None, cap_p2p: bool | None = None) -> pd.DataFrame:
    from .graph_analysis import laundering_network, scam_shops, HOT
    flag_laundering = FLAG_LAUNDERING if flag_laundering is None else flag_laundering
    cap_p2p = CAP_P2P if cap_p2p is None else cap_p2p
    comp = _components(df)
    for k in ("c_network", "c_launder", "c_shop"):
        comp[k] = 0.0
    comp["c_ml"] = _isolation(df, random_state)
    w = {k: v[0] for k, v in COMPONENTS.items()}
    base = sum(comp[k].values * w[k] for k in comp.columns if k in w)
    comp["c_graph"] = _graph_propagation(df, base)
    comp["c_session"] = 0.0
    pre = sum(comp[k].values * w[k] for k in COMPONENTS)
    comp["c_session"] = _session(df, 100 * (1 - np.exp(-pre / 30.0)))
    raw = sum(comp[k].values * w[k] for k in COMPONENTS)
    # не наказываем за один слабый признак: требуется совпадение нескольких факторов
    n_strong = (comp[list(COMPONENTS)].values >= 0.5).sum(axis=1)
    # явные сигналы логов (подозрительный текст, смена города за минуты) не ослабляются правилом «одного признака»
    decisive = comp["c_logs"].values >= 0.75
    raw = raw * np.where((n_strong >= 2) | decisive, 1.0, 0.6)
    risk = 100 * (1 - np.exp(-raw / 30.0))

    # --- структура сети: дропы, сборщики, подставные магазины, магазины-однодневки ---
    net = laundering_network(df, risk >= HOT)
    is_p2p = df["is_p2p"].values == 1
    comp["c_network"] = net["victim"].astype(float)
    comp["c_launder"] = net["launder"].astype(float) * (1.0 if flag_laundering else 0.0)
    comp["c_shop"] = ((~is_p2p) & df["cp"].astype(str).isin(scam_shops(df)).values).astype(float)
    extra = sum(comp[k].values * w[k] for k in ("c_network", "c_launder", "c_shop"))
    risk = np.where(extra > 0, 100 * (1 - np.exp(-(raw + extra) / 30.0)), risk)
    # перевод получателю вне сети («не всё странное — мошенничество: люди переводят деньги родным»):
    # не блокируем, а запрашиваем подтверждение. Исключение — молодой счёт, который сразу пересылает деньги дальше.
    in_net = net["victim"] | net["launder"]
    mule_like = (df["r_age_d"].values < 60) & (comp["c_passthru"].values > 0)
    capped = is_p2p & ~in_net & ~mule_like & (risk > P2P_CAP) & cap_p2p & bool(net["mules"])
    risk = np.where(capped, P2P_CAP, risk)
    n_strong = (comp[list(COMPONENTS)].values >= 0.5).sum(axis=1)
    out = comp.copy()
    out["p2p_capped"] = capped.astype(np.int8)
    out["net_role"] = np.select([net["victim"], net["launder"]], ["victim", "launder"], "")
    out["risk_score"] = np.round(risk, 2)
    out["n_signals"] = n_strong
    return out


def reasons_for(row: pd.Series, top: int = 4) -> list[dict]:
    items = []
    for k, (w, text) in COMPONENTS.items():
        v = float(row.get(k, 0) or 0)
        if v >= 0.25:
            items.append({"code": k, "weight": round(v * w, 2), "description": text})
    items.sort(key=lambda x: -x["weight"])
    return items[:top]


def level(score_value, t_review: float, t_fraud: float) -> str:
    return np.select([score_value >= t_fraud, score_value >= t_review], ["suspicious", "review"], "low")
