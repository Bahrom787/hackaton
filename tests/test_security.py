"""Защита сервера: файлы только из frontend/dist, изменяющие запросы только со своей страницы или с токеном."""
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from backend.main import app, DIST
from backend.services.datasets import ROOT

# без `with`: startup (генерация синтетики и анализ) этим проверкам не нужен
client = TestClient(app, client=("127.0.0.1", 50000))


@pytest.mark.skipif(not DIST.exists(), reason="frontend не собран")
@pytest.mark.parametrize("path", [
    "/..%2F..%2FREADME.md",                      # выход из dist через ../
    "/..%2F..%2F.env.example",
    "/" + quote(str(ROOT / "README.md"), safe=""),  # абсолютный путь (на Windows — с буквой диска)
    "/%2Fetc%2Fpasswd",
])
def test_spa_does_not_serve_files_outside_dist(path):
    r = client.get(path)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")   # вместо файла — страница приложения
    assert "<div id=\"root\"" in r.text or "<!doctype html" in r.text.lower()


@pytest.mark.skipif(not DIST.exists(), reason="frontend не собран")
def test_spa_still_serves_real_dist_files():
    r = client.get("/robots.txt")
    assert r.status_code == 200
    assert "text/plain" in r.headers["content-type"]


def test_foreign_origin_cannot_change_state():
    for path in ("/api/settings", "/api/analyze", "/api/upload", "/api/ai/chat"):
        r = client.post(path, json={}, headers={"Origin": "https://evil.example"})
        assert r.status_code == 403, path


def test_own_origin_passes_origin_check():
    r = client.post("/api/settings", json={"t_review": 300}, headers={"Origin": "http://testserver"})
    assert r.status_code != 403          # дошёл до проверки самих данных


def test_cors_does_not_allow_foreign_sites():
    r = client.get("/api/health", headers={"Origin": "https://evil.example"})
    assert r.headers.get("access-control-allow-origin") not in ("*", "https://evil.example")


def test_token_required_for_remote_clients(monkeypatch):
    monkeypatch.setenv("API_TOKEN", "s3cret")
    remote = TestClient(app, client=("192.168.1.50", 5000))
    assert remote.post("/api/settings", json={}).status_code == 401
    assert remote.post("/api/settings", json={}, headers={"X-API-Token": "wrong"}).status_code == 401
    assert remote.post("/api/settings", json={"t_review": 300}, headers={"X-API-Token": "s3cret"}).status_code != 401
    assert remote.get("/api/logs").status_code == 401                  # журнал тоже закрыт
    local = TestClient(app, client=("127.0.0.1", 5000))
    assert local.post("/api/settings", json={"t_review": 300}).status_code != 401


def test_remote_clients_blocked_without_token(monkeypatch):
    monkeypatch.delenv("API_TOKEN", raising=False)
    remote = TestClient(app, client=("192.168.1.50", 5000))
    assert remote.post("/api/settings", json={}).status_code == 403


def test_chat_question_length_limited():
    r = client.post("/api/ai/chat", json={"question": "x" * 5000})
    assert r.status_code == 422


# ---------- загрузка файлов ----------
@pytest.fixture
def upload_dir(tmp_path, monkeypatch):
    from backend.routes import analysis
    monkeypatch.setattr(analysis, "DEMO", False)
    monkeypatch.setattr(analysis, "DATA", tmp_path)
    return tmp_path / "stage2"


TX_HEADER = b"timestamp,transaction_id,client_id,amount,status,type\n"


def _upload(*files):
    return client.post("/api/upload", data={"stage": "2"}, files=[("files", f) for f in files])


def test_upload_saves_valid_files(upload_dir):
    r = _upload(("transactions.csv", TX_HEADER + b"2026-01-01,T1,C1,10,success,p2p\n"), ("clients.csv", b"client_id\nC1\n"))
    assert r.status_code == 200, r.text
    assert (upload_dir / "transactions.csv").read_bytes().startswith(TX_HEADER)
    assert not list(upload_dir.glob(".*.upload"))


def test_upload_rejects_missing_columns_and_keeps_old_data(upload_dir):
    upload_dir.mkdir(parents=True)
    (upload_dir / "clients.csv").write_text("client_id\nOLD\n")
    r = _upload(("clients.csv", b"client_id\nNEW\n"), ("transactions.csv", b"foo,bar\n1,2\n"))
    assert r.status_code == 400
    assert "transaction_id" in r.json()["detail"]
    assert (upload_dir / "clients.csv").read_text() == "client_id\nOLD\n"     # первый файл не перезаписан
    assert not list(upload_dir.glob(".*.upload"))


def test_upload_size_limit(upload_dir, monkeypatch):
    monkeypatch.setenv("UPLOAD_MAX_MB", "0.001")
    r = _upload(("clients.csv", b"client_id\n" + b"C1234567\n" * 500))
    assert r.status_code == 413
    assert not (upload_dir / "clients.csv").exists()


def test_upload_refused_while_analysis_runs(upload_dir, monkeypatch):
    from backend.state import S
    monkeypatch.setitem(S.job, "running", True)
    assert _upload(("clients.csv", b"client_id\nC1\n")).status_code == 409


# ---------- анализ и ИИ ----------
def test_analysis_starts_only_once(monkeypatch, tmp_path):
    import threading, time
    from backend import state
    (tmp_path / "stage1").mkdir()
    (tmp_path / "stage1" / "transactions.csv").write_text("x\n")
    monkeypatch.setattr(state, "DATA", tmp_path)
    release = threading.Event()
    monkeypatch.setattr(state.fraud_detection, "run", lambda *a, **k: release.wait(5))
    monkeypatch.setattr(state.S, "load", lambda stage: True)
    monkeypatch.setattr(state.S, "rebuild_alerts", lambda: None)
    monkeypatch.setattr(state, "save_settings", lambda s: None)
    monkeypatch.setitem(state.S.job, "running", False)
    started, errors = [], []

    def go():
        try:
            state.S.start_analysis(1)
            started.append(1)
        except RuntimeError:
            errors.append(1)

    ts = [threading.Thread(target=go) for _ in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    release.set()
    for _ in range(50):
        if not state.S.job["running"]:
            break
        time.sleep(0.05)
    assert len(started) == 1 and len(errors) == 7


def test_ai_hourly_budget(monkeypatch):
    from backend.services import ai_service
    monkeypatch.setenv("AI_MAX_CALLS_PER_HOUR", "2")
    monkeypatch.setattr(ai_service, "_recent_calls", ai_service.deque())
    assert [ai_service._within_budget() for _ in range(3)] == [True, True, False]
    monkeypatch.setenv("AI_MAX_CALLS_PER_HOUR", "0")
    assert ai_service._within_budget()
