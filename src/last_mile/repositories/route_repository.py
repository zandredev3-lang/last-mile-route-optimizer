"""Repository for Route aggregate persistence and queries."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from last_mile.repositories.models import Parcel, Route


class RouteRepository:
    """Data-access methods for ``Route`` manifests."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, route: Route) -> Route:
        """Persist a new ``Route`` (and cascaded parcels) into the current session."""
        self._session.add(route)
        self._session.flush()
        return route

    def get_by_id(self, route_id: UUID) -> Route | None:
        """Fetch a ``Route`` by primary key with its ordered parcels preloaded."""
        stmt = (
            select(Route)
            .where(Route.id == route_id)
            .options(
                selectinload(Route.parcels).selectinload(Parcel.events),
                selectinload(Route.parcels).selectinload(Parcel.items),
                selectinload(Route.parcels).selectinload(Parcel.review),
            )
        )
        return self._session.scalar(stmt)

    def get_by_code(self, code: str) -> Route | None:
        """Fetch a ``Route`` by its unique manifest code."""
        stmt = select(Route).where(Route.code == code)
        return self._session.scalar(stmt)

    def list_all(self) -> list[Route]:
        """Return all routes ordered by departure time descending."""
        stmt = (
            select(Route)
            .options(
                selectinload(Route.parcels).selectinload(Parcel.items),
                selectinload(Route.parcels).selectinload(Parcel.review),
            )
            .order_by(Route.departure_at.desc(), Route.created_at.desc())
        )
        return list(self._session.scalars(stmt).all())

    def flush(self) -> None:
        """Flush pending ORM state changes to the database."""
        self._session.flush()
