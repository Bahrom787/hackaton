"""Проверка и обработка настоящего этапа 2: python scripts/check_stage2.py [--run]
1) проверяет файлы data/stage2/ (наличие, столбцы, даты, пересечение ID с этапом 1);
2) с --run запускает тот же алгоритм (как ноутбук с STAGE = 2) и проверяет итоговый CSV."""
import subprocess, sys, time
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.services.datasets import DATA, OUT, ensure_demo_data  # noqa: E402
from backend.services.data_loader import ALIASES, REQUIRED, OPTIONAL  # noqa: E402

S2, S1 = DATA / "stage2", DATA / "stage1"
ensure_demo_data()
ok = True
def say(cond, msg):
    global ok
    ok &= bool(cond)
    print(("OK   " if cond else "FAIL ") + msg)

say((S2 / "transactions.csv").exists(), "data/stage2/transactions.csv на месте")
if not (S2 / "transactions.csv").exists():
    sys.exit("\nПоложите файлы этапа 2 в data/stage2/ (transactions.csv, clients.csv, merchants.csv).")
for f in ("clients.csv", "merchants.csv"):
    print(("OK   " if (S2 / f).exists() else "WARN ") + f"{f}: " + ("есть" if (S2 / f).exists() else "нет — будет взят из data/stage1/"))
t = pd.read_csv(S2 / "transactions.csv", nrows=200_000).rename(columns=ALIASES)
print(f"     столбцы: {list(t.columns)}")
say(not [c for c in REQUIRED if c not in t.columns], f"обязательные столбцы {REQUIRED}")
extra = [c for c in OPTIONAL if c in t.columns and c not in ("merchant_id", "recipient_id")]
print(f"     доп. поля логов: {extra or 'нет'}" + (" → включится сигнал c_logs" if extra else ""))
ts = pd.to_datetime(t["timestamp"], errors="coerce")
say(ts.notna().mean() > 0.99, f"даты читаются ({ts.min()} — {ts.max()})")
say(set(t["type"].astype(str).str.lower()) <= {"payment", "p2p"}, f"type: {sorted(t['type'].astype(str).str.lower().unique())}")
say(set(t["status"].astype(str).str.lower()) <= {"success", "failed"}, f"status: {sorted(t['status'].astype(str).str.lower().unique())}")
ids1 = set(pd.read_csv(S1 / "transactions.csv", usecols=["transaction_id"])["transaction_id"])
inter = len(set(t["transaction_id"]) & ids1)
say(inter == 0, f"ID этапа 2 не пересекаются с этапом 1 (пересечений: {inter})")
n = sum(1 for _ in open(S2 / "transactions.csv", encoding="utf-8")) - 1
print(f"     операций в этапе 2: {n:,}".replace(",", " "))

if "--run" in sys.argv and ok:
    print("\nЗапуск алгоритма для этапа 2 (как solution.ipynb с STAGE = 2)…")
    t0 = time.time()
    from backend.services.fraud_detection import run
    from backend.config import load_settings
    st = load_settings()
    meta = run(2, st.get("team", "clickguard"), st.get("t_review", 30), st.get("t_fraud", 50))
    print(f"Готово за {time.time() - t0:.0f} с: подозрительных {meta['n_fraud']}, на подтверждение {meta['n_review']}")
    csv = OUT / meta["submission"]
    rc = subprocess.call([sys.executable, str(ROOT / "scripts" / "check_submission.py"), str(csv), "2"])
    print(f"\nИтоговый файл: {csv}" if rc == 0 else "\nCSV НЕ прошёл проверку — см. выше")
    print("Перезапустите backend (или «Настройки → Этап 2 → Выбрать»), чтобы интерфейс показал этап 2.")
elif "--run" in sys.argv:
    sys.exit("\nПроверка данных не пройдена — алгоритм не запускался.")
else:
    print("\nДанные в порядке. Запуск: python scripts/check_stage2.py --run")
