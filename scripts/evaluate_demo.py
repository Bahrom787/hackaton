"""Насколько полно алгоритм находит сценарии, заложенные в синтетику.

    python scripts/evaluate_demo.py            # оба этапа, при необходимости сначала запускает анализ

Это проверка работоспособности. Синтетика проще настоящих операций, и сценарии в неё заложены теми же людьми,
что писали правила, поэтому эти цифры ничего не говорят о качестве на данных хакатона."""
import os
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("DEMO_MODE", "1")
from backend.services.datasets import DATA, OUT, read_marker  # noqa: E402


def evaluate(stage: int) -> tuple[dict, pd.DataFrame]:
    """Точность, полнота и F2 этапа, а также доля найденного по каждому сценарию."""
    res = pd.read_parquet(OUT / f"results_stage{stage}.parquet", columns=["transaction_id", "is_fraud", "risk_level"])
    labels = pd.read_csv(DATA / "labels.csv").set_index("transaction_id")["scenario"]
    res["scenario"] = res["transaction_id"].map(labels)
    true, flag = res["scenario"].notna(), res["is_fraud"] == 1
    tp = int((true & flag).sum())
    prec, rec = tp / max(int(flag.sum()), 1), tp / max(int(true.sum()), 1)
    f2 = 5 * prec * rec / (4 * prec + rec) if tp else 0.0
    by = res[true].groupby("scenario").agg(operations=("is_fraud", "size"), blocked=("is_fraud", "sum"),
                                           noticed=("risk_level", lambda s: int((s != "low").sum())))
    return {"operations": len(res), "fraud": int(true.sum()), "blocked": int(flag.sum()),
            "precision": round(prec, 3), "recall": round(rec, 3), "f2": round(f2, 3)}, by


def main():
    from backend.services.fraud_detection import run
    from backend.services.datasets import ensure_demo_data
    ensure_demo_data()
    if read_marker(DATA) is None:
        sys.exit(f"{DATA}: это не синтетический набор, разметки сценариев в нём нет.")
    for stage in (1, 2):
        if not (OUT / f"results_stage{stage}.parquet").exists():
            run(stage)
        m, by = evaluate(stage)
        print(f"\nЭтап {stage}: операций {m['operations']}, заложено {m['fraud']}, заблокировано {m['blocked']}; "
              f"точность {m['precision']}, полнота {m['recall']}, F2 {m['f2']} (только синтетика)")
        print(by.to_string())


if __name__ == "__main__":
    main()
