"""Create routes, parcels, and parcel_events tables.

Revision ID: 20261216_0001
Revises:
Create Date: 2026-12-16 15:25:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261216_0001"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "routes",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("driver_name", sa.String(length=120), nullable=True),
        sa.Column("vehicle_id", sa.String(length=64), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "PLANNED",
                "OPTIMIZED",
                "IN_PROGRESS",
                "COMPLETED",
                name="routestatus",
                native_enum=False,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("depot_name", sa.String(length=120), nullable=False),
        sa.Column("depot_lat", sa.Float(), nullable=False),
        sa.Column("depot_lon", sa.Float(), nullable=False),
        sa.Column("departure_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("avg_speed_kmh", sa.Float(), nullable=False),
        sa.Column("stop_dwell_minutes", sa.Float(), nullable=False),
        sa.Column("delay_minutes", sa.Float(), nullable=False),
        sa.Column("unoptimized_distance_km", sa.Float(), nullable=True),
        sa.Column("optimized_distance_km", sa.Float(), nullable=True),
        sa.Column("estimated_minutes_saved", sa.Float(), nullable=True),
        sa.Column("optimized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "depot_lat >= -90.0 AND depot_lat <= 90.0",
            name="ck_routes_depot_lat_range",
        ),
        sa.CheckConstraint(
            "depot_lon >= -180.0 AND depot_lon <= 180.0",
            name="ck_routes_depot_lon_range",
        ),
        sa.CheckConstraint("avg_speed_kmh > 0.0", name="ck_routes_avg_speed_positive"),
        sa.CheckConstraint("stop_dwell_minutes >= 0.0", name="ck_routes_dwell_non_negative"),
        sa.CheckConstraint("delay_minutes >= 0.0", name="ck_routes_delay_non_negative"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_index("ix_routes_status_departure", "routes", ["status", "departure_at"])

    op.create_table(
        "parcels",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("route_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("tracking_token", sa.String(length=64), nullable=False),
        sa.Column("external_ref", sa.String(length=64), nullable=False),
        sa.Column("recipient_name", sa.String(length=120), nullable=False),
        sa.Column("address_line", sa.String(length=255), nullable=False),
        sa.Column("suburb", sa.String(length=120), nullable=False),
        sa.Column("delivery_lat", sa.Float(), nullable=False),
        sa.Column("delivery_lon", sa.Float(), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("window_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "status",
            sa.Enum(
                "MANIFESTED",
                "SORTED",
                "OUT_FOR_DELIVERY",
                "NEXT_STOP",
                "DELIVERED",
                "FAILED_ATTEMPT",
                name="parcelstatus",
                native_enum=False,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("stop_sequence", sa.Integer(), nullable=True),
        sa.Column("eta_earliest", sa.DateTime(timezone=True), nullable=True),
        sa.Column("eta_latest", sa.DateTime(timezone=True), nullable=True),
        sa.Column("delivered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_reason", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "delivery_lat >= -90.0 AND delivery_lat <= 90.0",
            name="ck_parcels_lat_range",
        ),
        sa.CheckConstraint(
            "delivery_lon >= -180.0 AND delivery_lon <= 180.0",
            name="ck_parcels_lon_range",
        ),
        sa.CheckConstraint(
            "stop_sequence IS NULL OR stop_sequence >= 1",
            name="ck_parcels_stop_seq_positive",
        ),
        sa.CheckConstraint(
            "window_start IS NULL OR window_end IS NULL OR window_start <= window_end",
            name="ck_parcels_window_order",
        ),
        sa.CheckConstraint(
            "eta_earliest IS NULL OR eta_latest IS NULL OR eta_earliest <= eta_latest",
            name="ck_parcels_eta_order",
        ),
        sa.ForeignKeyConstraint(["route_id"], ["routes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("route_id", "external_ref", name="uq_parcels_route_external_ref"),
        sa.UniqueConstraint("tracking_token"),
    )
    op.create_index("ix_parcels_route_status", "parcels", ["route_id", "status"])
    op.create_index("ix_parcels_route_stop_seq", "parcels", ["route_id", "stop_sequence"])

    op.create_table(
        "parcel_events",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("parcel_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("route_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "from_status",
            sa.Enum(
                "MANIFESTED",
                "SORTED",
                "OUT_FOR_DELIVERY",
                "NEXT_STOP",
                "DELIVERED",
                "FAILED_ATTEMPT",
                name="parcelstatus",
                native_enum=False,
                length=32,
            ),
            nullable=True,
        ),
        sa.Column(
            "to_status",
            sa.Enum(
                "MANIFESTED",
                "SORTED",
                "OUT_FOR_DELIVERY",
                "NEXT_STOP",
                "DELIVERED",
                "FAILED_ATTEMPT",
                name="parcelstatus",
                native_enum=False,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("actor", sa.String(length=80), nullable=False),
        sa.Column("note", sa.String(length=255), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["parcel_id"], ["parcels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["route_id"], ["routes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_parcel_events_parcel_occurred",
        "parcel_events",
        ["parcel_id", "occurred_at"],
    )
    op.create_index(
        "ix_parcel_events_route_occurred",
        "parcel_events",
        ["route_id", "occurred_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_parcel_events_route_occurred", table_name="parcel_events")
    op.drop_index("ix_parcel_events_parcel_occurred", table_name="parcel_events")
    op.drop_table("parcel_events")

    op.drop_index("ix_parcels_route_stop_seq", table_name="parcels")
    op.drop_index("ix_parcels_route_status", table_name="parcels")
    op.drop_table("parcels")

    op.drop_index("ix_routes_status_departure", table_name="routes")
    op.drop_table("routes")
