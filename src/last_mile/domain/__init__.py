"""Pure domain layer: route optimization, state machine, and domain invariants."""

from last_mile.domain.enums import PackageCondition, ParcelStatus, RouteStatus
from last_mile.domain.exceptions import (
    DomainError,
    DomainValidationError,
    EntityNotFoundError,
    InvalidStateTransitionError,
    QrVerificationError,
    ReviewNotAllowedError,
)
from last_mile.domain.optimizer import (
    DeliveryStop,
    GeoPoint,
    OptimizedRoutePlan,
    ScheduledStop,
    calculate_open_tour_distance,
    compute_distance_matrix,
    compute_eta_schedule,
    haversine_km,
    nearest_neighbor_order,
    optimize_route,
    two_opt_improve,
)
from last_mile.domain.qr import build_qr_payload, generate_qr_secret, verify_qr_payload
from last_mile.domain.state_machine import (
    ALLOWED_TRANSITIONS,
    TERMINAL_STATES,
    allowed_next_states,
    can_transition,
    is_terminal_status,
    validate_transition,
)

__all__ = [
    "ALLOWED_TRANSITIONS",
    "DeliveryStop",
    "DomainError",
    "DomainValidationError",
    "EntityNotFoundError",
    "GeoPoint",
    "InvalidStateTransitionError",
    "OptimizedRoutePlan",
    "PackageCondition",
    "ParcelStatus",
    "QrVerificationError",
    "ReviewNotAllowedError",
    "RouteStatus",
    "ScheduledStop",
    "TERMINAL_STATES",
    "allowed_next_states",
    "build_qr_payload",
    "calculate_open_tour_distance",
    "can_transition",
    "compute_distance_matrix",
    "compute_eta_schedule",
    "generate_qr_secret",
    "haversine_km",
    "is_terminal_status",
    "nearest_neighbor_order",
    "optimize_route",
    "two_opt_improve",
    "validate_transition",
    "verify_qr_payload",
]
