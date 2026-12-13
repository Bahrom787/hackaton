"""Demo alert centre and Click notifications stored in SQLite (no real banking integration)."""
from __future__ import annotations
import sqlite3, threading
from datetime import datetime
from .data_loader import ROOT

DB = ROOT / "outputs" / "app_state.db"
_lock = threading.Lock()


def _conn():
    c = sqlite3.connect(DB, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init():
    with _lock, _conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS alerts(id INTEGER PRIMARY KEY AUTOINCREMENT, stage INT, transaction_id TEXT,
            created_at TEXT, tx_time TEXT, amount REAL, risk_score REAL, risk_level TEXT, reason TEXT, action TEXT,
            status TEXT DEFAULT 'new', is_read INT DEFAULT 0, client_answer TEXT, resolved_at TEXT, kind TEXT DEFAULT 'batch',
            UNIQUE(stage, transaction_id))""")
        c.execute("""CREATE TABLE IF NOT EXISTS reviews(transaction_id TEXT PRIMARY KEY, decision TEXT, updated_at TEXT, note TEXT)""")


def now():
    return datetime.now().isoformat(timespec="seconds")


def rebuild(stage: int, rows: list[dict]):
    """Create alerts for all 'suspicious' operations of a stage (idempotent)."""
    init()
    with _lock, _conn() as c:
        c.execute("DELETE FROM alerts WHERE stage=? AND kind='batch' AND status='new'", (stage,))
        c.executemany("""INSERT OR IGNORE INTO alerts(stage,transaction_id,created_at,tx_time,amount,risk_score,risk_level,reason,action,kind)
                         VALUES(?,?,?,?,?,?,?,?,?, 'batch')""",
                      [(stage, r["transaction_id"], now(), r["tx_time"], r["amount"], r["risk_score"], r["risk_level"], r["reason"],
                        r["action"]) for r in rows])


def add_live(stage: int, r: dict) -> int:
    init()
    with _lock, _conn() as c:
        c.execute("DELETE FROM alerts WHERE stage=? AND transaction_id=?", (stage, r["transaction_id"]))
        cur = c.execute("""INSERT INTO alerts(stage,transaction_id,created_at,tx_time,amount,risk_score,risk_level,reason,action,kind)
                           VALUES(?,?,?,?,?,?,?,?,?,'live')""",
                        (stage, r["transaction_id"], now(), r["tx_time"], r["amount"], r["risk_score"], r["risk_level"], r["reason"], r["action"]))
        return cur.lastrowid


def list_alerts(stage: int, status: str | None = None, kind: str | None = None, page=1, size=50):
    init()
    q, a = "FROM alerts WHERE stage=?", [stage]
    if status:
        q += " AND status=?"; a.append(status)
    if kind:
        q += " AND kind=?"; a.append(kind)
    with _conn() as c:
        total = c.execute("SELECT COUNT(*) " + q, a).fetchone()[0]
        rows = c.execute("SELECT * " + q + " ORDER BY (kind='live') DESC, id DESC LIMIT ? OFFSET ?", a + [size, (page - 1) * size]).fetchall()
        active = c.execute("SELECT COUNT(*) FROM alerts WHERE stage=? AND status='new'", (stage,)).fetchone()[0]
    return {"total": total, "active": active, "items": [dict(r) for r in rows]}


def get(alert_id: int):
    with _conn() as c:
        r = c.execute("SELECT * FROM alerts WHERE id=?", (alert_id,)).fetchone()
    return dict(r) if r else None


def resolve(alert_id: int, answer: str | None = None, mark_read_only=False):
    """answer: 'me' (клиент подтвердил -> разблокировать), 'not_me' (мошенничество -> блок), None (закрыть проверку)."""
    init()
    with _lock, _conn() as c:
        if mark_read_only:
            c.execute("UPDATE alerts SET is_read=1 WHERE id=?", (alert_id,))
        else:
            st = {"me": "approved_by_client", "not_me": "blocked_fraud_confirmed"}.get(answer, "resolved")
            c.execute("UPDATE alerts SET status=?, is_read=1, client_answer=?, resolved_at=? WHERE id=?", (st, answer, now(), alert_id))
    return get(alert_id)


def set_review(tx_id: str, decision: str, note: str = ""):
    init()
    with _lock, _conn() as c:
        c.execute("INSERT OR REPLACE INTO reviews VALUES(?,?,?,?)", (tx_id, decision, now(), note))


def get_review(tx_id: str):
    init()
    with _conn() as c:
        r = c.execute("SELECT * FROM reviews WHERE transaction_id=?", (tx_id,)).fetchone()
    return dict(r) if r else None
