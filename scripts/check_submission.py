"""Проверка итогового CSV по требованиям ТЗ: python scripts/check_submission.py outputs/team_clickguard_stage2.csv [STAGE]
Сверяет с transactions.csv этапа из активной папки данных: ровно 2 столбца, все ID этапа, без лишних, без пропусков и дублей, is_fraud ∈ {0,1}."""
import re, sys
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from backend.services.datasets import DATA, OUT  # noqa: E402

path = Path(sys.argv[1]) if len(sys.argv) > 1 else OUT / "team_clickguard_stage1.csv"
m = re.search(r"stage(\d)", path.name)
stage = int(sys.argv[2]) if len(sys.argv) > 2 else int(m.group(1)) if m else 1
sub = pd.read_csv(path, dtype={"transaction_id": str})
ids = pd.read_csv(DATA / f"stage{stage}" / "transactions.csv", usecols=["transaction_id"], dtype=str)["transaction_id"]
checks = {
    "имя файла team_<название>_stage<N>.csv": bool(re.fullmatch(r"team_[A-Za-z0-9_-]+_stage\d\.csv", path.name)),
    "столбцы ровно transaction_id,is_fraud": list(sub.columns) == ["transaction_id", "is_fraud"],
    "все ID этапа на месте": set(ids) <= set(sub["transaction_id"]),
    "нет лишних ID": set(sub["transaction_id"]) <= set(ids),
    "число строк = числу операций этапа": len(sub) == ids.nunique(),
    "нет дублей": sub["transaction_id"].is_unique,
    "нет пропусков": not sub.isna().any().any(),
    "is_fraud — целые 0/1": sub["is_fraud"].dtype.kind == "i" and set(sub["is_fraud"].unique()) <= {0, 1},
}
for k, v in checks.items():
    print(("OK   " if v else "FAIL ") + k)
sp = lambda x: f"{x:,}".replace(",", " ")
print(f"\n{path.name}: {sp(len(sub))} строк; is_fraud=1: {sp(int(sub['is_fraud'].sum()))} ({100 * sub['is_fraud'].mean():.2f}%); этап {stage}")
sys.exit(0 if all(checks.values()) else 1)
