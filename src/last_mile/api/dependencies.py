"""FastAPI dependency providers for database sessions and services."""

from __future__ import annotations

from collections.abc import Iterator

from fastapi import Request
from sqlalchemy.orm import Session, sessionmaker

from last_mile.config import Settings
from last_mile.repositories.db import session_scope
from last_mile.services.route_service import RouteService
from last_mile.services.tracking_service import TrackingService


def get_db_session(request: Request) -> Iterator[Session]:
    """Yield a transactional SQLAlchemy session stored on ``app.state``."""
    factory: sessionmaker[Session] = request.app.state.session_factory
    yield from session_scope(factory)


def get_app_settings(request: Request) -> Settings:
    """Return runtime application settings from ``app.state``."""
    settings: Settings = request.app.state.settings
    return settings


def build_route_service(session: Session, settings: Settings) -> RouteService:
    """Instantiate ``RouteService`` with configured ETA window half-width."""
    return RouteService(
        session,
        eta_half_width_minutes=settings.eta_window_half_width_minutes,
    )


def build_tracking_service(session: Session, settings: Settings) -> TrackingService:
    """Instantiate ``TrackingService`` with configured ETA window half-width."""
    return TrackingService(
        session,
        eta_half_width_minutes=settings.eta_window_half_width_minutes,
    )
