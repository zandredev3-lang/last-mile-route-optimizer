"""Add parcel QR verification columns, parcel_items, and parcel_reviews tables.

Revision ID: 20261216_0002
Revises: 20261216_0001
Create Date: 2026-12-16 18:00:00
"""

from __future__ import annotations

import secrets
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261216_0002"
down_revision: str | Sequence[str] | None = "20261216_0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("parcels") as batch_op:
        batch_op.add_column(
            sa.Column(
                "qr_secret",
                sa.String(length=64),
                nullable=False,
                server_default="pending",
            )
        )
        batch_op.add_column(
            sa.Column("qr_verified_at", sa.DateTime(timezone=True), nullable=True)
        )

    connection = op.get_bind()
    rows = connection.execute(sa.text("SELECT id FROM parcels")).fetchall()
    for row in rows:
        connection.execute(
            sa.text("UPDATE parcels SET qr_secret = :secret WHERE id = :parcel_id"),
            {"secret": secrets.token_urlsafe(18), "parcel_id": row[0]},
        )

    with op.batch_alter_table("parcels") as batch_op:
        batch_op.alter_column("qr_secret", server_default=None)

    op.create_table(
        "parcel_items",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("parcel_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("sku", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("verified_present", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("quantity >= 1", name="ck_parcel_items_qty_positive"),
        sa.ForeignKeyConstraint(["parcel_id"], ["parcels.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_parcel_items_parcel_id", "parcel_items", ["parcel_id"])

    op.create_table(
        "parcel_reviews",
        sa.Column("id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("parcel_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column(
            "condition_rating",
            sa.Enum(
                "INTACT",
                "MINOR_DAMAGE",
                "DAMAGED",
                "TAMPERED",
                name="packagecondition",
                native_enum=False,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("star_rating", sa.Integer(), nullable=False),
        sa.Column("all_items_present", sa.Boolean(), nullable=False),
        sa.Column("comment", sa.String(length=500), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "star_rating >= 1 AND star_rating <= 5",
            name="ck_parcel_reviews_star_range",
        ),
        sa.ForeignKeyConstraint(["parcel_id"], ["parcels.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("parcel_id"),
    )
    op.create_index("ix_parcel_reviews_parcel_id", "parcel_reviews", ["parcel_id"])


def downgrade() -> None:
    op.drop_index("ix_parcel_reviews_parcel_id", table_name="parcel_reviews")
    op.drop_table("parcel_reviews")

    op.drop_index("ix_parcel_items_parcel_id", table_name="parcel_items")
    op.drop_table("parcel_items")

    with op.batch_alter_table("parcels") as batch_op:
        batch_op.drop_column("qr_verified_at")
        batch_op.drop_column("qr_secret")
