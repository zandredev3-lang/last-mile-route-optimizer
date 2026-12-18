"""FastAPI application factory wiring routes, error handlers, DB engine, and static UI."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles

from last_mile.api.errors import register_exception_handlers
from last_mile.api.routes_dispatch import router as dispatch_router
from last_mile.api.routes_tracking import router as tracking_router
from last_mile.api.schemas import HealthResponse
from last_mile.config import Settings, get_settings
from last_mile.repositories.db import create_db_engine, create_session_factory, init_db

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_FAVICON_SVG = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'>"
    "<defs><linearGradient id='g' x1='0' y1='0' x2='1' y2='1'>"
    "<stop offset='0%' stop-color='#3b82f6'/>"
    "<stop offset='100%' stop-color='#10b981'/>"
    "</linearGradient></defs>"
    "<rect width='64' height='64' rx='14' fill='url(#g)'/>"
    "<text x='50%' y='54%' text-anchor='middle' dominant-baseline='middle' "
    "fill='white' font-family='Arial,sans-serif' font-weight='800' font-size='28'>LM</text>"
    "</svg>"
)


def create_app(
    *,
    database_url: str | None = None,
    auto_create_tables: bool = True,
) -> FastAPI:
    """Build and configure the FastAPI application instance."""
    settings: Settings = get_settings()
    resolved_db_url = database_url if database_url is not None else settings.database_url
    engine = create_db_engine(resolved_db_url)
    session_factory = create_session_factory(engine)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        del application
        if auto_create_tables:
            init_db(engine)
        try:
            yield
        finally:
            engine.dispose()

    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        description="Last-Mile Parcel Tracking & Route Optimization Platform",
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.session_factory = session_factory

    register_exception_handlers(app)
    app.include_router(dispatch_router)
    app.include_router(tracking_router)

    @app.get("/health", response_model=HealthResponse, tags=["System"])
    def health() -> HealthResponse:
        return HealthResponse(status="ok", app_name=settings.app_name)

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> Response:
        return Response(content=_FAVICON_SVG, media_type="image/svg+xml")

    static_dir = _PROJECT_ROOT / "static"
    if static_dir.is_dir():
        app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
        index_file = static_dir / "index.html"
        if index_file.is_file():

            @app.get("/", include_in_schema=False)
            def serve_ui() -> FileResponse:
                return FileResponse(index_file)

        track_file = static_dir / "track.html"
        if track_file.is_file():

            @app.get("/track", include_in_schema=False)
            def serve_customer_tracker() -> FileResponse:
                return FileResponse(track_file)

            @app.get("/track/{tracking_token}", include_in_schema=False)
            def serve_customer_tracker_token(tracking_token: str) -> FileResponse:
                del tracking_token
                return FileResponse(track_file)

    return app


app = create_app()
