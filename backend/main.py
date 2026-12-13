"""ClickGuard AI — FastAPI backend.
Run from the project root:  uvicorn backend.main:app --port 8000
"""
from __future__ import annotations
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .state import S
from .services.data_loader import ROOT, DATA
from .services import alert_service
from .routes import dashboard, transactions, clients, merchants, alerts, analysis

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("clickguard")

app = FastAPI(title="ClickGuard AI", version="1.0", description="Антифрод-система для платёжного сервиса Click (IHL Hackathon 2026)")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
app.add_middleware(GZipMiddleware, minimum_size=1024)


@app.middleware("http")
async def cache_assets(request, call_next):
    resp = await call_next(request)
    if request.url.path.startswith("/assets/") and resp.status_code == 200:
        resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"   # имена файлов содержат хэш
    return resp
for r in (analysis, dashboard, transactions, clients, merchants, alerts):
    app.include_router(r.router)


@app.on_event("startup")
def startup():
    alert_service.init()
    if S.load(S.stage):
        # результаты могли быть пересчитаны ноутбуком или CLI: уведомления всегда синхронизируются с ними
        S.rebuild_alerts()
    elif (DATA / f"stage{S.stage}" / "transactions.csv").exists():
        log.info("Нет сохранённых результатов — запускаю анализ этапа %s", S.stage)
        S.start_analysis(S.stage)


DIST = ROOT / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = DIST / path
        if path and f.is_file():
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
