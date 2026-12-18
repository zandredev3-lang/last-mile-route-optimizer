"""Domain enumerations shared across layers with zero framework dependencies."""

from __future__ import annotations

from enum import StrEnum


class RouteStatus(StrEnum):
    """Lifecycle states for a courier delivery route/manifest."""

    PLANNED = "PLANNED"
    OPTIMIZED = "OPTIMIZED"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"


class ParcelStatus(StrEnum):
    """Strict parcel delivery lifecycle states."""

    MANIFESTED = "MANIFESTED"
    SORTED = "SORTED"
    OUT_FOR_DELIVERY = "OUT_FOR_DELIVERY"
    NEXT_STOP = "NEXT_STOP"
    DELIVERED = "DELIVERED"
    FAILED_ATTEMPT = "FAILED_ATTEMPT"


class PackageCondition(StrEnum):
    """Recipient-reported package arrival condition."""

    INTACT = "INTACT"
    MINOR_DAMAGE = "MINOR_DAMAGE"
    DAMAGED = "DAMAGED"
    TAMPERED = "TAMPERED"
