"""Repository for Parcel entities and append-only ParcelEvent audit logs."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from last_mile.repositories.models import Parcel, ParcelEvent


class ParcelRepository:
    """Data-access methods for ``Parcel`` stops and immutable ``ParcelEvent`` records."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_id(self, parcel_id: UUID) -> Parcel | None:
        """Fetch a parcel by primary key with its route, events, items, and review."""
        stmt = (
            select(Parcel)
            .where(Parcel.id == parcel_id)
            .options(
                selectinload(Parcel.route),
                selectinload(Parcel.events),
                selectinload(Parcel.items),
                selectinload(Parcel.review),
            )
        )
        return self._session.scalar(stmt)

    def get_by_tracking_token(self, tracking_token: str) -> Parcel | None:
        """Fetch a parcel by its public cryptographic tracking token."""
        stmt = (
            select(Parcel)
            .where(Parcel.tracking_token == tracking_token)
            .options(
                selectinload(Parcel.route),
                selectinload(Parcel.events),
                selectinload(Parcel.items),
                selectinload(Parcel.review),
            )
        )
        return self._session.scalar(stmt)

    def list_by_route(self, route_id: UUID) -> list[Parcel]:
        """List all parcels on a route in stop sequence order."""
        stmt = (
            select(Parcel)
            .where(Parcel.route_id == route_id)
            .options(selectinload(Parcel.items), selectinload(Parcel.review))
            .order_by(Parcel.stop_sequence.asc().nulls_last(), Parcel.created_at.asc())
        )
        return list(self._session.scalars(stmt).all())

    def add_event(self, event: ParcelEvent) -> ParcelEvent:
        """Append an immutable state-transition audit event."""
        self._session.add(event)
        return event

    def flush(self) -> None:
        """Flush pending ORM mutations to the database."""
        self._session.flush()
