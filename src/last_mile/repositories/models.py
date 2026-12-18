"""SQLAlchemy 2.0 ORM models for routes, parcels, and immutable parcel audit events."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from last_mile.domain.enums import PackageCondition, ParcelStatus, RouteStatus


def utc_now() -> datetime:
    """Return timezone-aware UTC timestamp."""
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Declarative base for all ORM entities."""


class Route(Base):
    """Courier delivery manifest and optimization telemetry."""

    __tablename__ = "routes"
    __table_args__ = (
        CheckConstraint(
            "depot_lat >= -90.0 AND depot_lat <= 90.0",
            name="ck_routes_depot_lat_range",
        ),
        CheckConstraint(
            "depot_lon >= -180.0 AND depot_lon <= 180.0",
            name="ck_routes_depot_lon_range",
        ),
        CheckConstraint("avg_speed_kmh > 0.0", name="ck_routes_avg_speed_positive"),
        CheckConstraint(
            "stop_dwell_minutes >= 0.0",
            name="ck_routes_dwell_non_negative",
        ),
        CheckConstraint("delay_minutes >= 0.0", name="ck_routes_delay_non_negative"),
        Index("ix_routes_status_departure", "status", "departure_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    code: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    driver_name: Mapped[str | None] = mapped_column(String(120), nullable=True)
    vehicle_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[RouteStatus] = mapped_column(
        Enum(RouteStatus, native_enum=False, length=32),
        nullable=False,
        default=RouteStatus.PLANNED,
    )
    depot_name: Mapped[str] = mapped_column(String(120), nullable=False)
    depot_lat: Mapped[float] = mapped_column(Float, nullable=False)
    depot_lon: Mapped[float] = mapped_column(Float, nullable=False)
    departure_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    avg_speed_kmh: Mapped[float] = mapped_column(Float, nullable=False, default=35.0)
    stop_dwell_minutes: Mapped[float] = mapped_column(Float, nullable=False, default=4.0)
    delay_minutes: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    unoptimized_distance_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    optimized_distance_km: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_minutes_saved: Mapped[float | None] = mapped_column(Float, nullable=True)
    optimized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )

    parcels: Mapped[list[Parcel]] = relationship(
        back_populates="route",
        cascade="all, delete-orphan",
        order_by="Parcel.stop_sequence",
    )


class Parcel(Base):
    """Individual parcel stop belonging to a courier route."""

    __tablename__ = "parcels"
    __table_args__ = (
        UniqueConstraint("route_id", "external_ref", name="uq_parcels_route_external_ref"),
        CheckConstraint(
            "delivery_lat >= -90.0 AND delivery_lat <= 90.0",
            name="ck_parcels_lat_range",
        ),
        CheckConstraint(
            "delivery_lon >= -180.0 AND delivery_lon <= 180.0",
            name="ck_parcels_lon_range",
        ),
        CheckConstraint(
            "stop_sequence IS NULL OR stop_sequence >= 1",
            name="ck_parcels_stop_seq_positive",
        ),
        CheckConstraint(
            "window_start IS NULL OR window_end IS NULL OR window_start <= window_end",
            name="ck_parcels_window_order",
        ),
        CheckConstraint(
            "eta_earliest IS NULL OR eta_latest IS NULL OR eta_earliest <= eta_latest",
            name="ck_parcels_eta_order",
        ),
        Index("ix_parcels_route_stop_seq", "route_id", "stop_sequence"),
        Index("ix_parcels_route_status", "route_id", "status"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    route_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("routes.id", ondelete="CASCADE"),
        nullable=False,
    )
    tracking_token: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    qr_secret: Mapped[str] = mapped_column(String(64), nullable=False)
    qr_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    external_ref: Mapped[str] = mapped_column(String(64), nullable=False)
    recipient_name: Mapped[str] = mapped_column(String(120), nullable=False)
    address_line: Mapped[str] = mapped_column(String(255), nullable=False)
    suburb: Mapped[str] = mapped_column(String(120), nullable=False)
    delivery_lat: Mapped[float] = mapped_column(Float, nullable=False)
    delivery_lon: Mapped[float] = mapped_column(Float, nullable=False)
    window_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    window_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[ParcelStatus] = mapped_column(
        Enum(ParcelStatus, native_enum=False, length=32),
        nullable=False,
        default=ParcelStatus.MANIFESTED,
    )
    stop_sequence: Mapped[int | None] = mapped_column(Integer, nullable=True)
    eta_earliest: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    eta_latest: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    failure_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )

    route: Mapped[Route] = relationship(back_populates="parcels")
    events: Mapped[list[ParcelEvent]] = relationship(
        back_populates="parcel",
        cascade="all, delete-orphan",
        order_by="ParcelEvent.occurred_at",
    )
    items: Mapped[list[ParcelItem]] = relationship(
        back_populates="parcel",
        cascade="all, delete-orphan",
        order_by="ParcelItem.created_at",
    )
    review: Mapped[ParcelReview | None] = relationship(
        back_populates="parcel",
        cascade="all, delete-orphan",
        uselist=False,
    )


class ParcelItem(Base):
    """Individual ordered item packed inside a parcel for arrival verification."""

    __tablename__ = "parcel_items"
    __table_args__ = (
        CheckConstraint("quantity >= 1", name="ck_parcel_items_qty_positive"),
        Index("ix_parcel_items_parcel_id", "parcel_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    parcel_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("parcels.id", ondelete="CASCADE"),
        nullable=False,
    )
    sku: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    verified_present: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )

    parcel: Mapped[Parcel] = relationship(back_populates="items")


class ParcelReview(Base):
    """Recipient post-delivery arrival condition and completeness review."""

    __tablename__ = "parcel_reviews"
    __table_args__ = (
        CheckConstraint(
            "star_rating >= 1 AND star_rating <= 5",
            name="ck_parcel_reviews_star_range",
        ),
        Index("ix_parcel_reviews_parcel_id", "parcel_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    parcel_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("parcels.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    condition_rating: Mapped[PackageCondition] = mapped_column(
        Enum(PackageCondition, native_enum=False, length=32),
        nullable=False,
    )
    star_rating: Mapped[int] = mapped_column(Integer, nullable=False)
    all_items_present: Mapped[bool] = mapped_column(Boolean, nullable=False)
    comment: Mapped[str | None] = mapped_column(String(500), nullable=True)
    submitted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )

    parcel: Mapped[Parcel] = relationship(back_populates="review")


class ParcelEvent(Base):
    """Immutable append-only audit log of parcel state transitions."""

    __tablename__ = "parcel_events"
    __table_args__ = (
        Index("ix_parcel_events_parcel_occurred", "parcel_id", "occurred_at"),
        Index("ix_parcel_events_route_occurred", "route_id", "occurred_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    parcel_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("parcels.id", ondelete="CASCADE"),
        nullable=False,
    )
    route_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("routes.id", ondelete="CASCADE"),
        nullable=False,
    )
    from_status: Mapped[ParcelStatus | None] = mapped_column(
        Enum(ParcelStatus, native_enum=False, length=32),
        nullable=True,
    )
    to_status: Mapped[ParcelStatus] = mapped_column(
        Enum(ParcelStatus, native_enum=False, length=32),
        nullable=False,
    )
    actor: Mapped[str] = mapped_column(String(80), nullable=False)
    note: Mapped[str | None] = mapped_column(String(255), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )

    parcel: Mapped[Parcel] = relationship(back_populates="events")
