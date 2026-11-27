import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import structlog
from fastapi import APIRouter, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.routes import admin, auth, channels, chat, documents, health
from app.core.config import get_settings
from app.core.db import dispose_engine
from app.core.logging import configure_logging, get_logger

log = get_logger("app")


@asynccontextmanager
async def lifespan(_: FastAPI):
    configure_logging(get_settings().log_level)
    log.info("startup", env=get_settings().app_env, llm=get_settings().llm_provider)
    yield
    await dispose_engine()


app = FastAPI(title="SupportDesk AI", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)


@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id=request_id, path=request.url.path)
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        log.exception("unhandled_error")
        raise
    response.headers["X-Request-ID"] = request_id
    log.info(
        "request",
        method=request.method,
        status=response.status_code,
        duration_ms=round((time.perf_counter() - start) * 1000, 1),
    )
    return response


api = APIRouter()
for module in (health, auth, documents, chat, admin, channels):
    api.include_router(module.router)
api.include_router(auth.public_router)

app.include_router(api)  # canonical paths (/chat, /documents, ...)
app.include_router(api, prefix="/api", include_in_schema=False)  # used by the web UI

# Serve the built React app (frontend/dist) at "/" when it exists.
_dist = Path(__file__).resolve().parents[1] / "frontend" / "dist"
if _dist.is_dir():
    app.mount("/", StaticFiles(directory=_dist, html=True), name="web")
