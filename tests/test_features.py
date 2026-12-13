"""Модульные тесты признаков: временные окна (сверка с перебором), транзит денег, поля логов, проверка AI.
Запуск:  python tests/test_features.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.services.feature_engineering import _window_count, _window_sum, build_features  # noqa: E402
from backend.services.ai_service import grounded  # noqa: E402

rng = np.random.default_rng(0)
passed = 0


def ok(name, cond):
    global passed
    assert cond, name
    passed += 1
    print("ok", name)


# 1. окна: только прошлое, (t-w, t], отдельно по ключу; большие ключи (до 5 млн) без потери точности
n = 3000
key = np.sort(rng.integers(0, 5_000_000, n // 10).repeat(10))
t = np.zeros(n, dtype=np.int64)
for k in np.unique(key):
    m = key == k
    t[m] = np.sort(rng.integers(1_785_000_000, 1_795_000_000, m.sum()))
vals = rng.random(n)
w = 7200
brute_c = np.array([((key == key[i]) & (t > t[i] - w) & (np.arange(n) < i)).sum() for i in range(n)])
brute_s = np.array([vals[(key == key[i]) & (t > t[i] - w) & (np.arange(n) < i)].sum() for i in range(n)])  # только прошлые
ok("window_count == brute force", np.array_equal(_window_count(key, t, w), brute_c))
ok("window_sum (previous rows only) == brute force", np.allclose(_window_sum(key, t, vals, w), brute_s))

# 2. игрушечные операции: транзит, новое устройство, смена города, подозрительный комментарий
base = pd.Timestamp("2026-08-01 10:00")
rows = []
for i in range(6):  # история A: 6 обычных оплат с одного устройства в Ташкенте
    rows.append(("A", base + pd.Timedelta(days=i), 50_000, "payment", "M1", None, "D1", "Tashkent", ""))
rows.append(("A", base + pd.Timedelta(days=7), 900_000, "p2p", None, "B", "D9", "Tashkent", ""))        # новое устройство
rows.append(("A", base + pd.Timedelta(days=7, minutes=10), 40_000, "payment", "M1", None, "D1", "Samarkand", ""))  # город за 10 мин
rows.append(("A", base + pd.Timedelta(days=8), 30_000, "payment", "M1", None, "D1", "Samarkand", "срочно на безопасный счёт"))
rows.append(("B", base + pd.Timedelta(days=7, hours=2), 880_000, "p2p", None, "C", "DB", "Tashkent", ""))   # B пересылает дальше
rows.append(("B", base + pd.Timedelta(days=7, hours=3), 100_000, "p2p", None, "C", "DB", "Tashkent", ""))
tx = pd.DataFrame(rows, columns=["client_id", "timestamp", "amount", "type", "merchant_id", "recipient_id", "device_id", "geo_city", "comment"])
tx["transaction_id"] = [f"T{i:03d}" for i in range(len(tx))]
tx["status"] = "success"
for c in ["client_id", "merchant_id", "recipient_id", "type", "status"]:
    tx[c] = tx[c].astype("category")
for c in ["channel", "ip_address", "currency"]:
    tx[c] = np.nan
clients = pd.DataFrame({"client_id": ["A", "B", "C"], "registration_date": pd.to_datetime(["2020-01-01"] * 3)})
merchants = pd.DataFrame({"merchant_id": ["M1"], "registration_date": pd.to_datetime(["2020-01-01"]), "merchant_category": [1],
                          "latitude": [41.3], "longitude": [69.2]})
df = build_features(tx, clients, merchants).set_index("transaction_id")
ok("transfer to B: B forwarded 980k of 900k within 24h", abs(df.loc["T006", "r_fwd_ratio"] - 980_000 / 900_000) < 1e-9 and df.loc["T006", "r_fwd_n"] == 2)
ok("payment has no forwarding", df.loc["T000", "r_fwd_ratio"] == 0)
ok("new device after history", df.loc["T006", "dev_new"] == 1 and df.loc["T007", "dev_new"] == 0)
ok("no 'new device' without history", df.loc["T000", "dev_new"] == 0 and df.loc["T009", "dev_new"] == 0)
ok("city change within 10 min = fast jump", df.loc["T007", "geo_jump"] == 2)
ok("suspicious comment", df.loc["T008", "comment_sus"] == 1 and df.loc["T007", "comment_sus"] == 0)
ok("windows only look back", df.loc["T000", "n_24h"] == 0)

# 3. поле появилось только в новых данных: первая запись не «новое устройство»
tx2 = tx.copy()
tx2["device_id"] = tx2["device_id"].astype(object)
tx2.loc[:5, "device_id"] = np.nan
df2 = build_features(tx2, clients, merchants).set_index("transaction_id")
ok("field missing in history → no dev_new", df2["dev_new"].sum() == 0)

# 4. проверка AI на выдуманные числа
f = {"amount": 771700.0, "client_median": 25032.0, "risk_score": 83.1, "reasons": []}
ok("grounded: real numbers", grounded("Сумма 771 700 сум, норма ≈ 25 032, риск 83 из 100", f))
ok("grounded: rounded thousands", grounded("Около 772 тыс. сум", f))
ok("not grounded: invented sum", not grounded("Клиент перевёл 99 млн", f))
ok("not grounded: invented amount", not grounded("Перевод 1 500 000 сум", f))

# 5. сеть вывода денег на игрушечном графе: 7 жертв → 3 дропа → 2 сборщика → подставной магазин
from backend.services.graph_analysis import laundering_network, scam_shops  # noqa: E402
E = []
def tr(s, r, hot=False): E.append((s, r, 1, hot))
def pay(s, m): E.append((s, m, 0, False))
for v in ["V1", "V2", "V3"]:
    tr(v, "MULE1", True)                      # три жертвы с явно подозрительными переводами
for v in ["V5", "V6", "V7"]:
    tr(v, "MULE3", True)
tr("V4", "MULE2", False)                      # «незаметный» перевод обычной суммы дропу с одной жертвой
tr("MULE1", "COL1"); tr("MULE1", "COL2"); tr("MULE3", "COL1"); tr("MULE3", "COL2"); tr("MULE2", "COL1"); tr("MULE2", "COL2")
tr("COL1", "COL2")
for c_ in ["COL1", "COL2", "MULE1"]:
    pay(c_, "SHELL")
for i in range(40):
    tr(f"N{i}", "POPULAR", i < 5)              # популярный получатель: 5 подозрительных из 40 — не дроп
tr("POPULAR", "FRIEND"); tr("N1", "FRIEND"); tr("N2", "FRIEND"); pay("N1", "SHOP"); pay("N2", "SHOP"); pay("N3", "SHOP")
g = pd.DataFrame(E, columns=["client_id", "cp", "is_p2p", "hot"])
net = laundering_network(g, g["hot"].values)
ok("network: seed mules + single-victim mule found via collectors", net["seed"] == {"MULE1", "MULE3"} and net["mules"] == {"MULE1", "MULE2", "MULE3"})
ok("network: collectors and shell merchant", net["collectors"] == {"COL1", "COL2"} and net["shells"] == {"SHELL"})
ok("network: victim transfers incl. the normal-looking one", int(net["victim"].sum()) == 7)
ok("network: laundering = 7 transfers inside + 3 shell payments", int(net["launder"].sum()) == 10)
ok("network: popular recipient and ordinary shop untouched", "POPULAR" not in net["mules"] and "FRIEND" not in net["collectors"] and "SHOP" not in net["shells"])
shop = pd.DataFrame({"client_id": [f"B{i}" for i in range(10)] + ["R1", "R1", "R2", "R2", "R3", "R4", "R5", "R6", "R7", "R8"],
                     "cp": ["SCAM"] * 10 + ["NEWSHOP"] * 10, "is_p2p": 0, "amount": 1.0,
                     "amt_z": [1.2] * 10 + [1.2] * 10, "m_age_d": [1.0] * 20})
ok("scam shop: one-off buyers only; new shop with repeat buyers is not", scam_shops(shop) == {"SCAM"})
print(f"{passed} feature tests passed")
