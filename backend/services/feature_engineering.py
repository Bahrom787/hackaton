"""Vectorised behavioural, merchant and graph features for each transaction.
All windows are backward-looking (only past events) so the same code works on new data."""
from __future__ import annotations
import numpy as np
import pandas as pd

H = 3600
D = 86400


def _comb(key: np.ndarray, t: np.ndarray) -> np.ndarray:
    """Monotone (key, time) code. Time is taken from the start of the data so that key*1e9 + t stays
    far below 2**53 and float64 keeps one-second precision for any realistic number of keys."""
    return key.astype(np.float64) * 1e9 + (t - T0).astype(np.float64)


T0 = 1_700_000_000  # 2023-11-14; all data is later, the period fits in 1e9 seconds (31 years)


def _window_count(key: np.ndarray, t: np.ndarray, w: int) -> np.ndarray:
    """For rows sorted by (key, t): number of previous rows of same key within (t-w, t]."""
    comb = _comb(key, t)
    left = np.searchsorted(comb, comb - w, side="left")
    return np.arange(len(comb)) - left


def _window_sum(key, t, vals, w):
    comb = _comb(key, t)
    left = np.searchsorted(comb, comb - w, side="left")
    cs = np.concatenate([[0.0], np.cumsum(vals, dtype=np.float64)])
    idx = np.arange(len(comb))
    return cs[idx] - cs[left]


def build_features(tx: pd.DataFrame, clients: pd.DataFrame, merchants: pd.DataFrame) -> pd.DataFrame:
    df = tx.copy()
    df["t"] = df["timestamp"].values.astype("datetime64[s]").astype("int64")
    df["is_p2p"] = (df["type"] == "p2p").astype(np.int8)
    df["failed"] = (df["status"] == "failed").astype(np.int8)
    df["cp"] = np.where(df["is_p2p"] == 1, df["recipient_id"].astype(str), df["merchant_id"].astype(str))
    df["hour"] = df["timestamp"].dt.hour.astype(np.int8)
    df["night"] = (df["hour"] < 6).astype(np.int8)
    df["log_amt"] = np.log1p(df["amount"].astype(float))

    df = df.sort_values(["client_id", "t", "transaction_id"], kind="stable").reset_index(drop=True)
    ckey = df["client_id"].cat.codes.values.astype(np.int64)
    t = df["t"].values

    # --- client baseline (robust, on successful operations) ---
    ok = df[df["failed"] == 0]
    g = ok.groupby("client_id", observed=True)["log_amt"]
    med = g.median()
    mad = (ok["log_amt"] - ok["client_id"].map(med).astype(float)).abs().groupby(ok["client_id"], observed=True).median()
    df["c_med_log"] = df["client_id"].map(med).astype(float).fillna(df["log_amt"].median())
    df["c_mad_log"] = df["client_id"].map(mad).astype(float).fillna(1.0)
    df["amt_z"] = (df["log_amt"] - df["c_med_log"]) / (1.4826 * df["c_mad_log"] + 0.35)
    df["amt_ratio"] = np.expm1(df["log_amt"]) / np.expm1(df["c_med_log"]).clip(lower=1)
    df["c_p95"] = df["client_id"].map(ok.groupby("client_id", observed=True)["amount"].quantile(0.95)).astype(float)
    df["above_p95"] = (df["amount"] > df["c_p95"]).astype(np.int8)
    df["c_cnt"] = df.groupby("client_id", observed=True)["t"].transform("size")
    df["c_night_share"] = df.groupby("client_id", observed=True)["night"].transform("mean")
    df["c_p2p_share"] = df.groupby("client_id", observed=True)["is_p2p"].transform("mean")
    df["prev_cnt"] = df.groupby("client_id", observed=True).cumcount()

    # --- velocity ---
    df["n_1h"] = _window_count(ckey, t, H)
    df["n_24h"] = _window_count(ckey, t, D)
    df["n_7d"] = _window_count(ckey, t, 7 * D)
    span_days = max((t.max() - t.min()) / D, 1.0)          # реальная длина периода (этап 1 + этап 2)
    df["c_daily_rate"] = df["c_cnt"] / span_days
    df["vel_ratio"] = df["n_24h"] / (df["c_daily_rate"] + 0.3)
    df["fail_1h"] = _window_sum(ckey, t, df["failed"].values, H)
    df["sum_24h"] = _window_sum(ckey, t, df["amount"].values.astype(float), D)
    df["sum24_ratio"] = df["sum_24h"] / np.expm1(df["c_med_log"]).clip(lower=1)
    small = (df["amount"] < 0.3 * np.expm1(df["c_med_log"])).astype(np.int8).values
    df["small_3h"] = _window_sum(ckey, t, small, 3 * H)
    gap = df.groupby("client_id", observed=True)["t"].diff()
    df["gap_prev_h"] = (gap / H).fillna(1e4)

    # --- counterparty novelty ---
    df["new_cp"] = (~df.duplicated(["client_id", "cp"])).astype(np.int8)
    df.loc[df["prev_cnt"] < 3, "new_cp"] = 0  # нет истории — новизна неинформативна
    pair = (df["client_id"].astype(str) + "|" + df["cp"]).astype("category").cat.codes.values.astype(np.int64)
    order = np.lexsort((t, pair))
    inv = np.empty_like(order); inv[order] = np.arange(len(order))
    ps, ts_ = pair[order], t[order]
    df["same_cp_1h"] = _window_count(ps, ts_, H)[inv]
    df["same_cp_3d"] = _window_count(ps, ts_, 3 * D)[inv]
    df["pair_total"] = df.groupby(["client_id", "cp"], observed=True)["t"].transform("size")
    df["pair_rank"] = df.groupby(["client_id", "cp"], observed=True).cumcount()
    # прошлый отказ на большую сумму тому же получателю
    # последний отказ в паре (не обязательно непосредственно предыдущая операция)
    pk = df["client_id"].astype(str) + "|" + df["cp"]
    f_t = df["t"].where(df["failed"] == 1).astype(float)
    f_a = df["amount"].where(df["failed"] == 1).astype(float)
    last_f_t = f_t.groupby(pk).shift(1)
    last_f_a = f_a.groupby(pk).shift(1)
    last_f_t = last_f_t.groupby(pk).ffill()
    last_f_a = last_f_a.groupby(pk).ffill()
    gap_f = (df["t"] - last_f_t).fillna(1e12)
    df["after_big_fail"] = ((last_f_a.fillna(0) > df["amount"] * 1.05) & (gap_f < 2 * H)).astype(np.int8)
    # любой крупный отказ клиента за последний час (к любому контрагенту)
    big_fail = ((df["failed"] == 1) & (df["log_amt"] > df["c_med_log"] + 1.0)).astype(np.int8).values
    df["big_fail_1h"] = _window_sum(ckey, t, big_fail, H)  # окно не включает текущую операцию
    # повторяющиеся крупные одинаковые суммы за сутки (структурирование)
    amt_key = (df["client_id"].astype(str) + "|" + (df["amount"] // 1000).astype(str)).astype("category").cat.codes.values.astype(np.int64)
    o2 = np.lexsort((t, amt_key)); inv2 = np.empty_like(o2); inv2[o2] = np.arange(len(o2))
    df["same_amt_24h"] = _window_count(amt_key[o2], t[o2], D)[inv2]
    df["new_cp_24h"] = _window_sum(ckey, t, df["new_cp"].values, D)

    # --- client account ---
    creg = clients.set_index("client_id")["registration_date"]
    df["c_age_d"] = ((df["timestamp"] - df["client_id"].astype(str).map(creg)).dt.total_seconds() / D).fillna(9999)

    # --- recipient (graph) features ---
    p2p = df[df["is_p2p"] == 1]
    rcp = p2p["recipient_id"].astype(str)
    in_deg = p2p.groupby(rcp)["client_id"].nunique()
    in_vol = p2p.groupby(rcp)["amount"].sum()
    out_deg = df[df["is_p2p"] == 1].groupby(df["client_id"].astype(str))["recipient_id"].nunique()
    sender_cnt = df.groupby(df["client_id"].astype(str))["t"].size()
    r = df["recipient_id"].astype(str)
    df["r_in_deg"] = np.where(df["is_p2p"] == 1, r.map(in_deg).fillna(0), 0)
    df["r_in_vol"] = np.where(df["is_p2p"] == 1, r.map(in_vol).fillna(0), 0)
    df["r_out_cnt"] = np.where(df["is_p2p"] == 1, r.map(sender_cnt).fillna(0), 0)
    df["r_age_d"] = np.where(df["is_p2p"] == 1, ((df["timestamp"] - r.map(creg)).dt.total_seconds() / D).fillna(9999), 9999)
    # получатель-«дроп»: много новых отправителей в короткое окно
    rp = p2p[["t", "client_id"]].copy(); rp["r"] = rcp.values
    rp["first"] = ~rp.duplicated(["r", "client_id"])
    rp = rp.sort_values(["r", "t"])
    rkey = rp["r"].astype("category").cat.codes.values.astype(np.int64)
    rp["r_new_senders_7d"] = _window_sum(rkey, rp["t"].values, rp["first"].values.astype(float), 7 * D)
    rp["r_in_24h"] = _window_count(rkey, rp["t"].values, D) + 1
    df["r_new_senders_7d"] = 0.0; df["r_in_24h"] = 0.0
    df.loc[rp.index, "r_new_senders_7d"] = rp["r_new_senders_7d"].values
    df.loc[rp.index, "r_in_24h"] = rp["r_in_24h"].values
    # получатель, у которого почти нет собственной «нормальной» жизни (только принимает)
    df["r_passive"] = np.where(df["is_p2p"] == 1, (df["r_out_cnt"] <= 2).astype(np.int8), 0)

    # --- merchant features ---
    m = merchants.set_index("merchant_id")
    mid = df["merchant_id"].astype(str)
    pay = df["is_p2p"] == 0
    df["m_age_d"] = np.where(pay, ((df["timestamp"] - mid.map(m["registration_date"])).dt.total_seconds() / D).fillna(9999), 9999)
    df["m_cat"] = np.where(pay, mid.map(m["merchant_category"]).fillna(-1), -1)
    df["m_has_geo"] = np.where(pay, mid.map(m["latitude"]).notna().astype(int), 0)
    pays = df[pay]
    m_cli = pays.groupby(pays["merchant_id"].astype(str))["client_id"].nunique()
    m_cnt = pays.groupby(pays["merchant_id"].astype(str)).size()
    m_newshare = pays.groupby(pays["merchant_id"].astype(str))["new_cp"].mean()
    m_ratio = pays.groupby(pays["merchant_id"].astype(str))["amt_z"].median()
    m_night = pays.groupby(pays["merchant_id"].astype(str))["night"].mean()
    df["m_clients"] = np.where(pay, mid.map(m_cli).fillna(0), 0)
    df["m_cnt"] = np.where(pay, mid.map(m_cnt).fillna(0), 0)
    df["m_new_share"] = np.where(pay, mid.map(m_newshare).fillna(0), 0)
    df["m_med_z"] = np.where(pay, mid.map(m_ratio).fillna(0), 0)
    df["m_night_share"] = np.where(pay, mid.map(m_night).fillna(0), 0)
    # категория: насколько клиенту привычна эта категория
    df["cat_seen"] = 1
    if pay.any():
        cc = df.loc[pay, ["client_id", "m_cat"]].copy()
        df.loc[pay, "cat_seen"] = cc.duplicated(["client_id", "m_cat"]).astype(int).values
    df.loc[~pay, "cat_seen"] = 1
    df.loc[df["prev_cnt"] < 3, "cat_seen"] = 1

    # --- «жертвенность» контрагента: доля отправителей, для которых это новая и нетипично крупная операция ---
    vict = ((df["new_cp"] == 1) & (df["amt_z"] > 1.2)).astype(np.int8)
    tmp = pd.DataFrame({"cp": df["cp"].values, "cl": df["client_id"].astype(str).values, "v": vict.values})
    vs = tmp[tmp.v == 1].groupby("cp")["cl"].nunique()
    al = tmp.groupby("cp")["cl"].nunique()
    df["cp_victims"] = df["cp"].map(vs).fillna(0).values
    df["cp_victim_share"] = (df["cp_victims"] / df["cp"].map(al).fillna(1).values)
    cp_med = df.groupby("cp")["amount"].median()
    df["cp_med_ratio"] = df["cp"].map(cp_med).values / np.expm1(df["c_med_log"]).clip(lower=1)
    # время с первой операции пары (свежая связь)
    first_pair_t = df.groupby(["client_id", "cp"], observed=True)["t"].transform("min")
    df["pair_age_d"] = (df["t"] - first_pair_t) / D
    prev_at_first = df.groupby(["client_id", "cp"], observed=True)["prev_cnt"].transform("min")
    df["fresh_pair"] = ((df["pair_age_d"] <= 3) & (prev_at_first >= 3)).astype(np.int8)

    df["hour_unusual"] = (df["night"] == 1) & (df["c_night_share"] < 0.05)
    df["hour_unusual"] = df["hour_unusual"].astype(np.int8)

    _passthrough(df, ckey, t)
    _log_features(df)
    return df


def _passthrough(df: pd.DataFrame, ckey: np.ndarray, t: np.ndarray) -> None:
    """«Деньги не исчезают»: сколько получатель перевода сам отправил дальше за 24 ч после него.
    df отсортирован по (client_id, t); считаются только успешные исходящие операции получателя."""
    succ = (df["failed"].values == 0)
    comb = _comb(ckey, t)
    cs_amt = np.concatenate([[0.0], np.cumsum(np.where(succ, df["amount"].values.astype(float), 0.0))])
    cs_n = np.concatenate([[0], np.cumsum(succ.astype(np.int64))])
    cats = df["client_id"].cat.categories
    code = pd.Series(np.arange(len(cats)), index=cats.astype(str))
    rk = df["recipient_id"].astype(str).map(code)
    is_tr = (df["is_p2p"].values == 1) & succ & rk.notna().values
    rkey = rk.fillna(-1).astype(np.int64).values
    lo = np.searchsorted(comb, _comb(rkey, t), side="right")
    hi = np.searchsorted(comb, _comb(rkey, t + D), side="right")
    fwd = np.where(is_tr, cs_amt[hi] - cs_amt[lo], 0.0)
    df["r_fwd_ratio"] = np.where(is_tr, fwd / df["amount"].clip(lower=1).values, 0.0)
    df["r_fwd_n"] = np.where(is_tr, cs_n[hi] - cs_n[lo], 0)


SUSPICIOUS_TEXT = ("безопасн", "сотрудник банка", "служба безопасности", "код из смс", "код из sms", "срочно",
                   "в беде", "выигрыш", "приз", "предоплат", "инвест", "крипт", "залог", "штраф", "блокир",
                   "xavfsiz", "tezda", "yutuq", "kod")


def _log_features(df: pd.DataFrame) -> None:
    """Необязательные поля логов (device_id, channel, ip_address, geo_city, comment).
    Признак считается только если поле есть в данных; иначе он равен 0 и не влияет на оценку."""
    for col, name in (("device_id", "dev_new"), ("channel", "chan_new"), ("ip_address", "ip_new")):
        if col in df.columns and df[col].notna().any():
            has = df[col].notna()
            # сколько раньше у клиента было операций, где это поле заполнено: поле может появиться только
            # во втором этапе, и тогда первая же запись не должна считаться «новым устройством»
            seen_before = has.astype(np.int32).groupby(df["client_id"], observed=True).cumsum() - has.astype(np.int32)
            first = ~df.duplicated(["client_id", col]).values
            df[name] = (first & has.values & (seen_before.values >= 3)).astype(np.int8)
        else:
            df[name] = 0
    if "geo_city" in df.columns and df["geo_city"].notna().any():
        city = df["geo_city"].astype(str).where(df["geo_city"].notna())
        prev_city = city.groupby(df["client_id"], observed=True).shift(1)
        jump = city.notna() & prev_city.notna() & (city != prev_city)
        # 2 — смена города за минуты (< 30 мин), 1 — за 2 часа
        df["geo_jump"] = np.select([jump & (df["gap_prev_h"] < 0.5), jump & (df["gap_prev_h"] < 2)], [2, 1], 0).astype(np.int8)
    else:
        df["geo_jump"] = 0
    if "comment" in df.columns and df["comment"].notna().any():
        txt = df["comment"].fillna("").astype(str).str.lower()
        hit = np.zeros(len(df), dtype=bool)
        for k in SUSPICIOUS_TEXT:
            hit |= txt.str.contains(k, regex=False).values
        df["comment_sus"] = hit.astype(np.int8)
    else:
        df["comment_sus"] = 0


FEATURES = ["amt_z", "amt_ratio", "above_p95", "night", "hour_unusual", "n_1h", "n_24h", "vel_ratio", "fail_1h",
            "sum24_ratio", "small_3h", "gap_prev_h", "new_cp", "same_cp_1h", "same_cp_3d", "after_big_fail",
            "same_amt_24h", "new_cp_24h", "c_age_d", "r_in_deg", "r_age_d", "r_new_senders_7d", "r_in_24h",
            "r_passive", "m_age_d", "m_clients", "m_new_share", "m_med_z", "m_night_share", "cat_seen", "is_p2p", "failed",
            "cp_victims", "cp_victim_share", "cp_med_ratio", "fresh_pair", "big_fail_1h"]
