"""Генератор синтетических данных в формате хакатона.

Файлы: stage1/ и stage2/ (transactions.csv, clients.csv, merchants.csv), complaints.csv, labels.csv, dataset.json.
Столбцы и типы те же, что ждёт services/data_loader.py. Всё строится из случайных чисел с фиксированным зерном:
генератор не читает никаких файлов, а доли, суммы и расписания ниже — округлённые значения, выбранные вручную.

Все идентификаторы начинаются с двух нулей (C00…, M00…, T00…), поэтому синтетику видно сразу.
labels.csv содержит заложенные сценарии мошенничества. Алгоритм этот файл не читает, он нужен только для оценки
(scripts/evaluate_demo.py)."""
from __future__ import annotations
import json
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from .datasets import DEFAULT_DIR, MARKER, read_marker

VERSION = 1
START = pd.Timestamp("2025-02-01")     # вымышленный период
DAYS = {1: 100, 2: 21}
MIN, HOUR, DAY = 60, 3600, 86400
TX_COLS = ["timestamp", "transaction_id", "client_id", "amount", "status", "type", "merchant_id", "recipient_id"]

# сценарий -> текст вымышленной жалобы (слова подобраны под complaint_analysis.SCHEMES)
SCENARIOS = {
    "night_purchase": "Проснулся и вижу в истории две покупки, сделанные ночью. Я спал и телефон не трогал.",
    "card_testing": "Сперва прошли три мелких платежа, я не обратил внимания. Через час списали сразу много.",
    "fail_retry": "Банк прислал отказ на большую покупку, а следом кто-то всё равно провёл суммы меньше.",
    "new_service": "Вижу оплату на сайте, где никогда не регистрировалась и ничего не заказывала.",
    "stolen_phone": "В автобусе украли телефон. За час с него сделали перевод и две покупки.",
    "safe_account": "Мне позвонили и представились: сотрудник банка. Велели спасать накопления и продиктовали безопасный счёт.",
    "relative": "В мессенджере писал якобы мой родственник, просил срочно помочь. Я отправила деньги три раза.",
    "structuring": "Покупатель просил прислать залог частями, говорил, что так не помешает лимит. Потом пропал.",
    "scam_shop": "Нашла интернет-магазин со скидками, оплатила, товар не пришёл, телефон магазина отключён.",
    "blended": "Среди обычных трат нашёл перевод незнакомому человеку. Сумма небольшая, поэтому заметил только через день.",
}
P2P_SCENARIOS = ("stolen_phone", "safe_account", "relative", "structuring", "blended")
CITIES = [(41.31, 69.27), (39.65, 66.96), (40.78, 72.34), (39.77, 64.42), (42.46, 59.61)]   # центры городов
HOUR_WEIGHTS = np.array([.4, .2, .1, .1, .1, .3, 1, 2.5, 4, 5, 5.5, 6, 7, 7, 6, 6, 6.5, 7.5, 8, 7.5, 6.5, 5, 3, 1.3])


@dataclass(frozen=True)
class Params:
    seed: int = 20250201
    clients: int = 2000          # зарегистрированных клиентов на этапе 1
    merchants: int = 500
    tx_per_client: float = 36    # среднее число операций активного клиента за оба этапа
    episodes: int = 14           # эпизодов на каждый сценарий за оба этапа

    def check(self) -> "Params":
        if not (300 <= self.clients <= 60_000 and 100 <= self.merchants <= 6_000):
            raise ValueError("clients: от 300 до 60000, merchants: от 100 до 6000")
        if not (15 <= self.tx_per_client <= 200 and 5 <= self.episodes <= self.clients // 40):
            raise ValueError("tx_per_client: от 15 до 200, episodes: от 5 до clients/40")
        return self


class _Builder:
    def __init__(self, p: Params):
        self.p, self.rng = p.check(), np.random.default_rng(p.seed)
        self.end1 = DAYS[1] * DAY
        self.end = (DAYS[1] + DAYS[2]) * DAY
        self.rows: list[tuple] = []        # (t, client, amount, status, type, merchant, recipient, scenario)
        self.complaints: dict[str, tuple[int, int]] = {}

    # ---------- справочники ----------
    def people(self):
        r, p = self.rng, self.p
        new = max(5, p.clients // 100)                  # появятся только на этапе 2
        self.n_mule = max(6, p.episodes)
        self.n_coll = max(4, p.episodes // 3)
        n = p.clients + new + self.n_mule + self.n_coll
        self.cid = np.array([f"C{i:07d}" for i in r.choice(np.arange(1, 100_000), n, replace=False)])
        reg = -r.integers(60, 1500, n) * DAY + r.integers(0, DAY, n)
        late = r.choice(p.clients, p.clients // 25, replace=False)
        reg[late] = r.integers(0, int(self.end1 * .8), len(late))
        i = p.clients
        self.new_c = np.arange(i, i + new); i += new
        reg[self.new_c] = self.end1 + r.integers(0, 10 * DAY, new)
        self.mules = np.arange(i, i + self.n_mule); i += self.n_mule
        # каждый дроп работает в своём окне, счёт открыт незадолго до него
        self.mule_from = r.integers(5 * DAY, self.end1 - 20 * DAY, self.n_mule)
        self.mule_from[-(self.n_mule // 4):] = self.end1 - r.integers(0, 4, self.n_mule // 4) * DAY   # сеть работает и на этапе 2
        self.mule_from.sort()
        reg[self.mules] = self.mule_from - r.integers(3, 20, self.n_mule) * DAY
        self.coll = np.arange(i, i + self.n_coll)
        self.creg = reg
        self.active = np.concatenate([np.flatnonzero(r.random(p.clients) < .65), self.new_c])
        self.med = np.exp(r.normal(np.log(45_000), .55, n))

    def shops(self):
        r, p = self.rng, self.p
        self.n_scam = max(3, p.episodes // 4)
        self.n_shell = 2
        fresh = max(4, p.merchants // 60)               # честные новые магазины: к ним возвращаются
        n = p.merchants + fresh + self.n_scam + self.n_shell
        self.mid = np.array([f"M{i:06d}" for i in r.choice(np.arange(1, 10_000), n, replace=False)])
        self.mreg = -r.integers(90, 2000, n) * DAY + r.integers(0, DAY, n)
        i = p.merchants
        self.fresh = np.arange(i, i + fresh); i += fresh
        self.mreg[self.fresh] = r.integers(5 * DAY, self.end - 30 * DAY, fresh)
        self.scam = np.arange(i, i + self.n_scam); i += self.n_scam
        # один магазин-однодневка открывается рано, чтобы жалоба на него попала в этап 1, один — на этапе 2
        self.mreg[self.scam] = r.integers(20 * DAY, 80 * DAY, self.n_scam)
        self.mreg[self.scam[-1]] = self.end1 + 3 * DAY
        self.shell = np.arange(i, i + self.n_shell)
        self.mreg[self.shell] = r.integers(-20 * DAY, 0, self.n_shell)
        self.cat = r.choice(np.arange(1, 16), n, p=np.r_[.3, np.full(14, .05)])
        lat, lon = np.full(n, np.nan), np.full(n, np.nan)
        geo = np.flatnonzero(r.random(n) < .6)
        city = np.array(CITIES)[r.choice(len(CITIES), len(geo), p=[.5, .15, .15, .1, .1])]
        lat[geo], lon[geo] = (city + r.normal(0, .03, (len(geo), 2))).T.round(6)
        self.lat, self.lon = lat, lon

    # ---------- операции ----------
    def add(self, t, client, amount, merchant=None, recipient=None, failed=False, scenario=""):
        self.rows.append((int(t), int(client), max(500, int(amount)), "failed" if failed else "success",
                          "payment" if recipient is None else "p2p", merchant, recipient, scenario))

    def times(self, n, lo, hi, owl=False):
        w = np.roll(HOUR_WEIGHTS, 5) if owl else HOUR_WEIGHTS
        day = self.rng.integers(lo // DAY, max(hi // DAY, lo // DAY + 1), n)
        return np.sort(day * DAY + self.rng.choice(24, n, p=w / w.sum()) * HOUR + self.rng.integers(0, HOUR, n))

    def ordinary(self):
        r, p = self.rng, self.p
        popular = r.dirichlet(np.full(p.merchants, .5))
        for c in self.active:
            lo = max(0, int(self.creg[c]))
            n = r.poisson(r.gamma(4, p.tx_per_client / 4) * (self.end - lo) / self.end)
            if n < 1 or lo > self.end - 2 * DAY:
                continue
            ts = self.times(n, lo, self.end, owl=r.random() < .05)
            ts = ts[(ts >= lo) & (ts < self.end)]
            shops = r.choice(p.merchants, r.integers(4, 9), replace=False, p=popular)
            friends = r.choice(p.clients, r.integers(2, 6), replace=False)
            friends = friends[friends != c]
            for t in ts:
                a, fail = self.med[c] * np.exp(r.normal(0, .65)), r.random() < .035
                if r.random() < .54:
                    m = r.choice(shops) if r.random() < .88 else r.choice(p.merchants, p=popular)
                    self.add(t, c, a, merchant=int(m), failed=fail)
                else:
                    f = int(r.choice(friends) if r.random() < .94 else r.integers(p.clients))
                    if f != c:
                        self.add(t, c, round(a * 1.2, -3), recipient=f, failed=fail)
            # необычное, но честное: аренда одному человеку раз в месяц, разовая крупная покупка
            if r.random() < .06:
                rent = round(self.med[c] * r.uniform(12, 25), -4)
                for t in range(max(lo, 0) + 9 * DAY + 11 * HOUR, self.end, 30 * DAY):
                    self.add(t + r.integers(0, 5 * HOUR), c, rent, recipient=int(friends[0]))
            if r.random() < .08 and len(ts) > 10:
                self.add(ts[-3] + 5 * MIN, c, self.med[c] * r.uniform(8, 20), merchant=int(shops[0]))
        for m in self.fresh:                            # у честного нового магазина есть постоянные покупатели
            for c in r.choice(self.active, 25, replace=False):
                lo = int(max(self.mreg[m], self.creg[c]) + DAY)
                for t in self.times(r.integers(1, 5), lo, min(lo + 25 * DAY, self.end)):
                    if lo <= t < self.end:
                        self.add(t, c, self.med[c] * np.exp(r.normal(0, .4)), merchant=int(m))

    def fraud(self):
        r, p = self.rng, self.p
        base = pd.Series([x[1] for x in self.rows]).value_counts()
        pool = [int(c) for c in r.permutation(self.active) if base.get(c, 0) >= 15 and self.creg[c] < 0]
        need = p.episodes * (len(SCENARIOS) - 1) + 25 * self.n_scam
        if len(pool) < need:
            raise ValueError(f"Мало клиентов с историей: нужно {need}, есть {len(pool)}. Увеличьте clients или tx_per_client.")
        take = iter(pool)
        shop = lambda: int(r.integers(p.merchants))
        for name in SCENARIOS:
            if name in P2P_SCENARIOS or name == "scam_shop":
                continue
            for k in range(p.episodes):
                c, big = next(take), r.uniform(12, 30)
                # первый эпизод каждого сценария — с жалобой, он всегда на этапе 1
                day = int(r.integers(30, 90) if k == 0 else r.integers(15, DAYS[1] + DAYS[2] - 1))
                t = day * DAY + r.integers(1 * HOUR, 3 * HOUR)
                m = self.med[c]
                if name == "night_purchase":
                    for j in range(2):
                        self.add(t + j * r.integers(5, 25) * MIN, c, m * big * r.uniform(.7, 1), merchant=shop(), scenario=name)
                elif name == "card_testing":
                    s = shop()
                    for j in range(4):
                        self.add(t + j * r.integers(60, 200), c, m * r.uniform(.03, .1), merchant=s, failed=j == 0, scenario=name)
                    for j in range(2):
                        self.add(t + (35 + 20 * j) * MIN, c, m * big * r.uniform(.7, 1), merchant=shop(), scenario=name)
                elif name == "fail_retry":
                    s = shop()
                    self.add(t, c, m * big * 2, merchant=s, failed=True, scenario=name)
                    for j in range(3):
                        self.add(t + (4 + 6 * j) * MIN, c, m * big * r.uniform(.3, .6), merchant=s, scenario=name)
                else:  # new_service: днём, поэтому заметить труднее
                    t = day * DAY + r.integers(11 * HOUR, 20 * HOUR)
                    for j in range(2):
                        self.add(t + j * 9 * MIN, c, m * big * r.uniform(.5, 1), merchant=shop(), scenario=name)
                if k == 0:
                    self.complaints[name] = (c, t)
        self.network(take)
        for i, s in enumerate(self.scam):
            t0 = int(self.mreg[s])
            for j in range(int(r.integers(16, 25))):
                c = next(take)
                t = t0 + int(r.integers(6 * HOUR, 9 * DAY))
                self.add(t, c, self.med[c] * r.uniform(4, 14), merchant=int(s), scenario="scam_shop")
                if i == 0 and j == 0:
                    self.complaints["scam_shop"] = (c, t)

    def network(self, take):
        """Жертвы → дропы → сборщики → подставные магазины."""
        r, p = self.rng, self.p
        jobs = [(n, k) for k in range(p.episodes) for n in P2P_SCENARIOS]
        inflow = {int(c): [] for c in self.coll}
        early = np.flatnonzero((self.mule_from > 25 * DAY) & (self.mule_from < self.end1 - 25 * DAY))
        for i, (name, k) in enumerate(jobs):
            c, big = next(take), r.uniform(10, 28)
            # жалобы — на дропов середины этапа 1; остальные эпизоды распределены по дропам поровну
            q = int(early[i % len(early)]) if k == 0 and len(early) else i % self.n_mule
            mule, m = int(self.mules[q]), self.med[c]
            t = int(self.mule_from[q] + r.integers(0, 17) * DAY)
            t = t // DAY * DAY + int(r.integers(10 * HOUR, 21 * HOUR))
            parts = {"stolen_phone": [big], "safe_account": [big * 1.5], "relative": [big * .4] * 3,
                     "structuring": [big * .5] * 4, "blended": [r.uniform(.8, 1.6)]}[name]
            total = 0
            for j, x in enumerate(parts):
                a = round(m * x * (1 if name == "structuring" else r.uniform(.85, 1.1)), -3)
                self.add(t + j * 14 * MIN, c, a, recipient=mule, scenario=name)
                total += a
            if name == "stolen_phone":
                for j in range(2):
                    self.add(t + (12 + 9 * j) * MIN, c, m * big * r.uniform(.3, .7), merchant=int(r.integers(p.merchants)), scenario=name)
            if k == 0:
                self.complaints[name] = (c, t)
            t += len(parts) * 14 * MIN + int(r.integers(15, 90)) * MIN
            for j, col in enumerate(r.choice(self.coll, 2, replace=False)):
                a = total * (.55 if j == 0 else .42)
                self.add(t + j * 7 * MIN, mule, a, recipient=int(col), scenario="laundering")
                inflow[int(col)].append((t + j * 7 * MIN, a))
        for col, items in inflow.items():
            for t, a in items:
                self.add(t + int(r.integers(26, 60)) * HOUR, col, a * r.uniform(.85, .98), merchant=int(r.choice(self.shell)),
                         scenario="laundering")

    # ---------- сборка ----------
    def build(self) -> dict[str, pd.DataFrame]:
        r = self.rng
        self.people(); self.shops(); self.ordinary(); self.fraud()
        df = pd.DataFrame(self.rows, columns=["t", "c", "amount", "status", "type", "m", "r", "scenario"])
        df = df[(df["t"] >= 0) & (df["t"] < self.end)].sort_values("t", kind="stable").reset_index(drop=True)
        ids = np.unique(r.integers(1, 10_000_000_000, len(df) + len(df) // 50 + 10))
        ids = r.permutation(ids)[:len(df)]
        ts = lambda s: (START + pd.to_timedelta(np.asarray(s), unit="s")).strftime("%Y-%m-%d %H:%M:%S")
        look = lambda idx, names: [names[int(i)] if pd.notna(i) else None for i in idx]
        tx = pd.DataFrame({"timestamp": ts(df["t"]), "transaction_id": [f"T{i:012d}" for i in ids],
                           "client_id": self.cid[df["c"].values], "amount": df["amount"].astype("int64"),
                           "status": df["status"], "type": df["type"],
                           "merchant_id": look(df["m"], self.mid), "recipient_id": look(df["r"], self.cid)})[TX_COLS]
        first = (df["t"] < self.end1).values
        clients = pd.DataFrame({"client_id": self.cid, "registration_date": ts(self.creg)})
        merchants = pd.DataFrame({"merchant_id": self.mid, "registration_date": ts(self.mreg), "merchant_category": self.cat,
                                  "latitude": self.lat, "longitude": self.lon})
        oc, om = r.permutation(len(clients)), r.permutation(len(merchants))
        clients, creg = clients.iloc[oc], self.creg[oc]
        merchants, mreg = merchants.iloc[om], self.mreg[om]
        out = {"stage1/transactions": tx[first], "stage2/transactions": tx[~first],
               "stage1/clients": clients[creg < self.end1], "stage2/clients": clients,
               "stage1/merchants": merchants[mreg < self.end1], "stage2/merchants": merchants}
        out["complaints"] = pd.DataFrame(
            [{"complaint_id": f"K{i:02d}", "client_id": self.cid[self.complaints[n][0]],
              "complaint_date": ts([self.complaints[n][1] + DAY])[0][:10], "text": text}
             for i, (n, text) in enumerate(SCENARIOS.items(), 1)])
        bad = (df["scenario"] != "").values
        out["labels"] = pd.DataFrame({"transaction_id": tx["transaction_id"][bad], "scenario": df["scenario"][bad], "is_fraud": 1})
        return {k: v.reset_index(drop=True) for k, v in out.items()}


def generate(params: Params | None = None) -> dict:
    """Возвращает {'params': Params, 'tables': {имя: DataFrame}}. Одинаковые параметры дают одинаковые данные."""
    p = params or Params()
    return {"params": p, "tables": _Builder(p).build()}


def write(data: dict, target: Path) -> Path:
    """Пишет CSV в target. Папку с чужими данными не трогает: перезаписать можно только прошлую синтетику."""
    target = Path(target).resolve()
    if target == DEFAULT_DIR:
        raise ValueError("Папка data/ отведена под исходные данные. Выберите другую, например data/demo.")
    if target.exists() and any(target.iterdir()) and read_marker(target) is None:
        raise ValueError(f"Папка {target} не пустая и создана не генератором, поэтому перезаписана не будет.")
    tables = data["tables"]
    target.mkdir(parents=True, exist_ok=True)
    info = {"synthetic": True, "version": VERSION, "params": asdict(data["params"]), "rows": {k: len(v) for k, v in tables.items()}}
    (target / MARKER).write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    done = []
    for name, df in tables.items():
        path = target / f"{name}.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(path.with_suffix(".tmp"), index=False, lineterminator="\n")
        done.append(path)
    for path in done:       # CSV появляются только целиком: прерванный запуск не оставит неполный набор
        path.with_suffix(".tmp").replace(path)
    return target
