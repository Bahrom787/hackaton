"""Генератор синтетики и выбор папки данных:  pytest tests/test_synthetic.py"""
import re

import pandas as pd
import pytest

from backend.services import datasets
from backend.services.complaint_analysis import detect_schemes
from backend.services.synthetic_data import SCENARIOS, Params, generate, write

SMALL = Params(seed=1, clients=900, merchants=150, tx_per_client=30, episodes=5)


@pytest.fixture(scope="module")
def tables():
    return generate(SMALL)["tables"]


def both(tables, name):
    return pd.concat([tables[f"stage1/{name}"], tables[f"stage2/{name}"]])


# ---------- структура ----------
def test_columns_match_hackathon_format(tables):
    tx = ["timestamp", "transaction_id", "client_id", "amount", "status", "type", "merchant_id", "recipient_id"]
    for s in (1, 2):
        assert list(tables[f"stage{s}/transactions"].columns) == tx
        assert list(tables[f"stage{s}/clients"].columns) == ["client_id", "registration_date"]
        assert list(tables[f"stage{s}/merchants"].columns) == ["merchant_id", "registration_date", "merchant_category",
                                                               "latitude", "longitude"]
    assert list(tables["complaints"].columns) == ["complaint_id", "client_id", "complaint_date", "text"]


def test_values_are_consistent(tables):
    tx = both(tables, "transactions")
    assert tx["transaction_id"].is_unique
    assert set(tx["status"]) == {"success", "failed"} and set(tx["type"]) == {"payment", "p2p"}
    assert (tx["amount"] > 0).all() and tx["amount"].dtype.kind == "i"
    pay = tx["type"] == "payment"
    assert tx.loc[pay, "merchant_id"].notna().all() and tx.loc[pay, "recipient_id"].isna().all()
    assert tx.loc[~pay, "recipient_id"].notna().all() and tx.loc[~pay, "merchant_id"].isna().all()
    assert (tx["client_id"] != tx["recipient_id"]).all()
    for s in (1, 2):
        t, c, m = (tables[f"stage{s}/{n}"] for n in ("transactions", "clients", "merchants"))
        assert set(t["client_id"]) | set(t["recipient_id"].dropna()) <= set(c["client_id"])
        assert set(t["merchant_id"].dropna()) <= set(m["merchant_id"])
        assert c["client_id"].is_unique and m["merchant_id"].is_unique
    assert tables["stage1/transactions"]["timestamp"].max() < tables["stage2/transactions"]["timestamp"].min()
    assert set(tables["stage1/clients"]["client_id"]) < set(tables["stage2/clients"]["client_id"])


def test_nobody_acts_before_registration(tables):
    tx, reg = both(tables, "transactions"), tables["stage2/clients"].set_index("client_id")["registration_date"]
    assert (tx["timestamp"] >= tx["client_id"].map(reg)).all()
    shops, pay = tables["stage2/merchants"].set_index("merchant_id")["registration_date"], tx.dropna(subset=["merchant_id"])
    assert (pay["timestamp"] >= pay["merchant_id"].map(shops)).all()


def test_every_scenario_is_present_and_complaints_are_recognised(tables):
    labels, c = tables["labels"], tables["complaints"]
    assert set(labels["scenario"]) == set(SCENARIOS) | {"laundering"}
    assert set(labels["transaction_id"]) <= set(both(tables, "transactions")["transaction_id"])
    assert len(c) == 10 and c["client_id"].is_unique
    assert all(detect_schemes(t) for t in c["text"])
    assert set(c["client_id"]) <= set(tables["stage1/transactions"]["client_id"])


# ---------- воспроизводимость и происхождение ----------
def test_same_seed_same_data(tables):
    again = generate(SMALL)["tables"]
    for k, df in tables.items():
        pd.testing.assert_frame_equal(df, again[k])
    other = generate(Params(seed=2, clients=900, merchants=150, tx_per_client=30, episodes=5))["tables"]
    assert not other["stage1/transactions"].equals(tables["stage1/transactions"])


def test_ids_are_visibly_synthetic(tables):
    tx = both(tables, "transactions")
    assert tx["transaction_id"].str.fullmatch(r"T00\d{10}").all()
    assert tables["stage2/clients"]["client_id"].str.fullmatch(r"C00\d{5}").all()
    assert tables["stage2/merchants"]["merchant_id"].str.fullmatch(r"M00\d{4}").all()


def test_generator_reads_no_files(monkeypatch):
    def forbidden(*a, **k):
        raise AssertionError("генератор не должен читать файлы")
    monkeypatch.setattr("builtins.open", forbidden)
    monkeypatch.setattr(pd, "read_csv", forbidden)
    generate(SMALL)


def test_no_overlap_with_source_data(tables):
    """Если исходные данные лежат рядом, их ID не встречаются в синтетике. Сами значения в отчёт не выводятся."""
    root = datasets.DEFAULT_DIR
    if not datasets.has_transactions(root):
        pytest.skip("исходных данных нет")
    ids = set(both(tables, "transactions")["transaction_id"]) | set(tables["stage2/clients"]["client_id"])
    ids |= set(tables["stage2/merchants"]["merchant_id"])
    common = 0
    for s in datasets.STAGES:
        for name, col in (("transactions", "transaction_id"), ("clients", "client_id"), ("merchants", "merchant_id")):
            p = root / f"stage{s}" / f"{name}.csv"
            if p.exists():
                common += len(ids & set(pd.read_csv(p, usecols=[col])[col]))
    assert common == 0


# ---------- запись ----------
def test_write_never_touches_foreign_folders(tmp_path):
    data = generate(SMALL)
    mine = tmp_path / "mine"
    (mine / "stage1").mkdir(parents=True)
    keep = mine / "stage1" / "transactions.csv"
    keep.write_text("не трогать")
    with pytest.raises(ValueError):
        write(data, mine)
    assert keep.read_text() == "не трогать"
    with pytest.raises(ValueError):
        write(data, datasets.DEFAULT_DIR)
    demo = write(data, tmp_path / "demo")
    assert datasets.read_marker(demo)["params"]["seed"] == 1
    write(data, demo)       # свою прошлую синтетику перезаписать можно
    assert not list(demo.rglob("*.tmp"))


@pytest.mark.parametrize("bad", [Params(clients=10), Params(merchants=9000), Params(tx_per_client=1), Params(episodes=500)])
def test_bad_params_are_rejected(bad):
    with pytest.raises(ValueError):
        generate(bad)


# ---------- выбор папки ----------
@pytest.fixture
def env(monkeypatch, tmp_path):
    root = tmp_path / "data"
    monkeypatch.setattr(datasets, "DEFAULT_DIR", root)
    monkeypatch.setattr(datasets, "DEMO_DIR", root / "demo")

    def setup(demo="", data_dir="", real=False):
        monkeypatch.setenv("DEMO_MODE", demo)
        monkeypatch.setenv("DATA_DIR", str(data_dir))
        if real:
            (root / "stage1").mkdir(parents=True, exist_ok=True)
            (root / "stage1" / "transactions.csv").write_text("timestamp\n")
        return root
    return setup


def test_default_is_data_when_present_and_demo_otherwise(env):
    root = env()
    assert datasets.resolve() == (root / "demo", True)
    env(real=True)
    assert datasets.resolve() == (root, False)
    env(demo="0")
    assert datasets.resolve() == (root, False)


def test_demo_mode_ignores_source_data(env):
    root = env(demo="1 ", real=True)     # пробел остаётся после set DEMO_MODE=1 && ... в Windows
    assert datasets.resolve() == (root / "demo", True)
    env(demo="1", data_dir=root, real=True)
    with pytest.raises(RuntimeError):
        datasets.resolve()


def test_data_dir_is_used_and_marked_only_if_generated(env, tmp_path):
    own = tmp_path / "own"
    (own / "stage1").mkdir(parents=True)
    (own / "stage1" / "transactions.csv").write_text("timestamp\n")
    env(data_dir=own)
    assert datasets.resolve() == (own.resolve(), False)
    (own / datasets.MARKER).write_text('{"synthetic": true}')
    assert datasets.resolve() == (own.resolve(), True)


def test_results_of_different_datasets_do_not_mix(tmp_path):
    a, b = tmp_path / "a" / "set", tmp_path / "b" / "set"
    outs = {datasets.output_dir(p) for p in (datasets.DEFAULT_DIR, datasets.DEMO_DIR, a, b)}
    assert len(outs) == 4
    assert datasets.output_dir(datasets.DEFAULT_DIR) == datasets.ROOT / "outputs"


def test_root_complaints_belong_only_to_source_data(monkeypatch, tmp_path):
    monkeypatch.setattr(datasets, "DATA", tmp_path)
    assert datasets.complaints_file() == tmp_path / "complaints.csv"
    monkeypatch.setattr(datasets, "DATA", datasets.DEFAULT_DIR)
    assert re.search(r"complaints\.csv$", str(datasets.complaints_file()))
