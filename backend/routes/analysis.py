"""Analysis lifecycle, export, settings, complaints, AI, network endpoints."""
from __future__ import annotations
import os, re
from pathlib import Path
from fastapi import APIRouter, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from ..state import S, OUT, LOG_FILE
from ..services import ai_service, alert_service
from ..services.datasets import DATA, DEMO
from ..services.data_loader import ALIASES, REQUIRED
from ..services.graph_analysis import ego_network, counterparty_summary
from ..services.risk_scoring import COMPONENTS
from .common import need, tx_row, facts, records, TX_COLS
from .dashboard import dashboard

router = APIRouter()
UPLOAD_COLUMNS = {"transactions.csv": REQUIRED, "clients.csv": ["client_id"], "merchants.csv": ["merchant_id"]}


@router.get("/api/health")
def health():
    return {"status": "ok", "loaded": S.res is not None, "stage": S.stage, "rows": 0 if S.res is None else int(len(S.res)), "demo": DEMO,
            "ai": ai_service.status(), "job": S.job}


@router.get("/api/stages")
def stages():
    return {"active": S.stage, "stages": S.stages()}


class AnalyzeIn(BaseModel):
    stage: int | None = None


@router.post("/api/analyze")
def analyze(body: AnalyzeIn | None = None):
    stage = (body.stage if body and body.stage else None) or S.stage
    try:
        S.start_analysis(stage)
    except (RuntimeError, FileNotFoundError) as e:
        raise HTTPException(409, str(e))
    return {"started": True, "stage": stage}


@router.get("/api/analysis/status")
def status():
    return {**S.job, "loaded_stage": S.stage if S.res is not None else None, "meta": S.meta}


class StageIn(BaseModel):
    stage: int


@router.post("/api/stage")
def switch_stage(body: StageIn):
    if body.stage not in (1, 2):
        raise HTTPException(400, "Этап 1 или 2")
    if S.load(body.stage):
        S.settings["stage"] = body.stage
        from ..config import save_settings
        save_settings(S.settings)
        return {"stage": body.stage, "loaded": True}
    if not (DATA / f"stage{body.stage}" / "transactions.csv").exists():
        raise HTTPException(404, f"Данных этапа {body.stage} нет: положите CSV в data/stage{body.stage}/")
    S.settings["stage"] = body.stage
    S.start_analysis(body.stage)
    return {"stage": body.stage, "loaded": False, "analysis_started": True}


@router.post("/api/upload")
async def upload(stage: int = Form(...), files: list[UploadFile] = File(...)):
    """Upload transactions.csv / clients.csv / merchants.csv for a stage (e.g. stage 2 on hackathon day)."""
    if stage not in (1, 2):
        raise HTTPException(400, "Этап 1 или 2")
    if DEMO:    # чужие файлы не смешиваются с синтетикой и не получают её пометку
        raise HTTPException(409, "В демо-режиме загрузка отключена. Укажите DATA_DIR со своей папкой и DEMO_MODE=0, затем перезапустите сервер")
    if S.job.get("running"):    # анализ читает эти файлы прямо сейчас
        raise HTTPException(409, "Идёт анализ: загрузите файлы после его завершения")
    d = DATA / f"stage{stage}"
    d.mkdir(parents=True, exist_ok=True)
    limit = int(float(os.getenv("UPLOAD_MAX_MB", "200")) * 1024 * 1024)
    staged: list[tuple[Path, Path]] = []
    try:
        # сначала все файлы проверяются во временных копиях; данные этапа меняются, только если подошли все
        for f in files:
            name = Path(f.filename or "").name
            if name not in UPLOAD_COLUMNS:
                raise HTTPException(400, f"Неожиданный файл {name}: нужны transactions.csv, clients.csv, merchants.csv")
            tmp = d / f".{name}.upload"
            staged.append((tmp, d / name))
            size = 0
            with open(tmp, "wb") as out:
                while chunk := f.file.read(1024 * 1024):
                    size += len(chunk)
                    if size > limit:
                        raise HTTPException(413, f"{name} больше {limit // (1024 * 1024)} МБ (UPLOAD_MAX_MB)")
                    out.write(chunk)
            with open(tmp, encoding="utf-8-sig", errors="replace") as fh:
                header = {c.strip() for c in fh.readline().split(",")}
            header |= {ALIASES[c] for c in header if c in ALIASES}
            missing = [c for c in UPLOAD_COLUMNS[name] if c not in header]
            if missing:
                raise HTTPException(400, f"В {name} нет столбцов: {', '.join(missing)}")
        with S.lock:    # тот же замок, под которым запускается анализ: файлы не подменяются у него на ходу
            if S.job.get("running"):
                raise HTTPException(409, "Идёт анализ: загрузите файлы после его завершения")
            for tmp, dst in staged:
                os.replace(tmp, dst)
            staged.clear()
    finally:
        for tmp, _ in staged:
            tmp.unlink(missing_ok=True)
    return {"saved": [Path(f.filename or "").name for f in files], "stage": stage}


@router.get("/api/export")
def export(stage: int | None = None):
    stage = stage or S.stage
    team = re.sub(r"[^A-Za-z0-9_-]", "", S.settings.get("team", "clickguard")) or "clickguard"
    p = OUT / f"team_{team}_stage{stage}.csv"
    if stage == S.stage and S.res is not None:
        p, _ = S.write_csv()
    if not p.exists():
        raise HTTPException(404, "Файл ещё не сформирован: запустите анализ")
    return FileResponse(p, media_type="text/csv", filename=p.name)


@router.get("/api/export/check")
def export_check():
    return {"submission": S.meta.get("submission"), "check": S.meta.get("check")}


# ---------- settings ----------
class SettingsIn(BaseModel):
    t_review: float | None = None
    t_fraud: float | None = None
    team: str | None = None


@router.get("/api/settings")
def get_settings():
    return {**S.settings, "ai": ai_service.status(), "stages": S.stages(), "log_file": str(LOG_FILE.name)}


@router.post("/api/settings")
def set_settings(body: SettingsIn):
    if body.team is not None:
        t = re.sub(r"[^A-Za-z0-9_-]", "", body.team)
        if not t:
            raise HTTPException(400, "Название команды: латиница, цифры, _ и -")
        S.settings["team"] = t
    tr = body.t_review if body.t_review is not None else S.settings["t_review"]
    tf = body.t_fraud if body.t_fraud is not None else S.settings["t_fraud"]
    if not (0 <= tr < tf <= 100):
        raise HTTPException(400, "Нужно 0 ≤ порог проверки < порог блокировки ≤ 100")
    S.apply_thresholds(tr, tf, persist=True)
    return get_settings()


@router.get("/api/threshold/preview")
def threshold_preview():
    """How many operations each threshold would flag — helps tune against the leaderboard."""
    r = need()
    out = []
    for t in range(20, 95, 5):
        out.append({"threshold": t, "flagged": int((r["risk_score"] >= t).sum())})
    return {"items": out, "total": int(len(r))}


@router.get("/api/logs")
def logs():
    txt = LOG_FILE.read_text(encoding="utf-8")[-5000:] if LOG_FILE.exists() else ""
    return {"log": txt}


# ---------- complaints ----------
@router.get("/api/complaints")
def complaints():
    need()
    out = []
    for c in S.complaints:
        c = dict(c)
        rel = c.get("related", [])
        for x in rel:  # refresh flags with current thresholds
            if x["transaction_id"] in S.res.index:
                x["is_fraud"] = int(S.res.at[x["transaction_id"], "is_fraud"])
                x["risk_level"] = S.res.at[x["transaction_id"], "risk_level"]
        c["found_by_model"] = sum(x["is_fraud"] for x in rel)
        c["status"] = "confirmed_pattern" if c["found_by_model"] else ("needs_review" if rel else "no_match")
        c["ai"] = ai_service.cached_complaint(c)
        out.append(c)
    return {"items": out}


@router.post("/api/complaints/{cid}/analyze")
def complaint_ai(cid: str):
    need()
    for c in S.complaints:
        if c["complaint_id"] == cid:
            return ai_service.analyze_complaint(c)
    raise HTTPException(404, "Жалоба не найдена")


# ---------- AI ----------
class ExplainIn(BaseModel):
    transaction_id: str


@router.post("/api/ai/explain")
def explain(body: ExplainIn):
    row = tx_row(body.transaction_id.strip())
    return ai_service.explain_transaction(facts(row))


class ChatIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    transaction_id: str | None = Field(default=None, max_length=64)


def _context(q: str) -> dict:
    r = S.res
    d = dashboard()
    ctx = {"stage": S.stage, "total_tx": d["total_tx"], "safe": d["safe"], "review": d["review"], "suspicious": d["suspicious"],
           "suspicious_amount": d["suspicious_amount"], "clients_flagged": d["clients_flagged"], "thresholds": d["thresholds"],
           "top_anomalies": d["anomalies"][:8], "period": d["period"]}
    ids = set(re.findall(r"\b[TCMK]\d{2,}\b", q.upper()))
    for i in ids:
        if i.startswith("T") and i in r.index:
            ctx.setdefault("transactions", []).append(facts(r.loc[i]))
        elif i.startswith("C") and i in S.clients.index:
            c = S.clients.loc[i]
            ctx.setdefault("clients", []).append({k: (str(v) if not isinstance(v, (int, float)) else v) for k, v in c.to_dict().items()})
            ctx.setdefault("client_top_ops", {})[i] = records(r[r["client_id"] == i].nlargest(5, "risk_score"), TX_COLS)
        elif i.startswith("M") and i in S.merchants.index:
            ctx.setdefault("merchants", []).append({k: str(v) for k, v in S.merchants.loc[i].to_dict().items()})
            ctx.setdefault("merchant_summary", {})[i] = counterparty_summary(r, i)
        elif i.startswith("K"):
            for c in S.complaints:
                if c["complaint_id"] == i:
                    ctx.setdefault("complaints", []).append({k: c[k] for k in ("complaint_id", "client_id", "text", "related", "schemes")})
    ql = q.lower()
    if "рискованн" in ql and "transactions" not in ctx:
        ctx["transactions"] = [facts(r.loc[r["risk_score"].idxmax()])]
    if any(w in ql for w in ("клиент", "провер")):
        top = S.clients.sort_values(["suspicious", "max_risk"], ascending=False).head(10)
        ctx["top_clients"] = records(top, ["client_id", "suspicious", "max_risk", "tx_count", "total_amount"])
    if any(w in ql for w in ("активн", "динамик", "измен", "день", "дням")):
        bd = d["by_day"]
        ctx["by_week"] = _weekly(bd)
    if "жалоб" in ql:
        ctx["complaints_summary"] = [{"complaint_id": c["complaint_id"], "client_id": c["client_id"], "schemes": [s["code"] for s in c["schemes"]],
                                      "related": [x["transaction_id"] for x in c["related"][:6]], "found_by_model": c["found_by_model"]}
                                     for c in complaints()["items"]]
    if any(w in ql for w in ("групп", "сеть", "граф", "дроп", "кольц")):
        ctx["rings"] = S.rings[:10]
    return ctx


def _weekly(bd):
    import pandas as pd
    df = pd.DataFrame(bd)
    df["week"] = pd.to_datetime(df["date"]).dt.to_period("W").astype(str)
    w = df.groupby("week")[["total", "suspicious", "suspicious_amount"]].sum().reset_index()
    return w.to_dict("records")


def _local_answer(q: str, ctx: dict) -> str:
    """Deterministic answer built only from backend data (used when the AI API is unavailable)."""
    fmt = lambda x: f"{x:,.0f}".replace(",", " ")
    ql = q.lower()
    parts = []
    for t in ctx.get("transactions", []):
        rs = "; ".join(x["description"] for x in t["reasons"]) or "существенных отклонений нет"
        parts.append(f"Операция {t['transaction_id']}: Risk Score {t['risk_score']:.0f}/100, уровень «{t['risk_level']}». "
                     f"Сумма {fmt(t['amount'])} сум при обычной ≈ {fmt(t['client_median'])} (×{t['amount_to_median']:.1f}). Причины: {rs}.")
    for c in ctx.get("clients", []):
        parts.append(f"Клиент {c['client_id']}: операций {c.get('tx_count')}, подозрительных {c.get('suspicious')}, "
                     f"максимальный риск {float(c.get('max_risk') or 0):.0f}, уровень «{c.get('client_risk')}».")
    for mid, m in ctx.get("merchant_summary", {}).items():
        parts.append(f"Контрагент {mid}: {m['incoming_tx']} операций от {m['senders']} клиентов, подозрительных {m['fraud_tx']}, "
                     f"объём {fmt(m['volume'])} сум.")
    for c in ctx.get("complaints", []):
        rel = ", ".join(f"{x['transaction_id']} ({fmt(x['amount'])} сум, риск {x['risk_score']:.0f})" for x in c["related"][:6]) or "не найдено"
        parts.append(f"Жалоба {c['complaint_id']} (клиент {c['client_id']}): вероятные связанные операции — {rel}.")
    if "top_clients" in ctx:
        parts.append("Клиенты, требующие проверки: " + ", ".join(f"{x['client_id']} ({x['suspicious']} подозр., риск {x['max_risk']:.0f})"
                                                              for x in ctx["top_clients"][:8]) + ".")
    if any(w in ql for w in ("аномал", "отчёт", "отчет", "итог")):
        an = "; ".join(f"{a['description']} — {a['count']}" for a in ctx["top_anomalies"][:6])
        parts.append(f"Главные аномалии среди подозрительных операций: {an}.")
    if "by_week" in ctx:
        parts.append("Динамика по неделям: " + "; ".join(f"{w['week'][:10]}: {w['total']} операций, {w['suspicious']} подозр." for w in ctx["by_week"]) + ".")
    if "complaints_summary" in ctx:
        parts.append("Жалобы: " + "; ".join(f"{c['complaint_id']} → модель отметила {c['found_by_model']} опер." for c in ctx["complaints_summary"]) + ".")
    if "rings" in ctx and ctx["rings"]:
        parts.append("Крупнейшие группы связанных подозрительных операций: " + "; ".join(
            f"центр {r['hub']} ({r['hub_kind']}), {r['size']} узлов, {fmt(r['amount'])} сум" for r in ctx["rings"][:5]) + ".")
    if not parts or any(w in ql for w in ("отчёт", "отчет", "итог", "кратк")):
        parts.insert(0, f"Этап {ctx['stage']}: проанализировано {fmt(ctx['total_tx'])} операций. Лёгкий риск — {fmt(ctx['safe'])}, "
                        f"требуют подтверждения — {fmt(ctx['review'])}, подозрительные (блок) — {fmt(ctx['suspicious'])} "
                        f"на {fmt(ctx['suspicious_amount'])} сум; затронуто клиентов: {fmt(ctx['clients_flagged'])}. "
                        f"Пороги: проверка ≥ {ctx['thresholds']['review']}, блок ≥ {ctx['thresholds']['fraud']}.")
    return "\n\n".join(parts)


@router.post("/api/ai/chat")
def chat(body: ChatIn):
    need()
    q = body.question.strip()
    if body.transaction_id:
        q += f" {body.transaction_id}"
    ctx = _context(q)
    res = ai_service.chat(q, ctx)
    if res["answer"]:
        return {**res, "context_keys": list(ctx)}
    return {"answer": _local_answer(q, ctx), "source": "local-rules", "context_keys": list(ctx),
            "note": None if ai_service.status()["configured"] else "AI API не настроен — ответ сформирован локально по данным анализа"}


# ---------- network ----------
@router.get("/api/network")
def network(node: str | None = None, depth: int = 1, min_risk: float = 0, max_nodes: int = 120):
    r = need()
    if not node:
        node = S.rings[0]["hub"] if S.rings else r.nlargest(1, "risk_score")["client_id"].iloc[0]
    g = ego_network(r, node, max(1, min(depth, 3)), min_risk, min(max_nodes, 300))
    if not g["found"]:
        raise HTTPException(404, f"Узел {node} не найден")
    g["summary"] = counterparty_summary(r, node)
    return g


@router.get("/api/network/rings")
def rings():
    need()
    return {"items": S.rings}


@router.get("/api/meta/components")
def comps():
    return {"items": [{"code": k, "weight": w, "description": t} for k, (w, t) in COMPONENTS.items()]}
