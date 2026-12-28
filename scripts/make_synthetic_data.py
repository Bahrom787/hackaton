"""Создаёт синтетический набор данных в формате хакатона.

    python scripts/make_synthetic_data.py                          # data/demo, как в демо-режиме
    python scripts/make_synthetic_data.py --out data/demo --seed 7 --clients 5000
    DATA_DIR=<папка> uvicorn backend.main:app --port 8000          # открыть набор из другой папки

Генератор не читает исходные данные и не перезаписывает папки, которые создал не он."""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.services.datasets import DEMO_DIR, output_dir  # noqa: E402
from backend.services.synthetic_data import Params, generate, write  # noqa: E402


def main():
    d = Params()
    ap = argparse.ArgumentParser(description="Синтетические данные ClickGuard")
    ap.add_argument("--out", type=Path, default=DEMO_DIR, help="папка набора (по умолчанию data/demo)")
    ap.add_argument("--seed", type=int, default=d.seed)
    ap.add_argument("--clients", type=int, default=d.clients)
    ap.add_argument("--merchants", type=int, default=d.merchants)
    ap.add_argument("--tx-per-client", type=float, default=d.tx_per_client)
    ap.add_argument("--episodes", type=int, default=d.episodes, help="эпизодов на каждый сценарий мошенничества")
    a = ap.parse_args()
    try:
        data = generate(Params(a.seed, a.clients, a.merchants, a.tx_per_client, a.episodes))
        out = write(data, a.out)
    except ValueError as e:
        sys.exit(f"Ошибка: {e}")
    results = output_dir(out)           # прошлые результаты относились к прошлому набору
    for f in results.glob("*") if results.exists() else []:
        if f.is_file() and f.name != "errors.log":
            f.unlink()
    t = data["tables"]
    n1, n2, bad = len(t["stage1/transactions"]), len(t["stage2/transactions"]), len(t["labels"])
    print(f"Готово: {out}\nОпераций: {n1} на этапе 1 и {n2} на этапе 2, из них заложенного мошенничества {bad} ({bad / (n1 + n2):.1%})")


if __name__ == "__main__":
    main()
