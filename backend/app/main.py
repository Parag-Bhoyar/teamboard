import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.db import SessionLocal
from app.routers import ai, attachments, auth, companies, invites, projects, realtime, tasks
from app.services.digest_worker import run_digest_cycle
from app.services.realtime_manager import realtime_manager

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
)
logger = logging.getLogger("teamboard.app")


async def _digest_loop(interval_seconds: int) -> None:
    while True:
        try:
            with SessionLocal() as db:
                run_digest_cycle(db)
        except Exception:
            logger.exception("Background digest cycle failed")
        await asyncio.sleep(max(5, interval_seconds))


@asynccontextmanager
async def lifespan(app: FastAPI):
    realtime_manager.set_loop(asyncio.get_running_loop())
    settings = getattr(app.state, "settings_override", None) or get_settings()
    worker_task: asyncio.Task | None = None
    if settings.enable_background_worker:
        worker_task = asyncio.create_task(_digest_loop(settings.digest_interval_seconds))
    try:
        yield
    finally:
        if worker_task is not None:
            worker_task.cancel()
            try:
                await worker_task
            except asyncio.CancelledError:
                pass


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="TeamBoard API", version="0.3.0", lifespan=lifespan)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.app_base_url, "http://localhost:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.get("/api/health")
    def healthcheck() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(auth.router)
    app.include_router(companies.router)
    app.include_router(invites.router)
    app.include_router(projects.router)
    app.include_router(tasks.router)
    app.include_router(attachments.router)
    app.include_router(realtime.router)
    app.include_router(ai.router)

    return app


app = create_app()
