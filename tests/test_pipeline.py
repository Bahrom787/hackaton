"""Полный анализ на синтетике: python -m pytest tests/test_pipeline.py
Пороги ниже ловят поломку алгоритма или генератора. Качество на реальных данных они не измеряют."""
import json

import pandas as pd
import pytest

from backend.services import datasets
from backend.services.export_service import validate
from backend.services.fraud_detection import run
from scripts.evaluate_demo import evaluate


@pytest.fixture(scope="module", params=[1, 2])
def stage(request):
    datasets.ensure_demo_data()
    assert datasets.DEMO and datasets.read_marker(datasets.DATA)
    run(request.param)
    return request.param


def test_submission_is_valid(stage):
    ids = pd.read_csv(datasets.DATA / f"stage{stage}" / "transactions.csv", usecols=["transaction_id"])["transaction_id"]
    sub = pd.read_csv(datasets.OUT / f"team_clickguard_stage{stage}.csv")
    assert validate(sub, ids)["valid"]


def test_planted_fraud_is_found(stage):
    m, by = evaluate(stage)
    assert m["recall"] >= 0.85 and m["precision"] >= 0.75, m
    share = by["noticed"] / by["operations"]
    assert (share >= 0.6).all(), share.to_dict()


def test_demo_has_something_to_show(stage):
    read = lambda n: json.loads((datasets.OUT / f"{n}_stage{stage}.json").read_text(encoding="utf-8"))
    assert len(read("rings")) >= 3
    complaints = read("complaints")
    assert len(complaints) == 10 and all(c["schemes"] for c in complaints)
    assert sum(c["found_by_model"] > 0 for c in complaints) >= 8
    res = pd.read_parquet(datasets.OUT / f"results_stage{stage}.parquet", columns=["net_role", "risk_level"])
    assert {"victim", "launder"} <= set(res["net_role"])
    assert set(res["risk_level"]) == {"low", "review", "suspicious"}


def test_results_stay_in_demo_folder(stage):
    assert datasets.OUT == datasets.ROOT / "outputs" / "demo"
