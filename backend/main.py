"""ClickGuard AI — FastAPI backend.
Run from the project root:  uvicorn backend.main:app --port 8000
"""
from __future__ import annotations
import hmac
import logging
import os
from pathlib import Path
from urllib.parse import urlsplit
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .state import S
from .services.datasets import DATA, DEMO, ROOT, ensure_demo_data
from .services import alert_service
from .routes import dashboard, transactions, clients, merchants, alerts, analysis

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("clickguard")

app = FastAPI(title="ClickGuard AI", version="1.0", description="Антифрод-система для платёжного сервиса Click (IHL Hackathon 2026)")
# Интерфейс обычно открывается с того же адреса, что и API; CORS нужен только dev-серверу Vite
CORS_ORIGINS = [o.strip().rstrip("/") for o in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",") if o.strip()]
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])
app.add_middleware(GZipMiddleware, minimum_size=1024)

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
PROTECTED_GET = {"/api/logs"}          # журнал сервера может содержать пути и тексты ошибок
LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def _forbidden(status: int, detail: str):
    return JSONResponse({"detail": detail}, status_code=status)


@app.middleware("http")
async def guard(request, call_next):
    """Изменяющие запросы и ИИ: только со страницы самого приложения; с другого компьютера — только с токеном API_TOKEN."""
    path = request.url.path
    if path.startswith("/api/") and (request.method not in SAFE_METHODS or path in PROTECTED_GET):
        origin = request.headers.get("origin")
        if origin and origin.rstrip("/") not in CORS_ORIGINS and urlsplit(origin).netloc != request.headers.get("host"):
            return _forbidden(403, "Запрос с чужого сайта отклонён")
        host = request.client.host if request.client else ""
        if host not in LOOPBACK:
            token = os.getenv("API_TOKEN", "")
            if not token:
                return _forbidden(403, "Изменения доступны только с компьютера, где запущен сервер. "
                                       "Чтобы разрешить их по сети, задайте API_TOKEN в .env")
            if not hmac.compare_digest(request.headers.get("x-api-token", ""), token):
                return _forbidden(401, "Нужен токен доступа (API_TOKEN)")
    return await call_next(request)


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
    ensure_demo_data()
    alert_service.init()
    if S.load(S.stage):
        # результаты могли быть пересчитаны ноутбуком или CLI: уведомления всегда синхронизируются с ними
        S.rebuild_alerts()
    elif (DATA / f"stage{S.stage}" / "transactions.csv").exists():
        log.info("Нет сохранённых результатов — запускаю анализ этапа %s", S.stage)
        S.start_analysis(S.stage)


# Плашка встраивается сервером, поэтому не зависит от сборки frontend и не попадает в режим с обычными данными
DEMO_BADGE = ("<div id=\"demo-badge\" role=\"note\" style=\"position:fixed;left:50%;bottom:8px;transform:translateX(-50%);z-index:40;"
              "pointer-events:none;max-width:calc(100vw - 24px);padding:4px 12px;border-radius:999px;background:#1d4ed8;color:#fff;"
              "font:600 12px/1.4 system-ui,sans-serif;text-align:center\">Демо: все данные синтетические</div>")

DIST = (ROOT / "frontend" / "dist").resolve()


def dist_file(path: str) -> Path | None:
    """Файл из frontend/dist или None. Путь из адреса не может выйти за пределы dist (../, абсолютный путь, буква диска)."""
    if not path:
        return None
    try:
        f = (DIST / path).resolve()
    except (OSError, ValueError):
        return None
    return f if f.is_relative_to(DIST) and f.is_file() else None


if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = dist_file(path)
        if f:
            return FileResponse(f)
        if DEMO:
            html = (DIST / "index.html").read_text(encoding="utf-8")
            return HTMLResponse(html.replace("</body>", DEMO_BADGE + "</body>"))
        return FileResponse(DIST / "index.html")
