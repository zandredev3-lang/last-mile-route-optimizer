"""Strict parcel lifecycle state machine with zero framework dependencies."""

from __future__ import annotations

from types import MappingProxyType

from last_mile.domain.enums import ParcelStatus
from last_mile.domain.exceptions import InvalidStateTransitionError

ALLOWED_TRANSITIONS: MappingProxyType[ParcelStatus, frozenset[ParcelStatus]] = (
    MappingProxyType(
        {
            ParcelStatus.MANIFESTED: frozenset({ParcelStatus.SORTED}),
            ParcelStatus.SORTED: frozenset({ParcelStatus.OUT_FOR_DELIVERY}),
            ParcelStatus.OUT_FOR_DELIVERY: frozenset({ParcelStatus.NEXT_STOP}),
            ParcelStatus.NEXT_STOP: frozenset(
                {ParcelStatus.DELIVERED, ParcelStatus.FAILED_ATTEMPT}
            ),
            ParcelStatus.DELIVERED: frozenset(),
            ParcelStatus.FAILED_ATTEMPT: frozenset(),
        }
    )
)

TERMINAL_STATES: frozenset[ParcelStatus] = frozenset(
    {ParcelStatus.DELIVERED, ParcelStatus.FAILED_ATTEMPT}
)


def allowed_next_states(current_status: ParcelStatus) -> frozenset[ParcelStatus]:
    """Return the immutable set of valid target states from ``current_status``."""
    return ALLOWED_TRANSITIONS[current_status]


def is_terminal_status(status: ParcelStatus) -> bool:
    """Return True if ``status`` has no valid outgoing transitions."""
    return status in TERMINAL_STATES


def can_transition(current_status: ParcelStatus, target_status: ParcelStatus) -> bool:
    """Return True if transitioning from ``current_status`` to ``target_status`` is legal."""
    return target_status in ALLOWED_TRANSITIONS[current_status]


def validate_transition(
    current_status: ParcelStatus,
    target_status: ParcelStatus,
    *,
    parcel_id: str | None = None,
) -> ParcelStatus:
    """Validate a parcel state transition or raise ``InvalidStateTransitionError``."""
    if not can_transition(current_status, target_status):
        raise InvalidStateTransitionError(
            current_status=current_status,
            target_status=target_status,
            parcel_id=parcel_id,
        )
    return target_status
