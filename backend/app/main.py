from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Response, status
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.config import settings
from app.db import engine
from app.explain import router as explain_router
from app.explain.health import AnswerHealth
from app.explain.provider import build_provider
from app.explain.ratelimit import RateLimiter
from app.routers import movies as movies_router
from app.routers import search as search_router
from app.search.embedder import GemmaEmbedder


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.embedder = GemmaEmbedder()
    app.state.provider = build_provider()
    app.state.rate_limiter = RateLimiter(
        per_ip_limit=settings.explain_rate_per_ip,
        window_seconds=settings.explain_rate_window_seconds,
        global_daily_cap=settings.explain_global_daily_cap,
    )
    yield


app = FastAPI(lifespan=lifespan)
app.state.answer_health = AnswerHealth()
app.include_router(search_router.router)
app.include_router(movies_router.router)
app.include_router(explain_router.router)


class HealthResponse(BaseModel):
    status: str
    db: str
    model: str
    revision: str
    ask_ai_enabled: bool
    ask_ai_degraded: bool


@app.get("/health", response_model=HealthResponse)
async def health(response: Response) -> HealthResponse:
    response.headers["Cache-Control"] = "no-store"
    model_ready = getattr(app.state, "embedder", None) is not None
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1 FROM movies LIMIT 0"))
        db_ready = True
    except (SQLAlchemyError, OSError):
        db_ready = False
    ready = db_ready and model_ready
    if not ready:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        status="ok" if ready else "degraded",
        db="ok" if db_ready else "down",
        model="ready" if model_ready else "unavailable",
        revision=settings.release_revision,
        ask_ai_degraded=app.state.answer_health.degraded,
        ask_ai_enabled=ready and getattr(app.state, "provider", None) is not None,
    )
