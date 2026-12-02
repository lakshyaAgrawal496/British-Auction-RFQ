import asyncio
import contextlib
import logging

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .api.routes import build_ws_router, router
from .core.config import settings
from .core.database import init_db
from .core.exceptions import DomainError
from .realtime import ConnectionManager
from .services import AuctionService, EventBus
from .tasks.monitor import auction_monitor

logging.basicConfig(level=logging.INFO)


def create_app(*, start_monitor: bool = True) -> FastAPI:
    bus = EventBus()
    manager = ConnectionManager()
    bus.subscribe(manager.handle_event)
    service = AuctionService(bus)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        await init_db()
        task = asyncio.create_task(auction_monitor(service, settings.monitor_interval_seconds)) if start_monitor else None
        yield
        if task:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    app = FastAPI(title=settings.app_name, version="1.0.0", lifespan=lifespan)
    app.state.service = service
    app.state.manager = manager
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(DomainError)
    async def domain_error_handler(_: Request, exc: DomainError):
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.message})

    app.include_router(router)
    app.include_router(build_ws_router(manager))

    if settings.frontend_dir.exists():
        app.mount("/", StaticFiles(directory=settings.frontend_dir, html=True), name="frontend")
    return app


app = create_app()
